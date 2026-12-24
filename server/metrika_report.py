"""Данные раздела «Метрика и каналы» (макет v2 утверждён владельцем 14.10.2026:
claude.ai/artifact/QDB3snUcEiiZcUcTG8QWd1). Идеи – из отчёта metrika-export
(github.com/siteactivator/free): сравнение периодов, отставание Метрики,
каналы с заявками, поиск по неделям, страницы, потерявшие поиск, цели × источники.

refresh() опрашивает Метрику и Search Console (модуль gsc) по четырём режимам
сравнения и пишет кэш data/metrika_report.json; страница читает только кэш.
Запросы – через metrika.api/stat: токен, повторы на 429 и фильтр «только люди» там.
"""

from __future__ import annotations

import concurrent.futures
import contextlib
import datetime as dt
import json
import os
import pathlib
import sqlite3
import statistics
import threading
from zoneinfo import ZoneInfo

import gsc
import lead_handler as lead
import metrika
import metrika_periods
import ywm

HERE = pathlib.Path(__file__).resolve().parent
CACHE = pathlib.Path(os.environ.get("METRIKA_REPORT_CACHE", HERE / "data" / "metrika_report.json"))
ORGANIC = f"{metrika.DIM_SOURCE}=='organic'"
LAG_MIN_MEDIAN = 20  # на маленьком сайте провал в один день – обычное дело, проверку не включаем
HIDDEN = "(адрес скрыт Метрикой)"
HEAT_MIN_VISITS = 10  # источники с меньшим числом визитов в тепловой карте – шум

# (ключ, подпись кнопки, подпись периода сравнения)
MODES = [
    ("yoy", "Год к году", "Год назад"),
    ("mom", "Месяц к месяцу", "Месяц назад"),
    ("qoq", "Квартал к кварталу", "Квартал назад"),
    ("wow", "Неделя к неделе", "Неделя назад"),
]
HEAT_GOALS = [("lead", "Заявка"), ("phone_click", "Клик по телефону"), ("messenger_click", "Клик в мессенджер")]

D = dt.date


def _iso(d: D) -> str:
    return d.isoformat()


def last_full_day(today: D) -> tuple[D, list[str]]:
    """Последний полный день. Метрика после сбоев досчитывает с опозданием и не
    предупреждает: день меньше трети медианы прошлых 7 дней считаем недосчитанным."""
    start = today - dt.timedelta(days=21)
    data = metrika.stat(_iso(start), _iso(today - dt.timedelta(days=1)), ["ym:s:visits"],
                        ["ym:s:date"], sort="ym:s:date", limit=40)
    by_day = {r[0][0].get("name"): r[1][0] for r in metrika._rows(data)}
    days = [start + dt.timedelta(days=i) for i in range(21)]
    visits = [by_day.get(_iso(d), 0) for d in days]
    end, lagged = today - dt.timedelta(days=1), []
    while len(visits) > 7:
        med = statistics.median(visits[-8:-1])
        if med < LAG_MIN_MEDIAN or visits[-1] >= med / 3:
            break
        lagged.append(_iso(end))
        visits.pop()
        end -= dt.timedelta(days=1)
    return end, lagged


def _month_bounds(d: D) -> tuple[D, D]:
    first = d.replace(day=1)
    nxt = (first + dt.timedelta(days=32)).replace(day=1)
    return first, nxt - dt.timedelta(days=1)


