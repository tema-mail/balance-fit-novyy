"""Чтение своего счётчика без cookie (таблица events, пишет events.py) для отчёта.

Владелец 15.10.2026: «приплюсуй то, что уже было». Поэтому период делится в
день запуска счётчика: до него звонки и мессенджеры берутся из Метрики, с него –
из своего счётчика (он видит все нажатия). Один день не считается дважды.
"""

from __future__ import annotations
import site_config

import contextlib
import datetime as dt
import sqlite3
from zoneinfo import ZoneInfo

import lead_handler as lead

FMT = "%Y-%m-%d %H:%M:%S"
DEFAULT_TZ = site_config.TZ


def _rows(sql: str, args: tuple = ()) -> list:
    try:
        with contextlib.closing(sqlite3.connect(f"file:{lead.DB_PATH}?mode=ro", uri=True)) as conn:
            return conn.execute(sql, args).fetchall()
    except sqlite3.Error:  # базы или таблицы ещё нет – счётчик не запускался
        return []


def launch_date(tz: str = DEFAULT_TZ) -> dt.date | None:
    """День первого события по времени счётчика, None – событий ещё нет."""
    rows = _rows("SELECT MIN(created_at) FROM events")
    if not rows or not rows[0][0]:
        return None
    at = dt.datetime.strptime(rows[0][0], FMT).replace(tzinfo=dt.timezone.utc)
    return at.astimezone(ZoneInfo(tz)).date()


def split(d1: str, d2: str, launch: dt.date | None) -> tuple[tuple[str, str] | None, tuple[str, str] | None]:
    """Часть периода для Метрики (до запуска) и для своего счётчика (с запуска)."""
    a, b = dt.date.fromisoformat(d1), dt.date.fromisoformat(d2)
    if not launch or launch > b:
        return (d1, d2), None
    if launch <= a:
        return None, (d1, d2)
    return (d1, (launch - dt.timedelta(days=1)).isoformat()), (launch.isoformat(), d2)


def counts(d1: str, d2: str, tz: str = DEFAULT_TZ) -> dict:
    """Входы и нажатия за дни d1..d2 (включительно, по времени счётчика)."""
    zone = ZoneInfo(tz)
    start = dt.datetime.fromisoformat(d1).replace(tzinfo=zone).astimezone(dt.timezone.utc).strftime(FMT)
    end = (dt.datetime.fromisoformat(d2) + dt.timedelta(days=1)).replace(tzinfo=zone).astimezone(dt.timezone.utc).strftime(FMT)
    # просмотры страниц (pv) отчёту Метрики не нужны – их читает карточка страницы (page_stats.py)
    rows = _rows("SELECT kind, page, channel, COUNT(*) FROM events WHERE created_at >= ? AND created_at < ? "
                 "AND kind != 'pv' GROUP BY kind, page, channel", (start, end))
    out = {"kinds": {}, "by_channel": {}, "by_page": {}}
    for kind, page, channel, n in rows:
        out["kinds"][kind] = out["kinds"].get(kind, 0) + n
        ch = out["by_channel"].setdefault(channel, {})
        ch[kind] = ch.get(kind, 0) + n
        if kind != "in":
            pg = out["by_page"].setdefault(page, {})
            pg[kind] = pg.get(kind, 0) + n
    return out
