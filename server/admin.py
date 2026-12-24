#!/usr/bin/env python3
"""Админка заявок: доска по этапам, карточка заявки, выгрузка.

Страница собирается на сервере, а не в статике сайта: в ней персональные
данные клиентов, и она не должна попадать ни в сборку сайта, ни в поиск.
Доступ — по паролю из окружения, сессия в подписанной cookie.
"""

import base64
import csv
import pathlib
import re
import hashlib
import hmac
import html
import io
import json
import os
import time
import urllib.parse
from collections import defaultdict, deque

import lead_handler as lead
import page_seo
import seo_map
import tochka_a
import metrika
import metrika_report
import metrika_view
import settings_view
import page_stats
import locked_view
import admin_lead
import admin_bulk
import editor_view
import site_config
import sverh  # вход СВЕРХ админа – вторая учётка рядом с основной (17.11.2026)
from admin_assets import PAGE_CSS, DND_JS, GROUPS_JS

ADMIN_LOGIN = os.environ.get("ADMIN_LOGIN", "").strip()
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "").strip()
SECRET = os.environ.get("ADMIN_SECRET", "").strip() or hashlib.sha256(
    (ADMIN_PASSWORD + site_config.DOMAIN).encode()
).hexdigest()
SESSION_HOURS = 12
KEEP_DAYS = 30  # галочка «Оставаться в системе» – правило владельца 17.10.2026 для всех кабинетов
COOKIE = "site_admin"

LOGIN_LIMIT = 5
LOGIN_WINDOW = 900
_login_hits = defaultdict(deque)


def _sign(payload: str) -> str:
    return hmac.new(SECRET.encode(), payload.encode(), hashlib.sha256).hexdigest()[:32]


def make_token(hours: int = SESSION_HOURS) -> str:
    exp = str(int(time.time()) + hours * 3600)
    return base64.urlsafe_b64encode(f"{exp}.{_sign(exp)}".encode()).decode()


def token_valid(token: str) -> bool:
    try:
        raw = base64.urlsafe_b64decode(token.encode()).decode()
        exp, sig = raw.split(".", 1)
        if not hmac.compare_digest(sig, _sign(exp)):
            return False
        return int(exp) > time.time()
    except Exception:
        return False


def login_blocked(ip: str) -> bool:
    now = time.time()
    q = _login_hits[ip]
    while q and now - q[0] > LOGIN_WINDOW:
        q.popleft()
    return len(q) >= LOGIN_LIMIT


def note_login_fail(ip: str):
    _login_hits[ip].append(time.time())



SITE_ROOT = site_config.SITE_ROOT
SITE_URL = site_config.SITE_URL

# Тип страницы — чтобы в списке было видно, что это за страница,
# не вчитываясь в заголовок.
LEGAL = ("/privacy-policy/", "/terms/", "/consent/")


def _page_kind(route: str) -> str:
    if route == "/":
        return "Главная"
    if route in LEGAL:
        return "Документ"
    return "Служебная"


def scan_pages():
    """Собирает список страниц из выложенной статики: заголовок, описание,
    картинку. Источник — сами файлы сайта, поэтому список не может
    разойтись с тем, что реально опубликовано."""
    root = pathlib.Path(SITE_ROOT)
    out = []
    if not root.exists():
        return out
    for f in sorted(root.rglob("index.html")):
        rel = f.parent.relative_to(root).as_posix()
        route = "/" if rel == "." else f"/{rel}/"
        try:
            src = f.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        title = re.search(r"<title>(.*?)</title>", src, re.S)
        desc = re.search(r'name="description" content="(.*?)"', src)
        # Бейдж: первая картинка страницы, кроме фона первого экрана.
        shots = re.findall(r'<img[^>]+src="(/assets/img/[^"?]+)', src)
        slug = route.strip("/").rsplit("/", 1)[-1]
        img = next(
            (x for x in shots if slug and x.rsplit("/", 1)[-1].rsplit(".", 1)[0] == slug),
            next((x for x in shots if "hero" not in x.rsplit("/", 1)[-1]), shots[0] if shots else ""),
        )
        out.append(
            {
                "route": route,
                "title": html.unescape(title.group(1).strip()) if title else route,
                "desc": html.unescape(desc.group(1).strip()) if desc else "",
                "img": img,
                "kind": _page_kind(route),
                "size": f.stat().st_size,
            }
        )
    # главная всегда первой — так же, как в Tilda
    out.sort(key=lambda p: (p["route"] != "/", p["route"]))
    return out



