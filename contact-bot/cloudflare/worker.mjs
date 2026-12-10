import COPY from '../scenario.json' with {type: 'json'};

export async function handle(message, env, api) {
  if (!message?.chat) return;
  if (message.chat.type !== 'private') {
    const isGroup = ['group', 'supergroup'].includes(message.chat.type);
    const isOwner = env.OWNER_CHAT_ID && String(message.from?.id) === String(env.OWNER_CHAT_ID);
    const isCommand = /^\/chatid(?:@cinazes_contact_bot)?\s*$/i.test(message.text || '');
    if (isGroup && isOwner && isCommand) {
      await api('sendMessage', {chat_id: message.chat.id, text: `ID группы: ${message.chat.id}`});
    }
    return;
  }
  const chat = message.chat.id;
  const text = message.text || '';
  const send = (id, value, extra = {}) => api('sendMessage', {chat_id: id, text: value, ...extra});
  const sql = (query, ...values) => env.DB.prepare(query).bind(...values);
  const route = id => sql('INSERT OR REPLACE INTO routes VALUES (?, ?)', id, chat).run();
  const keyboard = labels => ({keyboard: labels.map(text => [{text}]), resize_keyboard: true, one_time_keyboard: true});
  const tell = (key, labels) => send(chat, COPY[key], {reply_markup: labels ? keyboard(labels) : {remove_keyboard: true}});
  const heading = async topic => {
    const user = message.from || {};
    const result = await send(env.OWNER_CHAT_ID, `CINAZES · ${topic}\n${user.first_name || 'Посетитель'} · ${user.username ? '@' + user.username : 'без username'}`);
    await route(result.message_id);
    return result.message_id;
  };
  if (String(chat) === String(env.OWNER_CHAT_ID)) {
    const reply = message.reply_to_message?.message_id;
    const target = reply ? await sql('SELECT chat FROM routes WHERE message = ?', reply).first() : null;
    if (!target) {
      await send(chat, 'Чтобы ответить клиенту, используйте «Ответить» на его сообщении.');
      return;
    }
    await api('copyMessage', {chat_id: target.chat, from_chat_id: chat, message_id: message.message_id});
    return;
  }
  const minute = Math.floor(Date.now() / 60000);
  const allowance = await sql(`
    INSERT INTO message_limits (chat, minute, count) VALUES (?, ?, 1)
    ON CONFLICT(chat, minute) DO UPDATE SET count = count + 1
    WHERE count < 30
    RETURNING count
  `, chat, minute).first();
  if (!allowance) return;

  await sql('INSERT OR IGNORE INTO conversations (chat) VALUES (?)', chat).run();
  const state = await sql('SELECT phase, topic, header FROM conversations WHERE chat=?', chat).first();
  if (['/start', '/help'].includes(text.split(' ')[0])) {
    await sql("UPDATE conversations SET phase='draft' WHERE chat=?", chat).run();
    await tell('welcome', COPY.main);
    if (await sql('SELECT 1 FROM drafts WHERE chat=?', chat).first()) await tell('draft', ['Отправить']);
    return;
  }
  if (text === 'Отправить') {
    const {results: items} = await sql('SELECT message, copied FROM drafts WHERE chat=? ORDER BY message', chat).all();
    if (!items.length) { await tell('empty', ['Отправить']); return; }
    try {
      if (!state.header) {
        const header = await heading(state.topic);
        await sql('UPDATE conversations SET header=? WHERE chat=?', header, chat).run();
      }
      for (const item of items) {
        if (item.copied) continue;
        const copied = await api('copyMessage', {chat_id: env.OWNER_CHAT_ID, from_chat_id: chat, message_id: item.message});
        await route(copied.message_id);
        await sql('UPDATE drafts SET copied=? WHERE chat=? AND message=?', copied.message_id, chat, item.message).run();
      }
    } catch {
      await tell('error', ['Отправить']);
      return;
    }
    await env.DB.batch([
      sql('DELETE FROM drafts WHERE chat=? AND message<=? AND copied IS NOT NULL', chat, items.at(-1).message),
      sql(`UPDATE conversations SET phase=CASE WHEN EXISTS
        (SELECT 1 FROM drafts WHERE chat=?) THEN 'draft' ELSE 'live' END,
        header=NULL WHERE chat=?`, chat, chat)
    ]);
    const pending = await sql('SELECT 1 FROM drafts WHERE chat=?', chat).first();
    await tell('sent', pending ? ['Отправить'] : undefined);
    return;
  }
  if (state.phase !== 'live') {
    const prompts = new Map([...COPY.main, ...COPY.stages].map((label, index) => [label, ['project', 'cooperation', 'question', 'brief', 'stuck', 'approved'][index]]));
    if (prompts.has(text)) {
      await sql('UPDATE conversations SET topic=? WHERE chat=?', text, chat).run();
      const key = prompts.get(text);
      await send(chat, COPY[key] + (COPY.stages.includes(text) ? '\n\n' + COPY.format : ''), {
        reply_markup: key === 'cooperation' ? keyboard(COPY.stages) : {remove_keyboard: true}
      });
      if (await sql('SELECT 1 FROM drafts WHERE chat=?', chat).first()) await tell('draft', ['Отправить']);
      return;
    }
  }
  if (!['text', 'photo', 'document', 'video', 'audio', 'voice', 'animation', 'sticker'].some(key => key in message)) {
    await send(chat, 'Пришлите сообщение текстом, файлом или голосовым.');
    return;
  }
  if (state.phase === 'live') {
    // No automatic acknowledgements during the personal conversation.
    await heading(state.topic);
    const copied = await api('copyMessage', {chat_id: env.OWNER_CHAT_ID, from_chat_id: chat, message_id: message.message_id});
    await route(copied.message_id);
    return;
  }
  const first = !await sql('SELECT 1 FROM drafts WHERE chat=?', chat).first();
  const stored = await sql(`
    INSERT OR IGNORE INTO drafts (chat, message)
    SELECT ?, ? WHERE (SELECT COUNT(*) FROM drafts WHERE chat=?) < 20
    RETURNING message
  `, chat, message.message_id, chat).first();
  if (!stored) {
    const existing = await sql('SELECT 1 FROM drafts WHERE chat=? AND message=?', chat, message.message_id).first();
    if (!existing) await send(chat, 'В черновике уже 20 сообщений. Отправьте их, затем добавьте остальное.', {
      reply_markup: keyboard(['Отправить']),
    });
    return;
  }
  if (first) await tell('draft', ['Отправить']);
}

