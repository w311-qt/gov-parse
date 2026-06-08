"""Скачивает СЫРОЙ HTML образцов страниц zakupki.gov.ru в data/eis_samples/.

ЗАПУСК (на машине с доступом к порталу):
    .venv\\Scripts\\python.exe tools/eis_fetch_sample.py

Можно передать свои URL:
    .venv\\Scripts\\python.exe tools/eis_fetch_sample.py URL1 URL2 ...

Скрипт сохраняет HTML как есть (для офлайн-парсинга у меня) и печатает по каждому:
HTTP-статус, размер, и эвристику «похоже на реальные данные / JS-заглушка / антибот».
Пришли мне вывод; файлы лягут в data/eis_samples/.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import httpx

SAMPLES_DIR = Path(__file__).resolve().parent.parent / "data" / "eis_samples"

# Дефолтные образцы: карточка контракта (пример пользователя), поиск 44-ФЗ, извещение.
DEFAULT_URLS = {
    "contract_card.html":
        "https://zakupki.gov.ru/epz/contract/contractCard/common-info.html?reestrNumber=3890600615826000036",
    "search_results.html":
        "https://zakupki.gov.ru/epz/order/extendedsearch/results.html?fz44=on&pageNumber=1&sortBy=UPDATE_DATE&recordsPerPage=_10",
    "notice_ea20.html":
        "https://zakupki.gov.ru/epz/order/notice/ea20/view/common-info.html?regNumber=0373200027426001105",
}

HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
}


def classify(html: str) -> str:
    low = html.lower()
    if "доступ ограничен" in low or "captcha" in low or "are you a robot" in low:
        return "ВОЗМОЖНО АНТИБОТ/КАПЧА"
    # маркеры реальных данных портала
    markers = ("reestrnumber", "regnumber", "заказчик", "поставщик", "common-info",
               "registry-entry", "cardMainInfo".lower(), "наименование объекта")
    hits = sum(m in low for m in markers)
    if hits >= 2:
        return f"похоже на реальные данные (маркеров: {hits})"
    if len(html) < 3000:
        return "слишком короткий — возможно JS-заглушка"
    return f"неясно (маркеров: {hits}) — проверю файл вручную"


def main() -> int:
    SAMPLES_DIR.mkdir(parents=True, exist_ok=True)
    urls = sys.argv[1:]
    targets = ({Path(u).name or f"sample_{i}.html": u for i, u in enumerate(urls)}
               if urls else DEFAULT_URLS)

    with httpx.Client(headers=HEADERS, follow_redirects=True, timeout=30.0) as client:
        for fname, url in targets.items():
            print(f"\n=== {url}")
            try:
                r = client.get(url)
                out = SAMPLES_DIR / fname
                out.write_text(r.text, encoding="utf-8")
                print(f"  HTTP {r.status_code}  size={len(r.text)}  -> {out}")
                print(f"  вердикт: {classify(r.text)}")
            except Exception as e:  # noqa: BLE001
                print(f"  ОШИБКА: {type(e).__name__}: {e}")

    print("\nГотово. Пришли этот вывод; файлы — в data/eis_samples/.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