# Группы страниц: сначала содержательные, техничка вниз (правило владельца 24.10.2026).
GROUPS = [
    ("main", "Главная"),
    ("tech", "Служебные"),
    ("legal", "Документы"),
]


def _group_of(route: str) -> str:
    if route == "/":
        return "main"
    if route in LEGAL:
        return "legal"
    return "tech"


def group_pages(pages):
    """Раскладывает страницы по группам; у лендинга вложенности нет – все строки первого уровня."""
    buckets = {key: [] for key, _ in GROUPS}
    for p in pages:
        buckets[_group_of(p["route"])].append(p)
    return [(title, [(p, 0) for p in sorted(buckets[key], key=lambda x: x["route"])], key) for key, title in GROUPS]

SORTS = {
    "default": "по умолчанию (деревом)",
    "title": "по заголовку",
    "route": "по адресу",
    "kind": "по типу страницы",
}


def sort_pages(pages, how):
    if how == "title":
        return sorted(pages, key=lambda p: p["title"].lower())
    if how == "route":
        return sorted(pages, key=lambda p: p["route"])
    if how == "kind":
        return sorted(pages, key=lambda p: (p["kind"], p["route"]))
    return pages

# Этапы воронки. Ключи не менять: они лежат в базе у существующих заявок.
STAGES = [
    ("new", "Новые"),
    ("work", "В работе"),
    ("booked", "Записан"),
    ("done", "Выполнена"),
    ("reject", "Отказ"),
]
STAGE_KEYS = [k for k, _ in STAGES]
STAGE_NAMES = dict(STAGES)


PAGE_CSS += page_seo.CSS
PAGE_CSS += seo_map.CSS
PAGE_CSS += admin_lead.CSS



# Сворачивание разделов в списке страниц. Владелец 24.10.2026: «делай, чтобы
# в админке разделы можно было сворачивать» – и это правило для всех сайтов.
# Состояние держим в localStorage, чтобы свёрнутое оставалось свёрнутым
# после перезагрузки и перехода по страницам админки.


def _doc(title: str, body: str, script: str = "") -> bytes:
    js = f"<script>{script}</script>" if script else ""
    return f"""<!doctype html>
<html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>{html.escape(title)}</title><style>{PAGE_CSS}{admin_bulk.CSS}{settings_view.CSS}</style></head>
<body>{body}{js}</body></html>""".encode()


def login_page(error: str = "") -> bytes:
    err = f'<div class="err">{html.escape(error)}</div>' if error else ""
    return _doc(
        "Вход – заявки",
        f"""<div class="login"><h1>Заявки с сайта</h1><p>{html.escape(site_config.BRAND_SHORT)}</p>{err}
<form method="post" action="/admin/login">
<input type="text" name="login" placeholder="Логин" autocomplete="username" autofocus required>
<input type="password" name="password" placeholder="Пароль" autocomplete="current-password" required>
<label class="keep"><input type="checkbox" name="keep" value="1" checked> Оставаться в системе</label>
<button type="submit">Войти</button></form></div>""",
    )


def _topbar(active: str = "pages", right: str = "") -> str:
    """Шапка как в Tilda: слева разделы, справа адрес сайта.
    Кнопок публикации и подключения домена нет намеренно — владелец их вычеркнул."""
    tabs = (
        ("pages", "/admin", "Страницы сайта"),
        ("editor", "/admin/editor", "Редактор"),
        ("leads", "/admin/leads", "Заявки"),
        ("metrika", "/admin/metrika", "Метрика"),
        ("seo", "/admin/seo", "SEO-аналитика"),
        ("positions", "/admin/positions", "Позиции"),
        ("tochka", "/admin/tochka-a", "Точка А"),
        ("recommendations", "/admin/recommendations", "Рекомендации"),  # закрыт замком (locked_view)
    )
    nav = "".join(
        f'<a href="{href}" class="{"on" if active == key else ""}">{title}</a>' for key, href, title in tabs
    )
    return (
        f'<div class="topnav">{nav}{right}'
        f'<span class="site">Адрес сайта: <a href="{SITE_URL}" target="_blank" rel="noopener">{SITE_URL}</a>'
        f'{settings_view.gear(active == "settings")}</span>'
        f'</div>'
    )



