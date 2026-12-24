#!/usr/bin/env python3
"""Приёмщик заявок с сайта: Telegram + почта.

Живёт на сервере, слушает только localhost — наружу его публикует Caddy
по пути /api/lead. Токен бота и пароль почты берутся из окружения и
никогда не попадают в код сайта: сайт статический, его исходник видит
любой посетитель.
"""

import datetime as dt
import html
import json
import os
import sqlite3
import re
import smtplib
import ssl
import sys
import time
import urllib.parse
import urllib.request
from collections import defaultdict, deque
from email.message import EmailMessage
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from zoneinfo import ZoneInfo

PORT = int(os.environ.get("LEAD_PORT", "8090"))
import site_config  # noqa: E402

DB_PATH = os.environ.get("LEAD_DB", os.path.join(site_config.DATA_DIR, "leads.db"))

TG_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
TG_CHAT_IDS = [c.strip() for c in os.environ.get("TELEGRAM_CHAT_IDS", "").split(",") if c.strip()]
# Адрес API Телеграма. С этого сервера api.telegram.org заблокирован
# (проверено 04.11.2026: 000 по IPv4, IPv6 и пяти адресам, при живом
# интернете), поэтому в бою здесь стоит локальный конец ssh-туннеля до
# claude-vps в Нидерландах – https://api.telegram.org:8443, где имя ведёт на
# шлюз docker-сети через extra_hosts. Сертификат и имя при этом настоящие:
# туннель прозрачный, проверка TLS идёт против api.telegram.org.
TG_API = os.environ.get("TELEGRAM_API_BASE", "https://api.telegram.org").rstrip("/")

SMTP_HOST = os.environ.get("SMTP_HOST", "").strip()
SMTP_PORT = int(os.environ.get("SMTP_PORT", "465"))
SMTP_USER = os.environ.get("SMTP_USER", "").strip()
SMTP_PASS = os.environ.get("SMTP_PASS", "").strip()
MAIL_TO = [a.strip() for a in os.environ.get("MAIL_TO", "").split(",") if a.strip()]

MAX_FIELD = 200
MAX_BODY = 4096
RATE_LIMIT = 5          # заявок с одного адреса
RATE_WINDOW = 600       # за 10 минут

_hits = defaultdict(deque)

PHONE_RE = re.compile(r"[\d+()\-\s]{6,}")
# Ник Telegram: форма сайта даёт выбрать «Telegram» и вписать @ник вместо телефона.
TG_NICK_RE = re.compile(r"@?[A-Za-z0-9_]{4,32}")
METHODS = {"phone": "Телефон", "telegram": "Telegram"}


def log(msg):
    print(f"[{time.strftime('%F %T')}] {msg}", flush=True)


def rate_limited(ip):
    now = time.time()
    q = _hits[ip]
    while q and now - q[0] > RATE_WINDOW:
        q.popleft()
    if len(q) >= RATE_LIMIT:
        return True
    q.append(now)
    return False


def clean(value):
    """Обрезаем и вычищаем управляющие символы — в телеграм и почту
    уходит текст от постороннего человека."""
    text = str(value or "").strip()[:MAX_FIELD]
    return "".join(ch for ch in text if ch.isprintable())



def db():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """CREATE TABLE IF NOT EXISTS leads (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            name TEXT NOT NULL,
            phone TEXT NOT NULL,
            page TEXT,
            ip TEXT,
            status TEXT NOT NULL DEFAULT 'new',
            note TEXT DEFAULT ''
        )"""
    )
    # Доращиваем таблицу по месту: база уже с боевыми заявками, пересоздавать нельзя.
    have = {r["name"] for r in conn.execute("PRAGMA table_info(leads)")}
    for column, ddl in (
        ("stage", "TEXT NOT NULL DEFAULT 'new'"),
        ("utm", "TEXT DEFAULT ''"),
        ("referrer", "TEXT DEFAULT ''"),
        ("journey", "TEXT DEFAULT ''"),
        ("visits", "INTEGER DEFAULT 1"),
        ("updated_at", "TEXT DEFAULT ''"),
        # обещанное клиенту предложение (скидка из окна при уходе со страницы):
        # менеджер должен увидеть его в заявке, иначе обещание потеряется
        ("offer", "TEXT DEFAULT ''"),
        # сколько человек пробыл на сайте до заявки (владелец 17.10.2026): секунды, пока
        # вкладка была на экране, секунды с входа и число открытых страниц в этом визите
        ("site_sec", "INTEGER"),
        ("site_open_sec", "INTEGER"),
        ("site_pages", "INTEGER"),
        # архив заявок (владелец 27.10.2026): время переноса в архив, пусто – заявка в работе.
        # Архив не удаляет строку, поэтому заявка остаётся в статистике Метрики
        # («Заявки – все» считает строки в этой таблице); удаление – настоящее DELETE.
        ("archived_at", "TEXT DEFAULT ''"),
        # как связаться: phone / telegram (форма сайта Анжелы, 10.11.2026)
        ("method", "TEXT DEFAULT ''"),
    ):
        if column not in have:
            conn.execute(f"ALTER TABLE leads ADD COLUMN {column} {ddl}")
    conn.execute(
        """CREATE TABLE IF NOT EXISTS lead_comments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lead_id INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            text TEXT NOT NULL
        )"""
    )
    # Этап у старых заявок берём из прежнего статуса
    conn.execute("UPDATE leads SET stage='done' WHERE status='done' AND stage='new'")
    return conn