def periods(end: D) -> dict:
    """Текущий и сравниваемый период для каждого режима. Год назад – ровно
    52 недели: те же дни недели. Месяц и квартал – последние полные."""
    out = {}
    out["yoy"] = (end - dt.timedelta(days=27), end, end - dt.timedelta(days=27 + 364), end - dt.timedelta(days=364))
    m1, m2 = _month_bounds(end)
    if m2 != end:  # месяц ещё не закончился – берём предыдущий
        m1, m2 = _month_bounds(m1 - dt.timedelta(days=1))
    p1, p2 = _month_bounds(m1 - dt.timedelta(days=1))
    out["mom"] = (m1, m2, p1, p2)
    q_start = D(end.year, 3 * ((end.month - 1) // 3) + 1, 1)
    q_end = _month_bounds(D(q_start.year, q_start.month + 2, 1))[1]
    if q_end != end:
        q_end = q_start - dt.timedelta(days=1)
        q_start = D(q_end.year, 3 * ((q_end.month - 1) // 3) + 1, 1)
    pq_end = q_start - dt.timedelta(days=1)
    pq_start = D(pq_end.year, 3 * ((pq_end.month - 1) // 3) + 1, 1)
    out["qoq"] = (q_start, q_end, pq_start, pq_end)
    out["wow"] = (end - dt.timedelta(days=6), end, end - dt.timedelta(days=13), end - dt.timedelta(days=7))
    return {k: {"date1": _iso(a), "date2": _iso(b), "prev1": _iso(c), "prev2": _iso(d)}
            for k, (a, b, c, d) in out.items()}


def first_lead_date(tz: str) -> str | None:
    """С какого дня в базе есть заявки: раньше сравнивать заявки не с чем."""
    try:
        with contextlib.closing(sqlite3.connect(f"file:{lead.DB_PATH}?mode=ro", uri=True)) as conn:
            row = conn.execute("SELECT MIN(created_at) FROM leads").fetchone()
        if not row or not row[0]:
            return None
        at = dt.datetime.strptime(row[0][:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=dt.timezone.utc)
        return _iso(at.astimezone(ZoneInfo(tz)).date())
    except (sqlite3.Error, ValueError):
        return None


def _lead_metric(goal_ids: dict) -> list[str]:
    return [f"ym:s:goal{goal_ids['lead']}reaches"] if "lead" in goal_ids else []


def _summary(p: dict, goal_ids: dict) -> dict:
    """Сводка сейчас и в сравнении – с целевыми действиями (формы, звонки, мессенджеры)."""
    return {"now": metrika_periods.summary({"date1": p["date1"], "date2": p["date2"]}, goal_ids),
            "prev": metrika_periods.summary({"date1": p["prev1"], "date2": p["prev2"]}, goal_ids)}


def _channels(p: dict, goal_ids: dict) -> list[dict]:
    """Каналы: визиты и целевые действия (все три вида) сейчас, визиты в сравнении."""
    now = metrika_periods.channels({"date1": p["date1"], "date2": p["date2"]}, goal_ids)
    prev = {r["name"]: r["visits"] for r in metrika_periods.channels({"date1": p["prev1"], "date2": p["prev2"]}, goal_ids)}
    names = [r["name"] for r in now] + [n for n in prev if n not in {r["name"] for r in now}]
    rows = {r["name"]: r for r in now}
    acts = lambda r: sum(r.get(g, 0) or 0 for g, _ in metrika_periods.ACTIONS)
    return [{"name": n, "visits": rows.get(n, {}).get("visits", 0), "leads": acts(rows.get(n, {})),
             **{g: rows.get(n, {}).get(g, 0) for g, _ in metrika_periods.ACTIONS},
             "prev_visits": prev.get(n, 0)} for n in names]


def _series(a: str, b: str, goal_ids: dict) -> dict:
    data = metrika.stat(a, b, ["ym:s:visits"] + _lead_metric(goal_ids), ["ym:s:date"],
                        sort="ym:s:date", limit=400, filters=ORGANIC)
    return {r[0][0].get("name"): (r[1][0], r[1][1] if len(r[1]) > 1 else 0) for r in metrika._rows(data)}


def _search_series(p: dict, goal_ids: dict, by_week: bool) -> dict:
    """Визиты из поиска по неделям (по 7 дней от конца периода, чтобы свежие дни
    не терялись; неполная неделя в начале отбрасывается) или по дням."""
    def buckets(a: str, b: str) -> tuple[list, list]:
        by_day = _series(a, b, goal_ids)
        start, n = D.fromisoformat(a), (D.fromisoformat(b) - D.fromisoformat(a)).days + 1
        step = 7 if by_week else 1
        visits, leads = [], []
        for i in range(n % step if by_week else 0, n, step):
            days = [_iso(start + dt.timedelta(days=i + j)) for j in range(step)]
            visits.append(sum(by_day.get(d, (0, 0))[0] for d in days))
            leads.append(sum(by_day.get(d, (0, 0))[1] for d in days))
        return visits, leads
    now_v, now_l = buckets(p["date1"], p["date2"])
    prev_v, _ = buckets(p["prev1"], p["prev2"])
    return {"unit": "week" if by_week else "day", "now": now_v, "leads": now_l, "prev": prev_v}


def _search_pages(p: dict, goal_ids: dict) -> dict:
    metrics = ["ym:s:visits"] + _lead_metric(goal_ids)

    def get(a: str, b: str) -> dict:
        data = metrika.stat(a, b, metrics, [metrika.DIM_START], sort="-ym:s:visits", limit=200, filters=ORGANIC)
        out: dict = {}
        for dims, m in metrika._rows(data):  # пустой адрес Метрика отдаёт отдельной строкой – это главная
            path = dims[0].get("name") or "/"
            v, l = out.get(path, (0, 0))
            out[path] = (v + m[0], l + (m[1] if len(m) > 1 else 0))
        tot = data.get("totals") or [0, 0]
        hidden = tot[0] - sum(v for v, _ in out.values())
        if hidden >= 1:  # часть визитов Метрика отдаёт без адреса страницы – иначе суммы не сходятся
            out[HIDDEN] = (hidden, (tot[1] if len(tot) > 1 else 0) - sum(l for _, l in out.values()))
        return out
    now, prev = get(p["date1"], p["date2"]), get(p["prev1"], p["prev2"])
    entry = [{"path": k, "visits": v, "leads": l} for k, (v, l) in sorted(now.items(), key=lambda x: -x[1][0])[:10]]
    paths = (set(now) | set(prev)) - {HIDDEN}
    diff = [{"path": k, "diff": now.get(k, (0, 0))[0] - prev.get(k, (0, 0))[0]} for k in paths]
    lost = sorted([d for d in diff if d["diff"] < 0], key=lambda d: d["diff"])[:8]
    won = sorted([d for d in diff if d["diff"] > 0], key=lambda d: -d["diff"])[:8]
    return {"entry": entry, "lost": lost, "won": won}


def _heat(p: dict, goal_ids: dict) -> dict:
    goals = [(g, t) for g, t in HEAT_GOALS if g in goal_ids]
    metrics = ["ym:s:visits"] + [f"ym:s:goal{goal_ids[g]}reaches" for g, _ in goals]
    data = metrika.stat(p["date1"], p["date2"], metrics, [metrika.DIM_SOURCE, metrika.DIM_ENGINE])
    buckets: dict = {}
    for dims, m in metrika._rows(data):
        src = (dims[0].get("id") or "").lower()
        if src == "organic":
            eng = (dims[1].get("id") or "").lower() if len(dims) > 1 else ""
            name = metrika.ENGINE_NAMES.get(eng, "Другие поисковики")
        else:
            name = metrika.SOURCE_NAMES.get(src, "Остальное")
        acc = buckets.setdefault(name, [0.0] * len(metrics))
        for i, v in enumerate(m):
            acc[i] += v
    sources = [n for n, acc in sorted(buckets.items(), key=lambda x: -x[1][0]) if acc[0] >= HEAT_MIN_VISITS]
    return {"goals": [t for _, t in goals], "sources": sources,
            "cells": [[(buckets[s][i + 1] / buckets[s][0] * 100) if buckets[s][0] else 0 for s in sources]
                      for i in range(len(goals))]}


# разбор целевых действий – за текущий период режима (откуда пришли, страница)
BLOCKS = [("summary", _summary), ("channels", _channels), ("pages", _search_pages), ("heat", _heat),
          ("action_pages", metrika_periods.action_pages), ("forms", metrika_periods.forms_db)]

_lock = threading.Lock()


def refresh() -> dict:
    """Опросить Метрику и Search Console и сохранить кэш. Ошибка одного блока не
    роняет остальные; при полном провале прежние цифры остаются, причина – в кэше."""
    if not _lock.acquire(blocking=False):
        with _lock:
            return load_cache() or {}
    try:
        return _refresh()
    except Exception as e:
        msg = str(e) if isinstance(e, metrika.MetrikaError) else f"сбой обновления: {type(e).__name__}"
        old = load_cache() or {}
        old["last_error"] = msg
        old["last_try"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        _save(old)
        raise metrika.MetrikaError(msg) from None
    finally:
        _lock.release()


def _refresh() -> dict:
    started = dt.datetime.now(dt.timezone.utc)
    tz, goal_ids = metrika.counter_info()
    today = dt.datetime.now(ZoneInfo(tz)).date()
    end, lagged = last_full_day(today)
    ranges = periods(end)
    for r in ranges.values():
        r["tz"] = tz  # нужен заявкам из базы: сутки – по времени счётчика
    if lagged:  # месяц и квартал не двигаем – только «год к году» и «неделя к неделе»
        normal = periods(today - dt.timedelta(days=1))
        for k in ("mom", "qoq"):
            ranges[k] = dict(normal[k], tz=tz)
    first_lead = first_lead_date(tz)
    result = {"fetched_at": started.isoformat(timespec="seconds"), "tz": tz, "counter": metrika.COUNTER,
              "goals_found": {g: (g in goal_ids) for g, _ in metrika.GOALS}, "lag_days": lagged,
              "first_lead": first_lead, "modes": {}, "periods": {}, "errors": []}
    ind = metrika_periods.ranges(end, tz)
    jobs = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=metrika.WORKERS) as pool:
        for key, label, prev_label in MODES:
            p = ranges[key]
            prev_ok = bool(first_lead) and p["prev1"] >= first_lead
            result["modes"][key] = dict(p, label=label, prev_label=prev_label,
                                        leads_db=metrika.leads_from_db(tz, p["date1"], p["date2"]),
                                        leads_db_prev=metrika.leads_from_db(tz, p["prev1"], p["prev2"]) if prev_ok else None)
            for name, fn in BLOCKS:
                jobs[pool.submit(fn, p, goal_ids)] = (key, name)
            jobs[pool.submit(_search_series, p, goal_ids, key in ("yoy", "qoq"))] = (key, "series")
        # вкладка «Показатели»: неделя, месяц, квартал, год – без сравнения
        for key, r in ind.items():
            result["periods"][key] = dict(r, leads_db=metrika.leads_from_db(tz, r["date1"], r["date2"]))
            for name, fn in metrika_periods.BLOCKS + [("heat", _heat)]:
                jobs[pool.submit(fn, r, goal_ids)] = ("p:" + key, name)
        labels = {k: l for k, l, _ in MODES} | {"p:" + k: l for k, l, _ in metrika_periods.PERIODS}
        for fut in concurrent.futures.as_completed(jobs):
            key, name = jobs[fut]
            target = result["periods"][key[2:]] if key.startswith("p:") else result["modes"][key]
            try:
                target[name] = fut.result()
            except Exception as e:  # блок без данных – показываем причину, остальное работает
                target[name] = None
                msg = str(e) if isinstance(e, metrika.MetrikaError) else f"{type(e).__name__}: {e}"
                result["errors"].append(f"{labels[key]}, {name}: {msg}")
    # Search Console – отдельно: его сбой не мешает цифрам Метрики, а сбой одной
    # вкладки – другой
    for key, rng, tab in (("gsc", ranges, "сравнение"), ("gsc_periods", ind, "показатели")):
        try:
            result[key] = gsc.report(rng)
        except Exception as e:
            result[key] = None
            msg = str(e) if isinstance(e, gsc.GscError) else f"сбой: {type(e).__name__}"
            result["errors"].append(f"Search Console ({tab}): {msg}")
    # Вебмастер – показы и позиции Яндекса. Его API с 11.10.2026 не отвечает: причину
    # пишем рядом с блоком Яндекса, а не в общий список ошибок, цифры берутся из Метрики
    try:
        result["ywm_periods"], result["ywm_error"] = ywm.report(ind), None
    except Exception as e:
        result["ywm_periods"] = None
        result["ywm_error"] = str(e) if isinstance(e, ywm.YwmError) else f"сбой: {type(e).__name__}"
    blocks = [m.get(n) for m in result["modes"].values() for n, _ in BLOCKS]
    if blocks and all(b is None for b in blocks):
        raise metrika.MetrikaError(result["errors"][0] if result["errors"] else "Метрика не отдала данные")
    _save(result)
    return result


def _save(data: dict) -> None:
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    tmp = CACHE.with_name(f"{CACHE.stem}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(CACHE)


def load_cache() -> dict | None:
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


if __name__ == "__main__":
    # ручной запуск: python3 server/metrika_report.py – обновить кэш и показать итог
    try:
        res = refresh()
        print(f"обновлено {res['fetched_at']}, отставание: {res['lag_days'] or 'нет'}, первая заявка {res['first_lead']}")
        for k, m in res["modes"].items():
            s = (m.get("summary") or {})
            print(f"  {m['label']:18} {m['date1']}…{m['date2']} vs {m['prev1']}…{m['prev2']}: визиты "
                  f"{s.get('now', {}).get('visits')} / {s.get('prev', {}).get('visits')}, заявки {m['leads_db']} / {m['leads_db_prev']}")
        for err in res["errors"]:
            print("  ошибка:", err)
    except metrika.MetrikaError as e:
        print("Метрика:", e)
