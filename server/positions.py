"""Позиции сайта в Яндексе и Google – раздел «Позиции» админки.

Владелец 17.10.2026: матрица «запрос × дата» как в Топвизоре; на каждой
коммерческой странице – главный запрос и основные запросы со спросом; съём раз
в месяц (по задачам решит, нужно ли чаще); своё решение на XMLRiver, без
платных трекеров. Отчёт-обоснование: claude.ai/artifact/Dj3r4R6T68qrwc3GLXGcgw

Как работает:
- запросы – из самих страниц: первая фраза meta keywords страницы – её главный
  запрос, плюс до трёх фраз страницы со спросом в Новосибирске (Wordstat из
  data/xmlriver-demand.json). Запрос закрепляется за первой страницей;
- съём – XMLRiver, Новосибирск, компьютер, топ-30. В том же запросе Яндекса –
  блок нейроответа Алисы: цитирует ли он нас;
- история – SQLite data/positions.db: каждый съём со своей датой.

Запуск: python3 positions.py collect [--limit N] – вручную или таймером на
сервере; кнопка «Снять сейчас» в админке запускает тот же съём в фоне.
Ключ XMLRiver: XMLRIVER_USER/XMLRIVER_KEY в окружении или файле xmlriver.env
рядом с кодом (сервер, права 600) или ~/.config/xmlriver/xmlriver.env.
"""

from __future__ import annotations

import concurrent.futures
import contextlib
import datetime as dt
import fcntl
import http.client
import json
import os
import pathlib
import re
import sqlite3
import ssl
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
DB = pathlib.Path(os.environ.get("POSITIONS_DB", HERE / "data" / "positions.db"))
DEMAND = HERE / "data" / "xmlriver-demand.json"
SITE_ROOT = os.environ.get("SITE_ROOT", "/var/www/ev-sibir")
OUR_DOMAIN = "evolutioncarservice.ru"
DEPTH = 30  # набирается листанием по 10: одним запросом XMLRiver отдаёт только 10 (док. и проверка 17.10.2026)
BATCH = 1  # каждая строка – сразу в базу: обрыв съёма не теряет оплаченное, досъём не платит за него второй раз
# (было 40 – 16.11.2026 за 6 минут до обрыва в базу не легло ни строки; пишем ~5 строк в минуту, это даром)
MAX_DOSYOM = 2  # досъёмов на один съём: контейнер в цикле падений не должен платить без конца
EXTRA_PER_PAGE = 3
WORKERS = 4
TIMEOUT = 75  # Яндекс с блоком Алисы отвечает до минуты
RETRY = 3  # провайдер на отказе сам просит «выполните перезапрос»
ENGINES = ("yandex", "google")
MAX_ERRORS_IN_ROW = 20  # отказы подряд – вероятно, кончился баланс или лимит: стоп, деньги не жжём
LOCK = DB.with_suffix(".lock")
# Метка «съём идёт» на диске. Убирается в конце съёма, в том числе при ошибке;
# остаётся, только если процесс убили (перезапуск контейнера). 16.11.2026
# перезапуск другим чатом оборвал оплаченный съём через 6 минут, в базу не легло
# ни строки, а статус в памяти обнулился – экран молчал. Теперь сервер при старте
# видит метку и доснимает то, чего нет в базе за этот день (resume_after_restart).
MARKER = DB.with_suffix(".running")


def _today_nsk() -> str:
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=7))).date().isoformat()

# коммерческие разделы: (префикс адреса, название раздела)
SECTIONS = [("/service/", "ТО и ремонт"), ("/rusifikaciya/", "Русификация"), ("/signalizacii/", "Сигнализации"),
            ("/marki/", "Главная и марки"), ("/", "Главная и марки")]

try:
    import certifi
    SSL_CTX = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    SSL_CTX = ssl.create_default_context()


class PositionsError(Exception):
    """Понятная ошибка съёма – без ключа внутри."""


def section(route: str) -> str | None:
    if route == "/":
        return "Главная и марки"
    for prefix, name in SECTIONS[:-1]:
        if route.startswith(prefix):
            return name
    return None


