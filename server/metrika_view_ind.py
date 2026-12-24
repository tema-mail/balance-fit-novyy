"""Вкладка «Показатели» раздела «Метрика и каналы»: цифры за неделю, месяц,
квартал или год – без сравнения (владелец 14.10.2026). Поиск разделён на
Яндекс и Google. Данные – cache["periods"] и cache["gsc_periods"] из
metrika_report; общие помощники вывода – из metrika_view.
"""

from __future__ import annotations
import site_config

import datetime as dt

import metrika_periods as mp
import metrika
import metrika_view as v

E = v.E

CSS = """
.mk{--ya:#e5412d;--gg:#1a73e8}
.mk-periods{display:inline-flex;max-width:100%;overflow-x:auto;border:1px solid var(--line);border-radius:8px;background:#fff}
.mk-periods a{padding:7px 16px;color:#1e1e1e;text-decoration:none;border-right:1px solid var(--line);white-space:nowrap}
.mk-periods a:last-child{border-right:0}.mk-periods a.on{background:#ffd43b;font-weight:600}
.mk-num{font-variant-numeric:tabular-nums}
.mk-kpi-link{text-decoration:none;color:inherit}.mk-kpi-link:hover{background:#fff8ee}
.mk-act{border:1px solid var(--line);border-radius:10px;margin-bottom:8px}
.mk-act summary{cursor:pointer;padding:12px 14px;font-weight:600;list-style-position:inside}
.mk-act[open] summary{border-bottom:1px solid var(--line)}
.mk-act>div{padding:12px 14px;display:grid;gap:10px}
#actions:target .mk-act{border-color:#e07b1a}
.mk-ch.mk-ch3{grid-template-columns:minmax(120px,190px) minmax(0,1fr) minmax(0,.8fr)}
@media (max-width:720px){.mk-ch.mk-ch3{grid-template-columns:minmax(0,1fr)}.mk-ch.mk-ch3 .n{padding-top:6px}}
.mk-tot{display:flex;flex-wrap:wrap;gap:6px 18px;font-size:13px;margin-bottom:10px}
.mk-tot b{font-size:18px;font-variant-numeric:tabular-nums}
.mk-dot{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:6px;vertical-align:0}
"""


def _acts_total(r: dict) -> float:
    return sum(r.get(g, 0) or 0 for g, _ in mp.ACTIONS)


def _kpis(s: dict | None, forms: dict | None, leads_db=None, dates: dict | None = None) -> str:
    """Целевые действия = все заявки с форм из базы + звонки и мессенджеры из Метрики.
    Конверсия – по Метрике: визиты и действия одних и тех же людей.

    Заявки считаются из базы ПРЯМО СЕЙЧАС, а не берутся из кэша. Владелец
    08.11.2026: «у нас целевые действия – это и заявки, и все целевые действия…
    заявки в первую очередь». До этого число форм лежало в кэше Метрики: пришла
    заявка – а «Целевые действия» оставались прежними до следующего сбора.
    Звонки и мессенджеры по-прежнему из Метрики: их наш сервер не видит.
    """
    if not s:
        return '<div class="mk-err">Сводка не загрузилась – причина в списке ошибок внизу.</div>'
    acts = s.get("actions") or {"lead": s.get("lead_goal") or 0}  # старый кэш – только цель «Заявка»
    forms_n = None
    if dates and dates.get("date1") and dates.get("date2"):
        try:
            forms_n = metrika.leads_from_db(dates.get("tz") or site_config.TZ,
                                            dates["date1"], dates["date2"])
        except Exception:
            forms_n = None
    if forms_n is None:
        forms_n = (forms or {}).get("total")
    if forms_n is None:
        forms_n = leads_db if leads_db is not None else acts.get("lead", 0)
    total = forms_n + acts.get("phone_click", 0) + acts.get("messenger_click", 0)
    conv = _acts_total(acts) / s["visits"] * 100 if s.get("visits") else 0
    sub = (f'<span class="mk-d">формы {v._n(forms_n)} · звонки {v._n(acts.get("phone_click"))} · '
           f'мессенджеры {v._n(acts.get("messenger_click"))}</span>')
    items = [
        ("Визиты", v._n(s["visits"]), ""), ("Посетители", v._n(s["users"]), ""),
        ("Целевые действия", v._n(total), sub),
        ("Конверсия в целевые действия", v._pct(conv, 2), ""), ("Отказы", v._pct(s["bounce"]), ""),
        ("Глубина просмотра", v._f(s["depth"]), ""), ("Время на сайте", v._time(s["duration"]), ""),
        ("Новые посетители", v._pct(s["new_pct"], 0), ""),
    ]
    cells = ""
    for t, val, extra in items:
        if t == "Целевые действия":  # плитка ведёт к разбору действий
            cells += (f'<a class="mk-kpi main mk-kpi-link" href="#actions"><span class="mk-muted">{t} →</span>'
                      f'<b>{val}</b>{extra}</a>')
        else:
            cells += f'<div class="mk-kpi"><span class="mk-muted">{t}</span><b>{val}</b>{extra}</div>'
    return f'<section class="mk-kpis" aria-label="Сводка">{cells}</section>'


