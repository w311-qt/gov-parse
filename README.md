# Tender Intelligence Bot (TIB)

Telegram-бот для мониторинга российских государственных закупок (44-ФЗ / 223-ФЗ).
Находит вероятных исполнителей тендеров и их контакты.

## Архитектура

- **Парсинг**: источники тендеров (zakupki.gov.ru, fixture-файлы для тестов)
- **Анализ**: подбор компаний-кандидатов по истории побед/участий
- **Контакты**: сайт компании, DaData, поисковые системы
- **Бот**: уведомления в Telegram, команды `/search`, `/stats`
- **API**: FastAPI для вебхуков и внутреннего управления

## Установка

```bash
# Создать и активировать venv (если ещё нет)
python -m venv .venv
.venv\Scripts\activate

# Установить зависимости
.venv\Scripts\python -m pip install -r requirements.txt

# Настроить переменные окружения
copy .env.example .env
# Отредактировать .env: вставить TELEGRAM_BOT_TOKEN, DADATA_TOKEN и т.д.
```

## Инициализация БД

```bash
# Применить миграции Alembic
.venv\Scripts\python -m alembic upgrade head

# Или напрямую через init_db() (без миграций)
.venv\Scripts\python -c "from app.db.session import init_db; init_db()"
```

## Запуск (будет доступен в следующих стадиях)

```bash
# Бот
.venv\Scripts\python -m app.bot

# API сервер
.venv\Scripts\python -m uvicorn app.api.main:app --reload
```

## Тесты

```bash
.venv\Scripts\python -m pytest tests/ -v --cov=app
```
