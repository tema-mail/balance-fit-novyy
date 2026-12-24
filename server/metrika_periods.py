"""Показатели за период – вкладка «Показатели» раздела «Метрика и каналы».

Владелец 14.10.2026: «мне нужны показатели за неделю, месяц, квартал, год – в
этом порядке; сравнение отдельно». Здесь только цифры за выбранный период, без
«против». Сравнение периодов – metrika_report.py (вкладка «Сравнение»).

Поиск разделён на Яндекс и Google: визиты по дням/неделям, страницы входа,
фразы Яндекса (Метрика их отдаёт; Google фразы скрывает – они из Search Console).
Вызывается из metrika_report.refresh(); запросы – через metrika.stat
(токен, повторы на 429, «только люди»).
"""

from __future__ import annotations
import site_config

import contextlib
import datetime as dt
import sqlite3
import urllib.parse
from zoneinfo import ZoneInfo

import lead_handler as lead
import metrika
import own_counter

# (ключ, подпись, длина в днях) – порядок владельца: неделя, месяц, квартал, год
PERIODS = [("week", "Неделя", 7), ("month", "Месяц", 30), ("quarter", "Квартал", 91), ("year", "Год", 365)]
ENGINES = [("yandex", "Яндекс"), ("google", "Google")]
ORGANIC = f"{metrika.DIM_SOURCE}=='organic'"
PHRASE = "ym:s:lastsignSearchPhrase"
HIDDEN = "(адрес скрыт Метрикой)"


# Целевые действия (владелец 15.10.2026): заявка с формы, клик по номеру, переход в
# мессенджер – всё это заявка. Конверсия – во все три, а не только в формы.
ACTIONS = [("lead", "Заявки с форм"), ("phone_click", "Звонки"), ("messenger_click", "Мессенджеры")]


def ranges(end: dt.date, tz: str = site_config.TZ) -> dict:
    return {k: {"label": label, "tz": tz, "date1": (end - dt.timedelta(days=n - 1)).isoformat(),
                "date2": end.isoformat()} for k, label, n in PERIODS}


def _lead(goal_ids: dict) -> list[str]:
    return [f"ym:s:goal{goal_ids['lead']}reaches"] if "lead" in goal_ids else []


def _acts(goal_ids: dict) -> list[str]:
    """Достижения целей-действий, только тех, что есть в счётчике (повторять метрику нельзя)."""
    return [f"ym:s:goal{goal_ids[g]}reaches" for g, _ in ACTIONS if g in goal_ids]


def _act_values(m: list[float], goal_ids: dict, start: int) -> dict:
    """Значения целей по порядку _acts; нет цели в счётчике – ноль."""
    present = [g for g, _ in ACTIONS if g in goal_ids]
    vals = {g: (m[start + i] if start + i < len(m) else 0) for i, g in enumerate(present)}
    return {g: vals.get(g, 0) for g, _ in ACTIONS}


def _own(p: dict) -> tuple:
    """Деление периода: (часть для Метрики, свой счётчик за свою часть или None, дата запуска)."""
    tz = p.get("tz") or own_counter.DEFAULT_TZ
    launch = own_counter.launch_date(tz)
    m_part, o_part = own_counter.split(p["date1"], p["date2"], launch)
    return m_part, (own_counter.counts(*o_part, tz) if o_part else None), launch


def _merge_acts(vals: dict, metrika_part: dict | None, own: dict) -> None:
    """Звонки и мессенджеры: Метрика до запуска счётчика + свой счётчик после."""
    mp_ = metrika_part or {}
    vals["phone_click"] = mp_.get("phone_click", 0) + own.get("phone", 0)
    vals["messenger_click"] = mp_.get("messenger_click", 0) + own.get("tg", 0) + own.get("max", 0)


