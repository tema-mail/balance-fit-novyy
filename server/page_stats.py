"""Цифры одной страницы для её карточки в админке (/admin/page?route=…).

Владелец 18.10.2026: «в карточке страницы строчка – сколько заходов, сколько показов,
сколько заявок, конверсия в целевые действия, отказы. Понять, конвертирует ли страница
(заходы есть, конверсии нет?), и отдельно – как она показывается в поиске; Яндекс и Google
не разделять, нужна общая цифра».

Откуда что (Метрика видит только согласных на cookie – около половины людей, поэтому
заходы и просмотры с запуска берём из своего счётчика без cookie, таблица events):
- просмотры – свой счётчик (pv) с дня первого просмотра, до него Метрика ym:pv:pageviews;
- заходы на сайт с этой страницы – свой счётчик (in) с его запуска, до него Метрика
  (визиты по странице входа); из них из поиска – каналы поисковиков / organic в Метрике;
- отказы – Метрика (доля визитов, начатых на странице, с отказом; это доля, выборки хватает);
- заявки – база заявок по странице формы; звонки и мессенджеры – свой счётчик по странице;
- показы в поиске – Google Search Console по странице; по Яндексу показы страниц
  взять неоткуда (API Вебмастера не отвечает с 11.10.2026), карточка так и пишет.
Целевые действия = заявки + звонки + мессенджеры; конверсия = действия / просмотры.

Всё считается сразу для всех страниц и кладётся в кэш data/page-stats.json; карточка его
только читает, а старше REFRESH_AFTER – перезапускает сбор в фоне.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import html
import json
import os
import pathlib
import sqlite3
import threading
import time
import urllib.parse
from zoneinfo import ZoneInfo

import gsc
import lead_handler as lead
import metrika
import metrika_periods
import own_counter

HERE = pathlib.Path(__file__).resolve().parent
CACHE = pathlib.Path(os.environ.get("PAGE_STATS_CACHE", HERE / "data" / "page-stats.json"))
REFRESH_AFTER = 3 * 3600
TZ = own_counter.DEFAULT_TZ
SEARCH_CHANNELS = {"Поиск Яндекса", "Поиск Google", "Другие поисковики"}
PERIOD_KEYS = [k for k, _, _ in metrika_periods.PERIODS]
_lock = threading.Lock()
STATE = {"running": False}


def route_of(path: str) -> str:
    """Адрес из Метрики, GSC или базы → вид маршрута админки «/путь/»."""
    path = urllib.parse.urlsplit(path).path if "://" in path else path.split("?")[0].split("#")[0]
    path = "/" + path.strip("/")
    last = path.rsplit("/", 1)[-1]
    return path if path == "/" or "." in last else path + "/"


def _utc(day: str, plus_days: int = 0) -> str:
    at = dt.datetime.fromisoformat(day).replace(tzinfo=ZoneInfo(TZ)) + dt.timedelta(days=plus_days)
    return at.astimezone(dt.timezone.utc).strftime(own_counter.FMT)


def _rows(sql: str, args: tuple) -> list:
    try:
        with contextlib.closing(sqlite3.connect(f"file:{lead.DB_PATH}?mode=ro", uri=True)) as conn:
            return conn.execute(sql, args).fetchall()
    except sqlite3.Error:
        return []


def _first_day(kind: str) -> dt.date | None:
    rows = _rows("SELECT MIN(created_at) FROM events WHERE kind = ?", (kind,))
    if not rows or not rows[0][0]:
        return None
    at = dt.datetime.strptime(rows[0][0], own_counter.FMT).replace(tzinfo=dt.timezone.utc)
    return at.astimezone(ZoneInfo(TZ)).date()


def _add(pages: dict, route: str, key: str, n: float) -> None:
    row = pages.setdefault(route, {})
    row[key] = row.get(key, 0) + n


def _own(pages: dict, d1: str, d2: str, launch_in, launch_pv) -> None:
    """Свой счётчик: просмотры с запуска pv, входы и нажатия с запуска счётчика."""
    for kind, page, channel, n in _rows(
            "SELECT kind, page, channel, COUNT(*) FROM events WHERE created_at >= ? AND created_at < ? "
            "GROUP BY kind, page, channel", (_utc(d1), _utc(d2, 1))):
        r = route_of(page or "/")
        if kind == "pv" and launch_pv:
            _add(pages, r, "views", n)
        elif kind == "in" and launch_in:
            _add(pages, r, "entries", n)
            if channel in SEARCH_CHANNELS:
                _add(pages, r, "search_entries", n)
        elif kind == "phone":
            _add(pages, r, "calls", n)
        elif kind in ("tg", "max"):
            _add(pages, r, "messengers", n)


def _forms(pages: dict, d1: str, d2: str) -> None:
    for page, n in _rows("SELECT page, COUNT(*) FROM leads WHERE created_at >= ? AND created_at < ? GROUP BY page",
                         (_utc(d1), _utc(d2, 1))):
        _add(pages, route_of(page or "/"), "forms", n)


def _metrika(pages: dict, p: dict, launch_in, launch_pv) -> None:
    """Метрика: отказы за весь период; входы и просмотры – только за дни до своего счётчика."""
    d1, d2 = p["date1"], p["date2"]
    for dims, m in metrika._rows(metrika.stat(d1, d2, ["ym:s:visits", "ym:s:bounceRate"],
                                              [metrika.DIM_START], limit=1000)):
        r = route_of(dims[0].get("name") or "/")
        _add(pages, r, "m_visits", m[0])
        _add(pages, r, "m_bounces", m[0] * m[1] / 100)
    part, _ = own_counter.split(d1, d2, launch_in)
    if part:
        for dims, m in metrika._rows(metrika.stat(part[0], part[1], ["ym:s:visits"],
                                                  [metrika.DIM_START, metrika.DIM_SOURCE], limit=5000)):
            r = route_of(dims[0].get("name") or "/")
            _add(pages, r, "entries", m[0])
            if dims[1].get("id") == "organic":
                _add(pages, r, "search_entries", m[0])
    part, _ = own_counter.split(d1, d2, launch_pv)
    if part:
        data = metrika.api("/stat/v1/data", {
            "ids": metrika.COUNTER, "date1": part[0], "date2": part[1], "metrics": "ym:pv:pageviews",
            "dimensions": "ym:pv:URLPath", "limit": 1000, "accuracy": "full", "lang": "ru",
            "filters": "ym:pv:isRobot=='No'"})
        for dims, m in metrika._rows(data):
            _add(pages, route_of(dims[0].get("name") or "/"), "views", m[0])


def _google(pages: dict, tok: str, p: dict) -> dict:
    """Показы и клики Google по странице; последние дни у Google недосчитаны – сдвиг как в gsc.py."""
    g = gsc._shift({"date1": p["date1"], "date2": p["date2"]}, dt.date.today())
    for row in gsc.query(tok, g["date1"], g["date2"], ["page"], 1000):
        r = route_of(row["keys"][0])
        _add(pages, r, "impressions", row.get("impressions", 0))
        _add(pages, r, "clicks", row.get("clicks", 0))
    return g


def collect() -> dict:
    """Все периоды для всех страниц. Каждый источник в своём try: сбой одного не стирает остальные."""
    today = dt.datetime.now(ZoneInfo(TZ)).date()
    launch_in, launch_pv = own_counter.launch_date(TZ), _first_day("pv")
    out = {"updated": dt.datetime.now(ZoneInfo(TZ)).strftime("%d.%m.%Y %H:%M"), "errors": [],
           "launch_in": launch_in and launch_in.isoformat(), "launch_pv": launch_pv and launch_pv.isoformat(),
           "periods": {}}
    tok = None
    try:
        tok = gsc.token()
    except Exception as e:  # битый ключ не должен ронять цифры Метрики
        out["errors"].append(f"Search Console: {e}")
    for key, p in metrika_periods.ranges(today, TZ).items():
        pages: dict = {}
        _own(pages, p["date1"], p["date2"], launch_in, launch_pv)
        _forms(pages, p["date1"], p["date2"])
        try:
            _metrika(pages, p, launch_in, launch_pv)
        except Exception as e:
            out["errors"].append(f"Метрика ({p['label']}): {e}")
        g = None
        if tok:
            try:
                g = _google(pages, tok, p)
            except Exception as e:
                out["errors"].append(f"Search Console ({p['label']}): {e}")
        out["periods"][key] = {"label": p["label"], "date1": p["date1"], "date2": p["date2"], "google": g,
                               "pages": pages}
    return out


def load() -> dict | None:
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _refresh() -> None:
    try:
        data = collect()
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        tmp = CACHE.with_name(f"{CACHE.stem}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        tmp.replace(CACHE)
    except Exception as e:  # фоновый поток не должен падать молча без следа
        STATE["error"] = str(e)[:200]
    finally:
        STATE["running"] = False
        _lock.release()


def refresh_in_background() -> bool:
    """Запустить сбор, если он ещё не идёт. True – запущен сейчас."""
    if not _lock.acquire(blocking=False):
        return False
    STATE["running"] = True
    threading.Thread(target=_refresh, daemon=True).start()
    return True


def _stale() -> bool:
    try:
        return time.time() - CACHE.stat().st_mtime > REFRESH_AFTER
    except OSError:
        return True


def _n(v) -> str:
    return f"{int(round(v or 0)):,}".replace(",", " ")


def _d(day: str) -> str:
    return dt.date.fromisoformat(day).strftime("%d.%m")


def _leads(route: str, d1: str, d2: str) -> list:
    return _rows("SELECT id, created_at, name, stage FROM leads WHERE page IN (?, ?) AND created_at >= ? "
                 "AND created_at < ? ORDER BY id DESC LIMIT 30", (route, route.rstrip("/") or "/", _utc(d1), _utc(d2, 1)))


CSS = """<style>
.pst{background:#fff;border:1px solid #dfe4e3;border-radius:12px;padding:16px 18px;margin-bottom:14px}
.pst h2{margin:0;font-size:16px;font-weight:600}
.pst .top{display:flex;flex-wrap:wrap;gap:8px 14px;align-items:center;justify-content:space-between;margin-bottom:12px}
.pst .seg{display:flex;flex-wrap:wrap;gap:4px;background:#eef1f0;border-radius:9px;padding:3px}
.pst .seg a{padding:5px 10px;border-radius:7px;font-size:13px;color:#2b302e;text-decoration:none}
.pst .seg a.on{background:#005653;color:#fff}
.pst .kp{display:grid;grid-template-columns:repeat(auto-fit,minmax(118px,1fr));gap:1px;background:#dfe4e3;
  border:1px solid #dfe4e3;border-radius:10px;overflow:hidden}
.pst .kp>div{background:#fff;padding:10px 12px;display:grid;gap:2px;align-content:start}
.pst .kp span{font-size:12px;color:#646b68}.pst .kp b{font-size:20px;font-variant-numeric:tabular-nums}
.pst .kp small{font-size:11px;color:#8a938f;line-height:1.35}
.pst .kp .warn b{color:#b3261e}
@media(max-width:420px){.pst .kp>div:last-child:nth-child(odd){grid-column:1/-1}}
.pst .note{margin:10px 0 0;font-size:12px;color:#77817e;line-height:1.5}
.pst ul{margin:10px 0 0;padding-left:18px;font-size:14px;line-height:1.6}
</style>"""


def render(route: str, period: str = "month") -> str:
    """Блок «Цифры страницы» для карточки: переключатель периода, плитки, заявки со страницы."""
    E = html.escape
    period = period if period in PERIOD_KEYS else "month"
    data = load()
    if _stale() or data is None:
        refresh_in_background()
    if not data or period not in (data.get("periods") or {}):
        return (CSS + '<div class="pst"><h2>Цифры страницы</h2><p class="note">Цифры собираются из Метрики, '
                'Search Console и счётчика сайта – обновите страницу через минуту.</p></div>')
    per = data["periods"][period]
    r = per["pages"].get(route, {})
    entries = r.get("entries", 0)
    # каждый заход – хотя бы один просмотр: до учёта просмотров их считала только Метрика,
    # а она не видит отказавшихся от cookie
    views = max(r.get("views", 0), entries)
    forms, calls, msgs = r.get("forms", 0), r.get("calls", 0), r.get("messengers", 0)
    acts = forms + calls + msgs
    if views and acts <= views:
        cr = f"{acts / views * 100:.1f}%".replace(".", ",")
        cr_note = "действия / просмотры" + (" · мало просмотров, цифра неточная" if views < 30 else "")
    else:  # действий больше просмотров: до учёта просмотров часть людей видела только Метрика
        cr = "–"
        cr_note = "просмотров учтено меньше, чем действий: до счётчика без cookie их видела только Метрика" if acts else "нет просмотров"
    m_visits = r.get("m_visits", 0)
    bounce = f"{r.get('m_bounces', 0) / m_visits * 100:.0f}%" if m_visits else "–"
    g = per.get("google")
    shows = _n(r.get("impressions")) if g else "–"
    shows_note = (f"Google {_d(g['date1'])}–{_d(g['date2'])}, {_n(r.get('clicks'))} перех.; Яндекс не отдаёт"
                  if g else "Search Console не ответила")
    q = lambda k: "/admin/page?" + urllib.parse.urlencode({"route": route, "p": k})
    seg = "".join(f'<a class="{"on" if k == period else ""}" href="{E(q(k))}">{E(data["periods"][k]["label"])}</a>'
                  for k in PERIOD_KEYS if k in data["periods"])
    tiles = [
        ("Показы в поиске", shows, shows_note, False),
        ("Заходы на сайт", _n(entries), f"из поиска {_n(r.get('search_entries'))}", False),
        ("Просмотры", _n(views), "все открытия страницы", False),
        ("Заявки", _n(forms), "формы на этой странице", False),
        ("Целевые действия", _n(acts), f"формы {_n(forms)} · звонки {_n(calls)} · мессенджеры {_n(msgs)}", False),
        ("CR в действия", cr, cr_note, bool(views >= 30 and not acts)),
        ("Отказы", bounce, f"по {_n(m_visits)} визитам Метрики" if m_visits else "Метрика не видела входов", False),
    ]
    kp = "".join(f'<div class="{"warn" if w else ""}"><span>{E(t)}</span><b>{E(v)}</b><small>{E(s)}</small></div>'
                 for t, v, s, w in tiles)
    leads = _leads(route, per["date1"], per["date2"])
    lead_list = ("<ul>" + "".join(
        f'<li><a href="/admin/lead?id={int(i)}">№{int(i)}</a> · {E(_local(c))} · {E(str(n))}</li>'
        for i, c, n, _ in leads) + "</ul>") if leads else '<p class="note">Заявок с этой страницы за период нет.</p>'
    li, lp = data.get("launch_in"), data.get("launch_pv")
    src = ("Заходы – счётчик сайта без cookie" + (f" с {_d(li)}" if li else "") + ", просмотры – с "
           + (_d(lp) if lp else "запуска учёта просмотров") + "; раньше – Метрика, а она видит только согласных на "
           "cookie (около половины). Отказы – по Метрике. Звонки и мессенджеры – счётчик сайта"
           + (f" с {_d(li)}" if li else "") + ".")
    errs = "".join(f'<p class="note" style="color:#b3261e">{E(e)}</p>' for e in data.get("errors") or [])
    return (CSS + f'<div class="pst"><div class="top"><h2>Цифры страницы · {_d(per["date1"])}–{_d(per["date2"])}</h2>'
            f'<div class="seg">{seg}</div></div><div class="kp">{kp}</div>'
            f'<p class="note">{E(src)} Обновлено {E(data.get("updated") or "")}.</p>{errs}'
            f'<h2 style="margin-top:14px;font-size:14px">Заявки с этой страницы за период</h2>{lead_list}</div>')


def _local(created_at: str) -> str:
    try:
        at = dt.datetime.strptime(created_at, own_counter.FMT).replace(tzinfo=dt.timezone.utc)
        return at.astimezone(ZoneInfo(TZ)).strftime("%d.%m.%Y %H:%M")
    except (TypeError, ValueError):
        return str(created_at)


if __name__ == "__main__":  # python3 page_stats.py – собрать кэш вручную
    d = collect()
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    print({k: len(v["pages"]) for k, v in d["periods"].items()}, d["errors"])
