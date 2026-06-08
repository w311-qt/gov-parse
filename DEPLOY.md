# Деплой TIB на российский VPS (Docker)

Бот ходит на **zakupki.gov.ru**, поэтому сервер должен быть с **российским IP**
(Timeweb Cloud, Selectel, Yandex Cloud, REG.RU и т.п.). Зарубежные VPS/PaaS
(Render, Railway, Hetzner, DigitalOcean) до `.gov.ru`, как правило, **не достучатся**.

Бот работает в режиме **long-polling** — публичный IP, домен и сертификат НЕ нужны.

## 1. Сервер
- ОС: Ubuntu 22.04/24.04 LTS, 1 vCPU / 1 GB RAM / 10 GB — достаточно (~150–300 ₽/мес).
- Зайти по SSH: `ssh root@<IP>`.

## 2. Установить Docker
```bash
curl -fsSL https://get.docker.com | sh
docker --version && docker compose version
```

## 3. Загрузить проект
Вариант А (git):
```bash
git clone <URL-репозитория> tib && cd tib
```
Вариант Б (без git) — скопировать с локальной машины (из каталога проекта):
```powershell
scp -r . root@<IP>:/root/tib
```
> `.dockerignore` не пакует `.venv/`, `tests/`, `data/`, `.env` — переносится только нужное.

## 4. Создать `.env` на сервере
`.env` НЕ хранится в git и НЕ попадает в образ — создать вручную из шаблона:
```bash
cp .env.example .env
nano .env
```
Заполнить как минимум:
```
TELEGRAM_BOT_TOKEN=<токен>
TELEGRAM_ADMIN_IDS=<твой Telegram ID>
SOURCE=eis_notices
HISTORY_ENABLED=true
KEYWORDS=ремонт,кровля
REGIONS=
```
`DB_URL` задавать не нужно — compose сам кладёт базу в том `data/`.

## 5. (Опционально) перенести уже накопленную базу знаний
Чтобы не собирать историю заново, скопировать локальную БД (лежит в корне проекта,
т.к. локально `DB_URL=sqlite:///tib.db`) в том `data/` на сервере:
```powershell
scp tib.db root@<IP>:/root/tib/data/tib.db
```
Иначе история наполнится сама (поток истории раз в час) либо командой `/backfill <ключи>`.

## 6. Запуск
```bash
docker compose up -d --build
docker compose logs -f         # смотреть лог; Ctrl+C — выйти из просмотра
```
В Telegram должен ответить `/status`. На старте монитор сразу опросит ЕИС и пришлёт карточки.

## 7. Эксплуатация
```bash
docker compose ps              # статус
docker compose restart         # перезапуск
docker compose down            # остановить
docker compose up -d --build   # обновить после git pull
```
- Логи также пишутся в `./logs/tib.log` (ротация).
- База и фильтры — в `./data/` (переживают пересборку).
- `restart: unless-stopped` — контейнер сам поднимается после перезагрузки сервера.

## Заметки
- Один и тот же токен бота нельзя гонять одновременно локально и на сервере
  (Telegram отдаёт 409 Conflict). Перед запуском на VPS останови локальный `run.py`.
- Часовой пояс контейнера — `Europe/Moscow`.
- DaData выключена (нет токена); контакты — из карточек ЕИС и скрейпинга сайтов.
