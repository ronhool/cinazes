"""Interactive first deployment; run locally, never prints credentials."""
import getpass
import json
from pathlib import Path
import re
import secrets
import shutil
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from bot import api, ApiError


def run(*args, value=None, capture=False):
    result = subprocess.run(['npx', '--yes', 'wrangler@4', *args], cwd=ROOT,
                            input=value, text=True, capture_output=capture or value is not None)
    if result.returncode:
        if value is None and capture:
            print(result.stdout)
            print(result.stderr)
        raise SystemExit('Команда Cloudflare не выполнена: ' + ' '.join(args) +
                         '. Исправьте ошибку и запустите публикацию повторно.')
    return result.stdout or ''


def wait_for_worker(worker_url, attempts=6):
    for attempt in range(attempts):
        try:
            request = urllib.request.Request(
                worker_url + '/health',
                headers={'User-Agent': 'CINAZES-Bot-Deploy/1.0 (+https://cinazes.ru)'},
            )
            with urllib.request.urlopen(request, timeout=10) as response:
                if response.status == 200 and response.read(100).decode() == 'CINAZES bot':
                    return
                raise SystemExit('Адрес отвечает, но это не ожидаемая версия бота. Telegram не переключён.')
        except urllib.error.URLError as error:
            # This URL contains no credentials, so the network reason is safe to show.
            print('Адрес пока недоступен: ' + str(error.reason), flush=True)
            if attempt + 1 < attempts:
                print('Повторная проверка через 5 секунд…', flush=True)
                time.sleep(5)
    raise SystemExit('Не удалось открыть /health. Telegram не переключён. '
                     'Проверьте адрес в браузере и пришлите сообщение ошибки. '
                     'Продолжить без повторной публикации: запустите этот скрипт с --finish.')


def main():
    if not shutil.which('npx'):
        raise SystemExit('Нужен Node.js LTS: https://nodejs.org/ — установите и откройте новый терминал.')
    token_path = ROOT.parent / '.token'
    token = token_path.read_text().strip() if token_path.exists() else getpass.getpass('Токен BotFather (ввод скрыт): ').strip()
    if api(token, 'getMe').get('username') != 'cinazes_contact_bot':
        raise SystemExit('Нужен токен cinazes_contact_bot.')
    active_url = api(token, 'getWebhookInfo').get('url')
    if active_url:
        if not re.fullmatch(r'https://cinazes-contact-bot\.[a-zA-Z0-9-]+\.workers\.dev/telegram', active_url):
            raise SystemExit('У бота уже настроен другой webhook. Сначала проверьте его назначение.')
        worker_url = active_url.removesuffix('/telegram')
        wait_for_worker(worker_url)
        config = json.loads((ROOT / 'wrangler.jsonc').read_text())
        if config['d1_databases'][0]['database_id'] == 'REPLACE_WITH_DATABASE_ID':
            raise SystemExit('Укажите ID действующей базы D1 перед обновлением.')
        if '--finish' not in sys.argv:
            run('d1', 'execute', 'cinazes-contact', '--remote', '--file=schema.sql')
            run('deploy')
            wait_for_worker(worker_url)
        print('Действующий webhook и секрет сохранены.')
        return
    state = ROOT.parent / 'state.sqlite3'
    if not state.exists():
        raise SystemExit('Не найдена локальная привязка владельца. Сначала подключите владельца в Python-боте.')
    with sqlite3.connect(f'file:{state}?mode=ro', uri=True) as db:
        row = db.execute("SELECT value FROM settings WHERE key='owner'").fetchone()
        if not row:
            raise SystemExit('Владелец ещё не привязан.')
        owner = str(row[0])
    if '--finish' in sys.argv:
        worker_url = input('Адрес опубликованного Worker: ').strip().rstrip('/')
    else:
        config_path = ROOT / 'wrangler.jsonc'
        config = json.loads(config_path.read_text())
        print('1. Войдите в Cloudflare в открывшемся браузере.', flush=True)
        run('login')
        if config['d1_databases'][0]['database_id'] == 'REPLACE_WITH_DATABASE_ID':
            print('2. Создаём базу для бота.', flush=True)
            # On repeat use an existing database ID rather than making duplicates.
            existing = input('Если база cinazes-contact уже создана, вставьте её Database ID. Иначе Enter: ').strip()
            if existing:
                database_id = existing
            else:
                output = run('d1', 'create', 'cinazes-contact', capture=True)
                ids = re.findall(r'\b[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\b', output)
                if not ids:
                    print(output)
                    raise SystemExit('Не удалось определить ID базы. Найдите Database ID в Cloudflare D1 и запустите ещё раз.')
                database_id = ids[0]
            if not re.fullmatch(r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}', database_id):
                raise SystemExit('Некорректный Database ID.')
            config['d1_databases'][0]['database_id'] = database_id
            config_path.write_text(json.dumps(config, indent=2) + '\n')
        print('3. Подготавливаем таблицы.', flush=True)
        run('d1', 'execute', 'cinazes-contact', '--remote', '--file=schema.sql')
        # Deliberately do not publish secrets or message content as static assets.
        print('4. Публикуем код.', flush=True)
        # Inherit the terminal so first-time workers.dev registration can prompt.
        run('deploy')
        worker_url = input('Скопируйте опубликованный URL выше (https://cinazes-contact-bot.…workers.dev): ').strip().rstrip('/')
    if not re.fullmatch(r'https://cinazes-contact-bot\.[a-zA-Z0-9-]+\.workers\.dev', worker_url):
        raise SystemExit('Некорректный адрес Worker.')
    print('5. Остановите локальный Python-бот: Ctrl+C в его окне терминала.', flush=True)
    input('После остановки нажмите Enter здесь. Не закрывайте это окно: ')
    wait_for_worker(worker_url)
    if api(token, 'getWebhookInfo').get('url'):
        raise SystemExit('Webhook уже подключён. Повторите запуск для обновления без смены секрета.')
    webhook_secret = secrets.token_urlsafe(32)
    print('6. Сохраняем секреты в Cloudflare, без вывода в терминал.', flush=True)
    for key, value in {'BOT_TOKEN': token, 'OWNER_CHAT_ID': owner, 'WEBHOOK_SECRET': webhook_secret}.items():
        run('secret', 'put', key, value=value + '\n')
    # New workers.dev names can take time to become reachable.
    print('7. Проверяем доступность адреса бота.', flush=True)
    wait_for_worker(worker_url)
    api(token, 'setWebhook', url=worker_url + '/telegram', secret_token=webhook_secret,
        allowed_updates=['message'], max_connections=1, drop_pending_updates=False)
    info = api(token, 'getWebhookInfo')
    if info.get('url') != worker_url + '/telegram':
        raise SystemExit('Адрес webhook не подтверждён.')
    print('\nБот опубликован, Telegram подключён: ' + worker_url)
    print('Проверьте с другого аккаунта: /start → сообщение и файл → Отправить → ответ владельца.')
    print('После успешной проверки компьютер можно выключать.')
    print('Старые заявки остаются в Telegram. Маршруты ответов на старые сообщения не перенесены.')


if __name__ == '__main__':
    try:
        main()
    except ApiError as error:
        raise SystemExit(str(error) + '. Публикация не завершена.') from None
    except (urllib.error.URLError, OSError):
        raise SystemExit('Ошибка соединения или доступа к файлу. Публикация не подтверждена; запустите команду повторно.') from None
    except KeyboardInterrupt:
        raise SystemExit('\nНастройка остановлена. Публикация не подтверждена.') from None
