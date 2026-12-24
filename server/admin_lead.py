"""Карточка заявки в админке: /admin/lead?id=N.

Владелец: «проваливаться» в любую заявку и видеть всё – кто человек,
на какую услугу и с какой страницы оставил заявку (со ссылкой), откуда
пришёл на сайт, как ходил по нему, статус и комментарии.

Источник, путь и число визитов сайт записывает только после согласия на
cookie – без него эти поля пустые, и карточка так и пишет.
"""

from __future__ import annotations
import site_config

import datetime as dt
import html

import admin_bulk
import re
import urllib.parse
from zoneinfo import ZoneInfo

import lead_handler as lead

TZ = ZoneInfo(site_config.TZ)  # created_at в базе – UTC (сервер в UTC)

# сайт, с которого пришёл человек → понятное название
REFERRERS = [
    (r"(^|\.)ya\.ru$|(^|\.)yandex\.[a-z]+$", "Поиск Яндекса"),
    (r"(^|\.)google\.[a-z.]+$", "Поиск Google"),
    (r"(^|\.)bing\.com$", "Поиск Bing"),
    (r"(^|\.)chatgpt\.com$|(^|\.)openai\.com$", "Нейросеть ChatGPT"),
    (r"(^|\.)perplexity\.ai$", "Нейросеть Perplexity"),
    (r"(^|\.)alice\.yandex\.ru$", "Алиса"),
    (r"(^|\.)gemini\.google\.com$", "Нейросеть Gemini"),
    (r"(^|\.)deepseek\.com$", "Нейросеть DeepSeek"),
    (r"(^|\.)t\.me$|telegram", "Telegram"),
    (r"(^|\.)vk\.(com|ru)$", "ВКонтакте"),
    (r"(^|\.)dzen\.ru$", "Дзен"),
    (r"(^|\.)2gis\.[a-z]+$", "2ГИС"),
    (r"(^|\.)drom\.ru$", "Дром"),
    (r"(^|\.)avito\.ru$", "Авито"),
]


def local_time(value: str) -> str:
    # заявки пишутся с секундами, комментарии – без; и то и другое в UTC
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            t = dt.datetime.strptime(str(value), fmt).replace(tzinfo=dt.timezone.utc)
            return t.astimezone(TZ).strftime("%d.%m.%Y, %H:%M") + " (НСК)"
        except ValueError:
            continue
    return str(value or "–")


def source_label(utm: str, referrer: str, site: str) -> str:
    """Откуда пришёл – словами. utm важнее: это метка рекламы или рассылки."""
    if utm:
        return f"Метка в ссылке: {utm}"
    if not referrer:
        return ""
    host = (urllib.parse.urlparse(referrer).hostname or "").lower()
    if host and host == (urllib.parse.urlparse(site).hostname or "").lower():
        return "Внутренний переход"
    for rx, name in REFERRERS:
        if re.search(rx, host):
            return name
    return f"Сайт {host}" if host else ""


def same_phone(phone: str, lead_id) -> list:
    digits = "".join(c for c in str(phone) if c.isdigit())[-10:]
    if len(digits) < 10:
        return []
    with lead.db() as conn:
        rows = conn.execute("SELECT id, created_at, page, stage, archived_at FROM leads WHERE id != ? ORDER BY id DESC",
                            (lead_id,)).fetchall()
        phones = dict(conn.execute("SELECT id, phone FROM leads").fetchall())
    return [r for r in rows if "".join(c for c in str(phones.get(r["id"], "")) if c.isdigit())[-10:] == digits]


def _page_link(route: str, titles: dict, site: str) -> str:
    if not route:
        return "–"
    if not route.startswith("/") or route.startswith("//"):  # путь пришёл из формы – не даём увести на чужой сайт
        return html.escape(route)
    title = titles.get(route) or titles.get(route.rstrip("/") + "/") or route
    return (f'<a href="{html.escape(site + route)}" target="_blank" rel="noopener">{html.escape(title)}</a>'
            f' <span style="color:#8a938f;font-size:12px">{html.escape(route)}</span>')


def _rows(pairs) -> str:
    return "".join(f'<div class="row"><span>{html.escape(k)}</span><span>{v}</span></div>' for k, v in pairs)