def _page_row(p, level=0):
    home = (
        '<svg class="home" width="15" height="15" viewBox="0 0 24 24" fill="#1e1e1e" aria-label="Главная">'
        '<path d="M12 3 2 11h3v10h5v-6h4v6h5V11h3z"/></svg>'
    ) if p["route"] == "/" else ""
    img = (
        f'<img class="badge-img" src="{html.escape(p["img"])}" alt="" loading="lazy">'
        if p["img"] else '<span class="badge-img"></span>'
    )
    desc = f'<span class="pdesc">{html.escape(p["desc"][:120])}</span>' if p["desc"] else ""
    cls = f" lvl{level}" if level else ""
    # вся строка ведёт в карточку страницы, кроме самой ссылки: по ней
    # по-прежнему открывается живая страница на сайте
    card = "/admin/page?route=" + urllib.parse.quote(p["route"])
    return (
        f'<div class="prow{cls}">'
        f'<a class="pcard" href="{card}">{img}</a>'
        f'<a class="pcard ptitle" href="{card}">{home}<div>{html.escape(p["title"])}{desc}</div></a>'
        f'<a class="plink" href="{SITE_URL}{p["route"]}" target="_blank" rel="noopener">'
        f'{html.escape(p["route"])}</a>'
        f'<div class="pkind">{html.escape(p["kind"])}</div></div>'
    )


def pages_page(pages, q: str, how: str) -> bytes:
    opts = "".join(
        f'<option value="{k}"{" selected" if k == how else ""}>Порядок: {v}</option>' for k, v in SORTS.items()
    )

    if how == "default" and not q:
        # Дерево по хабам: так видно, какая страница чья
        chunks = []
        for title, rows, key in group_pages(pages):
            if not rows:
                hint = " – страницы нет" if key == "service" else ""
                chunks.append(f'<div class="pgroup empty-grp">{title}<span>пусто{hint}</span></div>')
                continue
            chunks.append(
                f'<button type="button" class="pgroup" data-grp="{key}" aria-expanded="true">'
                f'<span class="pgroup__arrow" aria-hidden="true">▾</span>{title}<span>{len(rows)}</span></button>'
            )
            chunks.extend(
                _page_row(p, lvl).replace('class="prow', f'data-in="{key}" class="prow', 1)
                for p, lvl in rows
            )
        body = "".join(chunks)
    else:
        body = "".join(_page_row(p) for p in pages) or '<div class="empty">Страниц не найдено</div>'

    return _doc(
        "Страницы сайта",
        _topbar("pages")
        + f"""<main>
<form class="tools" method="get" action="/admin">
<span class="lbl">Страницы сайта: {len(pages)}</span>
<input type="search" name="q" value="{html.escape(q)}" placeholder="Введите запрос">
<select name="sort" onchange="this.form.submit()">{opts}</select>
</form>
<div class="pages"><div class="phead"><span>Бейдж</span><span>Заголовок</span><span>Ссылка</span>
<span style="text-align:right">Тип</span></div>{body}</div></main>""",
        GROUPS_JS,
    )



def _leads_tools(q: str, view: str) -> str:
    n = archive_count()
    sw = (
        f'<div class="switch"><a href="/admin/leads?view=board" class="{"on" if view == "board" else ""}">Доска</a>'
        f'<a href="/admin/leads?view=list" class="{"on" if view == "list" else ""}">Списком</a>'
        f'<a href="/admin/leads?view=archive" class="{"on" if view == "archive" else ""}">'
        f'Архив{f" · {n}" if n else ""}</a></div>'
    )
    extra = (
        f'{sw}'
        f'<form method="get" action="/admin/leads"><input type="hidden" name="view" value="{view}">'
        f'<input type="search" name="q" value="{html.escape(q)}" placeholder="Имя или телефон"'
        f' style="height:32px;padding:0 11px;border-radius:8px;border:none;font:inherit;font-size:13px"></form>'
        f'<a href="/admin/export.csv" style="color:#fff;text-decoration:underline">CSV</a>'
        f'<form method="post" action="/admin/logout">'
        f'<button type="submit" style="background:none;border:none;color:rgba(255,255,255,.75);'
        f'font:inherit;font-size:14px;cursor:pointer;padding:0">Выйти</button></form>'
    )
    return _topbar("leads", extra)


