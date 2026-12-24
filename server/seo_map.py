"""Карта поискового спроса сайта (перенос с EV Sibir) — уменьшенная версия технологии,
собранной для TEYES (`TEYES_SEARCH_VISIBILITY_FULL_HANDOFF_2026-10-10.md`).

Главный принцип оттуда, который переносим без изменений: у каждой внешней
метрики есть статус (`measured` / `not_collected`), а не только число.
Отсутствие данных никогда не подменяется нулём — ноль означает «проверили,
спроса нет», а не «не проверяли». Спрос по городу сайта (ключ demand_nsk) и по России —
разные срезы Wordstat, их не складывают.

Масштаб здесь другой: не 13 000 фраз конкурентного ядра, а несколько сотен
ключевых слов, которые уже лежат в keywords= страниц сайта. Реестр строится
из них, а не изобретается заново, и растёт вместе с сайтом.

Источники по состоянию на 2026-10-11:
- Ключевые слова и кластеры — из реального кода страниц (page_seo.py).
- Список реальных поисковых запросов — настоящая выгрузка Яндекс.Вебмастера
  (server/data/yandex-popular-queries.json), собрана один раз с мака через
  API, без секретов в репозитории.
- Спрос Wordstat (НСК/РФ/все регионы) и позиции в выдаче Яндекса и Google —
  XMLRiver, снапшот server/data/xmlriver-demand.json. Подключены, собраны
  10.10.2026 по тогдашнему реестру: 172 фразы. Сайт с тех пор вырос, поэтому
  у фраз новых страниц спрос ещё «не собрано» — досбор делает
  scripts/collect_demand.py (он же перезапрашивает unavailable).
- Показы Google Search Console — подключены, собраны 10.10.2026:
  measured_zero, у нового свойства домена истории показов ещё нет.
"""

import html
import json
import pathlib
import site_config

import page_seo

DATA_DIR = pathlib.Path(__file__).parent / "data"
QUERIES_SNAPSHOT = DATA_DIR / "yandex-popular-queries.json"
GOOGLE_SNAPSHOT = DATA_DIR / "google-search-console.json"
XMLRIVER_SNAPSHOT = DATA_DIR / "xmlriver-demand.json"

# Юридические и служебные страницы вне семантики — как и в TEYES, карта
# спроса касается только коммерческих/информационных страниц.
EXCLUDE_PREFIXES = ("/legal/",)
EXCLUDE_ROUTES = ("/thanks/", "/404/")

NOT_COLLECTED = {"status": "not_collected"}