def _stay(r, keys) -> str:
    """Время на сайте в этом визите: пока вкладка была на экране; если вкладка долго
    висела в фоне – отдельно, сколько прошло с входа."""
    sec = r["site_sec"] if "site_sec" in keys else None
    if sec is None:
        return '<span style="color:#8a938f">не записано – заявка до 17.10.2026 или браузер без хранилища</span>'
    out = html.escape(lead.stay_label(sec, r["site_pages"]))
    opened = r["site_open_sec"]
    if opened is not None and opened > sec * 1.5 + 60:
        out += (f'<span style="color:#8a938f;font-size:12px"> · вкладка открыта '
                f'{html.escape(lead.stay_label(opened))}, остальное время – в фоне</span>')
    return out


CSS = """/* архив: столбцов столько же, сколько в списке, но последний шире – в нём дата со временем */
@media(min-width:901px){.list--arch .lhead,.list--arch .lrow{grid-template-columns:150px 1fr 170px 110px 180px}}
.hint{max-width:760px;margin:0 0 14px;font-size:14px;line-height:1.5;color:#55605d}
.panel.danger{border-color:#f0d5d2}
.panel.danger h2{color:#b3261e}
.danger__txt{margin:0 0 14px;font-size:14px;line-height:1.5;color:#55605d}
.btn-danger{padding:9px 18px;border:1px solid #e0b4af;border-radius:8px;background:#fff;color:#b3261e;
 font:inherit;font-size:14px;cursor:pointer}
.btn-danger:hover{background:#fdecea}
.btn-ok{padding:9px 18px;border:none;border-radius:8px;background:#005653;color:#fff;font:inherit;
 font-size:14px;cursor:pointer}
.btn-cancel{padding:9px 14px;border:none;border-radius:8px;background:transparent;color:#55605d;
 font:inherit;font-size:14px;cursor:pointer}
.ask{border:none;border-radius:14px;padding:24px;max-width:470px;width:calc(100% - 32px);
 box-shadow:0 18px 50px rgba(16,28,26,.24);color:#1e1e1e;font-family:inherit}
.ask::backdrop{background:rgba(16,28,26,.45)}
.ask h3{margin:0 0 12px;font-size:18px;font-weight:600}
.ask p{margin:0 0 10px;font-size:14px;line-height:1.5;color:#404846}
.ask__btns{display:flex;gap:9px;flex-wrap:wrap;align-items:center;margin-top:18px}
.ask__btns form{margin:0}
@media(max-width:560px){.ask__btns{flex-direction:column;align-items:stretch}
 .ask__btns form,.ask__btns button{width:100%}}
"""


def archive_body(rows, stage_names: dict, stages=()) -> str:
    """Архив – отработанные заявки, убранные с доски. Вернуть на доску или удалить
    навсегда можно внутри самой заявки: разрушающее действие живёт в одном месте."""
    e = html.escape
    items = "".join(
        admin_bulk.row(r["id"], f"""<a class="lrow" href="/admin/lead?id={r['id']}">
<span>{e(str(r['created_at']))}</span>
<span>{e(str(r['name']))}</span>
<span style="color:#005653;font-weight:500">{e(str(r['phone']))}</span>
<span style="color:#77817e;font-size:13px">{e(stage_names.get(r['stage'], r['stage']))}</span>
<span style="color:#77817e;font-size:13px">{e(local_time(r['archived_at']))}</span></a>""")
        for r in rows
    ) or '<div class="empty">В архиве пусто</div>'
    return (admin_bulk.open_form("archive")
            + admin_bulk.panel("archive", stages)
            + f"""<main><p class="hint">Заявки из архива не видны на доске и в списке, но остаются в базе
и в статистике. Открыть – по строке; вернуть пачкой – галочками сверху, по одной или удалить
навсегда – внутри заявки.</p>
<div class="list list--arch"><div class="lhead bulk-head">
{admin_bulk.head_cell("archive")}
<span>Когда</span><span>Имя</span><span>Телефон</span><span>Этап</span><span>В архиве с</span>
</div>{items}</div></main>"""
            + admin_bulk.close_form())


ASK_JS = """
// Окно подтверждения перед удалением. Правило владельца 27.10.2026 для всех кабинетов:
// кнопка удаления не удаляет сразу, а спрашивает и предлагает архив вместо удаления.
(function () {
  var dlg = document.getElementById('ask-del');
  var open = document.getElementById('ask-open');
  if (!dlg || !open) return;
  open.addEventListener('click', function () {
    if (dlg.showModal) dlg.showModal(); else dlg.setAttribute('open', '');
  });
  var no = document.getElementById('ask-no');
  if (no) no.addEventListener('click', function () {
    if (dlg.close) dlg.close(); else dlg.removeAttribute('open');
  });
})();
"""


