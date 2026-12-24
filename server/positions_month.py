"""Данные раздела «Позиции» в версии TEYES Sibir (владелец 18.10.2026: «самая правильная – как в TEYES Сибирь…
все регионы и Новосибирск… по нейросетям всё то же самое; платное – только с моего разрешения»).

- Месяцы (month_queries в positions.db, схема TEYES): все запросы с показами за месяц по поисковику и региону.
  Яндекс – «Статистика запросов» Вебмастера из кабинета владельца в Chrome (API Вебмастера не отвечает с 11.10),
  Google – Search Console (бесплатно, gsc-month). Регионы – коды Яндекса: 0 «Все», 65 «Новосибирск».
- Новосибирск – снимок выдачи XMLRiver из results (positions.py): последний съём и прошлый не ближе MONTH_GAP.

CLI (на сервере, рядом с positions.db):
  python3 positions_month.py gsc-month 2026-09-17:2026-10-16 [...]   – Google «Все» за периоды (бесплатно)
  python3 positions_month.py import FILE.json                          – месяц из Вебмастера:
      {"engine": "yandex", "region": 0|65, "date_from": "ГГГГ-ММ-ДД", "date_to": "…", "rows": [[запрос, место, показы, клики], …]}
"""

from __future__ import annotations

import datetime as dt
import json
import math
import re
import sys
import urllib.parse

import gsc
import positions

REGION_NAMES = {0: "Все", 65: "Новосибирск"}  # порядок переключателя, «Все» первым (как TEYES 18.10)
ENGINES = ("yandex", "google")
MONTH_GAP = dt.timedelta(days=28)  # «Было» у снимка XMLRiver – замер не ближе месяца назад
MAX_MONTH_ROWS = 5000
DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# Брендовые – EV Service / Evolution Car Service в любом написании, адрес техцентра (Сухарная, 35) и телефон
BRAND = re.compile(
    r"\b(?:ev[\s-]?(?:service|сервис)|ev\s*car\s*service|evolution\s*car|evolutioncarservice|(?:by|компания|ооо)\s+evolution"
    r"|evolution\s+(?:авто|автомоб)|доставка из китая evolution|(?:официальный\s+)?сервис\s+evo\b|evo\s+(?:сервис|service)"
    r"|эволюшн|эволюшен|эволюция\s*кар|эвол[юу]т\w*\s+автосервис|эво\s*сервис|ев\s*сервис|ив\s*сервис"
    r"|автотехцентр\s+сухарн\w*|сухарн\w*\s*,?\s*35)"
    # Наши телефоны: 995 437-92-66 (с 30.10.2026), прежние 993 953-37-28 и 993 952-18-26 –
    # старые ещё долго живут в чужих каталогах и в ответах нейросетей, поэтому ловим все три.
    r"|(?<!\d)(?:[78]\D{0,2})?(?:\(?99[35]\)?\D{0,2})?(?:952\D?18\D?26|953\D?37\D?28|437\D?92\D?66)(?!\d)", re.I)
# Направления – как разделы сайта (positions.SECTIONS), по словам запроса
DIRECTIONS = [
    ("Русификация", re.compile(r"русиф|перевод|руссиф|прошивк|русский язык", re.I)),
    ("Сигнализации", re.compile(r"сигнализ|автозапуск|starline|старлайн|pandora|пандора|охран", re.I)),
    ("ТО и ремонт", re.compile(r"\bто\b|ремонт|сервис|обслуж|диагност|замен|масл|тормоз|подвеск|batter|батаре|"
                               r"электромоб|гибрид|техцентр|автосервис", re.I)),
]
MONTH_SCHEMA = """CREATE TABLE IF NOT EXISTS month_queries (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  engine TEXT NOT NULL CHECK (engine IN ('yandex', 'google')),
  region INTEGER NOT NULL,
  date_from TEXT NOT NULL,
  date_to TEXT NOT NULL,
  collected_at TEXT NOT NULL,
  data TEXT NOT NULL,
  UNIQUE (engine, region, date_from, date_to)
)"""


def is_brand(query: str) -> bool:
    return bool(BRAND.search(query))


def direction(query: str) -> str:
    return next((name for name, rx in DIRECTIONS if rx.search(query)), "Прочее")


def _conn():
    conn = positions._db()
    conn.execute(MONTH_SCHEMA)
    return conn


def wm_month(conn, engine: str, region: int) -> dict | None:
    """Последний месяц поисковика по региону и прошлый (закончился до начала текущего) – для сравнения."""
    months = conn.execute("SELECT date_from, date_to, collected_at, data FROM month_queries WHERE engine = ? AND region = ? "
                          "ORDER BY date_to DESC", (engine, region)).fetchall()
    if not months:
        return None
    cur = months[0]
    prev = next((m for m in months[1:] if m[1] < cur[0]), None)
    before = {r[0]: r for r in json.loads(prev[3])} if prev else {}
    rows = []
    for q, p, shows, clicks in json.loads(cur[3]):
        b = before.get(q)
        rows.append({"query": q, "position": p, "impressions": shows, "clicks": clicks,
                     "prev_position": b[1] if b else None, "prev_impressions": b[2] if b else None,
                     "prev_clicks": b[3] if b else None, "direction": direction(q), "brand": is_brand(q)})
    now = {r["query"] for r in rows}
    gone = [{"query": q, "position": p, "impressions": s, "clicks": c, "brand": is_brand(q)}
            for q, p, s, c in before.values() if q not in now]
    period = lambda m: {"date_from": m[0], "date_to": m[1], "collected_at": m[2]}
    return {"engine": engine, "region": region, "name": REGION_NAMES.get(region, f"регион {region}"), **period(cur),
            "prev": period(prev) if prev else None, "rows": rows, "gone": gone}


