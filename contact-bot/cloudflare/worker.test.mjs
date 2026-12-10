import {test} from 'node:test';
import assert from 'node:assert/strict';
import {DatabaseSync} from 'node:sqlite';
import {readFileSync} from 'node:fs';
import worker, {expireRecords, handle, maintain} from './worker.mjs';
import COPY from '../scenario.json' with {type: 'json'};

function fixture(t) {
  const db = new DatabaseSync(':memory:');
  db.exec(readFileSync(new URL('./schema.sql', import.meta.url), 'utf8'));
  t.after(() => db.close());
  const prepare = query => {
    const stmt = db.prepare(query);
    const bound = args => ({first: async () => stmt.get(...args) || null, all: async () => ({results: stmt.all(...args)}), run: async () => stmt.run(...args)});
    return {bind: (...args) => bound(args), ...bound([])};
  };
  const env = {OWNER_CHAT_ID: '1', DB: {prepare, batch: async statements => {for (const stmt of statements) await stmt.run();}}};
  const calls = [];
  const api = async (method, params) => {calls.push([method, params]); return {message_id: calls.length + 1000};};
  let id = 0;
  const receive = (text = '', extra = {}, chat = 2, transport = api) => handle({chat: {id: chat, type: 'private'}, from: {first_name: 'Test'}, text, message_id: ++id, ...extra}, env, transport);
  return {db, env, calls, api, receive};
}

test('unauthenticated webhook cannot reach storage or Telegram', async () => {
  const response = await worker.fetch(new Request('https://example.com/telegram', {method: 'POST', body: '{}'}), {WEBHOOK_SECRET: 'secret'});
  assert.equal(response.status, 403);
});
test('all branch prompts match final approved text', async t => {
  const {receive, calls} = fixture(t);
  const keys = ['project', 'cooperation', 'question', 'brief', 'stuck', 'approved'];
  for (const [index, label] of [...COPY.main, ...COPY.stages].entries()) {
    await receive(label);
    assert.equal(calls.at(-1)[1].text, COPY[keys[index]] + (COPY.stages.includes(label) ? '\n\n' + COPY.format : ''));
  }
});
test('draft text and files wait for send, then personal conversation is quiet', async t => {
  const {receive, calls, db} = fixture(t);
  await receive('/start');
  assert.equal(calls.at(-1)[1].text, COPY.welcome);
  await receive('Описание');
  await receive('', {document: {file_id: 'file'}});
  assert.equal(calls.filter(c => c[0] === 'copyMessage').length, 0);
  assert.equal(calls.filter(c => c[1].text === COPY.draft).length, 1);
  await receive('Отправить');
  assert.equal(calls.filter(c => c[0] === 'copyMessage').length, 2);
  assert.equal(calls.at(-1)[1].text, COPY.sent);
  assert.equal(db.prepare('SELECT count(*) AS n FROM drafts').get().n, 0);
  const before = calls.length;
  await receive('Дополнение');
  assert.ok(calls.slice(before).every(c => String(c[1].chat_id) === '1'));
  const route = db.prepare('SELECT message FROM routes ORDER BY message DESC').get();
  await receive('Ответ', {reply_to_message: {message_id: route.message}}, 1);
  assert.equal(calls.at(-1)[0], 'copyMessage');
  assert.equal(calls.at(-1)[1].chat_id, 2);
});
test('empty send only shows approved empty message', async t => {
  const {receive, calls} = fixture(t);
  await receive('Отправить');
  assert.equal(calls.length, 1);
  assert.equal(calls[0][1].text, COPY.empty);
});
test('partially failed batch keeps draft and retries only unfinished copies', async t => {
  const {receive, calls, api} = fixture(t);
  await receive('Первое');
  await receive('Второе');
  let copied = 0;
  await receive('Отправить', {}, 2, async (method, params) => {
    if (method === 'copyMessage' && ++copied === 2) throw Error('failed');
    return api(method, params);
  });
  assert.equal(calls.at(-1)[1].text, COPY.error);
  assert.ok(!calls.some(c => c[1].text === COPY.sent));
  const before = calls.length;
  await receive('Отправить');
  assert.equal(calls.slice(before).filter(c => c[0] === 'copyMessage').length, 1);
  assert.equal(calls.at(-1)[1].text, COPY.sent);
});
test('reopening menu preserves draft', async t => {
  const {receive, db} = fixture(t);
  await receive('Черновик');
  await receive('/start');
  assert.equal(db.prepare('SELECT count(*) AS n FROM drafts').get().n, 1);
});
test('groups are ignored', async () => {
  await handle({chat: {id: 2, type: 'group'}}, {}, () => {throw Error('must not send');});
});

