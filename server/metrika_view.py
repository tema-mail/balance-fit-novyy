"""Экран раздела «Метрика и каналы» в админке. Две вкладки (владелец 14.10.2026):
«Показатели» – цифры за неделю/месяц/квартал/год (metrika_view_ind.py) и
«Сравнение» – по макету v2 (claude.ai/artifact/QDB3snUcEiiZcUcTG8QWd1): режим
сравнения, плитки с изменением, каналы с заявками, поиск по неделям, страницы
из поиска, цели × источники, Search Console.

Данные берёт из кэша metrika_report.load_cache(); сам в Метрику не ходит.
Всё, что пришло из API (адреса, запросы, названия), выводится через escape.
Графики рисуются на сервере: полосы – шириной в процентах, неделя – SVG.
"""

from __future__ import annotations
import site_config

import datetime as dt
import html
from zoneinfo import ZoneInfo

import metrika
import metrika_report as report

NBSP = "\u00a0"
E = html.escape

CSS = """
.mk-live{background:#dcf1e2;border:1px solid #a9d9bb;border-radius:10px;padding:11px 16px;font-size:14px;margin-bottom:12px}

.mk{max-width:1160px;margin:0 auto;display:grid;grid-template-columns:minmax(0,1fr);gap:14px;
 --vis:#0b7a74;--vis-soft:#cfe7e4;--lead:#e07b1a;--prev:#a8afac;--good:#1a7f37;--bad:#c4302b;--line:#dfe4e3;--muted:#646b68}
.mk>*,.mk-bar>*{min-width:0}
.mk-bar{display:flex;flex-wrap:wrap;align-items:center;gap:12px 16px}
.mk-bar h1{margin:0;font-size:22px;font-weight:600}
.mk-muted{color:var(--muted);font-size:13px}
.mk-fresh{display:flex;align-items:center;gap:10px;margin-left:auto}
.mk-btn{font:inherit;font-weight:600;border:0;border-radius:8px;background:#ffd43b;color:#1e1e1e;padding:8px 16px;cursor:pointer}
.mk-btn[disabled]{opacity:.6;cursor:progress}
.mk-per{display:flex;flex-wrap:wrap;gap:10px;align-items:stretch}
.mk-per div{background:#fff;border:1px solid var(--line);border-radius:10px;padding:10px 14px;display:grid;gap:2px}
.mk-per div.now{box-shadow:inset 3px 0 0 var(--vis)}
.mk-per small{color:var(--muted);font-size:12px}.mk-per b{font-size:17px;font-weight:600;font-variant-numeric:tabular-nums}
.mk-per .vs{align-self:center;color:var(--muted);font-size:13px}
.mk-modes{display:inline-flex;max-width:100%;overflow-x:auto;border:1px solid var(--line);border-radius:8px;background:#fff}
.mk-modes a{padding:7px 14px;color:#1e1e1e;text-decoration:none;border-right:1px solid var(--line);white-space:nowrap}
.mk-modes a:last-child{border-right:0}.mk-modes a.on{background:#ffd43b;font-weight:600}
.mk-switch{display:inline-flex;gap:4px;padding:4px;border-radius:10px;background:#e6ebe9;max-width:100%;overflow-x:auto}
.mk-switch a{padding:9px 20px;border-radius:7px;color:#1e1e1e;text-decoration:none;font-weight:500;white-space:nowrap}
.mk-switch a.on{background:#0b4442;color:#fff;font-weight:600}
.mk-warn{background:#fff3cd;border:1px solid #f0d48a;border-radius:10px;padding:10px 14px;font-size:13px;line-height:1.5}
.mk-err{background:#fdecea;border:1px solid #f3c1bd;border-radius:10px;padding:14px 18px;font-size:13px;line-height:1.5}
.mk-note{background:#fffaf0;border:1px solid #f0d9a8;border-radius:10px;padding:14px 18px;font-size:13px;line-height:1.5}
.mk-kpis{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:1px;background:var(--line);border:1px solid var(--line);border-radius:10px;overflow:hidden}
.mk-kpi{background:#fff;padding:14px 16px;display:grid;gap:4px;align-content:start}
.mk-kpi b{font-size:24px;font-weight:600;font-variant-numeric:tabular-nums}.mk-kpi.main b{color:var(--lead)}
.mk-d{font-size:12px;font-weight:500;font-variant-numeric:tabular-nums;color:var(--muted)}
.mk-d.up{color:var(--good)}.mk-d.down{color:var(--bad)}
.mk .panel{margin:0;min-width:0}
.mk .panel h2{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:4px}
.mk-sub{margin:0 0 14px;color:var(--muted);font-size:13px;line-height:1.45;max-width:72ch}
.mk-leg{display:flex;flex-wrap:wrap;gap:14px;font-size:12px;color:var(--muted);margin-bottom:8px}
.mk-leg i{display:inline-block;width:12px;height:10px;border-radius:2px;margin-right:6px;vertical-align:-1px}
.mk-ch{display:grid;grid-template-columns:minmax(120px,190px) minmax(0,1fr) minmax(0,.8fr) 90px;gap:6px 14px;align-items:center;font-variant-numeric:tabular-nums}
.mk-ch .h{color:var(--muted);font-size:12px;padding-bottom:4px;border-bottom:1px solid var(--line)}
.mk-tr{display:flex;align-items:center;gap:8px;min-width:0;font-size:12px}
.mk-tr span{height:16px;border-radius:3px;flex:none}
.mk-tr em{font-style:normal;white-space:nowrap}.mk-tr em small{color:var(--muted)}
.mk-ch .r{text-align:right}
.mk-hb{display:grid;grid-template-columns:minmax(0,1.2fr) minmax(0,1fr);gap:7px 12px;align-items:center;font-variant-numeric:tabular-nums}
.mk-hb .p{font-size:13px;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.mk-hb .p a{color:inherit}
.mk-grid2{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,460px),1fr));gap:14px}
.mk-wrap{overflow-x:auto}
.mk table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums;font-size:14px}
.mk th{text-align:right;font-weight:500;font-size:12px;color:var(--muted);background:#f7f8f6;padding:8px 10px;border-bottom:1px solid var(--line);white-space:nowrap}
.mk td{text-align:right;padding:9px 10px;border-bottom:1px solid var(--line);white-space:nowrap}
.mk th:first-child,.mk td:first-child{text-align:left}.mk td:first-child{white-space:normal;min-width:170px}
.mk .heat td.c{text-align:center}
.mk svg text{fill:#646b68;font-size:11px;font-family:inherit}
.mk-src{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,260px),1fr));gap:12px;margin-bottom:14px}
.mk-src>div{border:1px solid var(--line);border-radius:10px;padding:12px 14px;display:grid;gap:8px}
.mk-src header{font-weight:600}
.mk-mini{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:6px}
.mk-mini div{display:grid;gap:2px}.mk-mini small{color:var(--muted);font-size:11px}.mk-mini b{font-size:16px;font-variant-numeric:tabular-nums}
@media (max-width:720px){.mk-ch{grid-template-columns:minmax(0,1fr) 80px}.mk-ch .h.hv,.mk-ch .h.hl{display:none}
 .mk-ch .n{grid-column:1/-1;padding-top:6px}.mk-ch .r{grid-row:span 2}.mk-hb{grid-template-columns:minmax(0,1fr)}}
@media (max-width:640px){.mk-fresh{margin-left:0;width:100%;justify-content:space-between}.mk-kpi b{font-size:20px}.mk-kpis{grid-template-columns:repeat(2,minmax(0,1fr))}}
"""