def _stop_words_ratio(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / min(len(a), len(b))


def build_registry_from_site(site_root: str, routes):
    """Разворачивает keywords= каждой страницы в реестр: одна строка — одно
    уникальное ключевое слово, со списком страниц, где оно заявлено."""
    rows_by_key = {}
    order = []
    for route in routes:
        if route in EXCLUDE_ROUTES or any(route.startswith(p) for p in EXCLUDE_PREFIXES):
            continue
        data = page_seo.read_page(site_root, route)
        if not data:
            continue
        cluster = data["cluster"]
        for kw in data["keywords"]:
            phrase = kw.strip()
            key = phrase.lower()
            if not key:
                continue
            if key not in rows_by_key:
                rows_by_key[key] = {
                    "phrase": phrase,
                    "pages": [],
                    "cluster": cluster,
                    "demand_nsk": dict(NOT_COLLECTED),
                    "demand_rf": dict(NOT_COLLECTED),
                    "yandex_impressions": dict(NOT_COLLECTED),
                    "google_impressions": dict(NOT_COLLECTED),
                    "yandex_position": dict(NOT_COLLECTED),
                    "google_position": dict(NOT_COLLECTED),
                    "real_query_match": False,
                }
                order.append(key)
            if route not in rows_by_key[key]["pages"]:
                rows_by_key[key]["pages"].append(route)
    return [rows_by_key[k] for k in order]


def load_queries_snapshot():
    if not QUERIES_SNAPSHOT.is_file():
        return None
    try:
        return json.loads(QUERIES_SNAPSHOT.read_text(encoding="utf-8"))
    except ValueError:
        return None


def enrich_with_real_queries(rows, snapshot):
    """Сверяет наш реестр с реальными запросами из Яндекс.Вебмастера.

    Совпадение — не точное строковое, а по пересечению слов: разметка
    фраз в keywords= и реальные формулировки посетителей отличаются
    порядком слов и окончаниями, точное совпадение почти ничего бы
    не нашло.
    """
    if not snapshot:
        return rows, [], None
    queries = snapshot["queries"]
    matched = set()
    for row in rows:
        phrase_words = set(row["phrase"].lower().split())
        for q in queries:
            q_words = set(q.lower().split())
            if _stop_words_ratio(phrase_words, q_words) >= 0.6:
                row["real_query_match"] = True
                matched.add(q)
    extra = [q for q in queries if q not in matched]
    return rows, extra, snapshot


def load_xmlriver_snapshot():
    if not XMLRIVER_SNAPSHOT.is_file():
        return None
    try:
        return json.loads(XMLRIVER_SNAPSHOT.read_text(encoding="utf-8"))
    except ValueError:
        return None


def enrich_with_xmlriver(rows, snapshot):
    """Подмешивает спрос Wordstat (НСК/РФ) и позиции в выдаче из XMLRiver.

    Совпадение точное, не по словам: сборщик брал фразы из этого же реестра
    (seo_map.build_registry_from_site), поэтому ключи буквально совпадают.
    status=unavailable (таймаут/ошибка запроса) не трогаем — оставляем как
    есть, это не то же самое, что measured/0.
    """
    if not snapshot:
        return rows
    data = snapshot.get("phrases", {})
    for row in rows:
        src = data.get(row["phrase"])
        if not src:
            continue
        for key in ("demand_nsk", "demand_rf", "yandex_position", "google_position"):
            if key in src and src[key].get("status") in ("measured", "unavailable"):
                row[key] = src[key]
    return rows


def load_google_snapshot():
    if not GOOGLE_SNAPSHOT.is_file():
        return None
    try:
        return json.loads(GOOGLE_SNAPSHOT.read_text(encoding="utf-8"))
    except ValueError:
        return None


def enrich_with_google(rows, snapshot):
    """Подмешивает показы Google Search Console.

    Отдельный случай от Яндекса: запрос по измерению `query` вернул 0 строк
    за весь проверенный период — это не «не собрано», а честный «собрано,
    и там ноль»: домен в Search Console новый, истории показов под ним ещё
    нет. Поэтому при status=measured_zero каждая строка реестра получает
    measured/0, а не остаётся not_collected — иначе колонка выглядела бы
    так, будто Google вообще не подключали, хотя его подключили и спросили.
    """
    if not snapshot:
        return rows
    if snapshot.get("status") == "measured_zero" and not snapshot.get("rows"):
        for row in rows:
            row["google_impressions"] = {
                "status": "measured",
                "value": 0,
                "period": f'{snapshot.get("date_from","")} – {snapshot.get("date_to","")}',
            }
        return rows
    # на будущее: когда появятся реальные строки по запросам, сверяем так же,
    # как с Яндекс.Вебмастером
    by_query = {r["keys"][0].lower(): r for r in snapshot.get("rows", [])}
    for row in rows:
        phrase_words = set(row["phrase"].lower().split())
        for q_text, r in by_query.items():
            if _stop_words_ratio(phrase_words, set(q_text.split())) >= 0.6:
                row["google_impressions"] = {
                    "status": "measured",
                    "value": r.get("impressions", 0),
                    "period": f'{snapshot.get("date_from","")} – {snapshot.get("date_to","")}',
                }
    return rows


CSS = """
.sm{max-width:1120px;margin:0 auto}
.sm h1{margin:0 0 6px;font-size:22px;font-weight:600}
.sm .lead{margin:0 0 20px;font-size:14px;color:#6b7472;max-width:62ch}
.sm .cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin-bottom:20px}
.sm .card{background:#fff;border:1px solid #dfe4e3;border-radius:12px;padding:16px}
.sm .card .num{font-size:28px;font-weight:700;color:#005653;line-height:1.1}
.sm .card .lbl{font-size:12px;color:#77817e;margin-top:4px}
.sm .panel{background:#fff;border:1px solid #dfe4e3;border-radius:12px;padding:18px;margin-bottom:16px}
.sm .panel h2{margin:0 0 10px;font-size:15px;font-weight:600}
.sm .explain{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:14px;font-size:13px;color:#55605d}
.sm .explain b{display:block;color:#1e1e1e;margin-bottom:3px}
.sm .note{background:#fffaf0;border:1px solid #f0d9a8;border-radius:9px;padding:11px 13px;font-size:13px;color:#55605d;margin-top:12px}
.sm .clusters{display:flex;flex-direction:column;gap:6px}
.sm .cl-row{display:grid;grid-template-columns:220px 1fr 50px;align-items:center;gap:10px;font-size:13px}
.sm .cl-bar{display:block;height:10px;border-radius:5px;background:#005653}
.sm .cl-track{display:block;height:10px;background:#eef1f0;border-radius:5px;overflow:hidden}
.sm table.smt{width:100%;border-collapse:collapse;font-size:13px}
.sm table.smt th{text-align:left;font-size:11px;text-transform:uppercase;letter-spacing:.04em;color:#77817e;
 font-weight:600;padding:0 10px 8px 0;border-bottom:1px solid #eceff0;white-space:nowrap}
.sm table.smt td{padding:9px 10px 9px 0;border-top:1px solid #f0f3f2;vertical-align:top}
.sm table.smt td.phrase{font-weight:500;color:#1e1e1e}
.sm table.smt td.muted{color:#a8b0ad}
.sm .pg{display:inline-block;background:#eef3f1;border-radius:5px;padding:1px 6px;margin:1px 3px 1px 0;font-size:11px;color:#36423f}
.sm .nc{color:#a8b0ad;font-style:italic}
.sm .yes{color:#136c2e;font-weight:600}
.sm details.xq summary{cursor:pointer;font-size:13px;color:#005653;font-weight:500}
.sm .xq-list{margin:10px 0 0;padding-left:18px;font-size:13px;line-height:1.9;color:#36423f}
@media(max-width:700px){.sm table.smt{font-size:12px}.sm .cl-row{grid-template-columns:140px 1fr 40px}}
"""


def _explain_block() -> str:
    return f"""
<div class="panel">
  <h2>Что означает каждая колонка</h2>
  <div class="explain">
    <div><b>Кластер</b>Группа запросов, к которой отнесена фраза – считается по разделу страницы (марка, модель, документ), не угадывается отдельно для каждого слова.</div>
    <div><b>Страницы</b>На каких страницах сайта эта фраза реально стоит в keywords – можно пересекаться, одна фраза бывает нужна двум страницам.</div>
    <div><b>Реальный запрос</b>Отмечено «да», если похожая формулировка реально встретилась в выгрузке Яндекс.Вебмастера – то есть кто-то так и искал, а не только мы так думаем.</div>
    <div><b>Спрос {site_config.CITY} / РФ</b>Широкая частотность Wordstat по городу и по России отдельно – не складывать. Пока не собрано: нужен доступ к XMLRiver или Яндекс.Директ.</div>
    <div><b>Показы Яндекс / Google</b>Сколько раз страница с этим запросом показывалась в поиске за период, по данным Вебмастера и Search Console.</div>
    <div><b>Позиция</b>Отдельный замер текущей выдачи, не то же самое, что показы за период.</div>
  </div>
  <div class="note">Прочерк значит «не собрано», а не «ноль». Подменять эти поля нулями нельзя – именно это было главной ошибкой, которую разобрали на примере TEYES: 20 измеренных строк из 6 466 показывались как завершённый сбор.</div>
</div>
"""


def render_body(rows, extra_queries, snapshot, site_root_pages_count: int, google_snapshot=None, xmlriver_snapshot=None) -> str:
    clusters = {}
    for r in rows:
        clusters[r["cluster"]] = clusters.get(r["cluster"], 0) + 1
    cl_sorted = sorted(clusters.items(), key=lambda kv: -kv[1])
    cl_max = cl_sorted[0][1] if cl_sorted else 1

    matched_count = sum(1 for r in rows if r["real_query_match"])

    cards = f"""
<div class="cards">
  <div class="card"><div class="num">{len(rows)}</div><div class="lbl">ключевых слов в реестре</div></div>
  <div class="card"><div class="num">{len(clusters)}</div><div class="lbl">кластеров</div></div>
  <div class="card"><div class="num">{matched_count}</div><div class="lbl">подтверждены реальным запросом</div></div>
  <div class="card"><div class="num">{len(extra_queries)}</div><div class="lbl">реальных запросов вне реестра</div></div>
</div>
"""

    cl_rows = "".join(
        f'<div class="cl-row"><span>{html.escape(name)}</span>'
        f'<span class="cl-track"><span class="cl-bar" style="width:{int(100*n/cl_max)}%"></span></span>'
        f'<span>{n}</span></div>'
        for name, n in cl_sorted
    )

    def fmt_cell(metric: dict) -> str:
        if metric.get("status") == "measured":
            return str(metric.get("value", "–"))
        if metric.get("status") == "unavailable":
            return '<span class="nc" title="таймаут или ошибка запроса к источнику">ошибка запроса</span>'
        if metric.get("status") == "skipped":
            return '<span class="nc">не проверяли</span>'
        return '<span class="nc">не собрано</span>'

    def fmt_position(metric: dict) -> str:
        if metric.get("status") == "measured":
            pos = metric.get("position")
            depth = metric.get("checked_depth", 10)
            if pos:
                return f'<b style="color:var(--ok,#136c2e)">{pos}</b>'
            return f'<span class="nc">вне топ-{depth}</span>'
        if metric.get("status") == "unavailable":
            return '<span class="nc" title="таймаут или ошибка запроса к источнику">ошибка запроса</span>'
        if metric.get("status") == "skipped":
            return f'<span class="nc" title="{html.escape(metric.get("reason",""))}">не проверяли</span>'
        return '<span class="nc">не собрано</span>'

    rows_sorted = sorted(rows, key=lambda r: (not r["real_query_match"], r["cluster"], r["phrase"]))
    table_rows = []
    for r in rows_sorted:
        pages_html = "".join(f'<span class="pg">{html.escape(p)}</span>' for p in r["pages"])
        match_html = '<span class="yes">да</span>' if r["real_query_match"] else '<span class="muted">–</span>'
        table_rows.append(
            f'<tr><td class="phrase">{html.escape(r["phrase"])}</td>'
            f'<td>{html.escape(r["cluster"])}</td>'
            f'<td>{pages_html}</td>'
            f'<td>{match_html}</td>'
            f'<td class="muted">{fmt_cell(r["demand_nsk"])}</td>'
            f'<td class="muted">{fmt_cell(r["demand_rf"])}</td>'
            f'<td class="muted">{fmt_cell(r["yandex_impressions"])}</td>'
            f'<td class="muted">{fmt_cell(r["google_impressions"])}</td>'
            f'<td class="muted">{fmt_position(r["yandex_position"])}</td>'
            f'<td class="muted">{fmt_position(r["google_position"])}</td></tr>'
        )

    snap_note = ""
    if snapshot:
        snap_note = (
            f'Список реальных запросов – выгрузка Яндекс.Вебмастера за '
            f'{html.escape(snapshot.get("date_from",""))} – {html.escape(snapshot.get("date_to",""))}, '
            f'снято {html.escape(snapshot.get("collected_at",""))}. '
            f'{html.escape(snapshot.get("note",""))}'
        )

    google_note = ""
    if google_snapshot and google_snapshot.get("status") == "measured_zero":
        google_note = f"""
<div class="note" style="margin-top:0">
  <b>Google Search Console подключён и проверен</b> ({html.escape(google_snapshot.get("date_from",""))} – {html.escape(google_snapshot.get("date_to",""))}):
  показов – 0 по всем запросам. Это измеренный ноль, не «не собрано»: {html.escape(google_snapshot.get("note",""))}
</div>
"""

    xmlriver_note = ""
    if xmlriver_snapshot:
        phrases_data = xmlriver_snapshot.get("phrases", {})
        measured = sum(1 for p in phrases_data.values() if p.get("demand_nsk", {}).get("status") == "measured")
        with_demand = sum(
            1 for p in phrases_data.values()
            if p.get("demand_nsk", {}).get("status") == "measured" and p["demand_nsk"].get("value", 0) > 0
        )
        in_top_yandex = sum(
            1 for p in phrases_data.values()
            if p.get("yandex_position", {}).get("status") == "measured" and p["yandex_position"].get("position")
        )
        in_top_google = sum(
            1 for p in phrases_data.values()
            if p.get("google_position", {}).get("status") == "measured" and p["google_position"].get("position")
        )
        serp_checked = sum(1 for p in phrases_data.values() if p.get("yandex_position", {}).get("status") == "measured")
        xmlriver_note = f"""
<div class="note" style="margin-top:0">
  <b>Спрос Wordstat и позиции в выдаче собраны через XMLRiver</b> ({html.escape(xmlriver_snapshot.get("collected_at",""))}):
  измерен спрос по городу по {measured} из {len(phrases_data)} слов, у {with_demand} спрос больше нуля.
  Позиции проверены только для них (экономия бюджета, как у TEYES): в топ-10 Яндекса сайт нашёлся
  по {in_top_yandex} из {serp_checked}, в топ-9 Google – по {in_top_google}. Это честный текущий результат,
  не ошибка подсчёта: домен новый, страницы ещё не успели набрать позиции.
</div>
"""

    extra_html = ""
    if extra_queries:
        items = "".join(f"<li>{html.escape(q)}</li>" for q in extra_queries)
        extra_html = f"""
<div class="panel">
<details class="xq">
<summary>Реальные запросы, которых нет ни в одной странице ({len(extra_queries)})</summary>
<p style="margin:10px 0 0;font-size:13px;color:#55605d">По ним кто-то реально находил сайт, но ни на одной странице такого ключевого слова не заявлено – возможный пробел в семантике, не точка роста автоматически.</p>
<ul class="xq-list">{items}</ul>
</details>
</div>
"""

    return f"""<main><div class="sm">
<h1>Карта поискового спроса</h1>
<p class="lead">Реестр ключевых слов сайта {site_config.BRAND_SHORT} ({site_root_pages_count} страниц), сверенный с реальными поисковыми запросами. Архитектура и дисциплина – по технологии, собранной для TEYES; масштаб – под наш сайт.</p>

{cards}
{google_note}
{xmlriver_note}

<div class="panel">
  <h2>Кластеры по числу ключевых слов</h2>
  <div class="clusters">{cl_rows}</div>
</div>

{_explain_block()}

<div class="panel">
  <h2>Реестр ({len(rows)})</h2>
  <p style="margin:0 0 12px;font-size:13px;color:#55605d">{snap_note}</p>
  <div style="overflow-x:auto">
  <table class="smt">
    <tr><th>Запрос</th><th>Кластер</th><th>Страницы</th><th>Реальный запрос</th>
    <th>Спрос {site_config.CITY}</th><th>Спрос РФ</th><th>Показы Яндекс</th><th>Показы Google</th>
    <th>Позиция Яндекс</th><th>Позиция Google</th></tr>
    {"".join(table_rows)}
  </table>
  </div>
</div>

{extra_html}
</div></main>"""