def credentials() -> tuple[str, str]:
    """Ключ XMLRiver. Порядок: кабинет, окружение, файл рядом с кодом.

    Кабинет первым с 07.11.2026: владелец вводит ключ в разделе «Настройки», и
    если бы съём его не читал, поле ввода было бы мёртвым – настройка есть, а
    ничего не меняет.
    """
    import site_settings  # внутри функции: site_settings спрашивает нас о статусе
    saved = site_settings.credentials("xmlriver")
    user, key = saved.get("user", ""), saved.get("key", "")
    user = user or os.environ.get("XMLRIVER_USER", "")
    key = key or os.environ.get("XMLRIVER_KEY", "")
    for path in (HERE / "xmlriver.env", pathlib.Path.home() / ".config" / "xmlriver" / "xmlriver.env"):
        if user and key:
            break
        if path.is_file():
            vals = dict(line.strip().partition("=")[::2] for line in path.read_text(encoding="utf-8").splitlines() if "=" in line)
            user = user or vals.get("XMLRIVER_USER", "").strip().strip("'\"")
            key = key or vals.get("XMLRIVER_KEY", "").strip().strip("'\"")
    if not (user and key):
        raise PositionsError("нет ключа XMLRiver")
    return user, key


def keys_present() -> str:
    """Откуда виден ключ XMLRiver: «» – ниоткуда. Для экрана «Настройки»."""
    if os.environ.get("XMLRIVER_USER") and os.environ.get("XMLRIVER_KEY"):
        return "окружение сервера"
    for path in (HERE / "xmlriver.env", pathlib.Path.home() / ".config" / "xmlriver" / "xmlriver.env"):
        if path.is_file():
            vals = dict(line.strip().partition("=")[::2]
                        for line in path.read_text(encoding="utf-8").splitlines() if "=" in line)
            if vals.get("XMLRIVER_USER") and vals.get("XMLRIVER_KEY"):
                return f"файл {path.name}"
    return ""


def _demand() -> dict:
    try:
        phrases = json.loads(DEMAND.read_text(encoding="utf-8")).get("phrases", {})
    except (OSError, ValueError):
        return {}
    out = {}
    for phrase, row in phrases.items():
        d = row.get("demand_nsk") or {}
        if d.get("status") == "measured":
            out[phrase.lower()] = d.get("value") or 0
    return out


def query_list() -> list[dict]:
    """Запросы для съёма: главный каждой коммерческой страницы + до трёх со спросом."""
    import admin
    import page_seo
    demand = _demand()
    pages = []
    for p in admin.scan_pages():
        sec = section(p["route"])
        data = page_seo.read_page(SITE_ROOT, p["route"]) if sec else None
        kws = [k.strip() for k in (data or {}).get("keywords") or [] if k.strip()]
        if kws:
            pages.append((p["route"], sec, kws))
    seen, out = set(), []

    def add(phrase, route, sec, main):
        if phrase.lower() not in seen:
            seen.add(phrase.lower())
            out.append({"query": phrase, "page": route, "section": sec, "main": main, "demand": demand.get(phrase.lower())})
    for route, sec, kws in pages:  # сначала главный запрос каждой страницы – его не заберёт родительская
        add(kws[0], route, sec, True)
    for route, sec, kws in pages:
        extras = sorted(kws[1:], key=lambda k: -demand.get(k.lower(), 0))
        for k in [k for k in extras if demand.get(k.lower(), 0) > 0][:EXTRA_PER_PAGE]:
            add(k, route, sec, False)
    return out


def _fetch(url: str) -> str:
    last = None
    for attempt in range(RETRY + 1):
        try:
            with urllib.request.urlopen(url, timeout=TIMEOUT, context=SSL_CTX) as r:
                text = r.read().decode("utf-8", errors="ignore")
            err = re.search(r'<error code="(\d+)">([^<]*)</error>', text[:600])
            if err:  # отказ приходит с HTTP 200 – это не «нас нет в выдаче»
                raise PositionsError(f"XMLRiver {err.group(1)}: {err.group(2)}")
            return text
        except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException, PositionsError) as e:
            last = e
            time.sleep(3 * (attempt + 1))
    raise PositionsError(str(last)[:120])