SCRIPT = """<script>
document.querySelector('.mk-refresh')?.addEventListener('submit', function (e) {
  var b = e.target.querySelector('button'); b.disabled = true; b.textContent = 'Обновляем…';
});
</script>"""


def _n(v) -> str:
    return f"{round(v or 0):,}".replace(",", NBSP)


def _f(v, digits=1) -> str:
    return f"{(v or 0):.{digits}f}".replace(".", ",")


def _pct(v, digits=1) -> str:
    return _f(v, digits) + "%"


def _time(sec) -> str:
    sec = round(sec or 0)
    return f"{sec // 60}:{sec % 60:02d}"


def _date(s: str, year=True) -> str:
    d = dt.date.fromisoformat(s)
    return f"{d:%d.%m.%Y}" if year else f"{d:%d.%m}"


def _span(a: str, b: str) -> str:
    return f"{_date(a, False)} – {_date(b)}"


def _delta(now, prev, kind="rel", lower_better=False) -> str:
    """Изменение к периоду сравнения: в процентах или, для долей, в п.п."""
    if prev is None or (kind == "rel" and not prev):
        return '<span class="mk-d">не с чем сравнить</span>'
    d = (now - prev) / prev * 100 if kind == "rel" else (now - prev)
    unit = "%" if kind == "rel" else f"{NBSP}п.п."
    text = f"{'▲ +' if d > 0 else '▼ −' if d < 0 else ''}{_f(abs(d), 0 if kind == 'rel' else 1)}{unit}"
    if abs(d) < 0.05:
        return f'<span class="mk-d">0{unit}</span>'
    good = (d < 0) if lower_better else (d > 0)
    return f'<span class="mk-d {"up" if good else "down"}">{E(text)}</span>'