def _actions(p: dict) -> str:
    """Разбор целевых действий: по каждому – откуда пришли и на какую страницу."""
    s, forms, pages, ch = p.get("summary") or {}, p.get("forms") or {}, p.get("action_pages"), p.get("channels") or []
    acts = s.get("actions") or {}
    own = s.get("own")
    since = v._date(own["since"], False) if own else ""
    source = (f"До {since} считает Метрика (только с согласием на cookie), с {since} – наш счётчик: все нажатия."
              if own else "Считает Метрика – только посетители с согласием на cookie.")

    def table(title: str, rows: list) -> str:
        if not rows:
            return f'<p class="mk-sub" style="margin:6px 0">{title}: пока не было.</p>'
        trs = "".join(f"<tr><td>{name}</td><td>{v._n(n)}</td></tr>" for name, n in rows)
        return f'<div class="mk-wrap"><table><thead><tr><th>{title}</th><th>Действий</th></tr></thead><tbody>{trs}</tbody></table></div>'

    blocks = []
    f_total = forms.get("total")
    blocks.append((
        f'Заявки с форм – {v._n(f_total if f_total is not None else acts.get("lead"))}',
        table("Откуда пришли", [(E(n), c) for n, c in forms.get("by_source") or []])
        + table("Страница формы", [(v._page_link(pg, ""), c) for pg, c in forms.get("by_page") or []])))
    tg_max = (f" С {since}: Telegram {v._n(own['tg'])}, MAX {v._n(own['max'])}." if own else "")
    for g, label, hint in (("phone_click", "Звонки (нажали на номер)", "Клик по номеру телефона в шапке, подвале и на страницах."),
                           ("messenger_click", "Мессенджеры (Telegram и MAX)", "Переход в Telegram или MAX по кнопкам сайта." + tg_max)):
        by_src = [(E(r["name"]), r.get(g, 0)) for r in ch if r.get(g)]
        by_page = [(v._page_link(r["path"], ""), r[g]) for r in (pages or {}).get("rows", []) if r.get(g)]
        hid = ((pages or {}).get("hidden") or {}).get(g)
        if hid:
            by_page.append((E(mp.HIDDEN), hid))
        blocks.append((f'{label} – {v._n(acts.get(g))}',
                       f'<p class="mk-sub">{hint} {source}</p>'
                       + table("Откуда пришли", by_src) + table("Страница", by_page)))
    items = "".join(f'<details class="mk-act"><summary>{t}</summary><div>{body}</div></details>' for t, body in blocks)
    return ('<section class="panel" id="actions"><h2>Целевые действия</h2>'
            f'{items}</section>')


def _channels(rows) -> str:
    head = ('<section class="panel"><h2>Каналы: откуда приходят и кто совершает целевые действия</h2><p class="mk-sub">За '
            'выбранный период. Слева визиты, справа целевые действия – формы, звонки и мессенджеры – и конверсия '
            'в них. Нейросети – переходы из ChatGPT, Perplexity, Алисы и других по адресу источника.</p>')
    if (msg := v._empty(rows)) is not None:
        return head + msg + "</section>"
    for r in rows:  # целевые действия канала: формы, звонки, мессенджеры
        r["leads"] = _acts_total(r) if "phone_click" in r else r.get("leads", 0)
    max_v = max(r["visits"] for r in rows) or 1
    max_l = max(r["leads"] for r in rows) or 1
    cells = '<span class="h">Канал</span><span class="h hv">Визиты</span><span class="h hl">Целевые действия · конверсия</span>'
    for r in rows:
        conv = f' <small>· {v._pct(r["leads"] / r["visits"] * 100)}</small>' if r["visits"] else ""
        cells += (f'<span class="n">{E(r["name"])}</span>'
                  f'<span class="mk-tr">{v._bar(r["visits"] / max_v * 100, "--vis", v._n(r["visits"]))}</span>'
                  f'<span class="mk-tr">{v._bar(r["leads"] / max_l * 100 if r["leads"] else 0, "--lead", v._n(r["leads"]) + conv)}</span>')
    legend = ('<div class="mk-leg"><span><i style="background:var(--vis)"></i>визиты</span>'
              '<span><i style="background:var(--lead)"></i>целевые действия</span></div>')
    return f'{head}{legend}<div class="mk-ch mk-ch3">{cells}</div></section>'


