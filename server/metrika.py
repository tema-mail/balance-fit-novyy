"""Яндекс.Метрика: общий доступ к API для раздела «Метрика и каналы» админки.

Здесь – токен, запросы с повтором на 429 (квота с IP сервера), фильтр «только
люди», цели сайта и названия источников. Показатели за период и каналы с
целевыми действиями – metrika_periods.py, сравнение периодов – metrika_report.py,
экран – metrika_view.py и metrika_view_ind.py.

Откуда цифры: визиты и цели – API отчётов Метрики (stat/v1/data). Метрика на
сайте включается только после согласия на cookie, поэтому видит не всех
посетителей; «Заявки – все» – из нашей базы заявок (leads.db), там каждая.

Токен – OAuth с правом metrika:read: переменная YANDEX_METRIKA_TOKEN или
файл со строкой YANDEX_METRIKA_TOKEN=… (METRIKA_ENV, metrika.env рядом с
кодом, ~/.config/yandex-metrika/metrika.env). В git не попадает.
"""

from __future__ import annotations
import site_config

import contextlib
import time
import datetime as dt
import json
import os
import pathlib
import sqlite3
import urllib.error
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

import lead_handler as lead

COUNTER = site_config.METRIKA_COUNTER
API = "https://api-metrika.yandex.net"
HERE = pathlib.Path(__file__).resolve().parent
TIMEOUT = 40
WORKERS = 2  # API отчётов не любит много одновременных запросов; IP сервера общий с другими проектами
RETRY_429 = (2, 4, 8)  # паузы перед повтором, когда Метрика ответила «превышена квота»

# Цели сайта: идентификатор в коде (evGoal) → название в админке
GOALS = [
    ("lead", "Цель «Заявка»"),
    ("phone_click", "Клик по телефону"),
    ("messenger_click", "Клик в мессенджер"),
    ("exit_offer_show", "Окно скидки: показано"),
    ("exit_offer_lead", "Окно скидки: заявка"),
    ("exit_offer_expired", "Окно скидки: время вышло"),
]

SUMMARY = [
    ("visits", "ym:s:visits"),
    ("users", "ym:s:users"),
    ("new_pct", "ym:s:percentNewVisitors"),
    ("bounce", "ym:s:bounceRate"),
    ("depth", "ym:s:pageDepth"),
    ("duration", "ym:s:avgVisitDurationSeconds"),
]

# Группировки вынесены сюда: названия сверяются с живым API при первом запуске.
DIM_SOURCE = "ym:s:lastsignTrafficSource"
DIM_ENGINE = "ym:s:lastsignSearchEngineRoot"
DIM_REFERER = "ym:s:lastsignReferalSource"
DIM_START = "ym:s:startURLPath"
HUMANS = "ym:s:isRobot=='No'"

SOURCE_NAMES = {
    "direct": "Прямые заходы",
    "referral": "Переходы с сайтов",
    "social": "Соцсети",
    "messenger": "Мессенджеры",
    "ad": "Реклама",
    "internal": "Внутренние переходы",
    "recommend": "Рекомендательные системы",
    "email": "Почтовые рассылки",
    "saved": "Сохранённые страницы",
}
ENGINE_NAMES = {"yandex": "Поиск Яндекса", "google": "Поиск Google"}
# Нейросети определяем по сайту, с которого пришёл человек
AI_DOMAINS = (
    "chatgpt.com", "openai.com", "perplexity.ai", "gemini.google.com", "copilot.microsoft.com",
    "claude.ai", "deepseek.com", "alice.yandex.ru", "giga.chat", "grok.com", "poe.com", "you.com",
    "chat.mistral.ai",
)
AI_ROW = "Нейросети"


class MetrikaError(Exception):
    """Ошибка Метрики с понятным текстом – без токена внутри."""


def token() -> str:
    value = os.environ.get("YANDEX_METRIKA_TOKEN", "").strip()
    if value:
        return value
    candidates = [os.environ.get("METRIKA_ENV", ""), HERE / "metrika.env",
                  pathlib.Path.home() / ".config" / "yandex-metrika" / "metrika.env"]
    for path in candidates:
        if path and pathlib.Path(path).is_file():
            for line in pathlib.Path(path).read_text(encoding="utf-8").splitlines():
                key, _, val = line.partition("=")
                if key.strip() == "YANDEX_METRIKA_TOKEN" and val.strip():
                    return val.strip().strip("'\"")
    return ""


def api(path: str, params: dict | None = None) -> dict:
    """Запрос к API Метрики. На 429 (квота запросов) – до трёх повторов с паузой."""
    for pause in RETRY_429:
        try:
            return _api_once(path, params)
        except _Quota:
            time.sleep(pause)
    try:
        return _api_once(path, params)
    except _Quota as e:
        raise MetrikaError(str(e)) from None


class _Quota(Exception):
    """429 от Метрики: квота запросов, имеет смысл повторить позже."""