async function telegram(token, method, params = {}) {
  const response = await fetch(`https://api.telegram.org/bot${token}/${method}`, {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(params),
    signal: AbortSignal.timeout(20000),
  });
  const result = await response.json();
  if (!response.ok || !result.ok) throw new Error('Telegram request failed');
  return result.result;
}

export async function expireRecords(db, now) {
  await db.batch([
    db.prepare(`DELETE FROM drafts WHERE (chat, message) IN
      (SELECT chat, message FROM draft_expiry WHERE expires <= ?)`).bind(now),
    db.prepare(`DELETE FROM routes WHERE message IN
      (SELECT message FROM route_expiry WHERE expires <= ?)`).bind(now),
    db.prepare(`UPDATE conversations SET header = NULL WHERE phase = 'draft' AND header IS NOT NULL
      AND NOT EXISTS (SELECT 1 FROM drafts WHERE drafts.chat = conversations.chat)`).bind(),
  ]);
}

export async function maintain(env, now, callTelegram = telegram) {
  let cleanupFailed = false;
  try {
    await expireRecords(env.DB, now);
  } catch {
    cleanupFailed = true;
    console.error(JSON.stringify({event: 'contact_cleanup_failed'}));
  }
  if (!env.ALERT_CHAT_ID) return;

  const issues = cleanupFailed ? ['Не удалось проверить и очистить базу заявок.'] : [];
  try {
    const info = await callTelegram(env.BOT_TOKEN, 'getWebhookInfo');
    if (!info.url) issues.push('Webhook Telegram не подключён.');
    if (info.last_error_date >= now - 600) issues.push('Telegram сообщил об ошибке доставки за последние 10 минут.');
    if (info.pending_update_count >= 10) issues.push('В очереди Telegram 10 или больше обновлений.');
  } catch {
    issues.push('Не удалось получить состояние webhook.');
  }
  if (!issues.length) return;
  try {
    await callTelegram(env.ALERT_BOT_TOKEN || env.BOT_TOKEN, 'sendMessage', {
      chat_id: env.ALERT_CHAT_ID,
      text: ['CINAZES · проверка бота', ...issues].join('\n'),
    });
  } catch {
    console.error(JSON.stringify({event: 'contact_alert_failed'}));
  }
}

export default {
  async scheduled(controller, env) {
    await maintain(env, Math.floor(controller.scheduledTime / 1000));
  },
  async fetch(request, env) {
    const path = new URL(request.url).pathname;
    if (path === '/health' && request.method === 'GET') return new Response('CINAZES bot');
    if (path === '/ready' && request.method === 'GET') {
      const headers = {'Cache-Control': 'no-store'};
      try {
        if (!env.BOT_TOKEN || !env.OWNER_CHAT_ID || !env.WEBHOOK_SECRET) throw new Error();
        await env.DB.prepare('SELECT 1 FROM message_limits LIMIT 1').first();
        return new Response('OK', {headers});
      } catch {
        return new Response('Unavailable', {status: 503, headers});
      }
    }
    if (path !== '/telegram' || request.method !== 'POST') return new Response('Not found', {status: 404});
    if (!env.WEBHOOK_SECRET || request.headers.get('X-Telegram-Bot-Api-Secret-Token') !== env.WEBHOOK_SECRET) return new Response('Forbidden', {status: 403});
    if (!env.BOT_TOKEN || !env.OWNER_CHAT_ID || !env.DB) return new Response('Not configured', {status: 503});
    let update;
    try { update = await request.json(); } catch { return new Response('Bad request', {status: 400}); }
    if (!Number.isSafeInteger(update?.update_id)) return new Response('Bad update', {status: 400});
    try {
      const seen = await env.DB.prepare('SELECT id FROM processed WHERE id = ?').bind(update.update_id).first();
      if (seen) return new Response('OK');
      const api = (method, params) => telegram(env.BOT_TOKEN, method, params);
      await handle(update.message, env, api);
      await env.DB.prepare('INSERT OR IGNORE INTO processed (id) VALUES (?)').bind(update.update_id).run();
      await env.DB.prepare('DELETE FROM message_limits WHERE minute < ?').bind(Math.floor(Date.now() / 60000) - 60).run();
      await env.DB.prepare("DELETE FROM processed WHERE created < datetime('now', '-7 days')").run();
      return new Response('OK');
    } catch {
      console.error(JSON.stringify({event: 'telegram_delivery_failed'}));
      return new Response('Delivery failed; retry', {status: 503});
    }
  }
};
