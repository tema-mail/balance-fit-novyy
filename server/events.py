"""Свой счётчик сайта без cookie: входы на сайт и целевые действия.

Владелец 15.10.2026: «звонки и мессенджеры тоже заявки, считать их сами, а не
только Метрикой». Метрика включается после согласия на cookie и видит не всех;
этот счётчик видит каждое нажатие, потому что не хранит ничего о человеке.

Что приходит (POST /api/e, JSON до 512 байт):
  k – вид события: in (вход на сайт), phone (нажали на номер), tg, max;
  p – путь страницы без параметров;
  s – откуда пришёл: хост сайта-источника, 'utm:<метка>', '' (прямой заход)
      или '?' (вкладка открыта до запуска счётчика).
Что хранится в leads.db, таблица events: время (UTC), вид, страница, канал.
IP не хранится – только держится в памяти минуту-другую для защиты от накрутки.
"""

from __future__ import annotations
import site_config

import json
import re
import sqlite3
import time
import urllib.parse
from collections import defaultdict, deque

import lead_handler as lead

# pv – просмотр страницы (владелец 18.10.2026: конверсия каждой страницы считается от просмотров)
KINDS = {"in", "pv", "phone", "tg", "max"}
MAX_BODY = 512
RATE_LIMIT = 120     # событий с одного адреса: просмотр каждой страницы – тоже событие
RATE_WINDOW = 600    # за 10 минут
PATH_RE = re.compile(r"^/(?!/)[\w\-./%]*$")  # «//сайт» – это чужой домен, не путь
BOT_RE = re.compile(r"bot|crawl|spider|slurp|headless|preview|scan|monitor", re.I)
AI_DOMAINS = ("chatgpt.com", "openai.com", "perplexity.ai", "gemini.google.com", "copilot.microsoft.com",
              "claude.ai", "deepseek.com", "alice.yandex.ru", "giga.chat", "grok.com", "poe.com", "you.com",
              "chat.mistral.ai")
OWN_HOST = site_config.DOMAIN

_hits: dict = defaultdict(deque)


def _limited(ip: str) -> bool:
    now = time.time()
    if len(_hits) > 5000:  # память не растёт: адреса без свежих событий забываем
        for old in [k for k, q in _hits.items() if not q or now - q[-1] > RATE_WINDOW]:
            del _hits[old]
    q = _hits[ip]
    while q and now - q[0] > RATE_WINDOW:
        q.popleft()
    if len(q) >= RATE_LIMIT:
        return True
    q.append(now)
    return False


def channel(src: str) -> str:
    """Сырой источник → канал, теми же названиями, что в отчёте Метрики."""
    src = (src or "").strip().lower()
    if src == "?":
        return "Неизвестно"
    if src.startswith("utm:"):
        return "Реклама и метки"
    host = src.split("/")[0].split(":")[0]
    if not host or host == OWN_HOST or host.endswith("." + OWN_HOST):
        return "Прямые заходы"
    if any(host == d or host.endswith("." + d) for d in AI_DOMAINS):
        return "Нейросети"
    if "yandex" in host or host in ("ya.ru", "www.ya.ru"):
        return "Поиск Яндекса"
    if "google" in host:
        return "Поиск Google"
    if any(x in host for x in ("bing.", "duckduckgo", "mail.ru", "rambler")):
        return "Другие поисковики"
    if host in ("t.me", "web.telegram.org", "max.ru", "web.max.ru", "wa.me", "web.whatsapp.com"):
        return "Мессенджеры"
    if any(x in host for x in ("vk.com", "ok.ru", "instagram", "facebook", "dzen.ru", "youtube")):
        return "Соцсети"
    return "Переходы с сайтов"


def _db() -> sqlite3.Connection:
    conn = sqlite3.connect(lead.DB_PATH, timeout=10)
    conn.execute("""CREATE TABLE IF NOT EXISTS events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        created_at TEXT NOT NULL,
        kind TEXT NOT NULL,
        page TEXT NOT NULL,
        channel TEXT NOT NULL)""")
    conn.execute("CREATE INDEX IF NOT EXISTS events_time ON events(created_at)")
    return conn


def parse(body: bytes) -> tuple[str, str, str] | None:
    """Проверка события: вид из белого списка, путь страницы, канал. Иначе None."""
    try:
        data = json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(data, dict) or data.get("k") not in KINDS:
        return None
    page = urllib.parse.urlsplit(str(data.get("p") or "/")).path[:200] or "/"
    if not PATH_RE.match(page):
        return None
    return data["k"], page, channel(str(data.get("s") or "")[:100])


def handle(req) -> None:
    """POST /api/e. Ответ всегда пустой 204 – страница его не ждёт (sendBeacon)."""
    # адрес, который добавил Caddy (последний в цепочке): первый может прислать сам клиент
    ip = req.headers.get("X-Forwarded-For", req.client_address[0]).split(",")[-1].strip()
    try:
        length = int(req.headers.get("Content-Length") or 0)
    except ValueError:
        length = 0
    bot = bool(BOT_RE.search(req.headers.get("User-Agent") or ""))  # роботов не считаем
    if 0 < length <= MAX_BODY and not bot and not _limited(ip):
        event = parse(req.rfile.read(length))
        if event:
            try:
                with _db() as conn:
                    conn.execute("INSERT INTO events (created_at, kind, page, channel) VALUES (?,?,?,?)",
                                 (time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime()), *event))
            except sqlite3.Error as e:
                lead.log(f"событие не записано: {e}")
    req.send_response(204)
    req.send_header("Content-Length", "0")
    req.end_headers()
