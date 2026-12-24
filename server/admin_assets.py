"""Стили и скрипты кабинета (вынесены из admin.py 10.11.2026, чтобы он остался ≤800 строк). Текст не менялся."""


PAGE_CSS = """
*{box-sizing:border-box}
body{margin:0;font-family:Inter,system-ui,-apple-system,sans-serif;background:#f3f5f4;color:#1e1e1e}
a{color:inherit}
header{background:#005653;color:#fff;padding:16px 20px;display:flex;align-items:center;gap:14px;flex-wrap:wrap}
header b{font-size:17px;font-weight:500}
header .sp{margin-left:auto;display:flex;gap:10px;flex-wrap:wrap;align-items:center}
.btn{display:inline-flex;align-items:center;gap:6px;padding:8px 14px;border-radius:8px;border:none;
 background:#fff;color:#005653;font:inherit;font-size:14px;cursor:pointer;text-decoration:none}
.btn.ghost{background:transparent;color:#fff;border:1px solid rgba(255,255,255,.4)}
header input[type=search]{height:34px;padding:0 12px;border-radius:8px;border:none;font:inherit;min-width:180px}
main{padding:18px 16px 60px}
.board{display:flex;gap:12px;align-items:flex-start;overflow-x:auto;padding-bottom:12px}
.col{flex:0 0 268px;background:#e9edec;border-radius:12px;padding:10px;min-height:120px}
.col.over{background:#d6e3e0;outline:2px dashed #005653}
.col h2{margin:0 0 10px;font-size:12px;font-weight:600;text-transform:uppercase;letter-spacing:.05em;color:#55605d;
 display:flex;justify-content:space-between}
.card{background:#fff;border:1px solid #dfe4e3;border-radius:10px;padding:11px 12px;margin-bottom:9px;cursor:grab;
 display:block;text-decoration:none}
.card:active{cursor:grabbing}
.card.drag{opacity:.4}
.card b{display:block;font-size:14px;font-weight:600;margin-bottom:3px}
.card .ph{font-size:14px;color:#005653;font-weight:500}
.card .meta{font-size:11px;color:#77817e;margin-top:6px;line-height:1.5}
.tag{display:inline-block;background:#eef3f1;border-radius:5px;padding:1px 6px;margin-right:4px;font-size:11px}
.empty{font-size:12px;color:#8a938f;text-align:center;padding:14px 0}
.lead{max-width:760px;margin:0 auto}
.panel{background:#fff;border:1px solid #dfe4e3;border-radius:12px;padding:20px;margin-bottom:14px}
.panel h2{margin:0 0 14px;font-size:16px;font-weight:600}
.row{display:flex;gap:10px;padding:7px 0;border-bottom:1px solid #f0f3f2;font-size:14px}
.row:last-child{border-bottom:none}
.row span:first-child{flex:0 0 150px;color:#77817e}
.row span:last-child{flex:1;word-break:break-word}
.stage-pick{display:flex;gap:7px;flex-wrap:wrap}
.stage-pick button{padding:7px 13px;border-radius:999px;border:1px solid #cfd6d4;background:#fff;font:inherit;
 font-size:13px;cursor:pointer}
.stage-pick button.on{background:#005653;border-color:#005653;color:#fff}
.cmt{border-left:3px solid #d9e2df;padding:3px 0 3px 11px;margin-bottom:11px}
.cmt i{display:block;font-style:normal;font-size:11px;color:#8a938f;margin-bottom:3px}
textarea{width:100%;min-height:76px;padding:10px;border:1px solid #d9dedc;border-radius:8px;font:inherit;font-size:14px}
.send{margin-top:9px;padding:9px 18px;border:none;border-radius:8px;background:#005653;color:#fff;font:inherit;cursor:pointer}
.login{max-width:360px;margin:12vh auto;background:#fff;border:1px solid #d9dedc;border-radius:16px;padding:28px}
.login h1{margin:0 0 6px;font-size:22px;font-weight:500}
.login p{margin:0 0 20px;font-size:14px;color:#6b7472}
.login input{width:100%;height:46px;padding:0 14px;border:1px solid #d9dedc;border-radius:8px;font:inherit;margin-bottom:12px}
.login button{width:100%;height:46px;border:none;border-radius:8px;background:#005653;color:#fff;font:inherit;cursor:pointer}
.login .keep{display:flex;align-items:center;gap:8px;margin:0 0 14px;font-size:14px;color:#1e1e1e;cursor:pointer}
.login .keep input{width:18px;height:18px;margin:0;padding:0}

.topnav{background:#005653;color:#fff;padding:13px 20px;display:flex;align-items:center;gap:20px;flex-wrap:wrap;font-size:14px}
.topnav a{color:rgba(255,255,255,.75);text-decoration:none;display:inline-flex;align-items:center;gap:7px}
.topnav a:hover{color:#fff}
.topnav a.on{color:#fff;font-weight:600}
.topnav .site{margin-left:auto;color:rgba(255,255,255,.6)}
.topnav .site a{color:#fff;text-decoration:underline}
.tools{display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin:0 0 14px}
.tools .lbl{color:#77817e;font-size:14px;margin-right:auto}
.tools input[type=search],.tools select{height:38px;padding:0 12px;border:1px solid #dfe4e3;border-radius:9px;
 font:inherit;font-size:14px;background:#fff}
.pages{background:#fff;border:1px solid #dfe4e3;border-radius:12px;overflow:hidden}
.phead,.prow{display:grid;grid-template-columns:70px 1fr 220px 150px;gap:14px;align-items:center;padding:12px 16px}
.phead{background:#eef1f0;font-size:11px;text-transform:uppercase;letter-spacing:.05em;color:#77817e}
.prow{border-top:1px solid #f0f3f2}
.prow:hover{background:#fafbfb}
.pgroup{display:flex;align-items:center;gap:10px;padding:13px 16px 9px;background:#f7f9f8;border-top:1px solid #eceff0;
 font-size:11px;text-transform:uppercase;letter-spacing:.05em;color:#55605d;font-weight:600}
.pgroup span{color:#99a3a0;font-weight:400}
.pgroup.empty-grp{color:#a8b0ad}
button.pgroup{width:100%;border:0;border-top:1px solid #eceff0;font-family:inherit;text-align:left;cursor:pointer}
button.pgroup:hover{background:#eef1f0}
.pgroup__arrow{color:#77817e;font-size:10px;transition:transform .15s ease;display:inline-block}
button.pgroup[aria-expanded="false"] .pgroup__arrow{transform:rotate(-90deg)}
.prow[hidden]{display:none}
.lvl1 .ptitle{padding-left:26px}
.lvl2 .ptitle{padding-left:52px}
.lvl1 .ptitle::before,.lvl2 .ptitle::before{content:"";position:absolute;margin-left:-16px;margin-top:9px;
 width:9px;height:1px;background:#c6cfcc}
.ptitle{position:relative}
.badge-img{width:54px;height:40px;border-radius:7px;object-fit:cover;background:#eef1f0;display:block}
.ptitle{font-size:14px;line-height:1.35;display:flex;gap:8px;align-items:flex-start}
.ptitle .home{flex:0 0 auto;margin-top:2px}
.pdesc{display:block;color:#8a938f;font-size:12px;margin-top:3px;line-height:1.4}
.plink{font-size:13px;color:#005653;text-decoration:none;word-break:break-all}
.pkind{font-size:12px;color:#77817e;text-align:right}
.switch{display:inline-flex;border:1px solid rgba(255,255,255,.4);border-radius:9px;overflow:hidden}
.switch a{padding:7px 13px;font-size:13px;color:rgba(255,255,255,.8);text-decoration:none}
.switch a.on{background:#fff;color:#005653;font-weight:600}
.list{background:#fff;border:1px solid #dfe4e3;border-radius:12px;overflow:hidden}
.lhead,.lrow{display:grid;grid-template-columns:140px 1fr 170px 150px 120px;gap:12px;align-items:center;padding:11px 16px}
.lhead{background:#eef1f0;font-size:11px;text-transform:uppercase;letter-spacing:.05em;color:#77817e}
.lrow{border-top:1px solid #f0f3f2;font-size:14px;text-decoration:none;color:inherit}
.lrow>span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.lrow>span:nth-child(5){overflow:visible;text-align:right}
.lrow:hover{background:#fafbfb}
.st{display:inline-block;padding:3px 10px;border-radius:999px;font-size:12px;background:#eef3f1;color:#55605d}
.st.new{background:#e6f4ea;color:#136c2e}
@media(max-width:900px){.phead,.prow{grid-template-columns:54px 1fr}.phead span:nth-child(n+3),.prow>:nth-child(n+3){display:none}
 .lhead,.lrow{grid-template-columns:1fr 130px}.lhead span:nth-child(n+3),.lrow>:nth-child(n+3){display:none}}
.err{background:#fdecea;color:#b3261e;padding:10px 14px;border-radius:8px;font-size:14px;margin-bottom:14px}
"""


