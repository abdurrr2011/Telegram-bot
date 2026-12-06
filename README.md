# Telegram IT News Bot

Бот показывает новости Хабра и погоду. В личном чате команда `/start` подписывает
на рассылку, а `/stop` отписывает. SQLite хранит только идентификаторы подписчиков.

## Запуск

Нужен Python 3.10+ и токен бота от BotFather. Установите зависимости в виртуальном
окружении, настройте переменные среды и запустите:

```bash
python -m pip install -r requirements.txt
export TELEGRAM_BOT_TOKEN='<новый токен>'
python telegram.py
```

В PowerShell переменная задаётся как `$env:TELEGRAM_BOT_TOKEN = '<новый токен>'`.

- `OPENWEATHER_API_KEY` включает команду `/weather`.
- `TELEGRAM_ADMIN_ID` включает команды администратора в личном чате.
- `TELEGRAM_BOT_DB` задаёт путь к SQLite, по умолчанию `bot_users.db`.
- `BOT_SITE_URL` и `DONATION_URL` задают ссылки для команд `/site` и `/donate`.

Храните ключи и SQLite локально. Если токен когда-либо попадал в Git, отзовите его
у поставщика и настройте новый перед запуском: удаление из кода не отзывает токен.
