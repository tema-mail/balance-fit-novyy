"""Google Search Console для раздела «Метрика и каналы»: клики, показы, CTR,
позиция и запросы – то, чего Метрика не видит (выдача до перехода на сайт).

Доступ – сервисный аккаунт teyes-seo-admin@… с правами на ресурс сайта
(site_config.GSC_SITE). Ключ – JSON сервисного
аккаунта: переменная GSC_SA, gsc-sa.json рядом с кодом (на сервере, права 600)
или ~/.config/gsc/teyes-sa.json. В git не попадает.

Подпись JWT – модулем rsa_sign (чистый Python). Раньше звали openssl, но в
образе python:3.12-alpine его нет, и 07.11.2026 кабинет показывал «не удалось
подписать запрос к Google (openssl)» – данные Google не приходили вовсе.
"""

from __future__ import annotations
import site_config

import base64
import datetime as dt
import json
import os
import pathlib
import time
import ssl
import urllib.error
import urllib.parse
import urllib.request

import rsa_sign  # подпись RS256 без openssl и сторонних пакетов

HERE = pathlib.Path(__file__).resolve().parent
SITE = site_config.GSC_SITE
SCOPE = "https://www.googleapis.com/auth/webmasters.readonly"
TIMEOUT = 30

# На маке у python.org-сборки нет системных корневых сертификатов, и запрос к
# Google падает как URLError – со стороны это читается как «доступа нет».
# Берём связку из certifi, как scripts/deploy.py; на сервере certifi может не
# быть, там хватает системной. Проверено 25.10.2026: без этого gsc.token()
# на маке отдаёт CERTIFICATE_VERIFY_FAILED.
try:
    import certifi

    CTX = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    CTX = ssl.create_default_context()
TOP_QUERIES = 20
LAG_DAYS = 3  # Google отдаёт полные данные с задержкой в 2–3 дня


class GscError(Exception):
    """Ошибка Search Console с понятным текстом – без ключа и токена внутри."""


def _sa_path() -> pathlib.Path | None:
    for p in (os.environ.get("GSC_SA", ""), HERE / "gsc-sa.json", pathlib.Path.home() / ".config" / "gsc" / "teyes-sa.json"):
        if p and pathlib.Path(p).is_file():
            return pathlib.Path(p)
    return None


def _post(url: str, data: bytes, headers: dict) -> dict:
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT, context=CTX) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read().decode("utf-8")).get("error", {})
            msg = msg.get("message", "") if isinstance(msg, dict) else str(msg)
        except Exception:
            msg = ""
        if e.code == 403:
            msg = "у сервисного аккаунта нет доступа к сайту в Search Console"
        raise GscError(f"Search Console ответил {e.code}: {msg or e.reason}") from None
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        raise GscError(f"Search Console не отвечает: {type(e).__name__}") from None


def token() -> str:
    path = _sa_path()
    if not path:
        raise GscError("Нет ключа сервисного аккаунта Search Console.")
    try:
        sa = json.loads(path.read_text(encoding="utf-8"))
        email, key = sa["client_email"], sa["private_key"]
    except (OSError, ValueError, KeyError, TypeError):
        raise GscError("ключ сервисного аккаунта Search Console не читается") from None
    b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=")
    now = int(time.time())
    msg = b64(b'{"alg":"RS256","typ":"JWT"}') + b"." + b64(json.dumps({
        "iss": email, "scope": SCOPE, "aud": "https://oauth2.googleapis.com/token",
        "iat": now, "exp": now + 3600}).encode())
    # Подпись считаем сами, на стандартном Python. Раньше звали openssl, но в
    # образе python:3.12-alpine его нет, и Search Console молча отваливался с
    # «не удалось подписать запрос» (07.11.2026). Ставить пакет в контейнер
    # бесполезно: при пересоздании он пропадёт, и ошибка вернётся.
    try:
        sig = rsa_sign.sign_rs256(msg, key)
    except rsa_sign.SignError as e:
        raise GscError(f"ключ Search Console не подходит для подписи: {e}") from None
    data = urllib.parse.urlencode({"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                                   "assertion": (msg + b"." + b64(sig)).decode()}).encode()
    tok = _post("https://oauth2.googleapis.com/token", data, {}).get("access_token")
    if not tok:
        raise GscError("Google не выдал токен сервисному аккаунту")
    return tok


def query(tok: str, date1: str, date2: str, dimensions: list[str] | None = None, limit: int = 1000) -> list[dict]:
    body = {"startDate": date1, "endDate": date2, "rowLimit": limit, "dataState": "all"}
    if dimensions:
        body["dimensions"] = dimensions
    url = f"https://www.googleapis.com/webmasters/v3/sites/{urllib.parse.quote(SITE, safe='')}/searchAnalytics/query"
    res = _post(url, json.dumps(body).encode(), {"Authorization": f"Bearer {tok}", "Content-Type": "application/json"})
    return res.get("rows", [])


def _totals(rows: list[dict]) -> dict:
    r = rows[0] if rows else {}
    return {"clicks": r.get("clicks", 0), "impressions": r.get("impressions", 0),
            "ctr": r.get("ctr", 0) * 100, "position": r.get("position")}


def _shift(p: dict, today: dt.date) -> dict:
    """Последние 2–3 дня у Google недосчитаны: если период заходит на них, сдвигаем
    оба периода назад на одно и то же число дней – сравнение остаётся честным."""
    over = (dt.date.fromisoformat(p["date2"]) - (today - dt.timedelta(days=LAG_DAYS))).days
    if over <= 0:
        return dict(p)
    return {k: (dt.date.fromisoformat(p[k]) - dt.timedelta(days=over)).isoformat()
            for k in ("date1", "date2", "prev1", "prev2") if k in p}


def report(ranges: dict) -> dict:
    """По каждому режиму: итоги сейчас и в сравнении, топ запросов с изменением позиции.
    Период без prev1/prev2 (вкладка «Показатели») – только итоги и запросы за него."""
    tok = token()
    today = dt.date.today()
    out = {}
    for key, p in ranges.items():
        p = _shift({k: p[k] for k in ("date1", "date2", "prev1", "prev2") if k in p}, today)
        compare = "prev1" in p
        now = query(tok, p["date1"], p["date2"])
        prev = query(tok, p["prev1"], p["prev2"]) if compare else []
        q_now = query(tok, p["date1"], p["date2"], ["query"], 250)
        q_prev = ({r["keys"][0]: r["position"] for r in query(tok, p["prev1"], p["prev2"], ["query"], 1000)}
                  if compare else {})
        top = sorted(q_now, key=lambda r: (-r["clicks"], -r["impressions"]))[:TOP_QUERIES]
        out[key] = {"dates": p, "now": _totals(now), "prev": _totals(prev),
                    "queries": [{"query": r["keys"][0], "clicks": r["clicks"], "impressions": r["impressions"],
                                 "ctr": r["ctr"] * 100, "position": r["position"],
                                 "prev_position": q_prev.get(r["keys"][0])} for r in top]}
    return out


if __name__ == "__main__":
    end = dt.date.today() - dt.timedelta(days=3)
    rng = {"wow": {"date1": str(end - dt.timedelta(days=6)), "date2": str(end),
                   "prev1": str(end - dt.timedelta(days=13)), "prev2": str(end - dt.timedelta(days=7))}}
    try:
        r = report(rng)["wow"]
        print("сейчас", r["now"], "\nраньше", r["prev"])
        for q in r["queries"][:10]:
            print(f"  {q['query']}: клики {q['clicks']}, показы {q['impressions']}, позиция {q['position']:.1f}")
    except GscError as e:
        print("Search Console:", e)