def _delete_block(r, arch: str) -> str:
    """Архив и удаление заявки. Архив – чтобы не удалять то, что просто отработано:
    строка остаётся в базе и в статистике, заявку можно вернуть на доску.
    Удаление – настоящее DELETE, поэтому только через окно подтверждения."""
    e = html.escape
    i = r["id"]

    back = '<input type="hidden" name="from" value="archive">' if arch else ""
    restore = ""
    if arch:
        restore = (
            f'<div class="panel"><h2>Заявка в архиве</h2>'
            + _rows([("Убрана в архив", e(local_time(arch))),
                     ("Где её видно", "в разделе «Архив»; на доске и в списке её нет"),
                     ("Статистика", "заявка осталась в базе, Метрика её считает")])
            + f'<form method="post" action="/admin/lead/archive" style="margin-top:14px">'
              f'<input type="hidden" name="id" value="{i}"><input type="hidden" name="on" value="0">'
              f'<button class="send" type="submit">Вернуть на доску</button></form></div>'
        )

    to_archive = "" if arch else (
        f'<form method="post" action="/admin/lead/archive"><input type="hidden" name="id" value="{i}">'
        f'<button class="btn-ok" type="submit">Перенести в архив</button></form>'
    )
    hint = ("Заявка уже в архиве – удаление уберёт её из базы насовсем."
            if arch else
            "Если заявка просто отработана, оказалась дублем или ошибкой – перенесите её в архив: "
            "она уйдёт с доски, но останется целиком, и её можно будет вернуть.")

    return restore + f"""<div class="panel danger"><h2>Удалить заявку</h2>
<p class="danger__txt">Удаление навсегда убирает заявку и её комментарии из базы. Восстановить будет нечем,
и заявка исчезнет из статистики заявок.</p>
<button class="btn-danger" type="button" id="ask-open">Удалить заявку</button></div>
<dialog class="ask" id="ask-del">
<h3>Удалить заявку №{i}?</h3>
<p>{e(str(r["name"]))}, {e(str(r["phone"]))} от {e(local_time(r["created_at"]))} будет удалена
<b>навсегда</b> – вместе с комментариями и путём по сайту. Восстановить её будет нельзя.</p>
<p>{hint}</p>
<div class="ask__btns">{to_archive}
<form method="post" action="/admin/lead/delete"><input type="hidden" name="id" value="{i}">{back}
<button class="btn-danger" type="submit">Удалить навсегда</button></form>
<button class="btn-cancel" type="button" id="ask-no">Отмена</button></div></dialog>"""