DND_JS = """
// Перетаскивание карточек между этапами. Статус уходит на сервер сразу,
// чтобы доска не расходилась с базой при закрытии вкладки.
document.addEventListener('DOMContentLoaded', function () {
  var dragged = null;
  document.querySelectorAll('.card').forEach(function (c) {
    c.addEventListener('dragstart', function (e) {
      dragged = c; c.classList.add('drag');
      e.dataTransfer.effectAllowed = 'move';
    });
    c.addEventListener('dragend', function () { c.classList.remove('drag'); });
    // клик по карточке открывает её, но только если это не было перетаскивание
    c.addEventListener('click', function (e) {
      if (c.classList.contains('drag')) e.preventDefault();
    });
  });
  document.querySelectorAll('.col').forEach(function (col) {
    col.addEventListener('dragover', function (e) { e.preventDefault(); col.classList.add('over'); });
    col.addEventListener('dragleave', function () { col.classList.remove('over'); });
    col.addEventListener('drop', function (e) {
      e.preventDefault(); col.classList.remove('over');
      if (!dragged) return;
      col.appendChild(dragged);
      fetch('/admin/stage', {
        method: 'POST',
        headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
        body: 'id=' + dragged.dataset.id + '&stage=' + col.dataset.stage
      }).then(function () { location.reload(); });
    });
  });
});
"""


GROUPS_JS = """
(function () {
  var KEY = 'ev-admin-groups';
  var closed = {};
  try { closed = JSON.parse(localStorage.getItem(KEY) || '{}'); } catch (e) { closed = {}; }

  function apply(key, isClosed) {
    var btn = document.querySelector('.pgroup[data-grp="' + key + '"]');
    if (btn) btn.setAttribute('aria-expanded', isClosed ? 'false' : 'true');
    var rows = document.querySelectorAll('.prow[data-in="' + key + '"]');
    for (var i = 0; i < rows.length; i++) rows[i].hidden = isClosed;
  }

  var btns = document.querySelectorAll('.pgroup[data-grp]');
  for (var i = 0; i < btns.length; i++) {
    (function (btn) {
      var key = btn.getAttribute('data-grp');
      if (closed[key]) apply(key, true);
      btn.addEventListener('click', function () {
        var now = btn.getAttribute('aria-expanded') === 'true';
        apply(key, now);
        closed[key] = now;
        try { localStorage.setItem(KEY, JSON.stringify(closed)); } catch (e) {}
      });
    })(btns[i]);
  }
})();
"""