def list_page(rows, q: str) -> bytes:
    items = []
    for r in rows:
        stage = STAGE_NAMES.get(r["stage"], r["stage"])
        cls = "new" if r["stage"] == "new" else ""
        src = (r["utm"] or r["referrer"] or "–")[:30]
        items.append(admin_bulk.row(r["id"], f"""<a class="lrow" href="/admin/lead?id={r['id']}">
<span>{html.escape(str(r['created_at']))}</span>
<span>{html.escape(str(r['name']))}</span>
<span style="color:#005653;font-weight:500">{html.escape(str(r['phone']))}</span>
<span style="color:#77817e;font-size:13px">{html.escape(src)}</span>
<span><i class="st {cls}" style="font-style:normal">{html.escape(stage)}</i></span></a>"""))
    body = "".join(items) or '<div class="empty">Заявок пока нет</div>'
    return _doc(
        "Заявки – список",
        _leads_tools(q, "list")
        + admin_bulk.open_form("list")
        + admin_bulk.panel("list", STAGES)
        + f"""<main><div class="list"><div class="lhead bulk-head">
{admin_bulk.head_cell("list")}
<span>Когда</span><span>Имя</span><span>Телефон</span><span>Источник</span><span>Этап</span>
</div>{body}</div></main>"""
        + admin_bulk.close_form(),
        admin_bulk.JS,
    )


def board_page(rows, q: str) -> bytes:
    by_stage = {k: [] for k in STAGE_KEYS}
    for r in rows:
        by_stage.setdefault(r["stage"] if r["stage"] in by_stage else "new", []).append(r)

    cols = []
    for key, title in STAGES:
        items = by_stage.get(key, [])
        cards = []
        for r in items:
            src = (r["utm"] or r["referrer"] or "").strip()
            steps = len([p for p in (r["journey"] or "").split("|") if p])
            meta = []
            if src:
                meta.append(f'<span class="tag">{html.escape(src[:28])}</span>')
            if steps > 1:
                meta.append(f'<span class="tag">{steps} стр.</span>')
            if (r["visits"] or 1) > 1:
                meta.append(f'<span class="tag">{r["visits"]} визита</span>')
            # обещанная скидка — первой меткой, чтобы менеджер не пропустил
            offer = r["offer"] if "offer" in r.keys() else ""
            if offer:
                meta.insert(0, f'<span class="tag" style="background:#d9f0e0;color:#136c2e">🎁 {html.escape(offer[:60])}</span>')
            cards.append(
                f"""<a class="card" draggable="true" data-id="{r['id']}" href="/admin/lead?id={r['id']}">
<b>{html.escape(str(r['name']))}</b>
<span class="ph">{html.escape(str(r['phone']))}</span>
<div class="meta">{''.join(meta)}<br>{html.escape(str(r['created_at']))} · {html.escape(str(r['page'] or '–'))}</div>
</a>"""
            )
        inner = "".join(cards) or '<div class="empty">пусто</div>'
        cols.append(
            f'<div class="col" data-stage="{key}"><h2>{title}<span>{len(items)}</span></h2>{inner}</div>'
        )

    return _doc(
        "Заявки – доска",
        _leads_tools(q, "board") + f'<main><div class="board">{"".join(cols)}</div></main>',
        DND_JS,
    )



# «в работе» – заявка, не унесённая в архив. Архив не удаляет строку из базы,
# поэтому Метрика («Заявки – все» считает строки таблицы) архивных не теряет.
ACTIVE = "(archived_at IS NULL OR archived_at = '')"


def fetch_leads(q: str = "", archived: bool = False):
    where = f"NOT {ACTIVE}" if archived else ACTIVE
    with lead.db() as conn:
        if q:
            like = f"%{q}%"
            return conn.execute(
                f"SELECT * FROM leads WHERE {where} AND (name LIKE ? OR phone LIKE ?) ORDER BY id DESC LIMIT 500",
                (like, like),
            ).fetchall()
        return conn.execute(f"SELECT * FROM leads WHERE {where} ORDER BY id DESC LIMIT 500").fetchall()


