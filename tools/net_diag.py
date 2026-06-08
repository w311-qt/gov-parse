"""Диагностика доступности сети и хостов ЕИС.

ЗАПУСК (в терминале с VPN):
    .venv\\Scripts\\python.exe tools/net_diag.py

Печатает: резолв DNS для контрольных и ЕИС-хостов + попытку HTTPS GET к порталу.
Пришли мне весь вывод.
"""
from __future__ import annotations

import socket

import httpx

socket.setdefaulttimeout(12)

DNS_HOSTS = [
    "ya.ru",                  # контроль: интернет вообще есть?
    "zakupki.gov.ru",         # основной портал
    "ftp.zakupki.gov.ru",     # FTP-выгрузки (классический путь)
    "ftp.zakupki.gov.ru.",    # с точкой (обход search-domain)
    "int44.zakupki.gov.ru",   # интеграционный endpoint
    "lk.zakupki.gov.ru",
]

HTTPS_URLS = [
    "https://zakupki.gov.ru/epz/main/public/home.html",
    "https://ftp.zakupki.gov.ru/",
]


def main() -> None:
    print("=== DNS резолв ===")
    for h in DNS_HOSTS:
        try:
            ip = socket.gethostbyname(h)
            print(f"  OK   {h:32} -> {ip}")
        except Exception as e:  # noqa: BLE001
            print(f"  FAIL {h:32} -> {type(e).__name__}: {e}")

    print("\n=== HTTPS GET ===")
    for url in HTTPS_URLS:
        try:
            r = httpx.get(url, timeout=15, follow_redirects=True,
                          headers={"User-Agent": "Mozilla/5.0"})
            print(f"  OK   {r.status_code}  {url}  (len={len(r.content)})")
        except Exception as e:  # noqa: BLE001
            print(f"  FAIL {url} -> {type(e).__name__}: {e}")

    print("\nПришли весь вывод мне.")


if __name__ == "__main__":
    main()
