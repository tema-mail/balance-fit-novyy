"""Яндекс Вебмастер для блока «Поиск в Яндексе»: клики, показы, CTR и позиции
запросов – то, что у Google даёт Search Console (владелец 14.10.2026: «сделать
поиск в Яндексе точно так же, как поиск в Google»).

Токен – тот же OAuth, что у Метрики (права webmaster:hostinfo), metrika.token().
Запросы – те же, что в scripts/collect_tochka_a.py (работали 10.10.2026):
/v4/user, /hosts, search-queries/all/history, search-queries/popular.

API с 11.10.2026 лежал, 07.11.2026 проверено – отвечает, разбор ответов верный.
Тогда же нашлись две причины, по которым блок был пустым:

1. Данные Яндекс приписывает ГЛАВНОМУ зеркалу, а у этого сайта главное до сих
   пор http (хотя сам сайт на https). Код брал https-зеркало и получал нули:
   13 показов лежали у http. Теперь зеркало выбирается по наличию данных.
2. Популярные запросы Вебмастер отдаёт только до 06.10.2026 – он обрезает
   date_to на эту дату при любом запросе. 06.10 – последний день перед аварией
   дата-центров Яндекса; после неё запросы не досчитаны. Поэтому берём тот
   период, который API реально отдал, и показываем его даты, а не выдуманные.
"""

from __future__ import annotations
import site_config

import datetime as dt
import json
import urllib.error
import urllib.parse
import urllib.request

import metrika

API = "https://api.webmaster.yandex.net/v4"
SITE = site_config.DOMAIN
PROBE_TIMEOUT = 10
TIMEOUT = 30
LAG_DAYS = 3  # Вебмастер, как и Google, досчитывает последние дни с задержкой
TOP_QUERIES = 20


class YwmError(Exception):
    """Ошибка Вебмастера с понятным текстом – без токена внутри."""