def _int(value, top):
    """Целое из формы в пределах 0…top; мусор и пустое – None (заявка всё равно примется)."""
    try:
        n = int(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return n if 0 <= n <= top else None


def stay_label(sec, pages=None):
    """«4 мин 12 с · 6 стр.» – сколько человек провёл на сайте до заявки."""
    if sec is None:
        return ""
    m, s = divmod(int(sec), 60)
    h, m = divmod(m, 60)
    t = f"{h} ч {m} мин" if h else (f"{m} мин {s} с" if m else f"{s} с")
    return t + (f" · {pages} стр." if pages else "")


def save_lead(name, phone, page, ip, utm="", referrer="", journey="", visits=1, offer="", stay=(None, None, None), method=""):
    """Заявка сохраняется до отправки: если Telegram или почта отвалятся,
    она всё равно не потеряется и будет видна в админке."""
    try:
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        with db() as conn:
            cur = conn.execute(
                """INSERT INTO leads (created_at, updated_at, name, phone, page, ip, utm, referrer, journey, visits, offer,
                                      site_sec, site_open_sec, site_pages, method)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (now, now, name, phone, page, ip, utm, referrer, journey, visits, offer, *stay, method),
            )
            return cur.lastrowid
    except Exception as exc:
        log(f"не удалось сохранить заявку: {exc}")
        return None

def send_telegram(text):
    if not TG_TOKEN or not TG_CHAT_IDS:
        return "telegram: не настроен"
    results = []
    for chat_id in TG_CHAT_IDS:
        payload = urllib.parse.urlencode(
            {"chat_id": chat_id, "text": text, "parse_mode": "HTML", "disable_web_page_preview": "true"}
        ).encode()
        url = f"{TG_API}/bot{TG_TOKEN}/sendMessage"
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=payload), timeout=10) as r:
                ok = json.loads(r.read().decode()).get("ok")
                results.append(f"telegram {chat_id}: {'ок' if ok else 'отказ'}")
        except Exception as exc:
            results.append(f"telegram {chat_id}: ошибка {exc}")
    return "; ".join(results)


def send_mail(subject, text):
    if not (SMTP_HOST and SMTP_USER and SMTP_PASS and MAIL_TO):
        return "почта: не настроена"
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = SMTP_USER
    msg["To"] = ", ".join(MAIL_TO)
    msg.set_content(text)
    try:
        ctx = ssl.create_default_context()
        if SMTP_PORT == 465:
            with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, context=ctx, timeout=20) as s:
                s.login(SMTP_USER, SMTP_PASS)
                s.send_message(msg)
        else:
            with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=20) as s:
                s.starttls(context=ctx)
                s.login(SMTP_USER, SMTP_PASS)
                s.send_message(msg)
        return "почта: ок"
    except Exception as exc:
        return f"почта: ошибка {exc}"


class Handler(BaseHTTPRequestHandler):
    server_version = "lead/1.0"

    def log_message(self, *args):
        pass  # свой лог ниже, стандартный только шумит

    def _reply(self, code, payload):
        body = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.rstrip("/") in ("/api/lead/health", "/health"):
            self._reply(200, {"ok": True, "telegram": bool(TG_TOKEN and TG_CHAT_IDS), "mail": bool(MAIL_TO)})
        else:
            self._reply(404, {"ok": False})

    def do_POST(self):
        if self.path.rstrip("/") != "/api/lead":
            return self._reply(404, {"ok": False})

        ip = self.headers.get("X-Forwarded-For", self.client_address[0]).split(",")[0].strip()
        if rate_limited(ip):
            log(f"лимит исчерпан: {ip}")
            return self._reply(429, {"ok": False, "error": "too_many"})

        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length <= 0 or length > MAX_BODY:
            return self._reply(400, {"ok": False, "error": "bad_size"})

        try:
            data = json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception:
            return self._reply(400, {"ok": False, "error": "bad_json"})

        # Ловушка для ботов: поле скрыто от людей, заполнить его может только робот.
        if clean(data.get("company")):
            log(f"бот отсеян: {ip}")
            return self._reply(200, {"ok": True})

        name = clean(data.get("name"))
        phone = clean(data.get("phone"))
        page = clean(data.get("page"))

        method = clean(data.get("method")) or "phone"
        if method not in METHODS:
            method = "phone"
        tg_nick = method == "telegram" and not PHONE_RE.fullmatch(phone) and TG_NICK_RE.fullmatch(phone)
        if not name or not phone or not (PHONE_RE.fullmatch(phone) or tg_nick):
            return self._reply(400, {"ok": False, "error": "bad_fields"})
        if tg_nick and not phone.startswith("@"):
            phone = "@" + phone
        if method == "phone":
            # номер к одному виду: 10 цифр, 8… или 7… → +7 (XXX) XXX-XX-XX; неполный – отказ (11.11.2026)
            digits = re.sub(r"\D", "", phone)
            if len(digits) == 11 and digits[0] in "78":
                digits = digits[1:]
            if len(digits) != 10:
                return self._reply(400, {"ok": False, "error": "bad_phone"})
            phone = f"+7 ({digits[:3]}) {digits[3:6]}-{digits[6:8]}-{digits[8:]}"
        if not data.get("consent"):
            return self._reply(400, {"ok": False, "error": "no_consent"})

        utm = clean(data.get("utm"))
        referrer = clean(data.get("referrer"))
        journey = clean(data.get("journey"))[:1000]
        try:
            visits = max(1, min(int(data.get("visits") or 1), 9999))
        except (TypeError, ValueError, OverflowError):
            visits = 1

        # предложение, на которое клиент оставил заявку (скидка 10% из окна при
        # уходе со страницы); пусто у обычных заявок
        offer = clean(data.get("offer"))[:200]
        stay = (_int(data.get("site_sec"), 86400), _int(data.get("site_open_sec"), 86400),
                _int(data.get("site_pages"), 999))
        stay_txt = stay_label(stay[0], stay[2])

        # часы контейнера – UTC, поэтому время для человека – явно по часовому поясу сайта
        when = dt.datetime.now(ZoneInfo(site_config.TZ)).strftime("%d.%m.%Y %H:%M")
        # parse_mode=HTML: всё от посетителя экранируем. Без этого «<» в имени даёт отказ Telegram (400),
        # и уведомление теряется (найдено 10.11.2026 при переносе с EV).
        e = html.escape
        text_tg = (
            "<b>Заявка с сайта</b>\n\n"
            + (f"🎁 <b>{e(offer)}</b>\n\n" if offer else "")
            + f"<b>Имя:</b> {e(name)}\n"
            + (f"<b>Telegram:</b> {e(phone)} – https://t.me/{e(phone[1:])}\n" if tg_nick else f"<b>Телефон:</b> {e(phone)}\n")
            + f"<b>Связаться:</b> {METHODS[method]}\n"
            +
            f"<b>Страница:</b> {e(page) or '–'}\n"
            + (f"<b>Источник:</b> {e(utm or referrer)}\n" if (utm or referrer) else "")
            + (f"<b>Визитов до заявки:</b> {visits}\n" if visits > 1 else "")
            + (f"<b>На сайте:</b> {stay_txt}\n" if stay_txt else "")
            +
            f"<b>Время:</b> {when} (Москва)"
        )
        text_mail = (
            f"Заявка с сайта {site_config.DOMAIN}\n\n"
            + (f"Предложение: {offer}\n\n" if offer else "")
            + f"Имя: {name}\nТелефон: {phone}\nСтраница: {page or '–'}\n"
            + (f"Источник: {utm or referrer}\n" if (utm or referrer) else "")
            + (f"На сайте: {stay_txt}\n" if stay_txt else "")
            + f"Время: {when}\n"
        )

        lead_id = save_lead(name, phone, page, ip, utm, referrer, journey, visits, offer, stay, method)

        r1 = send_telegram(text_tg)
        r2 = send_mail(f"{'Заявка со скидкой' if offer else 'Заявка с сайта'}: {name}", text_mail)
        log(f"заявка #{lead_id} от {ip} | {r1} | {r2}")

        # Для клиента заявка принята, раз она сохранена: сбой доставки
        # в Telegram не его проблема, и повторная отправка только задвоит заявку.
        return self._reply(200, {"ok": True})


if __name__ == "__main__":
    log(f"старт на 127.0.0.1:{PORT}; telegram={'да' if TG_TOKEN and TG_CHAT_IDS else 'НЕТ'}, почта={'да' if MAIL_TO else 'НЕТ'}")
    try:
        ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
    except KeyboardInterrupt:
        sys.exit(0)