def summary(p: dict, goal_ids: dict) -> dict:
    metrics = [m for _, m in metrika.SUMMARY] + _acts(goal_ids)
    tot = metrika.stat(p["date1"], p["date2"], metrics).get("totals", [])
    row = {k: (tot[i] if i < len(tot) else 0) for i, (k, _) in enumerate(metrika.SUMMARY)}
    row["actions"] = _act_values(tot, goal_ids, len(metrika.SUMMARY))
    row["lead_goal"] = row["actions"]["lead"]
    m_part, own, launch = _own(p)
    if own is not None:
        before = None
        if m_part and _acts(goal_ids):
            before = _act_values(metrika.stat(*m_part, _acts(goal_ids)).get("totals") or [], goal_ids, 0)
        _merge_acts(row["actions"], before, own["kinds"])
        row["own"] = {"since": launch.isoformat(), **{k: own["kinds"].get(k, 0) for k in ("in", "phone", "tg", "max")},
                      "entries_by_channel": sorted(((ch, v.get("in", 0)) for ch, v in own["by_channel"].items()
                                                    if v.get("in")), key=lambda x: -x[1])}
    return row


def _channel_name(dims: list[dict]) -> str:
    src = (dims[0].get("id") or "").lower()
    if src == "organic":
        eng = (dims[1].get("id") or "").lower() if len(dims) > 1 else ""
        return metrika.ENGINE_NAMES.get(eng, "Другие поисковики")
    return metrika.AI_ROW if src in ("ai", "llm") else metrika.SOURCE_NAMES.get(src, "Остальное")


def channels(p: dict, goal_ids: dict) -> list[dict]:
    """Каналы: визиты – Метрика; звонки и мессенджеры – Метрика до запуска своего
    счётчика и свой счётчик после (его каналы называются так же)."""
    rows = _channels_metrika(p["date1"], p["date2"], goal_ids)
    m_part, own, _ = _own(p)
    if own is None:
        return rows
    before = {r["name"]: r for r in (_channels_metrika(*m_part, goal_ids) if m_part else [])}
    by_name = {r["name"]: r for r in rows}
    for name in set(own["by_channel"]) - set(by_name):
        by_name[name] = {"name": name, "visits": 0, **{g: 0 for g, _ in ACTIONS}}
        rows.append(by_name[name])
    for name, r in by_name.items():
        _merge_acts(r, before.get(name), own["by_channel"].get(name, {}))
    return [r for r in rows if r["visits"] > 0 or r["name"] == metrika.AI_ROW or any(r.get(g) for g, _ in ACTIONS)]


def _channels_metrika(d1: str, d2: str, goal_ids: dict) -> list[dict]:
    """Каналы по Метрике: визиты и каждое целевое действие. Нейросети – по домену источника."""
    p = {"date1": d1, "date2": d2}
    metrics = ["ym:s:visits"] + _acts(goal_ids)
    rows: dict = {}

    def add(name: str, m: list[float], sign: int = 1) -> None:
        r = rows.setdefault(name, {"name": name, "visits": 0, **{g: 0 for g, _ in ACTIONS}})
        r["visits"] += sign * (m[0] if m else 0)
        for g, val in _act_values(m, goal_ids, 1).items():
            r[g] += sign * val
    for dims, m in metrika._rows(metrika.stat(p["date1"], p["date2"], metrics, [metrika.DIM_SOURCE, metrika.DIM_ENGINE])):
        add(_channel_name(dims), m)
    referral = f"{metrika.DIM_SOURCE}=='referral'"
    for dims, m in metrika._rows(metrika.stat(p["date1"], p["date2"], metrics, [metrika.DIM_REFERER],
                                              filters=referral, limit=1000)):
        domain = (dims[0].get("name") or "").lower()
        if any(domain == d or domain.endswith("." + d) for d in metrika.AI_DOMAINS):
            add(metrika.AI_ROW, m)
            add(metrika.SOURCE_NAMES["referral"], m, -1)
    order = ["Поиск Яндекса", "Поиск Google", "Другие поисковики", "Прямые заходы", "Мессенджеры", "Соцсети",
             "Переходы с сайтов", metrika.AI_ROW, "Реклама"]
    out = sorted(rows.values(), key=lambda r: (order.index(r["name"]) if r["name"] in order else 99, -r["visits"]))
    if not any(r["name"] == metrika.AI_ROW for r in out):
        out.append({"name": metrika.AI_ROW, "visits": 0, **{g: 0 for g, _ in ACTIONS}})
    return [r for r in out if r["visits"] > 0 or r["name"] == metrika.AI_ROW]