def archive_count() -> int:
    with lead.db() as conn:
        return conn.execute(f"SELECT COUNT(*) FROM leads WHERE NOT {ACTIVE}").fetchone()[0]


def fetch_lead(lead_id):
    with lead.db() as conn:
        row = conn.execute("SELECT * FROM leads WHERE id=?", (lead_id,)).fetchone()
        cmts = conn.execute(
            "SELECT * FROM lead_comments WHERE lead_id=? ORDER BY id DESC", (lead_id,)
        ).fetchall()
        return row, cmts


def set_stage(lead_id, stage):
    if stage not in STAGE_KEYS:
        return
    with lead.db() as conn:
        conn.execute(
            "UPDATE leads SET stage=?, updated_at=? WHERE id=?",
            (stage, time.strftime("%Y-%m-%d %H:%M:%S"), lead_id),
        )


def add_comment(lead_id, text):
    text = text.strip()[:2000]
    if not text:
        return
    with lead.db() as conn:
        conn.execute(
            "INSERT INTO lead_comments (lead_id, created_at, text) VALUES (?,?,?)",
            (lead_id, time.strftime("%Y-%m-%d %H:%M"), text),
        )


def _lead_id(raw):
    """id приходит из формы: пускаем в SQL только целое, иначе действие не делаем."""
    try:
        return int(str(raw))
    except (TypeError, ValueError):
        return None


def archive_lead(lead_id, on: bool):
    """Перенос в архив и возврат из него. Строка в базе остаётся целиком."""
    i = _lead_id(lead_id)
    if i is None:
        return
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    with lead.db() as conn:
        conn.execute("UPDATE leads SET archived_at=?, updated_at=? WHERE id=?", (now if on else "", now, i))
    lead.log(f"админка: заявка #{i} {'в архив' if on else 'возвращена из архива'}")


def delete_lead(lead_id):
    """Удаление навсегда – заявка и её комментарии. Отката нет: резервной копии
    базы заявок нет, поэтому кнопка закрыта окном подтверждения (admin_lead)."""
    i = _lead_id(lead_id)
    if i is None:
        return
    with lead.db() as conn:
        conn.execute("DELETE FROM lead_comments WHERE lead_id=?", (i,))
        conn.execute("DELETE FROM leads WHERE id=?", (i,))
    lead.log(f"админка: заявка #{i} удалена навсегда")


def export_csv() -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["id", "дата", "имя", "телефон", "страница", "этап", "источник", "визитов", "путь",
                "предложение", "в архиве"])
    # архивные тоже в выгрузке – иначе CSV выглядел бы как потеря заявок
    for r in sorted(list(fetch_leads()) + list(fetch_leads(archived=True)), key=lambda x: x["id"], reverse=True):
        w.writerow([
            r["id"], r["created_at"], r["name"], r["phone"], r["page"] or "",
            STAGE_NAMES.get(r["stage"], r["stage"]), r["utm"] or "", r["visits"] or 1,
            (r["journey"] or "").replace("|", " > "),
            (r["offer"] if "offer" in r.keys() else "") or "",
            "да" if (r["archived_at"] if "archived_at" in r.keys() else "") else "",
        ])
    # BOM — иначе Excel откроет кириллицу кракозябрами
    return "﻿".encode() + buf.getvalue().encode("utf-8")