def _series(s) -> str:
    head = ('<section class="panel"><h2>Визиты из поиска: Яндекс и Google</h2><p class="mk-sub">По дням для недели и '
            'месяца, по неделям (7 дней от конца периода) для квартала и года. Внизу – заявки с поиска (цель Метрики).</p>')
    if not s or not s.get("starts"):
        return head + (v._empty(None if s is None else []) or "") + "</section>"
    ya, gg, leads, starts = s["yandex"], s["google"], s["leads"], s["starts"]
    tot = (f'<div class="mk-tot"><span><span class="mk-dot" style="background:var(--ya)"></span>Яндекс '
           f'<b>{v._n(sum(ya))}</b></span><span><span class="mk-dot" style="background:var(--gg)"></span>Google '
           f'<b>{v._n(sum(gg))}</b></span><span><span class="mk-dot" style="background:var(--lead)"></span>заявки с поиска '
           f'<b>{v._n(sum(leads))}</b></span></div>')
    L, R, T, B, LT, LB = 44, 744, 14, 176, 204, 250
    n = len(starts)
    step = (R - L) / max(n - 1, 1)
    top = max(ya + gg + [1])
    top = top if top <= 4 else (int(top / 4) + 1) * 4
    y = lambda val: B - val / top * (B - T)
    x = lambda i: L + i * step if n > 1 else (L + R) / 2
    max_l = max(leads + [1])
    yl = lambda val: LB - val / max_l * (LB - LT)
    parts = []
    for g in range(5):
        val = top * g / 4
        parts.append(f'<line x1="{L}" x2="{R}" y1="{y(val):.1f}" y2="{y(val):.1f}" stroke="#dfe4e3"/>'
                     f'<text x="{L - 8}" y="{y(val) + 4:.1f}" text-anchor="end">{v._n(val)}</text>')
    pts = lambda arr: " ".join(f"{x(i):.1f},{y(val):.1f}" for i, val in enumerate(arr))
    for arr, color in ((gg, "--gg"), (ya, "--ya")):
        parts.append(f'<polyline points="{pts(arr)}" fill="none" stroke="var({color})" stroke-width="2.5"/>')
        parts.append(f'<circle cx="{x(n - 1):.1f}" cy="{y(arr[-1]):.1f}" r="3.5" fill="var({color})"/>')
    parts.append(f'<line x1="{L}" x2="{R}" y1="{LB}" y2="{LB}" stroke="#dfe4e3"/><text x="{L - 8}" y="{LT + 8}" text-anchor="end">заявки</text>')
    for i, val in enumerate(leads):
        if val:
            parts.append(f'<rect x="{x(i) - 5:.1f}" y="{yl(val):.1f}" width="10" height="{LB - yl(val):.1f}" rx="2" fill="var(--lead)"/>')
    every = max(1, n // 8)
    for i in range(n):
        if i % every == 0 or i == n - 1:
            parts.append(f'<text x="{x(i):.1f}" y="268" text-anchor="middle">{dt.date.fromisoformat(starts[i]):%d.%m}</text>')
    return (f'{head}{tot}<div class="mk-wrap"><svg viewBox="0 0 760 274" style="width:100%;min-width:520px" role="img" '
            f'aria-label="Визиты из поиска Яндекса и Google">{"".join(parts)}</svg></div></section>')


def _pages(rows, site: str) -> str:
    head = ('<section class="panel"><h2>Страницы входа из поиска</h2><p class="mk-sub">На какие страницы приходят из Яндекса '
            'и из Google и сколько заявок они дают. Часть визитов Метрика отдаёт без адреса страницы – это отдельная строка.</p>')
    if (msg := v._empty(rows)) is not None:
        return head + msg + "</section>"
    cell = lambda val: "–" if val is None else v._n(val)
    trs = "".join(
        f'<tr><td>{v._page_link(r["path"], site)}</td><td>{cell(r["yandex"])}</td><td>{cell(r["google"])}</td>'
        f'<td>{v._n(r["yandex"] + r["google"] + r["other"]) if r["yandex"] is not None else v._n(r["other"])}</td>'
        f'<td>{v._n(r["leads"])}</td></tr>' for r in rows)
    return (f'{head}<div class="mk-wrap"><table><thead><tr><th>Страница</th><th>Яндекс</th><th>Google</th><th>Всего</th>'
            f'<th>Заявки</th></tr></thead><tbody>{trs}</tbody></table></div></section>')


def _yandex(ph, wm, wm_error, key: str, dates: dict) -> str:
    """Тот же вид, что у «Поиска в Google»: карточка с периодом и четырьмя цифрами,
    ниже – запросы. Есть Вебмастер – клики, показы, CTR, позиция (+ отказы из Метрики);
    нет – визиты, отказы и заявки по фразам из Метрики."""
    head = '<section class="panel"><h2>Поиск в Яндексе</h2>'
    d = (wm or {}).get(key)
    if ph is None and not d:
        return head + v._empty(None) + "</section>"
    ph = ph or {"rows": [], "total": 0, "hidden": 0}
    bounce = {r["phrase"].lower(): r["bounce"] for r in ph.get("rows") or []}
    if d:
        now, wd = d["now"], d.get("dates") or dates
        title = "Яндекс Вебмастер"
        mini = (f'<div><small>Клики</small><b>{v._n(now["clicks"])}</b></div>'
                f'<div><small>Показы</small><b>{v._n(now["impressions"])}</b></div>'
                f'<div><small>CTR</small><b>{v._pct(now["ctr"])}</b></div>'
                f'<div><small>Позиция</small><b>{v._f(now["position"]) if now["position"] else "–"}</b></div>')
        note = ""
    else:
        # тот же вид, что у Google (владелец 16.10.2026): клики – переходы из поиска Яндекса по
        # Метрике; показы, CTR и позиция есть только в Вебмастере – без него прочерк и причина
        wd, title = dates, "Яндекс"
        mini = (f'<div><small>Клики</small><b>{v._n(ph["total"])}</b></div>'
                '<div><small>Показы</small><b>–</b></div>'
                '<div><small>CTR</small><b>–</b></div>'
                '<div><small>Позиция</small><b>–</b></div>')
        note = ('<p class="mk-muted" style="margin:0 0 10px">Показы, CTR и позиция – из Вебмастера, '
                f'при последнем обновлении он ответил: {E(wm_error or "без данных")}.</p>')
    when = f'<p class="mk-muted" style="margin:0">{v._span(wd["date1"], wd["date2"])}</p>' if wd else ""
    cards = f'<div class="mk-src"><div><header>{title}</header>{when}<div class="mk-mini">{mini}</div></div></div>'
    if d:
        qs = d.get("queries") or []
        if not qs:
            return head + cards + '<p class="mk-sub">Запросов за этот период нет.</p></section>'
        # Период запросов отдельной строкой: Вебмастер досчитывает их с большим
        # отставанием, чем показы, и 07.11.2026 обрезал date_to на 06.10 – без
        # этой строки в кабинете над таблицей стоял бы период показов, то есть
        # цифры выглядели бы свежее, чем они есть.
        qd = d.get("queries_dates")
        q_when = (f'<p class="mk-muted" style="margin:0 0 8px">Запросы: {v._span(qd["date1"], qd["date2"])}</p>'
                  if qd and (qd["date1"], qd["date2"]) != (wd["date1"], wd["date2"]) else "")
        trs = "".join(f'<tr><td>{E(q["query"])}</td><td>{v._n(q["clicks"])}</td><td>{v._n(q["impressions"])}</td>'
                      f'<td>{v._pct(q["ctr"])}</td><td>{v._f(q["position"]) if q["position"] else "–"}</td>'
                      f'<td>{v._pct(bounce[q["query"].lower()], 0) if q["query"].lower() in bounce else "–"}</td></tr>'
                      for q in qs)
        table = (q_when + '<div class="mk-wrap"><table><thead><tr><th>Запрос в Яндексе</th><th>Клики</th><th>Показы</th><th>CTR</th>'
                 f'<th>Позиция</th><th>Отказы</th></tr></thead><tbody>{trs}</tbody></table></div>')
        return head + cards + table + "</section>"
    rows = ph.get("rows") or []
    if not rows:
        return head + cards + note + '<p class="mk-sub">За этот период фраз нет.</p></section>'
    trs = "".join(f'<tr><td>{E(r["phrase"])}</td><td>{v._n(r["visits"])}</td><td>{v._pct(r["bounce"], 0)}</td>'
                  f'<td>{v._n(r["leads"])}</td></tr>' for r in rows)
    table = ('<div class="mk-wrap"><table><thead><tr><th>Фраза в Яндексе</th><th>Визиты</th><th>Отказы</th>'
             f'<th>Заявки</th></tr></thead><tbody>{trs}</tbody></table></div>')
    return head + cards + note + table + "</section>"


def _google(g, key: str) -> str:
    head = '<section class="panel"><h2>Поиск в Google</h2>'
    if not g or key not in g:
        return head + '<p class="mk-sub">Search Console не загрузился – причина в списке ошибок внизу.</p></section>'
    d = g[key]
    now, dates = d["now"], d.get("dates") or {}
    when = f'<p class="mk-muted" style="margin:0">{v._span(dates["date1"], dates["date2"])}</p>' if dates else ""
    mini = (f'<div><small>Клики</small><b>{v._n(now["clicks"])}</b></div>'
            f'<div><small>Показы</small><b>{v._n(now["impressions"])}</b></div>'
            f'<div><small>CTR</small><b>{v._pct(now["ctr"])}</b></div>'
            f'<div><small>Позиция</small><b>{v._f(now["position"]) if now["position"] else "–"}</b></div>')
    cards = f'<div class="mk-src"><div><header>Google Search Console</header>{when}<div class="mk-mini">{mini}</div></div></div>'
    qs = d.get("queries") or []
    if not qs:
        return head + cards + '<p class="mk-sub">Запросов за этот период нет: Google скрывает редкие запросы.</p></section>'
    trs = "".join(f'<tr><td>{E(q["query"])}</td><td>{v._n(q["clicks"])}</td><td>{v._n(q["impressions"])}</td>'
                  f'<td>{v._pct(q["ctr"])}</td><td>{v._f(q["position"])}</td></tr>' for q in qs)
    return (f'{head}{cards}<div class="mk-wrap"><table><thead><tr><th>Запрос в Google</th><th>Клики</th><th>Показы</th>'
            f'<th>CTR</th><th>Позиция</th></tr></thead><tbody>{trs}</tbody></table></div></section>')


def _entries(s: dict | None) -> str:
    """Входы на сайт по своему счётчику: видит всех, без cookie."""
    own = (s or {}).get("own")
    if not own:
        return ""
    rows = own.get("entries_by_channel") or []
    head = (f'<section class="panel"><h2>Входы на сайт – наш счётчик</h2><p class="mk-sub">С {v._date(own["since"])}: каждый '
            'вход на сайт и откуда, без cookie – видит и тех, кто не согласился на Метрику. Не различает людей, поэтому это '
            f'входы, а не посетители. Всего входов: <b>{v._n(own["in"])}</b>.</p>')
    if not rows:
        return head + '<p class="mk-sub">Входов за этот период пока нет.</p></section>'
    mx = max(n for _, n in rows) or 1
    cells = "".join(f'<div class="p">{E(name)}</div><div class="mk-tr">{v._bar(n / mx * 100, "--vis", v._n(n), 14)}</div>'
                    for name, n in rows)
    return f'{head}<div class="mk-hb">{cells}</div></section>'


def parts(cache: dict, period: str, site: str) -> list[str]:
    """Блоки вкладки «Показатели» под шапкой и переключателем."""
    keys = [k for k, *_ in mp.PERIODS]
    period = period if period in keys else "month"
    tabs = "".join(f'<a href="/admin/metrika?v=ind&amp;p={k}" class="{"on" if k == period else ""}">{label}</a>'
                   for k, label, _ in mp.PERIODS)
    out = [f'<style>{CSS}</style>', f'<nav class="mk-periods" aria-label="Период">{tabs}</nav>']
    p = (cache.get("periods") or {}).get(period)
    if not p:
        out.append('<section class="panel"><h2>Данных за период пока нет</h2><p class="mk-sub">Нажмите «Обновить».</p></section>')
        return out
    days = (dt.date.fromisoformat(p["date2"]) - dt.date.fromisoformat(p["date1"])).days + 1
    out.append(f'<p class="mk-muted" style="margin:0">{v._span(p["date1"], p["date2"])} · {days} дн. · только люди, '
               'без роботов · сегодняшний день не берём: Метрика его ещё досчитывает</p>')
    out.append(v._live_leads())
    out.append(_kpis(p.get("summary"), p.get("forms"), p.get("leads_db"),
                     {"date1": p.get("date1"), "date2": p.get("date2"), "tz": p.get("tz")}))
    out.append(_actions(p))
    out.append(_entries(p.get("summary")))
    out.append(_channels(p.get("channels")))
    out.append(_series(p.get("series")))
    out.append(_pages(p.get("pages"), site))
    out.append(v._heat(p.get("heat")))
    yandex = _yandex(p.get("phrases"), cache.get("ywm_periods"), cache.get("ywm_error"), period,
                     {"date1": p["date1"], "date2": p["date2"]})
    out.append(f'<div class="mk-grid2">{yandex}{_google(cache.get("gsc_periods"), period)}</div>')
    return out