def _get(path: str, timeout: int = TIMEOUT) -> dict:
    tok = metrika.token()
    if not tok:
        raise YwmError("нет токена Яндекса")
    req = urllib.request.Request(API + path, headers={"Authorization": f"OAuth {tok}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        msg = "нет прав на Вебмастер у токена" if e.code in (401, 403) else e.reason
        raise YwmError(f"Вебмастер ответил {e.code}: {msg}") from None
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        raise YwmError("API Вебмастера не отвечает") from None


def _host(uid: int) -> str:
    """Зеркало, у которого ЕСТЬ данные, а не просто https.

    Яндекс приписывает показы главному зеркалу. У этого сайта главным до сих пор
    считается http, поэтому выбор «сначала https» 07.11.2026 давал нули при 13
    показах на http. Проверяем каждое своё зеркало за последний месяц и берём
    то, где показов больше; при равенстве – https, оно правильное по смыслу.
    """
    hosts = [h.get("host_id", "") for h in _get(f"/user/{uid}/hosts").get("hosts", [])]
    # точно наш сайт: «https:<домен>:443», не www-зеркало и не поддомен
    ours = [h for h in hosts if h.split(":")[1:2] == [SITE]]
    if not ours:
        raise YwmError(f"сайта {SITE} нет в Вебмастере этого аккаунта")
    if len(ours) == 1:
        return ours[0]

    d2 = dt.date.today() - dt.timedelta(days=LAG_DAYS)
    d1 = d2 - dt.timedelta(days=30)
    best, best_shows = None, -1
    for h in ours:
        try:
            shows = _shows(f"/user/{uid}/hosts/{urllib.parse.quote(h, safe='')}",
                           d1.isoformat(), d2.isoformat())[0]
        except YwmError:
            continue
        # https при равном числе показов важнее: это зеркало, которое мы хотим видеть главным
        if shows > best_shows or (shows == best_shows and h.startswith("https")):
            best, best_shows = h, shows
    if best is None:
        raise YwmError("ни одно зеркало сайта не отдало данных")
    return best


def _shows(base: str, d1: str, d2: str) -> tuple[int, int]:
    """Показы и клики за период: (показы, клики)."""
    hist = _get(f"{base}/search-queries/all/history?query_indicator=TOTAL_SHOWS"
                f"&query_indicator=TOTAL_CLICKS&device_type_indicator=ALL&{_range(d1, d2)}"
                ).get("indicators", {})
    shows = sum(p.get("value") or 0 for p in hist.get("TOTAL_SHOWS", []))
    clicks = sum(p.get("value") or 0 for p in hist.get("TOTAL_CLICKS", []))
    return int(shows), int(clicks)


def _range(d1: str, d2: str) -> str:
    return f"date_from={d1}T00:00:00%2B07:00&date_to={d2}T23:59:59%2B07:00"


def _period(base: str, d1: str, d2: str) -> dict:
    rng = _range(d1, d2)
    shows, clicks = _shows(base, d1, d2)
    pop = _get(f"{base}/search-queries/popular?order_by=TOTAL_SHOWS&query_indicator=TOTAL_SHOWS"
               f"&query_indicator=TOTAL_CLICKS&query_indicator=AVG_SHOW_POSITION&limit=500&{rng}")
    queries = []
    for q in pop.get("queries", []):
        ind = q.get("indicators") or {}
        s, c = ind.get("TOTAL_SHOWS") or 0, ind.get("TOTAL_CLICKS") or 0
        queries.append({"query": q.get("query_text") or "", "clicks": c, "impressions": s,
                        "ctr": c / s * 100 if s else 0, "position": ind.get("AVG_SHOW_POSITION")})
    weighted = [(q["position"], q["impressions"]) for q in queries if q["position"] and q["impressions"]]
    position = sum(p * w for p, w in weighted) / sum(w for _, w in weighted) if weighted else None
    top = sorted(queries, key=lambda q: (-q["clicks"], -q["impressions"]))[:TOP_QUERIES]
    # Вебмастер может отдать запросы не за тот период, который спросили: он
    # обрезает date_to по последнему досчитанному дню (на 07.11.2026 это 06.10).
    # Отдаём фактические даты – пусть кабинет показывает их, а не запрошенные.
    q_dates = {"date1": pop.get("date_from") or d1, "date2": pop.get("date_to") or d2}
    # Если конец оказался раньше начала – Вебмастер обрезал период целиком, то
    # есть за эти дни запросов у него просто нет. Перевёрнутый диапазон в
    # кабинете выглядел бы бессмыслицей, поэтому отдаём пустоту честно.
    if q_dates["date2"] < q_dates["date1"]:
        q_dates, top = None, []
    return {"now": {"clicks": clicks, "impressions": shows, "ctr": clicks / shows * 100 if shows else 0,
                    "position": position}, "queries": top, "queries_dates": q_dates,
            "host": base.rsplit("/", 1)[-1]}


def report(ranges: dict) -> dict:
    """По каждому периоду: итоги и топ запросов. Сначала короткая проверка доступности."""
    uid = _get("/user", timeout=PROBE_TIMEOUT).get("user_id")
    if not uid:
        raise YwmError("Вебмастер не вернул пользователя")
    base = f"/user/{uid}/hosts/{urllib.parse.quote(_host(uid), safe='')}"
    limit = dt.date.today() - dt.timedelta(days=LAG_DAYS)
    out = {}
    for key, p in ranges.items():
        over = (dt.date.fromisoformat(p["date2"]) - limit).days
        d1, d2 = (dt.date.fromisoformat(p[k]) - dt.timedelta(days=max(0, over)) for k in ("date1", "date2"))
        out[key] = dict(_period(base, d1.isoformat(), d2.isoformat()), dates={"date1": d1.isoformat(), "date2": d2.isoformat()})
    return out


if __name__ == "__main__":
    end = dt.date.today() - dt.timedelta(days=1)
    try:
        r = report({"month": {"date1": str(end - dt.timedelta(days=29)), "date2": str(end)}})["month"]
        print(r["dates"], r["now"])
        for q in r["queries"][:10]:
            print(f"  {q['query']}: клики {q['clicks']}, показы {q['impressions']}, позиция {q['position']}")
    except YwmError as e:
        print("Вебмастер:", e)