def serp(query: str, engine: str, user: str, key: str) -> dict:
    """Позиция нашего сайта в топ-30, наш адрес в выдаче, топ-3 доменов; для
    Яндекса – цитирует ли нас нейроответ Алисы."""
    q = urllib.parse.quote(query)
    if engine == "yandex":  # страницы Яндекса – с 0, нейроответ Алисы – на первой
        base = f"https://xmlriver.com/search_yandex/xml?user={user}&key={key}&query={q}&lr=65&domain=ru&device=desktop"
        pages = [(0, "&ai=1"), (1, ""), (2, "")]
    else:  # страницы Google – с 1
        base = f"https://xmlriver.com/search/xml?user={user}&key={key}&query={q}&loc=Novosibirsk,Novosibirsk+Oblast,Russia&device=desktop"
        pages = [(1, ""), (2, ""), (3, "")]
    result = None
    for page, extra in pages[: (DEPTH + 9) // 10]:
        try:
            part = parse(_fetch(f"{base}&page={page}{extra}"), engine)
        except PositionsError as e:
            if result is None:
                return {"error": str(e).replace(key, "***").replace(user, "***")}
            break  # первая страница есть – отдаём, что успели
        if result is None:
            result = part
        else:
            if part["position"] and not result["position"]:
                result["position"] = result["depth"] + part["position"]
                result["url"] = part["url"]
            result["depth"] += part["depth"]
        if result["position"] or part["depth"] < 8:  # нашли себя или выдача кончилась – дальше не платим
            break
    return result


def _host(url: str) -> str:
    return (urllib.parse.urlparse(url.strip()).hostname or "").lower().removeprefix("www.")


def _ours(url: str) -> bool:
    h = _host(url)
    return h == OUR_DOMAIN or h.endswith("." + OUR_DOMAIN)


def parse(raw: str, engine: str) -> dict:
    """Разбор ответа XMLRiver: органика без блока нейроответа, наш сайт – по
    адресу хоста (не подстрокой), цитирование Алисой – по ссылкам блока <ai>."""
    ai = re.search(r"<ai>(.*?)</ai>", raw, re.S)
    ai_urls = re.findall(r"https?://[^\s<\"']+", ai.group(1)) if ai else []
    cited = any(_ours(u) for u in ai_urls)
    organic = re.sub(r"<ai>.*?</ai>", "", raw, flags=re.S)
    urls = re.findall(r"<doc>.*?<url>([^<]+)</url>", organic, re.S)
    pos = next((i for i, u in enumerate(urls, 1) if _ours(u)), None)
    return {"position": pos, "url": urls[pos - 1].strip() if pos else None, "depth": len(urls),
            "ai_cited": cited if engine == "yandex" else None, "top3": [_host(u) for u in urls[:3]]}


def _db() -> sqlite3.Connection:
    DB.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB, timeout=30)
    conn.execute("""CREATE TABLE IF NOT EXISTS results (
        id INTEGER PRIMARY KEY AUTOINCREMENT, run_date TEXT NOT NULL, engine TEXT NOT NULL,
        query TEXT NOT NULL, page TEXT NOT NULL, section TEXT, main INTEGER, demand INTEGER,
        position INTEGER, found_url TEXT, depth INTEGER, ai_cited INTEGER, top3 TEXT, error TEXT)""")
    conn.execute("CREATE INDEX IF NOT EXISTS results_run ON results(run_date, engine)")
    return conn


_lock = threading.Lock()
STATE = {"running": False, "done": 0, "total": 0, "started": None, "error": None}