def handle(req) -> bool:
    """Обрабатывает /admin*. Возвращает True, если запрос обслужен."""
    # без "or" — иначе корень сайта "/" превращался бы в "/admin"
    path = req.path.split("?")[0].rstrip("/")
    if not path.startswith("/admin"):
        return False

    if not (ADMIN_PASSWORD and ADMIN_LOGIN):
        req.send_response(503)
        req.send_header("Content-Type", "text/plain; charset=utf-8")
        req.end_headers()
        req.wfile.write("Админка не настроена: не заданы ADMIN_LOGIN и ADMIN_PASSWORD".encode())
        return True

    ip = req.headers.get("X-Forwarded-For", req.client_address[0]).split(",")[0].strip()
    cookies = dict(
        c.strip().split("=", 1) for c in (req.headers.get("Cookie") or "").split(";") if "=" in c
    )
    authed = token_valid(cookies.get(COOKIE, ""))

    def send(code, body, ctype="text/html; charset=utf-8", extra=None):
        req.send_response(code)
        req.send_header("Content-Type", ctype)
        req.send_header("Content-Length", str(len(body)))
        req.send_header("X-Robots-Tag", "noindex, nofollow")
        req.send_header("Cache-Control", "no-store")
        for k, v in (extra or []):
            req.send_header(k, v)
        req.end_headers()
        req.wfile.write(body)
        return True  # без этого site_server решит, что запрос не обслужен,
        # и допишет статику поверх уже отправленного ответа

    def form_data(multi: bool = False):
        """multi=True отдаёт значения списками: массовая правка присылает
        много полей id. Лимит выше обычного по той же причине – 500 отмеченных
        заявок дают около 5 КБ, и запас нужен."""
        try:
            n = int(req.headers.get("Content-Length") or 0)
        except ValueError:
            return {}
        if n <= 0 or n > (65536 if multi else 8192):
            return {}
        pairs = urllib.parse.parse_qs(req.rfile.read(n).decode())
        return pairs if multi else {k: v[0] for k, v in pairs.items()}

    if path == "/admin/login" and req.command == "POST":
        if login_blocked(ip):
            lead.log(f"админка: перебор пароля с {ip}")
            return send(429, login_page("Слишком много попыток. Подождите 15 минут."))
        d = form_data()
        pw = d.get("password", "")
        who = d.get("login", "").strip()
        # сравниваем байты: compare_digest падает на строках с кириллицей; оба сравнения всегда
        login_ok = hmac.compare_digest(who.encode("utf-8"), ADMIN_LOGIN.encode("utf-8"))
        pass_ok = hmac.compare_digest(pw.encode("utf-8"), ADMIN_PASSWORD.encode("utf-8"))
        # СВЕРХ админ (SVERH_LOGIN + scrypt-хэш в lead.env) – рядом с основной учёткой, её не меняет
        if (ADMIN_LOGIN and login_ok and pass_ok) or sverh.check(who, pw):
            # с галочкой «Оставаться в системе» – вход на 30 дней, без неё – как раньше, на 12 часов
            hours = KEEP_DAYS * 24 if d.get("keep") else SESSION_HOURS
            cookie = f"{COOKIE}={make_token(hours)}; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age={hours*3600}"
            return send(303, b"", extra=[("Location", "/admin"), ("Set-Cookie", cookie)])
        note_login_fail(ip)
        lead.log(f"админка: неверный пароль с {ip}")
        return send(401, login_page("Неверный логин или пароль"))

    if path == "/admin/logout" and req.command == "POST":
        return send(303, b"", extra=[("Location", "/admin"), ("Set-Cookie", f"{COOKIE}=; Path=/; Max-Age=0")])

    if not authed:
        return send(200, login_page())

    # Редактор сайта (site-editor): файлы интерфейса и данных – только после входа
    found = editor_view.static(path)
    if found:
        return send(200, found[1], ctype=found[0])
    if path == "/admin/editor":
        return send(200, _doc("Редактор", _topbar("editor") + editor_view.render()))

    if path == "/admin/stage" and req.command == "POST":
        d = form_data()
        # один и тот же код на одиночную и массовую смену: выбор этапа
        # возвращает заявку на доску, выбор «Архив» уносит в архив
        admin_bulk.apply_bulk([d.get("id", "")], d.get("stage", ""), STAGE_KEYS)
        where = f"/admin/lead?id={d.get('id','')}" if d.get("back") else "/admin/leads"
        return send(303, b"", extra=[("Location", where)])

    # Массовая правка из списка и архива (владелец 04.11.2026): галочки и этапы.
    # Удаления здесь нет намеренно – оно живёт только внутри заявки.
    if path == "/admin/bulk" and req.command == "POST":
        d = form_data(multi=True)
        ids = d.get("id", [])
        action = (d.get("action", [""]) or [""])[0]
        view = (d.get("view", ["list"]) or ["list"])[0]
        admin_bulk.apply_bulk(ids, action, STAGE_KEYS)
        back = "/admin/leads?view=archive" if view == "archive" else "/admin/leads?view=list"
        return send(303, b"", extra=[("Location", back)])

    if path == "/admin/comment" and req.command == "POST":
        d = form_data()
        add_comment(d.get("id", ""), d.get("text", ""))
        return send(303, b"", extra=[("Location", f"/admin/lead?id={d.get('id','')}")])

    # Архив и удаление заявки (владелец 27.10.2026). Только POST: действие меняет данные.
    # CSRF закрыт самой cookie админки – SameSite=Lax не уходит на POST с чужого сайта.
    if path == "/admin/lead/archive" and req.command == "POST":
        d = form_data()
        back_to_card = d.get("on") == "0"  # возврат из архива – остаёмся в заявке
        archive_lead(d.get("id", ""), not back_to_card)
        where = f"/admin/lead?id={_lead_id(d.get('id','')) or ''}" if back_to_card else "/admin/leads?view=archive"
        return send(303, b"", extra=[("Location", where)])

    if path == "/admin/lead/delete" and req.command == "POST":
        d = form_data()
        delete_lead(d.get("id", ""))
        # адрес возврата не берём из формы: иначе Location увёл бы на чужой сайт
        where = "/admin/leads?view=archive" if d.get("from") == "archive" else "/admin/leads"
        return send(303, b"", extra=[("Location", where)])

    # Настройки кабинета (шестерёнка у адреса сайта). Экран и разбор формы – в
    # settings_view: admin.py уже больше 800 строк, здесь только подключение.
    if path == "/admin/settings":
        if req.command == "POST":
            msg = settings_view.apply(form_data())
            return send(303, b"", extra=[("Location", "/admin/settings?"
                                          + urllib.parse.urlencode({"ok": msg} if msg else {}))])
        # params и запрос здесь свои: общие params/query заводятся ниже, в ветках Метрики и Позиций, и без этой строки
        # раздел падал с UnboundLocalError (найдено 10.11.2026, то же в эталоне EV).
        ok_q = urllib.parse.parse_qs(urllib.parse.urlparse(req.path).query)
        params = {k: v[0] for k, v in ok_q.items() if k in ("ok",)}
        saved = (params.get("ok") or "")[:120]
        return send(200, _doc("Настройки", _topbar("settings")
                              + settings_view.render(params, SITE_URL.rstrip("/"), saved)))

    if path == "/admin/metrika/refresh" and req.command == "POST":
        back = metrika_view._clean(form_data())  # вкладка, период, режим – по белым спискам
        try:
            metrika_report.refresh()
        except metrika.MetrikaError as e:  # причина уже в кэше – страница её покажет
            lead.log(f"метрика: {e}")
        return send(303, b"", extra=[("Location", "/admin/metrika?" + urllib.parse.urlencode(back))])

    if path == "/admin/lead":
        lead_id = urllib.parse.parse_qs(urllib.parse.urlparse(req.path).query).get("id", [""])[0]
        row, cmts = fetch_lead(lead_id)
        if not row:
            return send(404, _doc("Не найдено", _leads_tools("", "board") + '<main><div class="empty">Заявка не найдена</div></main>'))
        titles = {p["route"]: html.unescape(re.sub(r"\s+[–—-]\s+EV Service.*$", "", p["title"])) for p in scan_pages()}
        body = admin_lead.render(row, cmts, titles, STAGES, SITE_URL.rstrip("/"))
        where = "archive" if (row["archived_at"] if "archived_at" in row.keys() else "") else "board"
        return send(200, _doc(f"Заявка №{row['id']}", _leads_tools("", where) + body, admin_lead.ASK_JS))

    if path == "/admin/page":
        route = urllib.parse.parse_qs(urllib.parse.urlparse(req.path).query).get("route", [""])[0]
        # ходим только внутрь выложенного сайта: адрес из запроса в путь к файлу
        # попадает после нормализации, иначе ../ увёл бы за пределы SITE_ROOT
        route = "/" + urllib.parse.unquote(route).strip("/")
        route = route if route == "/" else route + "/"
        if ".." in route or "\\" in route:
            return send(400, _doc("Плохой адрес", _topbar("pages") + '<main><div class="empty">Некорректный адрес страницы</div></main>'))
        data = page_seo.read_page(SITE_ROOT, route)
        if not data:
            return send(404, _doc("Не найдено", _topbar("pages") + '<main><div class="empty">Такой страницы на сайте нет</div></main>'))
        period = urllib.parse.parse_qs(urllib.parse.urlparse(req.path).query).get("p", ["month"])[0]
        stats = page_stats.render(route, period)  # период – по белому списку внутри render
        return send(200, _doc(data["title"] or route, _topbar("pages") + page_seo.detail_body(data, SITE_URL, stats)))

    if path == "/admin/export.csv":
        return send(200, export_csv(), "text/csv; charset=utf-8",
                    [("Content-Disposition", 'attachment; filename="leads.csv"')])

    query = urllib.parse.parse_qs(urllib.parse.urlparse(req.path).query)
    q = query.get("q", [""])[0][:60]

    if path == "/admin/metrika":
        params = {k: v[0] for k, v in query.items() if k in ("v", "p", "c")}
        body = metrika_view.render(metrika_report.load_cache(), params, SITE_URL.rstrip("/"))
        return send(200, _doc("Метрика", _topbar("metrika") + body))

    # Базовый ЛК (владелец 11.11.2026): открыто только site_config.OPEN, остальное – замок.
    # Точка А – только вместе с позициями и SEO-аналитикой.
    if path == "/admin/seo" and "seo" not in site_config.OPEN:
        return send(200, _doc("SEO-аналитика", _topbar("seo") + locked_view.render(**locked_view.SEO)))
    if path == "/admin/tochka-a" and not {"tochka", "seo", "positions"} <= site_config.OPEN:
        return send(200, _doc("Точка А", _topbar("tochka") + locked_view.render(**locked_view.TOCHKA)))
    if path == "/admin/seo":
        pages_for_map = scan_pages()
        registry = seo_map.build_registry_from_site(SITE_ROOT, [p["route"] for p in pages_for_map])
        snapshot = seo_map.load_queries_snapshot()
        registry, extra_queries, snapshot = seo_map.enrich_with_real_queries(registry, snapshot)
        google_snapshot = seo_map.load_google_snapshot()
        registry = seo_map.enrich_with_google(registry, google_snapshot)
        xmlriver_snapshot = seo_map.load_xmlriver_snapshot()
        registry = seo_map.enrich_with_xmlriver(registry, xmlriver_snapshot)
        body = seo_map.render_body(registry, extra_queries, snapshot, len(pages_for_map), google_snapshot, xmlriver_snapshot)
        return send(200, _doc("SEO-аналитика", _topbar("seo") + body))

    if path == "/admin/positions":
        # закрытый раздел – только замок (владелец 17.10.2026), открывать по слову владельца
        return send(200, _doc("Позиции", _topbar("positions") + locked_view.render(**locked_view.POSITIONS)))

    if path == "/admin/recommendations":  # закрытый раздел – только замок, данных нет (владелец 17.10.2026)
        return send(200, _doc("Рекомендации", _topbar("recommendations") + locked_view.render(**locked_view.RECOMMENDATIONS)))

    if path == "/admin/tochka-a":
        months = tochka_a.available_months()
        month = query.get("month", [months[0] if months else ""])[0]
        month = month if month in months else (months[0] if months else "")
        body = tochka_a.render_body(tochka_a.load(month) if month else None, month)
        return send(200, _doc("Точка А", _topbar("tochka") + body))

    if path == "/admin/leads":
        view = query.get("view", ["board"])[0]
        if view == "archive":
            return send(200, _doc("Заявки – архив",
                                  _leads_tools(q, "archive")
                                  + admin_lead.archive_body(fetch_leads(q, archived=True),
                                                            STAGE_NAMES, STAGES),
                                  admin_bulk.JS))
        rows = fetch_leads(q)
        return send(200, list_page(rows, q) if view == "list" else board_page(rows, q))

    how = query.get("sort", ["default"])[0]
    pages = scan_pages()
    if q:
        needle = q.lower()
        pages = [p for p in pages if needle in p["title"].lower() or needle in p["route"].lower()]
    return send(200, pages_page(sort_pages(pages, how), q, how if how in SORTS else "default"))