test('a message arriving during delivery stays in the draft and can be sent next', async t => {
  const {receive, calls, db, api} = fixture(t);
  await receive('Первое');
  await receive('Отправить', {}, 2, async (method, params) => {
    if (method === 'copyMessage') await receive('Дополнение');
    return api(method, params);
  });
  assert.equal(db.prepare('SELECT count(*) AS n FROM drafts').get().n, 1);
  assert.equal(db.prepare('SELECT phase FROM conversations').get().phase, 'draft');
  await receive('Отправить');
  assert.equal(calls.filter(([method]) => method === 'copyMessage').length, 2);
  assert.equal(db.prepare('SELECT count(*) AS n FROM drafts').get().n, 0);
});

test('draft cap preserves queued messages and allows submission', async t => {
  const {receive, calls, db} = fixture(t);
  for (let i = 0; i < 21; i++) await receive(`Сообщение ${i}`);
  assert.equal(db.prepare('SELECT count(*) AS n FROM drafts').get().n, 20);
  assert.match(calls.at(-1)[1].text, /уже 20/);
  await receive('Отправить');
  assert.equal(calls.filter(([method]) => method === 'copyMessage').length, 20);
});

test('rate limit stops excessive replies', async t => {
  const {receive, calls} = fixture(t);
  for (let i = 0; i < 30; i++) await receive('/start');
  const before = calls.length;
  await receive('/start');
  assert.equal(calls.length, before);
});

test('retention expires only due records and tracks existing records on migration', async t => {
  const {db, env} = fixture(t);
  db.exec(`
    INSERT INTO drafts (chat, message) VALUES (2, 1), (2, 2);
    INSERT INTO routes (message, chat) VALUES (100, 2), (101, 2);
    UPDATE draft_expiry SET expires = 1 WHERE message = 1;
    UPDATE route_expiry SET expires = 1 WHERE message = 100;
    DELETE FROM draft_expiry WHERE message = 2;
    DELETE FROM route_expiry WHERE message = 101;
  `);
  db.exec(readFileSync(new URL('./schema.sql', import.meta.url), 'utf8'));
  const now = Math.floor(Date.now() / 1000);
  assert.ok(db.prepare('SELECT expires FROM draft_expiry WHERE message = 2').get().expires >= now + 604799);
  assert.ok(db.prepare('SELECT expires FROM route_expiry WHERE message = 101').get().expires >= now + 7775999);
  await expireRecords(env.DB, now);
  assert.deepEqual(db.prepare('SELECT message FROM drafts').all().map(row => row.message), [2]);
  assert.deepEqual(db.prepare('SELECT message FROM routes').all().map(row => row.message), [101]);
  assert.equal(db.prepare('SELECT count(*) AS n FROM route_expiry').get().n, 1);
});

test('monitoring alerts only the configured chat when Telegram reports trouble', async t => {
  const {env} = fixture(t);
  const calls = [];
  let pending = 0;
  const transport = async (token, method, params) => {
    calls.push({token, method, params});
    return {url: 'https://worker.example/telegram', pending_update_count: pending};
  };
  const config = {...env, BOT_TOKEN: 'contact', ALERT_BOT_TOKEN: 'monitor', ALERT_CHAT_ID: '-1001'};
  await maintain(config, 3600, transport);
  assert.deepEqual(calls.map(call => call.method), ['getWebhookInfo']);
  pending = 10;
  await maintain(config, 4200, transport);
  assert.equal(calls.at(-1).token, 'monitor');
  assert.equal(calls.at(-1).params.chat_id, '-1001');
  assert.match(calls.at(-1).params.text, /10 или больше/);
});

test('only the owner can request the group ID', async () => {
  const calls = [];
  const env = {OWNER_CHAT_ID: '1'};
  const api = (...args) => calls.push(args);
  const group = {chat: {id: -123456789, type: 'group'}, text: '/chatid@cinazes_contact_bot'};
  await handle({...group, from: {id: 2}}, env, api);
  await handle({...group, from: {id: 1}, text: 'тест'}, env, api);
  assert.deepEqual(calls, []);
  await handle({...group, from: {id: 1}}, env, api);
  assert.deepEqual(calls, [['sendMessage', {chat_id: -123456789, text: 'ID группы: -123456789'}]]);
});