def collect(limit: int | None = None, resume: bool = False, run_date: str | None = None,
            popytka: int = 0) -> dict:
    """Один съём: все запросы × оба поисковика. Дата съёма – по Новосибирску;
    повторный съём в тот же день заменяет записи этого дня.

    resume=True – досъём после обрыва: пары «запрос × поисковик», уже снятые
    сегодня без ошибки, не запрашиваются второй раз (не платим дважды).
    run_date – дата съёма из метки: досъём после полуночи остаётся досъёмом
    прошлого дня, а не полным платным съёмом нового. popytka – номер досъёма."""
    if not _lock.acquire(blocking=False):
        raise PositionsError("съём уже идёт")
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    lock_file = open(LOCK, "w")
    try:  # между процессами: кнопка в админке и таймер не снимают одновременно
        fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        lock_file.close()
        _lock.release()
        STATE["error"] = "съём уже идёт в другом процессе (таймер или ручной запуск)"
        raise PositionsError(STATE["error"]) from None
    try:
        user, key = credentials()
        queries = query_list()[:limit] if limit else query_list()
        run_date = run_date or _today_nsk()
        jobs = [(q, e) for q in queries for e in ENGINES]
        total = len(jobs)
        conn = _db()
        if resume:
            snyato = set(conn.execute("SELECT engine, query FROM results WHERE run_date = ? AND error IS NULL",
                                      (run_date,)))
            jobs = [(q, e) for q, e in jobs if (e, q["query"]) not in snyato]
        started = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        STATE.update(running=True, done=total - len(jobs), total=total, error=None, started=started)
        MARKER.write_text(json.dumps({"run_date": run_date, "started": started, "limit": limit,
                                     "popytka": popytka}), encoding="utf-8")
        rows, in_row, written = [], 0, 0
        stop = threading.Event()

        def flush():
            nonlocal written
            batch = rows[written:]
            if not batch:
                return
            with conn:  # повторный съём в тот же день заменяет только эти запросы
                conn.executemany("DELETE FROM results WHERE run_date = ? AND engine = ? AND query = ?",
                                 [(r[0], r[1], r[2]) for r in batch])
                conn.executemany("INSERT INTO results (run_date, engine, query, page, section, main, demand, position, "
                                 "found_url, depth, ai_cited, top3, error) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", batch)
            written = len(rows)

        def one(job):
            return {"error": "съём остановлен"} if stop.is_set() else serp(job[0]["query"], job[1], user, key)
        with concurrent.futures.ThreadPoolExecutor(WORKERS) as pool:
            for (q, engine), res in zip(jobs, pool.map(one, jobs)):
                rows.append((run_date, engine, q["query"], q["page"], q["section"], int(q["main"]), q["demand"],
                             res.get("position"), res.get("url"), res.get("depth"),
                             None if res.get("ai_cited") is None else int(res["ai_cited"]),
                             json.dumps(res.get("top3") or [], ensure_ascii=False), res.get("error")))
                STATE["done"] += 1
                in_row = in_row + 1 if res.get("error") else 0
                if in_row >= MAX_ERRORS_IN_ROW:
                    stop.set()
                if len(rows) - written >= BATCH:
                    flush()
        if stop.is_set():  # серия отказов: успешные строки сохраняем, отказы не пишем
            rows[written:] = [r for r in rows[written:] if not r[-1]]
            flush()
            conn.close()
            raise PositionsError(f"{MAX_ERRORS_IN_ROW} отказов XMLRiver подряд – проверьте баланс и лимиты; снятое сохранено")
        flush()
        conn.close()
        errors = sum(1 for r in rows if r[-1])
        return {"run_date": run_date, "queries": len(queries), "requests": len(rows), "errors": errors}
    except Exception as e:
        STATE["error"] = str(e)[:200]
        raise
    finally:
        STATE["running"] = False
        MARKER.unlink(missing_ok=True)  # дошли сюда – процесс жив, досъём не нужен
        fcntl.flock(lock_file, fcntl.LOCK_UN)
        lock_file.close()
        _lock.release()


# Цена одного обращения к XMLRiver, рублей. Снято 07.11.2026 из рабочей сметы
# SEO-админки TEYES (~/Documents/teyes-seo-admin, migrate_legacy.py:36). Цена
# внешняя и может измениться молча, поэтому рядом стоит дата: если расчёт в
# кабинете разойдётся с балансом XMLRiver, сверить и поправить здесь.
PRICE_PER_REQUEST_RUB = 0.025
PRICE_CHECKED = "07.11.2026"