def _api_once(path: str, params: dict | None = None) -> dict:
    tok = token()
    if not tok:
        raise MetrikaError("Нет токена Метрики – раздел заработает после подключения доступа.")
    url = f"{API}{path}" + (f"?{urllib.parse.urlencode(params)}" if params else "")
    req = urllib.request.Request(url, headers={"Authorization": f"OAuth {tok}", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            body = json.loads(e.read().decode("utf-8"))
            msg = "; ".join(err.get("message", "") for err in body.get("errors", [])) or body.get("message", "")
        except Exception:
            msg = ""
        if e.code in (401, 403):
            msg = "доступ не выдан или токен устарел"
        if e.code == 429:
            raise _Quota(f"Метрика ответила 429: {msg or 'превышена квота запросов'}".replace(tok, "***")) from None
        raise MetrikaError(f"Метрика ответила {e.code}: {msg or e.reason}".replace(tok, "***")) from None
    except (urllib.error.URLError, TimeoutError) as e:
        raise MetrikaError(f"Метрика не отвечает: {getattr(e, 'reason', e)}") from None
    except (ValueError, OSError) as e:  # оборванный ответ, не-JSON
        raise MetrikaError(f"Метрика вернула непонятный ответ: {type(e).__name__}") from None


def counter_info() -> tuple[str, dict]:
    """Часовой пояс счётчика и числовые id наших целей."""
    tz = api(f"/management/v1/counter/{COUNTER}").get("counter", {}).get("time_zone_name") or site_config.TZ
    ids = {}
    for g in api(f"/management/v1/counter/{COUNTER}/goals").get("goals", []):
        for cond in g.get("conditions", []):
            if cond.get("url") in dict(GOALS) and g.get("type") == "action":
                ids[cond["url"]] = g["id"]
    return tz, ids


def stat(date1, date2, metrics, dimensions=(), sort=None, limit=100, filters=None) -> dict:
    params = {"ids": COUNTER, "date1": date1, "date2": date2, "metrics": ",".join(metrics),
              "accuracy": "full", "lang": "ru", "limit": limit}
    if dimensions:
        params["dimensions"] = ",".join(dimensions)
    if sort:
        params["sort"] = sort
    # только люди: роботы – до 15–20 % визитов и сильнее всего искажают отказы и время
    params["filters"] = f"({filters}) AND {HUMANS}" if filters else HUMANS
    return api("/stat/v1/data", params)


def _rows(data: dict) -> list[tuple[list[dict], list[float]]]:
    return [(r.get("dimensions", []), r.get("metrics", [])) for r in data.get("data", [])]


def leads_live(tz: str = site_config.TZ) -> dict:
    """Заявки из нашей базы прямо сейчас: сегодня, вчера, за 7 дней, всего.

    Владелец 08.11.2026: «пришла заявка, я её вижу, а в кабинете как было 97,
    так и осталось 97… мне нужно, чтобы заявки приходили, если не в моменте, то
    хотя бы срез ежедневный».

    Причина была в том, что все цифры кабинета берутся из кэша Метрики: он
    собирался раз в неделю и заканчивался вчерашним полным днём, поэтому
    сегодняшняя заявка не показывалась нигде, кроме списка заявок. Здесь мы
    считаем прямо из базы, без Метрики и без кэша: заявка видна в ту же секунду,
    как пришла.
    """
    zone = ZoneInfo(tz)
    today = dt.datetime.now(zone).date()
    fmt = "%Y-%m-%d %H:%M:%S"

    def border(d: dt.date) -> str:
        return dt.datetime.combine(d, dt.time.min).replace(tzinfo=zone).astimezone(
            dt.timezone.utc).strftime(fmt)

    out = {"today": 0, "yesterday": 0, "week": 0, "total": 0, "last_at": None}
    try:
        with contextlib.closing(sqlite3.connect(f"file:{lead.DB_PATH}?mode=ro", uri=True)) as conn:
            q = "SELECT COUNT(*) FROM leads WHERE created_at >= ?"
            out["today"] = conn.execute(q, (border(today),)).fetchone()[0]
            out["yesterday"] = conn.execute(
                q + " AND created_at < ?",
                (border(today - dt.timedelta(days=1)), border(today))).fetchone()[0]
            out["week"] = conn.execute(q, (border(today - dt.timedelta(days=6)),)).fetchone()[0]
            out["total"] = conn.execute("SELECT COUNT(*) FROM leads").fetchone()[0]
            row = conn.execute("SELECT created_at FROM leads ORDER BY id DESC LIMIT 1").fetchone()
            if row:
                # время в базе – UTC, показываем по времени сайта (site_config.TZ)
                last = dt.datetime.strptime(row[0], fmt).replace(tzinfo=dt.timezone.utc)
                out["last_at"] = last.astimezone(zone).strftime("%d.%m %H:%M")
    except sqlite3.Error:
        pass
    return out


def leads_from_db(tz: str, date1: str, date2: str) -> int | None:
    """Все заявки из нашей базы за период (created_at хранится в UTC)."""
    zone = ZoneInfo(tz)
    start = dt.datetime.fromisoformat(date1).replace(tzinfo=zone).astimezone(dt.timezone.utc)
    end = (dt.datetime.fromisoformat(date2) + dt.timedelta(days=1)).replace(tzinfo=zone).astimezone(dt.timezone.utc)
    fmt = "%Y-%m-%d %H:%M:%S"
    try:
        # только чтение: если базы нет, sqlite не должен создавать пустую
        with contextlib.closing(sqlite3.connect(f"file:{lead.DB_PATH}?mode=ro", uri=True)) as conn:
            row = conn.execute("SELECT COUNT(*) FROM leads WHERE created_at >= ? AND created_at < ?",
                               (start.strftime(fmt), end.strftime(fmt))).fetchone()
        return int(row[0])
    except sqlite3.Error:
        return None