def render(r, comments, titles: dict, stages: list, site: str) -> str:
    """Тело страницы карточки (без шапки – её добавляет admin)."""
    e = html.escape
    keys = r.keys()
    journey = [p for p in (r["journey"] or "").split("|") if p]
    offer = r["offer"] if "offer" in keys else ""
    stage_name = dict(stages).get(r["stage"], r["stage"])
    phone_digits = "".join(c for c in str(r["phone"]) if c.isdigit() or c == "+")
    others = same_phone(r["phone"], r["id"])

    person = [
        ("Имя", e(str(r["name"]))),
        ("Телефон", f'<a href="tel:{e(phone_digits)}" style="font-weight:600;color:#005653">{e(str(r["phone"]))}</a>'),
        ("Визитов до заявки", e(str(r["visits"] or 1))),
        ("На сайте до заявки", _stay(r, keys)),
    ]
    if others:
        links = ", ".join(f'<a href="/admin/lead?id={o["id"]}">№{o["id"]}</a> от {e(local_time(o["created_at"]))}'
                          + (" (в архиве)" if o["archived_at"] else "")
                          for o in others[:10])
        person.append(("Уже обращался", links))
    else:
        person.append(("Уже обращался", "нет, первая заявка с этого номера"))

    want = [("Страница заявки", _page_link(r["page"] or "", titles, site))]
    if offer:
        want.append(("Обещанная скидка", f'<span class="tag" style="background:#d9f0e0;color:#136c2e">🎁 {e(offer)}</span>'))
    want.append(("Что оставил", "Имя и телефон через форму записи – текста в форме нет, детали уточняются звонком"))

    src = source_label(r["utm"] or "", r["referrer"] or "", site)
    if src or journey:
        came = [("Источник", e(src) if src else "прямой заход – набрал адрес или открыл закладку")]
        if r["referrer"]:
            ref = r["referrer"]
            # ссылкой – только http(s): поле пишет посетитель, javascript: в админке выполняться не должен
            safe = urllib.parse.urlparse(ref).scheme in ("http", "https")
            came.append(("Пришёл со страницы", f'<a href="{e(ref)}" target="_blank" rel="noopener noreferrer">{e(ref[:120])}</a>'
                         if safe else e(ref[:120])))
        if r["utm"]:
            came.append(("Метки ссылки", e(r["utm"])))
    else:
        came = [("Источник", "неизвестен: посетитель не дал согласие на cookie, а без него сайт не записывает "
                              "источник и путь")]

    if journey:
        steps = []
        for i, route in enumerate(journey):
            mark = " · вход на сайт" if i == 0 else ""
            if route == (r["page"] or "") and i == len(journey) - 1:
                mark += " · здесь оставил заявку"
            steps.append(f'<li style="margin-bottom:6px">{_page_link(route, titles, site)}'
                         f'<span style="color:#136c2e;font-size:12px">{mark}</span></li>')
        path_html = f'<ol style="margin:0;padding-left:20px;font-size:14px;line-height:1.5">{"".join(steps)}</ol>'
        if len(journey) >= 15:
            path_html += '<p style="margin:8px 0 0;font-size:12px;color:#8a938f">Сайт хранит последние 15 страниц.</p>'
    else:
        path_html = '<div class="empty">Путь не записан – нет согласия на cookie</div>'

    arch_now = bool(r["archived_at"]) if "archived_at" in keys else False
    picks = "".join(
        # у заявки в архиве ни один этап не подсвечен: подсвечен «Архив»
        f'<button type="submit" name="stage" value="{k}" '
        f'class="{"on" if (r["stage"] == k and not arch_now) else ""}">{t}</button>'
        for k, t in stages
    ) + (
        # Выбор этапа возвращает заявку на доску, выбор «Архив» уносит в архив –
        # одним и тем же обработчиком, что и массовая правка.
        f'<button type="submit" name="stage" value="{admin_bulk.ARCHIVE}" '
        f'class="{"on" if arch_now else ""}">Архив</button>'
    )
    cmt_html = "".join(
        f'<div class="cmt"><i>{e(local_time(c["created_at"]))}</i>{e(str(c["text"]))}</div>' for c in comments
    ) or '<div class="empty">Комментариев нет</div>'

    tech = [("Создана", e(local_time(r["created_at"])))]
    if "updated_at" in keys and r["updated_at"] and r["updated_at"] != r["created_at"]:
        tech.append(("Изменена", e(local_time(r["updated_at"]))))
    tech.append(("IP", e(str(r["ip"] or "–"))))

    return f"""<main><div class="lead">
<p style="display:flex;gap:16px;flex-wrap:wrap;font-size:14px"><a href="/admin/leads?view=board">← к доске</a>
<a href="/admin/leads?view=list">к списку</a></p>
<div class="panel"><h2>Заявка №{r['id']} <span class="tag" style="font-size:12px;vertical-align:middle">{e(stage_name)}</span>
<span style="font-weight:400;font-size:13px;color:#77817e">{e(local_time(r['created_at']))}</span></h2>
{_rows(person)}</div>
<div class="panel"><h2>Что хотел</h2>{_rows(want)}</div>
<div class="panel"><h2>Откуда пришёл</h2>{_rows(came)}</div>
<div class="panel"><h2>Путь по сайту</h2>{path_html}</div>
<div class="panel"><h2>Статус</h2>
<form method="post" action="/admin/stage"><input type="hidden" name="id" value="{r['id']}">
<input type="hidden" name="back" value="1"><div class="stage-pick">{picks}</div></form></div>
<div class="panel"><h2>Комментарии</h2>{cmt_html}
<form method="post" action="/admin/comment"><input type="hidden" name="id" value="{r['id']}">
<textarea name="text" placeholder="Что обсудили, о чём договорились" required></textarea>
<button class="send" type="submit">Добавить</button></form></div>
<div class="panel"><h2>Служебное</h2>{_rows(tech)}</div>
{_delete_block(r, r["archived_at"] if "archived_at" in keys else "")}
</div></main>"""
