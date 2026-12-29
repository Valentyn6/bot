# Tracklet

Telegram-бот для раціону, активності, тренувань, фінансів, цілей, звичок і рефлексії. Використовує Python, aiogram та SQLite.

## Локальний запуск

1. Створіть середовище командою `python -m venv .venv` та активуйте його.
2. Встановіть залежності командою `python -m pip install -r requirements.txt`.
3. Скопіюйте `.env.example` у `.env` у корені проєкту. Вкажіть `BOT_TOKEN` і `ADMIN_TELEGRAM_ID`. Для Monobank і резервних копій задайте окремі `MONOBANK_TOKEN_SECRET` та `BACKUP_ENCRYPTION_KEY`.
4. Запустіть `python -m fitness_bot`.

Тести запускаються командою `python -m pytest -c fitness_bot/pytest.ini fitness_bot/tests`.