def months() -> list[dict]:
    """Месячные замеры регионов из REGION_NAMES: по одному на поисковик и регион, в порядке REGION_NAMES."""
    order = list(REGION_NAMES)
    with _conn() as conn:
        pairs = [p for p in conn.execute("SELECT DISTINCT engine, region FROM month_queries") if p[1] in REGION_NAMES]
        pairs.sort(key=lambda p: (order.index(p[1]), p[0]))
        return [wm_month(conn, e, r) for e, r in pairs]


def save_month(body: dict) -> int:
    """Проверить и записать месячный замер; тот же поисковик, регион и период заменяется."""
    eng, region, d1, d2, rows = (body.get("engine", "yandex"), body.get("region"), body.get("date_from"),
                                 body.get("date_to"), body.get("rows"))
    if not (eng in ENGINES and type(region) is int and region >= 0 and isinstance(d1, str) and isinstance(d2, str)
            and DAY.match(d1) and DAY.match(d2) and d1 < d2 and isinstance(rows, list) and 0 < len(rows) <= MAX_MONTH_ROWS):
        raise ValueError("замер не прошёл проверку: поисковик, регион, даты ГГГГ-ММ-ДД, 1–5000 строк")
    clean = []
    for r in rows:
        if not (isinstance(r, list) and len(r) == 4 and isinstance(r[0], str) and 0 < len(r[0]) <= 300
                and type(r[1]) in (int, float) and math.isfinite(r[1]) and r[1] > 0
                and all(type(x) is int and x >= 0 for x in r[2:])):
            raise ValueError(f"строка не прошла проверку: {str(r)[:80]}")
        clean.append([r[0].strip(), float(r[1]), r[2], r[3]])
    with _conn() as conn:
        conn.execute("INSERT OR REPLACE INTO month_queries (engine, region, date_from, date_to, collected_at, data) "
                     "VALUES (?,?,?,?,?,?)", (eng, region, d1, d2, dt.datetime.now().isoformat(timespec="seconds"),
                                              json.dumps(clean, ensure_ascii=False)))
    return len(clean)


def gsc_month(d1: str, d2: str) -> list[list]:
    """Все запросы Google с показами за период, без фильтра по стране (регион 0 «Все»)."""
    tok, rows, start = gsc.token(), [], 0
    url = f"https://www.googleapis.com/webmasters/v3/sites/{urllib.parse.quote(gsc.SITE, safe='')}/searchAnalytics/query"
    while start < MAX_MONTH_ROWS:
        body = {"startDate": d1, "endDate": d2, "dimensions": ["query"], "rowLimit": 1000, "startRow": start, "dataState": "all"}
        page = gsc._post(url, json.dumps(body).encode(), {"Authorization": f"Bearer {tok}",
                                                         "Content-Type": "application/json"}).get("rows", [])
        rows += [[r["keys"][0].strip(), round(float(r["position"]), 2), int(r["impressions"]), int(r["clicks"])] for r in page]
        start += len(page)
        if len(page) < 1000:
            break
    return rows


def nsk() -> dict:
    """Снимок XMLRiver по Новосибирску из results: последний съём по запросу и прошлый не ближе MONTH_GAP."""
    with positions._db() as conn:
        data = conn.execute("SELECT run_date, engine, query, section, demand, position, found_url, depth, error "
                            "FROM results ORDER BY run_date DESC").fetchall()
    by: dict = {}
    for run, eng, q, sec, demand, pos, url, depth, err in data:
        by.setdefault((q, eng), []).append({"at": run, "position": pos, "url": url, "depth": depth, "error": err,
                                            "demand": demand, "section": sec})
    rows: dict = {}
    dates = []
    for (q, eng), runs in by.items():
        ok = [r for r in runs if not r["error"]]
        if not ok:
            continue
        cur = ok[0]
        cur_at = dt.date.fromisoformat(cur["at"])
        prev = next((r for r in ok[1:] if dt.date.fromisoformat(r["at"]) <= cur_at - MONTH_GAP), None)
        row = rows.setdefault(q, {"query": q, "demand": cur["demand"], "direction": cur["section"] or direction(q),
                                  "yandex": None, "google": None})
        row[eng] = {"position": cur["position"], "depth": cur["depth"], "url": cur["url"], "at": cur["at"],
                    "prev": prev["position"] if prev else None, "had_prev": prev is not None}
        dates.append(cur["at"])
    out = sorted(rows.values(), key=lambda r: -(r["demand"] or 0))
    return {"rows": out, "measured_from": min(dates) if dates else None, "measured_to": max(dates) if dates else None}


def main(argv: list[str]) -> None:
    if len(argv) >= 2 and argv[0] == "gsc-month":
        for p in argv[1:]:
            d1, _, d2 = p.partition(":")
            rows = gsc_month(d1, d2)
            print(f"Google {d1} – {d2}: {len(rows)} запросов, {sum(r[2] for r in rows)} показов, {sum(r[3] for r in rows)} кликов")
            if rows:
                save_month({"engine": "google", "region": 0, "date_from": d1, "date_to": d2, "rows": rows})
    elif len(argv) == 2 and argv[0] == "import":
        body = json.loads(open(argv[1], encoding="utf-8").read())
        print("записано строк:", save_month(body))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
