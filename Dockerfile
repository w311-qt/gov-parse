# TIB — Tender Intelligence Bot. Лёгкий образ для российского VPS.
FROM python:3.13-slim-bookworm

# tzdata — чтобы логи/время были в МСК; остальное lxml ставит из wheel.
RUN apt-get update \
    && apt-get install -y --no-install-recommends tzdata \
    && rm -rf /var/lib/apt/lists/*

ENV PYTHONUNBUFFERED=1 \
    PYTHONIOENCODING=utf-8 \
    PIP_NO_CACHE_DIR=1 \
    TZ=Europe/Moscow

WORKDIR /app

# Сначала зависимости — кэшируется отдельным слоем.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Затем код.
COPY . .

# Каталоги под изменяемые данные (SQLite, фильтры) и логи — монтируются томами.
RUN mkdir -p /app/data /app/logs

# Long-polling бот + планировщик (история/мониторинг).
CMD ["python", "run.py"]