def action_pages(p: dict, goal_ids: dict) -> dict:
    """Страницы с целевыми действиями: по Метрике – страница входа визита (до запуска
    счётчика), по своему счётчику – страница, где нажали (после)."""
    m_part, own, _ = _own(p)
    out = (_action_pages_metrika(*m_part, goal_ids) if m_part else
           {"rows": [], "hidden": {g: 0 for g, _ in ACTIONS}})
    if own is not None:
        by_path = {r["path"]: r for r in out["rows"]}
        for page, kinds in own["by_page"].items():
            r = by_path.setdefault(page, {"path": page, **{g: 0 for g, _ in ACTIONS}})
            r["phone_click"] += kinds.get("phone", 0)
            r["messenger_click"] += kinds.get("tg", 0) + kinds.get("max", 0)
        out["rows"] = list(by_path.values())
    return out


def _action_pages_metrika(d1: str, d2: str, goal_ids: dict) -> dict:
    if not _acts(goal_ids):
        return {"rows": [], "hidden": {g: 0 for g, _ in ACTIONS}}
    data = metrika.stat(d1, d2, _acts(goal_ids), [metrika.DIM_START], limit=1000)
    rows: dict = {}
    for dims, m in metrika._rows(data):
        vals = _act_values([0] + m, goal_ids, 1)
        if any(vals.values()):
            r = rows.setdefault(dims[0].get("name") or "/", {g: 0 for g, _ in ACTIONS})
            for g, val in vals.items():
                r[g] += val
    tot = _act_values([0] + (data.get("totals") or []), goal_ids, 1)
    hidden = {g: max(0, tot[g] - sum(r[g] for r in rows.values())) for g, _ in ACTIONS}
    return {"rows": [{"path": k, **v} for k, v in rows.items()], "hidden": hidden}


def _form_source(referrer: str, utm: str) -> str:
    """Откуда пришёл человек, оставивший заявку: сайт запоминает первый источник
    только после согласия на cookie, поэтому у части заявок источник неизвестен."""
    if utm:
        return "Реклама и метки"
    host = (urllib.parse.urlparse(referrer or "").hostname or "").lower()
    if not host or host.endswith(site_config.DOMAIN):
        return "Неизвестно"
    if "yandex" in host or host in ("ya.ru", "www.ya.ru"):
        return "Поиск Яндекса"
    if "google" in host:
        return "Поиск Google"
    if any(host == d or host.endswith("." + d) for d in metrika.AI_DOMAINS):
        return metrika.AI_ROW
    if host in ("t.me", "web.telegram.org", "max.ru", "web.max.ru", "wa.me", "web.whatsapp.com"):
        return "Мессенджеры"
    if any(x in host for x in ("vk.com", "ok.ru", "instagram", "facebook", "dzen.ru")):
        return "Соцсети"
    return "Переходы с сайтов"


def forms_db(p: dict, goal_ids: dict) -> dict:
    """Все заявки с форм из базы сайта: по странице формы и по источнику."""
    zone = ZoneInfo(p.get("tz") or site_config.TZ)
    start = dt.datetime.fromisoformat(p["date1"]).replace(tzinfo=zone).astimezone(dt.timezone.utc)
    end = (dt.datetime.fromisoformat(p["date2"]) + dt.timedelta(days=1)).replace(tzinfo=zone).astimezone(dt.timezone.utc)
    fmt = "%Y-%m-%d %H:%M:%S"
    try:
        with contextlib.closing(sqlite3.connect(f"file:{lead.DB_PATH}?mode=ro", uri=True)) as conn:
            rows = conn.execute("SELECT page, referrer, utm FROM leads WHERE created_at >= ? AND created_at < ?",
                                (start.strftime(fmt), end.strftime(fmt))).fetchall()
    except sqlite3.Error:
        return {"total": None, "by_page": [], "by_source": []}
    by_page: dict = {}
    by_source: dict = {}
    for page, ref, utm in rows:
        by_page[page or "/"] = by_page.get(page or "/", 0) + 1
        src = _form_source(ref, utm)
        by_source[src] = by_source.get(src, 0) + 1
    srt = lambda d: sorted(d.items(), key=lambda x: -x[1])
    return {"total": len(rows), "by_page": srt(by_page), "by_source": srt(by_source)}


