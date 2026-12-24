"""Скрипт экрана «Позиции» – перенос кабинета TEYES Sibir один в один (владелец 18.10.2026: «самая правильная –
как в TEYES Сибирь»): ~/Documents/teyes-sibir-kod/site/src/islands/admin/Positions.tsx и WmMonth.tsx (коммит b096bc17).
Preact там, обычный JS здесь: данные – JSON из positions_view.render (#ps-data), весь текст – через textContent.
Отличие от TEYES: снимок XMLRiver у EV – до 30-го места; «подтянуть» – места 4–20, «нас нет» – нет в топ-20.
"""

SCRIPT = r"""
(function () {
  var D = JSON.parse(document.getElementById('ps-data').textContent);
  var root = document.getElementById('ps-root');
  var RARE = 5, PAGE = 300;
  var ENG = { yandex: 'Яндекс', google: 'Google' };
  var SOURCE = { yandex: 'Яндекс Вебмастер', google: 'Google Search Console' };
  var CTR = [0, 0.28, 0.15, 0.11, 0.08, 0.06, 0.05, 0.04, 0.03, 0.03, 0.02];
  var TOP3 = (CTR[1] + CTR[2] + CTR[3]) / 3;
  var S = { tab: 'pos', eng: 'yandex', mreg: null, wkey: null, only: 'all', kind: 'all', dir: '', limit: PAGE,
            nOnly: 'all', nDir: '' };

  function h(tag, attrs) {
    var el = document.createElement(tag);
    for (var k in attrs || {}) {
      if (k === 'on') el.addEventListener('click', function (f) { return function (ev) { ev.preventDefault(); f(); }; }(attrs[k]));
      else if (attrs[k] != null && attrs[k] !== false) el.setAttribute(k, attrs[k]);
    }
    for (var i = 2; i < arguments.length; i++) add(el, arguments[i]);
    return el;
  }
  function add(el, c) {
    if (c == null || c === false || c === '') return;
    if (Array.isArray(c)) { c.forEach(function (x) { add(el, x); }); return; }
    el.appendChild(typeof c === 'object' ? c : document.createTextNode(String(c)));
  }
  var num = function (n) { return Number(n || 0).toLocaleString('ru-RU'); };
  var pos = function (p) { return p == null ? '–' : p.toFixed(1).replace('.', ','); };
  var dm = function (iso) { return iso.slice(8, 10) + '.' + iso.slice(5, 7) + '.' + iso.slice(2, 4); };
  var inTop = function (p, n) { return p != null && p < n + 1; };
  var cls = function (p) { return p == null ? 'out' : inTop(p, 3) ? 't3' : inTop(p, 10) ? 't10' : inTop(p, 30) ? 't30' : 'out'; };
  var sum = function (a) { return a.reduce(function (s, x) { return s + x; }, 0); };
  function seg(list, cur, set, label) {
    return h('nav', { 'class': 'ps-seg', 'aria-label': label }, list.map(function (x) {
      return h('a', { href: '#', 'class': x[0] === cur ? 'on' : '', on: function () { set(x[0]); draw(); } }, x[1]);
    }));
  }
  function kpis(list) {
    return h('section', { 'class': 'ps-kpis' }, list.map(function (k) {
      return h('div', { 'class': 'ps-kpi' }, h('span', { 'class': 'ps-muted' }, k[0]), h('b', null, k[1]), h('span', { 'class': 'ps-d' }, k[2]));
    }));
  }
  var uniq = function (a) { return a.filter(function (x, i) { return a.indexOf(x) === i; }); };

  /* Нейросети – AiView */
  function aiView() {
    var ai = D.ai;
    if (!ai) return h('section', { 'class': 'ps-note' }, 'Прогона по нейросетям ещё не было.');
    return [
      h('p', { 'class': 'ps-muted', style: 'margin:0' }, 'Прогон ' + ai.date + ': вопросы, которые задаёт клиент, – называет ли нейросеть ' +
        'EV Service (Evolution Car Service) или сайт evolutioncarservice.ru. Наведите на ячейку – кусок ответа.' +
        (ai.cost_usd != null ? ' Стоимость прогона – ' + String(ai.cost_usd).replace('.', ',') + ' $.' : '')),
      kpis(ai.models.map(function (m) { return [m, (ai.summary[m] || 0) + ' из ' + ai.rows.length, 'ответов называют нас']; })),
      h('div', { 'class': 'ps-wrap' }, h('table', null,
        h('thead', null, h('tr', null, h('th', { 'class': 'l' }, 'Вопрос'), ai.models.map(function (m) { return h('th', null, m); }))),
        h('tbody', null, ai.rows.map(function (r) {
          return h('tr', null, h('td', { 'class': 'q l' }, r.question), ai.models.map(function (m) {
            var a = r.answers[m] || {};
            var tip = [a.snippet, a.sources && a.sources.length ? 'Источники: ' + a.sources.join(', ') : ''].filter(Boolean).join('\n\n');
            return a.error ? h('td', { 'class': 'p err', title: a.error }, '?')
              : a.mentioned ? h('td', { 'class': 'p t10', title: tip }, 'да' + (a.linked ? ' · ссылка' : ''))
              : h('td', { 'class': 'p out', title: tip }, 'нет');
          }));
        }))))
    ];
  }

  /* Прогноз трафика по снимку Новосибирска */
  var ctr = function (p) { return p == null ? 0 : p <= 10 ? CTR[p] : p <= 20 ? 0.01 : 0; };
  var spot = function (r, e) { return r[e]; };
  var place = function (r, e) { var s = r[e]; return s && s.position != null && s.position <= 20 ? s.position : null; };
  var now = function (r, e) { return Math.round((r.demand || 0) * ctr(place(r, e))); };
  var gain = function (r, e) { return Math.max(0, Math.round((r.demand || 0) * TOP3) - now(r, e)); };
  function nskTiles(rows, e) {
    var got = rows.filter(function (r) { return spot(r, e); });
    var p = got.map(function (r) { return place(r, e); }).filter(function (x) { return x != null; });
    return { checked: got.length, top3: p.filter(function (x) { return x <= 3; }).length, top10: p.filter(function (x) { return x <= 10; }).length,
      avg: p.length ? sum(p) / p.length : null, all: p,
      demandTop3: sum(got.filter(function (r) { var x = place(r, e); return x != null && x <= 3; }).map(function (r) { return r.demand || 0; })) };
  }
  function nskTotal() {
    var n = D.nsk, y = nskTiles(n.rows, 'yandex'), g = nskTiles(n.rows, 'google');
    var sp = function (a, b) { return 'Яндекс ' + a + ' · Google ' + b; };
    var all = y.all.concat(g.all);
    var when = n.measured_to ? 'Замер ' + dm(n.measured_from) + (n.measured_from !== n.measured_to ? ' – ' + dm(n.measured_to) : '') : 'Замера ещё нет';
    return [
      h('p', { 'class': 'ps-muted', style: 'margin:0' }, h('b', null, 'Новосибирск, Яндекс + Google вместе – снимок выдачи XMLRiver.'),
        ' ' + when + ' · выдача как у человека в Новосибирске, компьютер, топ-20.'),
      kpis([
        ['Запросов проверено', num(y.checked + g.checked), sp(num(y.checked), num(g.checked))],
        ['В топ-3', num(y.top3 + g.top3), sp(num(y.top3), num(g.top3))],
        ['В топ-10', num(y.top10 + g.top10), sp(num(y.top10), num(g.top10))],
        ['Средняя позиция', pos(all.length ? sum(all) / all.length : null), 'по найденным в топ-20 · ' + sp(pos(y.avg), pos(g.avg))],
        ['Спрос по запросам из топ-3', num(y.demandTop3 + g.demandTop3), 'в месяц в Новосибирске · ' + sp(num(y.demandTop3), num(g.demandTop3))]
      ])
    ];
  }

  /* Главный счётчик за месяц по региону – MonthTotal */
  function monthTotal() {
    var months = D.months || [];
    var regions = [];
    months.forEach(function (m) { if (!regions.some(function (r) { return r[0] === m.region; })) regions.push([m.region, m.name]); });
    if (!regions.length) return null;
    if (S.mreg == null || !regions.some(function (r) { return r[0] === S.mreg; })) S.mreg = regions[0][0];
    var pick = function (e) { return months.filter(function (m) { return m.engine === e && m.region === S.mreg; })[0] || null; };
    var y = pick('yandex'), g = pick('google');
    var rows = function (w) { return w ? w.rows : []; };
    var cnt = function (w, f) { return rows(w).filter(f).length; };
    var part = function (name, w, v) { return name + ' ' + (w ? num(v) : 'нет замера'); };
    var both = function (f) { return [num(cnt(y, f) + cnt(g, f)), part('Яндекс', y, cnt(y, f)) + ' · ' + part('Google', g, cnt(g, f))]; };
    var clicks = function (w) { return sum(rows(w).map(function (r) { return r.clicks; })); };
    var GOOGLE = [0, 225];
    var missing = function (name, w) {
      return w ? '' : name === 'Google' && GOOGLE.indexOf(S.mreg) < 0
        ? ' Google городов и областей не отдаёт – здесь только Яндекс.' : ' ' + name + ': замер за этот месяц ещё не загружен.';
    };
    var name = regions.filter(function (r) { return r[0] === S.mreg; })[0][1];
    var k = [
      ['Запросов с показами', both(function () { return true; })],
      ['Брендовые', both(function (r) { return r.brand; })],
      ['Редкие', both(function (r) { return !r.brand && r.impressions < RARE; })],
      ['В топ-3', both(function (r) { return inTop(r.position, 3); })],
      ['В топ-10', both(function (r) { return inTop(r.position, 10); })],
      ['Кликов', [num(clicks(y) + clicks(g)), part('Яндекс', y, clicks(y)) + ' · ' + part('Google', g, clicks(g))]]
    ];
    return [
      regions.length > 1 ? seg(regions, S.mreg, function (v) { S.mreg = v; }, 'Регион счётчика') : null,
      h('p', { 'class': 'ps-muted', style: 'margin:0' }, h('b', null, 'Всего за месяц, Яндекс + Google – ' + name + '.'),
        (y ? ' Яндекс – Вебмастер ' + dm(y.date_from) + ' – ' + dm(y.date_to) + '.' : '') + missing('Яндекс', y) +
        (g ? ' Google – Search Console ' + dm(g.date_from) + ' – ' + dm(g.date_to) + '.' : '') + missing('Google', g) +
        ' Один запрос в двух поисковиках считается дважды. Редкие – меньше ' + RARE + ' показов за месяц.'),
      kpis(k.map(function (x) { return [x[0], x[1][0], x[1][1]]; }))
    ];
  }

  /* Месяц к прошлому месяцу по поисковику и региону – WmMonth */
  function wmMonth() {
    var list = (D.months || []).filter(function (m) { return m.engine === S.eng; });
    var views = list.length ? list.map(function (m) { return { key: String(m.region), label: m.name, title: SOURCE[S.eng] + ', ' + m.name, wm: m }; })
      : [{ key: 'none', label: '', title: SOURCE[S.eng], wm: null }];
    var view = views.filter(function (v) { return v.key === S.wkey; })[0] || views[0];
    var wm = view.wm;
    var tabs = views.length > 1 ? seg(views.map(function (v) { return [v.key, v.label]; }), view.key,
      function (k) { S.wkey = k; S.only = 'all'; S.dir = ''; S.limit = PAGE; }, 'Регион') : null;
    // Вебмастер с 08.10.2026 не отдаёт статистику запросов ни по одному нашему сайту
    // (сбой у Яндекса после аварии дата-центров; проверено по API 16.11.2026) –
    // пишем это прямо, а не «замера нет» (владелец 16.11: «Яндекс, почему нет цифр?»).
    var stale = S.eng === 'yandex' && wm && (Date.now() - new Date(wm.date_to + 'T00:00:00').getTime()) / 864e5 > 21;
    var why = h('div', { 'class': 'ps-note' }, S.eng === 'yandex'
      ? 'Яндекс Вебмастер не отдаёт статистику запросов после 08.10.2026 – сбой у Яндекса, так у всех наших сайтов (проверено по API 16.11.2026). ' +
        (wm ? 'Ниже – последний полный месяц, ' + dm(wm.date_from) + ' – ' + dm(wm.date_to) + '. ' : '') +
        'Свежие места в Яндексе – в снимке XMLRiver (кнопка «Обновить» сверху).'
      : view.title + ': замера за месяц ещё нет.');
    if (!wm) return [tabs, why];
    var avg = function (rs) { var w = sum(rs.map(function (r) { return r.impressions; })); return w ? sum(rs.map(function (r) { return r.position * r.impressions; })) / w : null; };
    var span = function (p) { return dm(p.date_from) + ' – ' + dm(p.date_to); };
    var shift = function (r) { return r.prev_position == null ? null : Math.round((r.prev_position - r.position) * 10) / 10; };
    var isKind = function (k) { return function (r) { return k === 'all' || (k === 'brand' ? r.brand : k === 'plain' ? !r.brand && r.impressions >= RARE : !r.brand && r.impressions < RARE); }; };
    var was = wm.prev ? wm.rows.filter(function (r) { return r.prev_position != null; })
      .map(function (r) { return { position: r.prev_position, impressions: r.prev_impressions || 0, clicks: r.prev_clicks || 0, brand: r.brand }; }).concat(wm.gone) : null;
    var d = function (a, b) { if (b == null) return ''; var x = a - b; return x === 0 ? 'без изменений' : (x > 0 ? '▲ +' : '▼ ') + num(Math.round(x * 10) / 10) + ' к прошлому месяцу'; };
    var top = function (rs, n) { return rs.filter(function (r) { return inTop(r.position, n); }).length; };
    var shows = function (rs) { return sum(rs.map(function (r) { return r.impressions; })); };
    var clicks = function (rs) { return sum(rs.map(function (r) { return r.clicks; })); };
    var brand = wm.rows.filter(isKind('brand')), rare = wm.rows.filter(isKind('rare'));
    var k = [
      ['Запросов с показами', num(wm.rows.length), d(wm.rows.length, was && was.length)],
      ['Брендовые', num(brand.length), num(shows(brand)) + ' показов · ' + num(clicks(brand)) + ' кликов'],
      ['Редкие', num(rare.length), 'меньше ' + RARE + ' показов за месяц · ' + num(shows(rare)) + ' показов'],
      ['Показов', num(shows(wm.rows)), d(shows(wm.rows), was ? shows(was) : null)],
      ['Кликов', num(clicks(wm.rows)), d(clicks(wm.rows), was ? clicks(was) : null) || 'переходов на сайт'],
      ['В топ-3', num(top(wm.rows, 3)), d(top(wm.rows, 3), was ? top(was, 3) : null)],
      ['В топ-10', num(top(wm.rows, 10)), d(top(wm.rows, 10), was ? top(was, 10) : null)],
      ['Средняя позиция', pos(avg(wm.rows)), was ? 'была ' + pos(avg(was)) + ' · с весом по показам' : 'с весом по показам']
    ];
    var keep = function (r) {
      var s = shift(r), o = S.only;
      return o === 'all' || (o === 'near' ? r.position >= 4 && r.position < 21 : o === 'top' ? inTop(r.position, 3)
        : o === 'up' ? s != null && s >= 1 : o === 'down' ? s != null && s <= -1 : o === 'new' ? r.prev_position == null : false);
    };
    var dirs = uniq(wm.rows.map(function (r) { return r.direction; }));
    var rows = wm.rows.filter(function (r) { return (!S.dir || r.direction === S.dir) && isKind(S.kind)(r) && keep(r); });
    if (S.only === 'up' || S.only === 'down') rows.sort(function (a, b) { return Math.abs(shift(b)) - Math.abs(shift(a)); });
    var gone = wm.gone.filter(isKind(S.kind));
    var filters = [['all', 'Все'], ['near', 'Места 4–20 – подтянуть'], ['top', 'Топ-3 – держать']].concat(wm.prev
      ? [['up', 'Выросли'], ['down', 'Упали'], ['new', 'Новые'], ['gone', 'Пропали (' + num(gone.length) + ')']] : []);
    var kinds = [['all', 'Все запросы'], ['brand', 'Брендовые'], ['plain', 'Небрендовые от ' + RARE + ' показов'], ['rare', 'Редкие']];
    var reset = function (f) { return function (v) { f(v); S.limit = PAGE; }; };
    var table;
    if (S.only === 'gone') {
      table = h('table', null, h('thead', null, h('tr', null, h('th', { 'class': 'l' }, 'Запрос, по которому были показы в прошлом месяце, а в этом нет'),
        h('th', null, 'Показов было'), h('th', null, 'Место было'))),
        h('tbody', null, gone.slice(0, S.limit).map(function (r) {
          return h('tr', { 'class': !r.brand && r.impressions < RARE ? 'ps-rare' : '' }, h('td', { 'class': 'q l' }, r.query, r.brand ? h('span', { 'class': 'mark brand' }, 'бренд') : null),
            h('td', null, num(r.impressions)), h('td', { 'class': 'p ' + cls(r.position) }, pos(r.position)));
        }), gone.length ? null : h('tr', null, h('td', { colspan: 3, 'class': 'ps-muted' }, 'Нет запросов'))));
    } else {
      table = h('table', null, h('thead', null, h('tr', null, h('th', { 'class': 'l' }, 'Запрос'), h('th', null, 'Показы'), h('th', null, 'Клики'),
        h('th', null, 'Ср. место'), wm.prev ? h('th', null, 'Было') : null)),
        h('tbody', null, rows.slice(0, S.limit).map(function (r) {
          var s = shift(r);
          return h('tr', { 'class': !r.brand && r.impressions < RARE ? 'ps-rare' : '' },
            h('td', { 'class': 'q l' }, r.query, r.brand ? h('span', { 'class': 'mark brand' }, 'бренд') : r.impressions < RARE ? h('span', { 'class': 'mark rare' }, 'редкий') : null,
              h('small', null, r.direction)),
            h('td', null, num(r.impressions), r.prev_impressions != null && r.prev_impressions !== r.impressions ? h('small', { 'class': 'ps-muted' }, ' было ' + num(r.prev_impressions)) : null),
            h('td', null, num(r.clicks)),
            h('td', { 'class': 'p ' + cls(r.position) }, pos(r.position), s != null && Math.abs(s) >= 1 ? h('sup', { 'class': s > 0 ? 'ps-d up' : 'ps-d down' }, s > 0 ? '+' + pos(s) : pos(s)) : null),
            wm.prev ? h('td', { 'class': 'ps-muted' }, r.prev_position == null ? 'новый' : pos(r.prev_position)) : null);
        }), rows.length ? null : h('tr', null, h('td', { colspan: 5, 'class': 'ps-muted' }, 'Нет запросов'))));
    }
    var total = S.only === 'gone' ? gone.length : rows.length;
    return [
      tabs,
      stale ? why : null,
      h('p', { 'class': 'ps-muted', style: 'margin:0' }, h('b', null, view.title + ' за ' + span(wm)),
        (wm.prev ? ' – сравнение с ' + span(wm.prev) + '.' : ' – прошлого месяца для сравнения нет.') +
        ' Все запросы, по которым сайт показывался, вместе с редкими. Брендовые – EV Service / Evolution в любом написании, ' +
        'адрес на Сухарной и телефон. Средняя позиция за месяц по всем показам.'),
      kpis(k),
      h('div', { 'class': 'ps-row' }, seg(kinds, S.kind, reset(function (v) { S.kind = v; }), 'Тип запросов'),
        seg(filters, S.only, reset(function (v) { S.only = v; }), 'Показать'),
        S.only !== 'gone' && dirs.length > 1 ? seg([['', 'Все направления']].concat(dirs.map(function (x) { return [x, x]; })), S.dir,
          reset(function (v) { S.dir = v; }), 'Направление') : null),
      h('div', { 'class': 'ps-wrap' }, table),
      total > S.limit ? h('p', { 'class': 'ps-muted', style: 'margin:0' }, 'Показано ' + num(S.limit) + ' из ' + num(total) + ' · ',
        h('a', { href: '#', on: function () { S.limit += PAGE * 3; draw(); } }, 'показать ещё')) : null
    ];
  }

  /* Снимок по Новосибирску: подтянуть / нас нет / держать – NskView */
  function nskView() {
    var n = D.nsk, e = S.eng;
    var dirs = uniq(n.rows.map(function (r) { return r.direction; }));
    var rows = n.rows.filter(function (r) { return r[e] && (!S.nDir || r.direction === S.nDir); }).filter(function (r) {
      var p = place(r, e), o = S.nOnly;
      return o === 'all' || (o === 'top' ? p != null && p <= 3 : o === 'near' ? p != null && p > 3 && p <= 20 : p == null);
    });
    var HINT = {
      all: 'Все запросы со спросом в Новосибирске, по которым есть замер.',
      near: 'Места 4–20: страница уже в выдаче – подтянуть её до топ-3 быстрее всего. Сортировка – по прибавке людей.',
      none: 'Нас нет в топ-20: нужна своя страница под запрос или серьёзная доработка существующей.',
      top: 'Уже в топ-3: удерживать – не ломать страницу, обновлять цены и фото.'
    };
    if (S.nOnly === 'near' || S.nOnly === 'none') rows.sort(function (a, b) { return gain(b, e) - gain(a, e); });
    var sumNow = sum(rows.map(function (r) { return now(r, e); })), sumGain = sum(rows.map(function (r) { return gain(r, e); }));
    return [
      h('div', { 'class': 'ps-row' },
        seg([['all', 'Все'], ['near', 'Рядом с топом – подтянуть'], ['none', 'Спрос есть – нас нет'], ['top', 'Уже в топе – держать']],
          S.nOnly, function (v) { S.nOnly = v; }, 'Показать'),
        seg([['', 'Все направления']].concat(dirs.map(function (x) { return [x, x]; })), S.nDir, function (v) { S.nDir = v; }, 'Направление')),
      h('p', { 'class': 'ps-muted', style: 'margin:0' }, HINT[S.nOnly] + ' В списке ' + num(rows.length) + ' запросов: сейчас дают ≈ ',
        h('b', null, num(sumNow)), ' чел. в месяц, в топ-3 добавят ≈ ', h('b', null, num(sumGain)), '.'),
      h('div', { 'class': 'ps-wrap' }, h('table', null,
        h('thead', null, h('tr', null, h('th', { 'class': 'l' }, 'Запрос · страница в выдаче'), h('th', null, 'Спрос в НСК, мес.'),
          h('th', null, ENG[e] + ', место'), h('th', null, 'Было'), h('th', null, 'Сейчас, чел./мес.'), h('th', null, '+ в топ-3'))),
        h('tbody', null, rows.map(function (r) {
          var s = r[e], p = s.position;
          var dd = p != null && s.prev != null ? s.prev - p : null;
          var url = s.url && /^https?:\/\//.test(s.url) ? s.url : null;
          return h('tr', null,
            h('td', { 'class': 'q l' }, r.query, h('small', null, r.direction, url ? ' · ' : '', url ? h('a', { href: url, target: '_blank', rel: 'noopener' }, url.replace(/^https?:\/\/(www\.)?/, '')) : null)),
            h('td', null, r.demand == null ? '–' : num(r.demand)),
            h('td', { 'class': 'p ' + cls(p) }, p != null ? String(p) : 'нет в топ-' + (s.depth >= 30 ? 30 : s.depth >= 20 ? 20 : s.depth || 20),
              dd != null && Math.abs(dd) >= 1 ? h('sup', { 'class': dd > 0 ? 'ps-d up' : 'ps-d down' }, dd > 0 ? '+' + dd : String(dd)) : null),
            h('td', { 'class': 'ps-muted' }, s.had_prev ? (s.prev != null ? String(s.prev) : 'нет') : '–'),
            h('td', null, num(now(r, e))), h('td', null, h('b', null, gain(r, e) ? '+' + num(gain(r, e)) : '–')));
        }), rows.length ? null : h('tr', null, h('td', { colspan: 6, 'class': 'ps-muted' }, 'Нет запросов')))))
    ];
  }

  // Кнопка «Обновить» и окно о платности. Владелец 07.11.2026: «срезу что через
  // XMLRiver – по кнопке ОБНОВИТЬ в разделе позиции, там надо выдать окно
  // предупреждения и согласия, что операция платная; и если нет привязки
  // XMLRiver, то сказать, что её нет».
  // Галочка в окне – вежливость, а не защита: согласие и число обращений из
  // сметы проверяет сервер (positions.start_paid).
  function money(n) { return Number(n || 0).toFixed(2).replace('.', ',') + ' ₽'; }

  // Ход съёма: кнопка показывает «Идёт съём» и не нажимается, пока работа идёт.
  // Владелец 08.11.2026: «ссылка обновить должна менять статус на "Идёт работа"
  // и не активной быть; а когда нажимаю Запуск съём, окно должно выскакивать,
  // что процесс запустил». До этого экран о ходе работы не знал ничего.
  var RUN = D.run || { running: false };

  function runBox() {
    var box = h('div', { 'class': 'ps-fresh', id: 'ps-run' });
    paint(box);
    return box;
  }

  function paint(box) {
    box.replaceChildren();
    var c = D.cost || {}, linked = (D.paid || {}).xmlriver;
    if (RUN.running) {
      var t = RUN.total ? ' ' + num(RUN.done) + ' из ' + num(RUN.total) + ' (' + RUN.percent + '%)' : '';
      add(box, [
        h('button', { 'class': 'ps-btn', disabled: 'disabled' }, 'Идёт работа'),
        h('span', { 'class': 'ps-muted' }, 'съём идёт' + t + ' – можно закрыть страницу, работа не прервётся')
      ]);
      return;
    }
    if (!linked) {
      add(box, [
        h('button', { 'class': 'ps-btn', disabled: 'disabled', title: 'Нет привязки XMLRiver' }, 'Обновить'),
        h('span', { 'class': 'ps-muted' }, 'XMLRiver не привязан – съём недоступен. Привязка в '),
        h('a', { href: '/admin/settings' }, 'настройках')
      ]);
      return;
    }
    add(box, askButton(c));
  }

  // Спрашиваем сервер о ходе работы: пока съём идёт – каждые 5 секунд, иначе
  // каждые 30. Без этого человек не видит, закончилось ли, и жмёт кнопку снова.
  function watch() {
    fetch('/admin/positions/status', { cache: 'no-store' })
      .then(function (r) { return r.json(); })
      .then(function (s) {
        var was = RUN.running;
        RUN = s;
        var box = document.getElementById('ps-run');
        // Окно сметы живёт внутри блока: перерисовка выкидывала открытое окно
        // каждые 30 секунд, пока человек читал смету (поймано 08–16.11.2026).
        // Пока окно открыто и съём не начался – блок не трогаем.
        var open = box && box.querySelector('dialog[open]');
        if (box && !(open && !s.running)) paint(box);
        // Съём кончился – показываем кнопку «Посмотреть цифры», а не перезагружаем
        // страницу сами: автоматический reload при расхождении данных и статуса
        // уходит в цикл перезагрузок, это поймано на проверке 08.11.2026.
        if (was && !s.running && box) {
          add(box, h('a', { 'class': 'ps-btn', href: location.pathname + '?e=' + S.eng,
                            style: 'text-decoration:none' }, 'Съём закончился – посмотреть цифры'));
        }
        setTimeout(watch, s.running ? 5000 : 30000);
      })
      .catch(function () { setTimeout(watch, 30000); });
  }

  function askButton(c) {
    var dlg = h('dialog', { 'class': 'ps-ask', id: 'ps-ask' },
      h('h3', null, 'Это платный съём'),
      h('p', null, 'Снимем места в Яндексе и Google по Новосибирску: ' + num(c.queries) +
        ' запросов, ' + num(c.requests) + ' обращений к XMLRiver.'),
      h('p', null, h('b', null, 'Примерно ' + money(c.rub)),
        ' — по ' + String(c.per_request).replace('.', ',') + ' ₽ за обращение (цена сверена ' + c.checked + ').'),
      h('p', { 'class': 'ps-muted' }, 'Съём идёт в фоне 1–2 часа. Деньги списывает XMLRiver со своего баланса, ' +
        'точная сумма — в его кабинете.'),
      h('form', { method: 'post', action: '/admin/positions/run', id: 'ps-ask-form' },
        h('input', { type: 'hidden', name: 'e', value: S.eng }),
        h('input', { type: 'hidden', name: 'requests', value: String(c.requests || 0) }),
        h('input', { type: 'hidden', name: 'confirm', value: 'да' }),
        h('div', { 'class': 'ps-ask-row' },
          h('button', { 'class': 'ps-btn', type: 'submit' }, 'Снять, я согласен на расход'),
          h('button', { 'class': 'ps-thin', type: 'button', on: function () { dlg.close(); } }, 'Отмена'))));
    // Сразу после нажатия – окно «Съём запускается», кнопка гаснет. Без этого
    // ответ сервера шёл секунды, человек жал ещё и ещё (владелец 16.11.2026:
    // «СРАЗУ ПОСЛЕ НАЖАТИЯ ПОСТАВЬ ПОПАП ЧТО СБОР ИДЁТ»).
    var form = dlg.querySelector('form');
    form.addEventListener('submit', function (ev) {
      if (form.dataset.sent) { ev.preventDefault(); return; }
      form.dataset.sent = '1';
      dlg.replaceChildren(
        h('h3', null, 'Съём запускается…'),
        h('p', null, 'Запрос ушёл на сервер, через пару секунд страница покажет ход работы.'),
        h('p', { 'class': 'ps-muted' }, 'Нажимать ещё раз не нужно. Съём идёт в фоне 1–2 часа, страницу можно закрыть.'),
        form);
      form.style.display = 'none';
    });
    return [
      h('button', { 'class': 'ps-btn', on: function () { dlg.showModal(); } }, 'Обновить'),
      h('span', { 'class': 'ps-muted' }, 'платно, примерно ' + money(c.rub)), dlg];
  }

  // Окно с итогом запуска. Раньше результат приходил только строкой в адресе
  // страницы, и человек его не замечал – владелец 08.11.2026: «когда нажимаю
  // Запуск съём, у меня окно поп-ап должно выскакивать, что процесс запустил».
  function showResult(text) {
    var ok = /запущен/i.test(text), busy = /уже идёт/i.test(text);
    var dlg = h('dialog', { 'class': 'ps-ask' },
      h('h3', null, ok ? 'Съём запущен' : busy ? 'Съём уже идёт' : 'Съём не запущен'),
      h('p', null, text),
      h('p', { 'class': 'ps-muted' }, ok || busy
        ? 'Идёт в фоне 1–2 часа. Кнопка показывает ход работы; можно закрыть страницу, съём не прервётся.'
        : 'Ничего не списано.'),
      h('div', { 'class': 'ps-ask-row' },
        h('button', { 'class': 'ps-btn', type: 'button', on: function () { dlg.close(); clean(); } }, 'Понятно')));
    document.body.appendChild(dlg);
    dlg.showModal();
  }
  // Убираем сообщение из адреса, чтобы при обновлении страницы оно не выскочило снова.
  function clean() {
    if (window.history && history.replaceState) {
      var u = new URL(location.href);
      u.searchParams.delete('msg');
      history.replaceState(null, '', u.pathname + (u.search || '') + u.hash);
    }
  }

  function draw() {
    var out = [h('div', { 'class': 'ps-bar' }, h('h1', null, 'Позиции в Новосибирске'), runBox()),
      seg([['pos', 'Позиции'], ['ai', 'Нейросети']], S.tab, function (v) { S.tab = v; }, 'Вкладка')];
    if (S.tab === 'ai') out.push(aiView());
    else out.push(monthTotal(), nskTotal(), seg([['yandex', 'Яндекс'], ['google', 'Google']], S.eng, function (v) {
      S.eng = v; S.wkey = null; S.only = 'all'; S.kind = 'all'; S.dir = ''; S.limit = PAGE; }, 'Поисковик'),
      wmMonth(),
      h('div', { 'class': 'ps-note' }, 'Снимок выдачи XMLRiver – в моменте, не за месяц. Место в выдаче ' + ENG[S.eng] + ' для человека ' +
        'в Новосибирске (XMLRiver, компьютер, первые 20 результатов) по запросам со спросом в Новосибирске. Цвет: синий – топ-3, ' +
        'зелёный – топ-10, светлый – 11–20 (у EV снимок до 30-го места – 21–30 тоже светлым). «Было» – замер не ближе месяца ' +
        'назад; первый снимок EV – 17.10.2026, сравнивать пока не с чем. Маленькая цифра – сколько мест прибавили. Прогноз: ' +
        'спрос × доля кликов места (1-е – 28%, 3-е – 11%, 10-е – 2%, средние данные по рунету) – оценка, а не обещание.'),
      nskView());
    root.replaceChildren();
    add(root, out);
  }
  draw();
  if (D.msg) showResult(D.msg);
  watch();
})();
"""