def _stamp(cache: dict) -> str:
    try:
        tz = ZoneInfo(cache.get("tz") or site_config.TZ)
        at = dt.datetime.fromisoformat(cache["fetched_at"]).astimezone(tz)
        mins = int((dt.datetime.now(dt.timezone.utc) - at).total_seconds() // 60)
        ago = "только что" if mins < 1 else (f"{mins} мин назад" if mins < 60 else
                                             f"{mins // 60} ч назад" if mins < 1440 else f"{mins // 1440} дн назад")
        return f"Данные на {at:%d.%m.%Y, %H:%M} · {ago}"
    except (KeyError, ValueError):
        return "Данных ещё нет"


def _empty(rows) -> str | None:
    if rows is None:
        return '<p class="mk-sub">Блок не загрузился – причина в списке ошибок внизу.</p>'
    if not rows:
        return '<p class="mk-sub">За этот период данных нет.</p>'
    return None


def _targets(forms_db, s: dict) -> float:
    """Формы – все из базы (если она есть), звонки и мессенджеры – из Метрики."""
    a = s.get("actions") or {}
    forms = forms_db if forms_db is not None else a.get("lead", s.get("lead_goal") or 0)
    return (forms or 0) + (a.get("phone_click") or 0) + (a.get("messenger_click") or 0)


def _act_split(forms_db, s: dict) -> str:
    a = s.get("actions") or {"lead": s.get("lead_goal") or 0}
    forms = forms_db if forms_db is not None else a.get("lead", 0)
    return (f'<span class="mk-d">формы {_n(forms)} · звонки {_n(a.get("phone_click"))} · '
            f'мессенджеры {_n(a.get("messenger_click"))}</span>')


def _live_leads() -> str:
    """Заявки из базы прямо сейчас – до всех цифр Метрики.

    Владелец 08.11.2026: «пришла заявка, я её вижу, а в кабинете как было 97,
    так и осталось». Все остальные цифры экрана берутся из кэша Метрики: он
    собирается по расписанию и кончается вчерашним полным днём, поэтому
    сегодняшних заявок там нет. Эта строка считается из базы при каждом
    открытии страницы, без кэша.
    """
    try:
        d = metrika.leads_live()
    except Exception:
        return ""
    if not d.get("total"):
        return ""
    last = f' · последняя {E(d["last_at"])}' if d.get("last_at") else ""
    return (f'<div class="mk-live"><b>Заявки с форм, прямо сейчас:</b> '
            f'сегодня {_n(d["today"])} · вчера {_n(d["yesterday"])} · '
            f'за 7 дней {_n(d["week"])} · всего {_n(d["total"])}{last}</div>')


def _kpis(m: dict) -> str:
    s = m.get("summary")
    if not s:
        return '<div class="mk-err">Сводка не загрузилась – причина в списке ошибок внизу.</div>'
    now, prev = s["now"], s["prev"]
    # Заявки берём из базы ПРЯМО СЕЙЧАС, а не из кэша: иначе «Целевые действия»
    # не меняются до следующего сбора, хотя заявка уже пришла (владелец
    # 08.11.2026). Звонки и мессенджеры остаются из Метрики – их мы не видим.
    forms_now = m.get("leads_db")
    if m.get("date1") and m.get("date2"):
        try:
            live = metrika.leads_from_db(m.get("tz") or site_config.TZ, m["date1"], m["date2"])
            if live is not None:
                forms_now = live
        except Exception:
            pass
    # целевые действия: формы, звонки, мессенджеры (владелец 15.10.2026); старый кэш – только «Заявка»
    acts = lambda x: sum((x.get("actions") or {"lead": x.get("lead_goal") or 0}).values())
    conv = lambda x: acts(x) / x["visits"] * 100 if x.get("visits") else 0
    items = [
        ("Визиты", _n(now["visits"]), _delta(now["visits"], prev["visits"]), False),
        ("Посетители", _n(now["users"]), _delta(now["users"], prev["users"]), False),
        ("Целевые действия →", _n(_targets(forms_now, now)),
         _act_split(forms_now, now) + (_delta(_targets(forms_now, now), _targets(m.get("leads_db_prev"), prev))
         if m.get("leads_db_prev") is not None else '<span class="mk-d">не с чем сравнить</span>'), True),
        ("Конверсия в целевые действия", _pct(conv(now), 2), _delta(conv(now), conv(prev), "pp"), False),
        ("Отказы", _pct(now["bounce"]), _delta(now["bounce"], prev["bounce"], "pp", True), False),
        ("Глубина просмотра", _f(now["depth"]), _delta(now["depth"], prev["depth"]), False),
        ("Время на сайте", _time(now["duration"]), _delta(now["duration"], prev["duration"]), False),
        ("Новые посетители", _pct(now["new_pct"], 0), _delta(now["new_pct"], prev["new_pct"], "pp"), False),
    ]
    cells = "".join(
        (f'<a class="mk-kpi main mk-kpi-link" href="#actions"><span class="mk-muted">{t}</span><b>{v}</b>{d}</a>' if main else
         f'<div class="mk-kpi"><span class="mk-muted">{t}</span><b>{v}</b>{d}</div>') for t, v, d, main in items)
    return f'<section class="mk-kpis" aria-label="Сводка">{cells}</section>'


def _bar(width: float, color: str, value: str, height: int = 16) -> str:
    w = max(0.0, min(100.0, width))
    return (f'<span style="width:calc({w:.1f}% - {70 if w else 0}px);min-width:{2 if w else 0}px;'
            f'height:{height}px;background:var({color})"></span><em>{value}</em>')


def _channels(rows) -> str:
    head = ('<section class="panel"><h2>Каналы: откуда приходят и кто совершает целевые действия</h2><p class="mk-sub">Слева '
            'визиты, справа целевые действия – формы, звонки и мессенджеры – и конверсия в них. Последняя колонка – изменение визитов к '
            'периоду сравнения. Нейросети – переходы из ChatGPT, Perplexity, Алисы и других по адресу источника.</p>')
    if (msg := _empty(rows)) is not None:
        return head + msg + "</section>"
    max_v = max(r["visits"] for r in rows) or 1
    max_l = max(r["leads"] for r in rows) or 1
    cells = ('<span class="h">Канал</span><span class="h hv">Визиты</span><span class="h hl">Целевые действия · конверсия</span>'
             '<span class="h r">К сравнению</span>')
    for r in rows:
        conv = f' <small>· {_pct(r["leads"] / r["visits"] * 100)}</small>' if r["visits"] else ""
        if r["visits"] and not r["prev_visits"]:
            delta = '<span class="mk-d up">новый</span>'
        elif r["visits"]:
            delta = _delta(r["visits"], r["prev_visits"])
        else:
            delta = '<span class="mk-d down">нет визитов</span>' if r["prev_visits"] else '<span class="mk-d">–</span>'
        cells += (f'<span class="n">{E(r["name"])}</span>'
                  f'<span class="mk-tr">{_bar(r["visits"] / max_v * 100, "--vis", _n(r["visits"]))}</span>'
                  f'<span class="mk-tr">{_bar(r["leads"] / max_l * 100 if r["leads"] else 0, "--lead", _n(r["leads"]) + conv)}</span>'
                  f'<span class="r">{delta}</span>')
    legend = '<div class="mk-leg"><span><i style="background:var(--vis)"></i>визиты</span><span><i style="background:var(--lead)"></i>заявки</span></div>'
    return f'{head}{legend}<div class="mk-ch">{cells}</div></section>'


def _series(s, start: str) -> str:
    head = ('<section class="panel"><h2>Визиты из поиска: этот период и период сравнения</h2><p class="mk-sub">Яндекс и '
            'Google вместе. Внизу – заявки с поиска (цель Метрики). Недели – по 7 дней от конца периода.</p>')
    if not s or not s.get("now"):
        return head + (_empty(None if s is None else []) or "") + "</section>"
    now, prev, leads = s["now"], s["prev"][:len(s["now"])], s["leads"]
    L, R, T, B, LT, LB, W = 44, 744, 14, 176, 204, 250, 760
    n = len(now)
    step = (R - L) / max(n - 1, 1)
    top = max(now + prev + [1])
    top = top if top <= 4 else (int(top / 4) + 1) * 4
    y = lambda v: B - v / top * (B - T)
    max_l = max(leads + [1])
    yl = lambda v: LB - v / max_l * (LB - LT)
    x = lambda i: L + i * step if n > 1 else (L + R) / 2
    parts = []
    for g in range(5):
        val = top * g / 4
        parts.append(f'<line x1="{L}" x2="{R}" y1="{y(val):.1f}" y2="{y(val):.1f}" stroke="#dfe4e3"/>'
                     f'<text x="{L - 8}" y="{y(val) + 4:.1f}" text-anchor="end">{_n(val)}</text>')
    pts = lambda arr: " ".join(f"{x(i):.1f},{y(v):.1f}" for i, v in enumerate(arr))
    if n > 1:
        parts.append(f'<polygon points="{L},{B} {pts(now)} {x(n - 1):.1f},{B}" fill="var(--vis-soft)" opacity=".6"/>')
    if prev:
        parts.append(f'<polyline points="{pts(prev)}" fill="none" stroke="var(--prev)" stroke-width="2" stroke-dasharray="5 4"/>')
    parts.append(f'<polyline points="{pts(now)}" fill="none" stroke="var(--vis)" stroke-width="2.5"/>')
    parts.append(f'<circle cx="{x(n - 1):.1f}" cy="{y(now[-1]):.1f}" r="4" fill="var(--vis)"/>')
    parts.append(f'<line x1="{L}" x2="{R}" y1="{LB}" y2="{LB}" stroke="#dfe4e3"/><text x="{L - 8}" y="{LT + 8}" text-anchor="end">заявки</text>')
    for i, v in enumerate(leads):
        if v:
            parts.append(f'<rect x="{x(i) - 6:.1f}" y="{yl(v):.1f}" width="12" height="{LB - yl(v):.1f}" rx="2" fill="var(--lead)"/>'
                         f'<text x="{x(i):.1f}" y="{yl(v) - 4:.1f}" text-anchor="middle">{_n(v)}</text>')
    every = max(1, n // 8)
    d0 = dt.date.fromisoformat(start)
    for i in range(n):
        if i % every == 0 or i == n - 1:
            label = f"нед. {i + 1}" if s["unit"] == "week" else f"{d0 + dt.timedelta(days=i):%d.%m}"
            parts.append(f'<text x="{x(i):.1f}" y="268" text-anchor="middle">{label}</text>')
    legend = ('<div class="mk-leg"><span><i style="background:var(--vis)"></i>этот период</span>'
              '<span><i style="background:var(--prev)"></i>период сравнения</span><span><i style="background:var(--lead)"></i>заявки с поиска</span></div>')
    return (f'{head}{legend}<div class="mk-wrap"><svg viewBox="0 0 {W} 274" style="width:100%;min-width:520px" role="img" '
            f'aria-label="Визиты из поиска по неделям">{"".join(parts)}</svg></div></section>')


def _page_link(path: str, site: str) -> str:
    if path.startswith("/"):
        return f'<a href="{E(site + path)}" target="_blank" rel="noopener">{E(path)}</a>'
    return E(path)


def _pages(pg, site: str) -> str:
    entry_head = ('<section class="panel"><h2>Страницы входа из поиска</h2><p class="mk-sub">На какие страницы приходят из '
                  'поиска и сколько заявок они дают.</p>')
    diff_head = ('<section class="panel"><h2>Где переходов из поиска стало меньше или больше</h2><p class="mk-sub">Сколько '
                 'визитов из поиска страница получила сейчас по сравнению с периодом сравнения. Минус – страницу стали '
                 'реже находить в Яндексе и Google: упали позиции, сменился адрес (например, старые страницы Тильды) или '
                 'спрос. С таких страниц начинаем разбор. Плюс – страница стала приводить больше людей.</p>')
    if pg is None:
        msg = _empty(None)
        return f'<div class="mk-grid2">{entry_head}{msg}</section>{diff_head}{msg}</section></div>'
    rows = pg.get("entry") or []
    if rows:
        mv = max(r["visits"] for r in rows) or 1
        ml = max(r["leads"] for r in rows) or 1
        body = "".join(f'<div class="p">{_page_link(r["path"], site)}</div><div class="mk-tr" style="display:grid;gap:3px">'
                       f'<span class="mk-tr">{_bar(r["visits"] / mv * 100, "--vis", _n(r["visits"]), 14)}</span>'
                       f'<span class="mk-tr">{_bar(r["leads"] / ml * 100 if r["leads"] else 0, "--lead", _n(r["leads"]), 8)}</span></div>'
                       for r in rows)
        entry = (f'{entry_head}<div class="mk-leg"><span><i style="background:var(--vis)"></i>визиты</span>'
                 f'<span><i style="background:var(--lead)"></i>заявки</span></div><div class="mk-hb">{body}</div></section>')
    else:
        entry = entry_head + _empty([]) + "</section>"

    def diff_list(items, color, sign):
        if not items:
            return '<p class="mk-sub">Таких страниц нет.</p>'
        mx = max(abs(d["diff"]) for d in items) or 1
        return '<div class="mk-hb">' + "".join(
            f'<div class="p">{_page_link(d["path"], site)}</div><div class="mk-tr">'
            f'{_bar(abs(d["diff"]) / mx * 100, color, sign + _n(abs(d["diff"])), 14)}</div>' for d in items) + "</div>"
    diff = (f'{diff_head}<p class="mk-muted" style="margin:0 0 6px">Стало меньше</p>{diff_list(pg.get("lost"), "--bad", "−")}'
            f'<p class="mk-muted" style="margin:14px 0 6px">Стало больше</p>{diff_list(pg.get("won"), "--good", "+")}</section>')
    return f'<div class="mk-grid2">{entry}{diff}</div>'


def _heat(h) -> str:
    head = ('<section class="panel"><h2>Цели × источники</h2><p class="mk-sub">В клетке – конверсия источника в цель. Цвет '
            f'сравнивает источники внутри одной цели: темнее – выше. Источники от {report.HEAT_MIN_VISITS} визитов.</p>')
    if h is None or not h.get("sources"):
        return head + (_empty(None if h is None else [])) + "</section>"
    rows = ""
    for goal, cells in zip(h["goals"], h["cells"]):
        mx = max(cells) or 0
        tds = ""
        for v in cells:
            a = v / mx if mx else 0
            style = f'background:rgba(11,122,116,{a * .85:.2f});' + ("color:#fff;font-weight:600" if a > .62 else "")
            tds += f'<td class="c" style="{style}">{_pct(v) if v else "–"}</td>'
        rows += f"<tr><td>{E(goal)}</td>{tds}</tr>"
    ths = "".join(f'<th style="text-align:center">{E(s)}</th>' for s in h["sources"])
    return f'{head}<div class="mk-wrap"><table class="heat"><thead><tr><th>Цель</th>{ths}</tr></thead><tbody>{rows}</tbody></table></div></section>'


def _gsc(g, mode: str) -> str:
    head = '<section class="panel"><h2>Поиск в Google</h2>'
    if g is None or mode not in g:
        return head + '<p class="mk-sub">Search Console не загрузился – причина в списке ошибок внизу.</p></section>'
    d = g[mode]
    now, prev = d["now"], d["prev"]
    has_prev = bool(prev["impressions"])
    dl = lambda a, b, kind="rel", low=False: _delta(a, b if has_prev else None, kind, low)
    mini = (f'<div><small>Клики</small><b>{_n(now["clicks"])}</b>{dl(now["clicks"], prev["clicks"])}</div>'
            f'<div><small>Показы</small><b>{_n(now["impressions"])}</b>{dl(now["impressions"], prev["impressions"])}</div>'
            f'<div><small>CTR</small><b>{_pct(now["ctr"])}</b>{dl(now["ctr"], prev["ctr"], "pp")}</div>'
            f'<div><small>Позиция</small><b>{_f(now["position"]) if now["position"] else "–"}</b></div>')
    dates = d.get("dates") or {}
    when = (f'<p class="mk-muted" style="margin:0">{_span(dates["date1"], dates["date2"])} против '
            f'{_span(dates["prev1"], dates["prev2"])}</p>') if dates else ""
    cards = (f'<div class="mk-src"><div><header>Google Search Console</header>{when}'
             f'<div class="mk-mini">{mini}</div></div></div>')
    qs = d.get("queries") or []
    if not qs:
        return head + cards + '<p class="mk-sub">Запросов за этот период нет: Google скрывает редкие запросы.</p></section>'
    trs = ""
    for q in qs:
        pp = q.get("prev_position")
        change = "–"
        if pp:
            dv = pp - q["position"]  # позиция стала меньше – это рост
            change = (f'<span class="mk-d {"up" if dv > 0 else "down"}">{"▲" if dv > 0 else "▼"} {_f(abs(dv))}</span>'
                      if abs(dv) >= 0.1 else "0")
        trs += (f'<tr><td>{E(q["query"])}</td><td>{_n(q["clicks"])}</td><td>{_n(q["impressions"])}</td>'
                f'<td>{_pct(q["ctr"])}</td><td>{_f(q["position"])}</td><td>{change}</td></tr>')
    table = ('<div class="mk-wrap"><table><thead><tr><th>Запрос в Google</th><th>Клики</th><th>Показы</th><th>CTR</th>'
             f'<th>Позиция</th><th>Изменение</th></tr></thead><tbody>{trs}</tbody></table></div>')
    return head + cards + table + "</section>"


VIEWS = [("ind", "Показатели"), ("cmp", "Сравнение")]


def _clean(params: dict) -> dict:
    """Параметры страницы – только из белых списков."""
    import metrika_periods
    # старые ссылки ?c=… вели в сравнение – туда и открываем
    view = params.get("v") if params.get("v") in dict(VIEWS) else ("cmp" if params.get("c") else "ind")
    period = params.get("p") if params.get("p") in {k for k, *_ in metrika_periods.PERIODS} else "month"
    mode = params.get("c") if params.get("c") in {k for k, *_ in report.MODES} else "yoy"
    return {"v": view, "p": period, "c": mode}


def render(cache: dict | None, params: dict, site: str) -> str:
    """Шапка, переключатель «Показатели | Сравнение» и выбранная вкладка."""
    import metrika_view_ind  # здесь, а не наверху: тот модуль сам импортирует этот
    q = _clean(params)
    stamp = _stamp(cache) if cache and cache.get("fetched_at") else "Данных ещё нет"
    hidden = "".join(f'<input type="hidden" name="{k}" value="{val}">' for k, val in q.items())
    bar = (f'<div class="mk-bar"><h1>Метрика и каналы</h1>'
           f'<div class="mk-fresh"><span class="mk-muted">{E(stamp)}</span>'
           f'<form class="mk-refresh" method="post" action="/admin/metrika/refresh">{hidden}'
           '<button class="mk-btn" type="submit">Обновить</button></form></div></div>')
    switch = "".join(f'<a href="/admin/metrika?v={k}" class="{"on" if k == q["v"] else ""}">{label}</a>' for k, label in VIEWS)
    parts = [bar, f'<nav class="mk-switch" aria-label="Вкладка">{switch}</nav>']
    if cache and cache.get("last_error"):
        parts.append(f'<div class="mk-err">Последнее обновление не удалось: {E(cache["last_error"])}</div>')
    if not cache or not (cache.get("modes") or cache.get("periods")):
        parts.append('<section class="panel"><h2>Данных пока нет</h2><p class="mk-sub">Нажмите «Обновить» – админка заберёт '
                     'цифры из Метрики и Search Console и сохранит их. Если не получится, причина появится выше.</p></section>')
    elif q["v"] == "ind":
        parts += metrika_view_ind.parts(cache, q["p"], site)
    else:
        parts += _compare(cache, q["c"], site)
    if cache and cache.get("errors"):
        items = "".join(f"<li>{E(e)}</li>" for e in cache["errors"][:30])
        parts.append(f'<div class="mk-err"><b>Не всё загрузилось.</b><ul style="margin:6px 0 0;padding-left:18px">{items}</ul></div>')
    return f'<style>{CSS}</style><main><div class="mk">{"".join(parts)}</div></main>{SCRIPT}'


def _compare(cache: dict, mode: str, site: str) -> list[str]:
    """Вкладка «Сравнение»: выбранный период против предыдущего или того же год назад."""
    tabs = "".join(f'<a href="/admin/metrika?v=cmp&amp;c={k}" class="{"on" if k == mode else ""}">{label}</a>'
                   for k, label, _ in report.MODES)
    parts = [f'<nav class="mk-modes" aria-label="Сравнение">{tabs}</nav>']
    m = (cache.get("modes") or {}).get(mode)
    if not m:
        return parts + ['<section class="panel"><h2>Данных для сравнения пока нет</h2><p class="mk-sub">Нажмите «Обновить».</p></section>']
    days = (dt.date.fromisoformat(m["date2"]) - dt.date.fromisoformat(m["date1"])).days + 1
    parts.append(f'<div class="mk-per"><div class="now"><small>Период</small><b>{_span(m["date1"], m["date2"])}</b>'
                 f'<small>{days} дн.</small></div><span class="vs">против</span><div><small>{E(m["prev_label"])}</small>'
                 f'<b>{_span(m["prev1"], m["prev2"])}</b><small>{"те же дни недели" if mode == "yoy" else "предыдущий период"}</small></div></div>')
    parts.append(f'<p class="mk-muted" style="margin:0">Счётчик {metrika.COUNTER} · только люди, без роботов · главная цель – '
                 'заявка · сегодняшний день не берём: Метрика его ещё досчитывает</p>')
    if cache.get("lag_days"):
        days_txt = ", ".join(_date(d, False) for d in sorted(cache["lag_days"]))
        parts.append(f'<div class="mk-warn"><b>Метрика отстаёт.</b> За {days_txt} данных меньше трети от обычного – Яндекс '
                     'ещё досчитывает. «Год к году» и «неделя к неделе» сдвинуты на последний полный день. Нажмите '
                     '«Обновить» позже.</div>')
    parts.append(_live_leads())
    parts.append(_kpis(m))
    import metrika_view_ind  # разбор целевых действий – тот же, что во вкладке «Показатели»
    parts.append(f'<style>{metrika_view_ind.CSS}</style>')
    parts.append(metrika_view_ind._actions({"summary": (m.get("summary") or {}).get("now"), "forms": m.get("forms"),
                                            "action_pages": m.get("action_pages"), "channels": m.get("channels")}))
    parts.append(_channels(m.get("channels")))
    parts.append(_series(m.get("series"), m["date1"]))
    parts.append(_pages(m.get("pages"), site))
    parts.append(_heat(m.get("heat")))
    parts.append(_gsc(cache.get("gsc"), mode))
    return parts