def search_series(p: dict, goal_ids: dict) -> dict:
    """Визиты из поиска Яндекса и Google: по дням для недели и месяца, по неделям
    (по 7 дней от конца периода) для квартала и года."""
    data = metrika.stat(p["date1"], p["date2"], ["ym:s:visits"] + _lead(goal_ids),
                        ["ym:s:date", metrika.DIM_ENGINE], limit=2000, filters=ORGANIC)
    by_day: dict = {}
    for dims, m in metrika._rows(data):
        day, eng = dims[0].get("name"), (dims[1].get("id") or "").lower()
        acc = by_day.setdefault(day, {"yandex": 0, "google": 0, "leads": 0})
        if eng in acc:
            acc[eng] += m[0]
        acc["leads"] += m[1] if len(m) > 1 else 0
    start, end = dt.date.fromisoformat(p["date1"]), dt.date.fromisoformat(p["date2"])
    n = (end - start).days + 1
    step = 1 if n <= 31 else 7
    out = {"unit": "day" if step == 1 else "week", "starts": [], "yandex": [], "google": [], "leads": []}
    for i in range(n % step if step > 1 else 0, n, step):
        days = [(start + dt.timedelta(days=i + j)).isoformat() for j in range(step)]
        out["starts"].append(days[0])
        for key in ("yandex", "google", "leads"):
            out[key].append(sum(by_day.get(d, {}).get(key, 0) for d in days))
    return out


def search_pages(p: dict, goal_ids: dict) -> list[dict]:
    """Страницы входа из поиска: визиты из Яндекса и из Google отдельно, заявки."""
    data = metrika.stat(p["date1"], p["date2"], ["ym:s:visits"] + _lead(goal_ids),
                        [metrika.DIM_START, metrika.DIM_ENGINE], sort="-ym:s:visits", limit=500, filters=ORGANIC)
    rows: dict = {}
    for dims, m in metrika._rows(data):
        path = dims[0].get("name") or "/"
        eng = (dims[1].get("id") or "").lower()
        r = rows.setdefault(path, {"path": path, "yandex": 0, "google": 0, "other": 0, "leads": 0})
        r[eng if eng in ("yandex", "google") else "other"] += m[0]
        r["leads"] += m[1] if len(m) > 1 else 0
    tot = data.get("totals") or [0, 0]
    shown = sum(r["yandex"] + r["google"] + r["other"] for r in rows.values())
    out = sorted(rows.values(), key=lambda r: -(r["yandex"] + r["google"] + r["other"]))[:10]
    if tot[0] - shown >= 1:  # часть визитов Метрика отдаёт без адреса – иначе суммы не сходятся
        out.append({"path": HIDDEN, "yandex": None, "google": None, "other": tot[0] - shown,
                    "leads": max(0, (tot[1] if len(tot) > 1 else 0) - sum(r["leads"] for r in rows.values()))})
    return out


def yandex_phrases(p: dict, goal_ids: dict) -> dict:
    """Фразы, по которым пришли из поиска Яндекса. Часть Яндекс скрывает: итог по фразам
    их не включает, поэтому все визиты из Яндекса – отдельным запросом без группировки."""
    engine = f"{metrika.DIM_ENGINE}=='yandex'"
    tot = metrika.stat(p["date1"], p["date2"], ["ym:s:visits", "ym:s:bounceRate"] + _lead(goal_ids),
                       filters=engine).get("totals") or [0, 0]
    all_visits = tot[0]
    data = metrika.stat(p["date1"], p["date2"], ["ym:s:visits", "ym:s:bounceRate"] + _lead(goal_ids), [PHRASE],
                        sort="-ym:s:visits", limit=100, filters=engine)
    rows = [{"phrase": dims[0].get("name") or "", "visits": m[0], "bounce": m[1], "leads": m[2] if len(m) > 2 else 0}
            for dims, m in metrika._rows(data) if dims and dims[0].get("name")]
    return {"total": all_visits, "bounce": tot[1] if len(tot) > 1 else 0, "leads": tot[2] if len(tot) > 2 else 0,
            "hidden": max(0, all_visits - sum(r["visits"] for r in rows)), "rows": rows[:20]}


BLOCKS = [("summary", summary), ("channels", channels), ("series", search_series),
          ("pages", search_pages), ("phrases", yandex_phrases), ("action_pages", action_pages),
          ("forms", forms_db)]