def estimate() -> dict:
    """Смета одного съёма: сколько запросов, обращений и рублей.

    Считается на сервере и заново при каждом открытии раздела – чтобы в окне
    подтверждения стояло настоящее число, а не записанное когда-то в коде.
    """
    try:
        count = len(query_list())
    except Exception:
        count = 0
    requests = count * len(ENGINES)
    return {"queries": count, "engines": len(ENGINES), "requests": requests,
            "rub": round(requests * PRICE_PER_REQUEST_RUB, 2),
            "per_request": PRICE_PER_REQUEST_RUB, "checked": PRICE_CHECKED}


def start_paid(form: dict) -> tuple[bool, str]:
    """Запуск платного съёма по кнопке. Возвращает (пошёл ли, что сказать).

    Три отказа, и все три проверяются здесь, на сервере. Галочка в окне ничего
    не защищает: кто угодно может отправить форму мимо окна, поэтому согласие и
    число обращений из сметы сервер требует и сверяет сам.
    """
    if not keys_present() and not credentials_quiet():
        return False, "XMLRiver не привязан – съём не запускался. Привязать можно в настройках."
    if (form.get("confirm") or "") != "да":
        return False, "Съём не запускался: не было подтверждения."
    want = (form.get("requests") or "").strip()
    now = estimate()
    if not want.isdigit() or abs(int(want) - now["requests"]) > max(20, now["requests"] // 10):
        return False, (f"Смета изменилась: в окне было {want or 'неизвестно'} обращений, "
                       f"сейчас {now['requests']}. Откройте раздел заново и подтвердите ещё раз.")
    if not collect_in_background():
        return False, "Съём уже идёт – дождитесь конца."
    return True, (f"Съём запущен: {now['queries']} запросов, {now['requests']} обращений, "
                  f"примерно {now['rub']:.2f} ₽.")


def credentials_quiet() -> bool:
    """Есть ли ключ XMLRiver, не поднимая ошибку. Для проверок перед съёмом."""
    try:
        credentials()
        return True
    except PositionsError:
        return False


def status() -> dict:
    """Ход съёма для экрана: идёт ли, сколько сделано, была ли ошибка.

    Нужен, чтобы кнопка «Обновить» показывала «Идёт съём» и не давала нажать
    второй раз. Владелец 08.11.2026: «ссылка обновить должна менять статус на
    "Идёт работа" и не активной быть». До этого экран о ходе работы не знал
    вовсе: человек нажимал кнопку и не понимал, случилось ли что-нибудь.
    """
    done, total = STATE["done"], STATE["total"]
    return {
        "running": bool(STATE["running"]),
        "done": done,
        "total": total,
        "percent": round(done / total * 100) if total else 0,
        # started уже строка ISO (пишет collect); .isoformat() у строки ронял
        # страницу «Позиции» в 502 на всё время съёма (16.11.2026)
        "started": STATE["started"],
        "error": STATE["error"],
    }


def collect_in_background(resume: bool = False, limit: int | None = None, run_date: str | None = None,
                          popytka: int = 0) -> bool:
    """Для кнопки «Снять сейчас»: False, если съём уже идёт."""
    if STATE["running"]:
        return False
    threading.Thread(target=lambda: _safe_collect(resume, limit, run_date, popytka), daemon=True).start()
    return True


def _safe_collect(resume: bool = False, limit: int | None = None, run_date: str | None = None,
                  popytka: int = 0) -> None:
    try:
        collect(limit, resume=resume, run_date=run_date, popytka=popytka)
    except Exception:  # причина уже в STATE["error"], страница её покажет
        pass


def resume_after_restart() -> str:
    """При старте сервера: если прошлый съём убили на полпути – доснять его.

    Только в тот же день по Новосибирску: съём вчерашнего дня владелец уже не
    ждёт, а новый день – новый платный съём, на него нужно его согласие.
    Возвращает строку для лога сервера."""
    try:
        meta = json.loads(MARKER.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return ""
    except (OSError, ValueError):
        meta = None
    if not isinstance(meta, dict) or not isinstance(meta.get("run_date"), str):
        MARKER.unlink(missing_ok=True)
        return "позиции: метка съёма битая – убрана, досъёма нет"
    popytka = (meta.get("popytka") if isinstance(meta.get("popytka"), int) else 0) + 1
    if popytka > MAX_DOSYOM:
        MARKER.unlink(missing_ok=True)
        return (f"позиции: съём {meta['run_date']} обрывался {popytka} раз подряд – досъём остановлен, "
                "нужен ручной запуск после починки")
    if meta.get("run_date") != _today_nsk():
        MARKER.unlink(missing_ok=True)
        return f"позиции: оборванный съём от {meta.get('run_date')} – не сегодняшний, досъёма нет"
    collect_in_background(resume=True, limit=meta.get("limit"), run_date=meta["run_date"], popytka=popytka)
    return f"позиции: съём {meta.get('run_date')} оборван перезапуском – доснимаю недостающее"


def history(engine: str, runs: int = 12) -> dict:
    """Последние съёмы по поисковику: даты (новые первыми) и строки по запросам."""
    if not DB.is_file():
        return {"dates": [], "rows": []}
    with contextlib.closing(sqlite3.connect(DB)) as conn:
        dates = [r[0] for r in conn.execute("SELECT DISTINCT run_date FROM results WHERE engine = ? "
                                            "ORDER BY run_date DESC LIMIT ?", (engine, runs))]
        if not dates:
            return {"dates": [], "rows": []}
        marks = ",".join("?" * len(dates))
        data = conn.execute(f"SELECT run_date, query, page, section, main, demand, position, found_url, ai_cited, top3, error "
                            f"FROM results WHERE engine = ? AND run_date IN ({marks})", (engine, *dates)).fetchall()
    rows: dict = {}
    latest = dates[0]
    for run_date, query, page, sec, main, demand, pos, url, ai, top3, err in data:
        r = rows.setdefault(query, {"query": query, "page": page, "section": sec, "main": bool(main),
                                    "demand": demand, "cells": {}})
        if run_date == latest:  # страница и частота – по последнему съёму
            r.update(page=page, section=sec, main=bool(main), demand=demand)
        r["cells"][run_date] = {"position": pos, "url": url, "ai": ai, "top3": json.loads(top3 or "[]"), "error": err}
    return {"dates": dates, "rows": list(rows.values())}


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "collect":
        lim = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else None
        sys.path.insert(0, str(HERE))
        try:
            print(collect(lim))
        except PositionsError as e:
            print("позиции:", e)
            sys.exit(1)  # таймер увидит сбой
    elif len(sys.argv) > 1 and sys.argv[1] == "selftest":
        sample = ("<ai><item><content>x</content><sources>https://evolutioncarservice.ru/service/zeekr/</sources></item></ai>"
                  "<doc><url>https://2gis.ru/x</url></doc><doc><url>https://evil.ru/?evolutioncarservice.ru</url></doc>"
                  "<doc><url>https://www.evolutioncarservice.ru/service/byd/</url></doc>")
        r = parse(sample, "yandex")
        assert r["position"] == 3 and r["url"].endswith("/service/byd/") and r["ai_cited"] is True, r
        assert r["top3"] == ["2gis.ru", "evil.ru", "evolutioncarservice.ru"], r
        assert parse("<doc><url>https://a.ru/</url></doc>", "google") == {"position": None, "url": None, "depth": 1,
                                                                            "ai_cited": None, "top3": ["a.ru"]}
        print("самопроверка разбора: ок")
    elif len(sys.argv) > 1 and sys.argv[1] == "queries":
        sys.path.insert(0, str(HERE))
        qs = query_list()
        print(len(qs), "запросов, главных", sum(q["main"] for q in qs))
        for q in qs[:15]:
            print(" ", q)
    else:
        print("python3 positions.py collect [--limit N] | queries")
