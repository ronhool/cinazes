"""CINAZES contact relay. Python 3.10+, standard library only."""
import getpass
import json
import os
from pathlib import Path
import secrets
import sqlite3
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parent
COPY = json.loads((ROOT / 'scenario.json').read_text())


class ApiError(Exception):
    pass


def api(token, method, **params):
    request = urllib.request.Request(
        f'https://api.telegram.org/bot{token}/{method}',
        data=json.dumps(params).encode(), headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(request, timeout=40) as response:
            result = json.load(response)
    except urllib.error.HTTPError as error:
        # Never log the request URL: it contains the token.
        raise ApiError(f'Telegram HTTP {error.code}') from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise ApiError('Нет соединения с Telegram') from None
    if not result.get('ok'):
        raise ApiError('Telegram отклонил запрос')
    return result['result']


class Bot:
    def __init__(self, token, db, claim):
        self.token, self.db, self.claim = token, db, claim
        db.executescript('''
        CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE IF NOT EXISTS routes (message INTEGER PRIMARY KEY, chat INTEGER);
        CREATE TABLE IF NOT EXISTS topics (chat INTEGER PRIMARY KEY, topic TEXT);
        CREATE TABLE IF NOT EXISTS conversations (chat INTEGER PRIMARY KEY, phase TEXT DEFAULT 'draft', topic TEXT DEFAULT 'Сообщение', header INTEGER);
        CREATE TABLE IF NOT EXISTS drafts (chat INTEGER, message INTEGER, copied INTEGER, PRIMARY KEY(chat, message));
        ''')

    def setting(self, key):
        row = self.db.execute('SELECT value FROM settings WHERE key=?', (key,)).fetchone()
        return row[0] if row else None

    def save(self, key, value):
        self.db.execute('INSERT OR REPLACE INTO settings VALUES (?,?)', (key, str(value)))
        self.db.commit()

    def send(self, chat, text, **kwargs):
        return api(self.token, 'sendMessage', chat_id=chat, text=text, **kwargs)

    def handle(self, update):
        message = update.get('message')
        if not message or message['chat']['type'] != 'private':
            return
        chat = message['chat']['id']
        text = message.get('text', '')
        owner = self.setting('owner')
        if not owner:
            if text.startswith('/claim ') and secrets.compare_digest(text[7:].strip(), self.claim):
                self.save('owner', chat)
                self.send(chat, 'Вы подключены как владелец CINAZES. Заявки будут приходить сюда. '
                          'Чтобы ответить клиенту, используйте «Ответить» на сообщении заявки.')
            else:
                self.send(chat, 'Приём заявок пока настраивается. Пожалуйста, вернитесь позже.')
            return
        if str(chat) == owner:
            reply = message.get('reply_to_message', {}).get('message_id')
            target = self.db.execute('SELECT chat FROM routes WHERE message=?', (reply,)).fetchone()
            if target:
                api(self.token, 'copyMessage', chat_id=target[0], from_chat_id=chat,
                    message_id=message['message_id'])
            else:
                self.send(chat, 'Используйте «Ответить» на сообщении клиента, чтобы отправить ответ.')
            return
        self.db.execute('INSERT OR IGNORE INTO conversations (chat) VALUES (?)', (chat,))
        self.db.commit()
        phase, topic, header = self.db.execute(
            'SELECT phase, topic, header FROM conversations WHERE chat=?', (chat,)).fetchone()
        def keyboard(labels):
            return {'keyboard': [[{'text': label}] for label in labels],
                    'resize_keyboard': True, 'one_time_keyboard': True}
        def tell(key, labels=None):
            self.send(chat, COPY[key], reply_markup=keyboard(labels) if labels else {'remove_keyboard': True})
        if text.split(' ')[0] in ('/start', '/help'):
            # Keep existing drafts; reopening the menu must never discard files.
            self.db.execute("UPDATE conversations SET phase='draft' WHERE chat=?", (chat,))
            self.db.commit()
            tell('welcome', COPY['main'])
            if self.db.execute('SELECT 1 FROM drafts WHERE chat=?', (chat,)).fetchone():
                tell('draft', ['Отправить'])
            return
        if text == 'Отправить':
            items = self.db.execute('SELECT message, copied FROM drafts WHERE chat=? ORDER BY message', (chat,)).fetchall()
            if not items:
                tell('empty', ['Отправить'])
                return
            try:
                if not header:
                    user = message.get('from', {})
                    username = '@' + user['username'] if user.get('username') else 'без username'
                    header = self.send(owner, f"CINAZES · {topic}\n{user.get('first_name', 'Посетитель')} · {username}")['message_id']
                    self.db.execute('INSERT OR REPLACE INTO routes VALUES (?,?)', (header, chat))
                    self.db.execute('UPDATE conversations SET header=? WHERE chat=?', (header, chat))
                    self.db.commit()
                for source, copied in items:
                    if copied:
                        continue
                    copied = api(self.token, 'copyMessage', chat_id=int(owner), from_chat_id=chat,
                                 message_id=source)['message_id']
                    self.db.execute('INSERT OR REPLACE INTO routes VALUES (?,?)', (copied, chat))
                    self.db.execute('UPDATE drafts SET copied=? WHERE chat=? AND message=?', (copied, chat, source))
                    self.db.commit()
                tell('sent')
            except ApiError:
                # Preserve the draft and progress so the visitor can retry.
                tell('error', ['Отправить'])
                return
            self.db.execute('DELETE FROM drafts WHERE chat=?', (chat,))
            self.db.execute("UPDATE conversations SET phase='live', header=NULL WHERE chat=?", (chat,))
            self.db.commit()
            return
        # Once the introduction is sent, all ordinary messages are conversation.
        if phase != 'live':
            prompts = dict(zip(COPY['main'] + COPY['stages'],
                               ['project', 'cooperation', 'question', 'brief', 'stuck', 'approved']))
            if text in prompts:
                self.db.execute('UPDATE conversations SET topic=? WHERE chat=?', (text, chat))
                self.db.commit()
                key = prompts[text]
                value = COPY[key] + ('\n\n' + COPY['format'] if text in COPY['stages'] else '')
                self.send(chat, value, reply_markup=keyboard(COPY['stages']) if key == 'cooperation' else {'remove_keyboard': True})
                if self.db.execute('SELECT 1 FROM drafts WHERE chat=?', (chat,)).fetchone():
                    tell('draft', ['Отправить'])
                return
        if not any(key in message for key in ('text', 'photo', 'document', 'video', 'audio', 'voice', 'animation', 'sticker')):
            self.send(chat, 'Пришлите сообщение текстом, файлом или голосовым.')
            return
        if phase == 'live':
            try:
                user = message.get('from', {})
                username = '@' + user['username'] if user.get('username') else 'без username'
                label = self.send(owner, f"CINAZES · {topic}\n{user.get('first_name', 'Посетитель')} · {username}")
                self.db.execute('INSERT OR REPLACE INTO routes VALUES (?,?)', (label['message_id'], chat))
                self.db.commit()
                copied = api(self.token, 'copyMessage', chat_id=int(owner), from_chat_id=chat,
                             message_id=message['message_id'])
                self.db.execute('INSERT OR REPLACE INTO routes VALUES (?,?)', (copied['message_id'], chat))
                self.db.commit()
            except ApiError:
                tell('error')
            return
        first = not self.db.execute('SELECT 1 FROM drafts WHERE chat=?', (chat,)).fetchone()
        self.db.execute('INSERT OR IGNORE INTO drafts (chat, message) VALUES (?,?)', (chat, message['message_id']))
        self.db.commit()
        if first:
            tell('draft', ['Отправить'])



def main():
    os.umask(0o077)
    token_path = ROOT / '.token'
    token = os.environ.get('TELEGRAM_BOT_TOKEN') or (token_path.read_text().strip() if token_path.exists() else '')
    if not token:
        token = getpass.getpass('Вставьте токен BotFather (ввод скрыт): ').strip()
        if not token:
            raise SystemExit('Токен не указан.')
        # Validate before saving; do not print secret or remote error body.
        try:
            api(token, 'getMe')
        except ApiError as error:
            raise SystemExit(str(error)) from None
        token_path.write_text(token)
    db = sqlite3.connect(ROOT / 'state.sqlite3')
    bot = Bot(token, db, secrets.token_urlsafe(24))
    try:
        info = api(token, 'getMe')
        if info.get('username') != 'cinazes_contact_bot':
            raise SystemExit('Токен принадлежит другому боту. Нужен cinazes_contact_bot.')
        webhook = api(token, 'getWebhookInfo')
        if webhook.get('url'):
            raise SystemExit('У бота уже настроен webhook. Сначала согласуйте переключение способа запуска.')
        print('Бот запущен. Для остановки: Ctrl+C.', flush=True)
        if not bot.setting('owner'):
            print('В личном чате с ботом отправьте:\n/claim ' + bot.claim, flush=True)
        while True:
            try:
                updates = api(token, 'getUpdates', offset=int(bot.setting('offset') or 0),
                              timeout=25, allowed_updates=['message'])
                for update in updates:
                    bot.handle(update)
                    bot.save('offset', update['update_id'] + 1)
            except ApiError as error:
                print(str(error) + '. Повтор через 5 секунд.', flush=True)
                time.sleep(5)
    except ApiError as error:
        raise SystemExit(str(error)) from None
    finally:
        db.close()


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        pass
