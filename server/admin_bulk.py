#!/usr/bin/env python3
"""Массовые действия над заявками: галочки в списке и архиве.

Владелец 04.11.2026: «со списком и с архивом нужна возможность массовой
правки, то есть галочки и статусы». Правило общее для всех кабинетов.

Что здесь есть и чего намеренно нет:

- есть смена этапа пачкой и перенос в архив или возврат из него;
- **нет массового удаления** – правило владельца от 27.10.2026: удалять
  можно только внутри самой заявки, через окно, где рядом предлагается
  архив. Разрушающее действие живёт в одном месте, и пачкой не делается.

Модуль не знает ни про этапы, ни про отрисовку страниц: список этапов
приходит параметром из admin.py, чтобы не было кольцевого импорта.
"""
import html
import time

import lead_handler as lead

ARCHIVE = "archive"      # псевдоэтап: «убрать в архив»
UNARCHIVE = "unarchive"  # вернуть из архива на доску

CSS = """
.bulk{position:sticky;top:0;z-index:5;background:#fff;border-bottom:1px solid #e7ebea;
padding:10px 16px;display:none;gap:10px;align-items:center;flex-wrap:wrap}
.bulk.on{display:flex}
.bulk .cnt{font-size:13px;color:#77817e;margin-right:4px}
.bulk button{font:inherit;font-size:13px;padding:6px 12px;border-radius:7px;border:1px solid #dfe4e3;
background:#fff;color:#1e1e1e;cursor:pointer}
.bulk button:hover{background:#f3f5f4}
.bulk button.arch{border-color:#005653;color:#005653}
.brow{display:grid;grid-template-columns:36px 1fr;align-items:center;border-top:1px solid #f0f3f2}
.brow:hover{background:#fafbfb}
.brow .lrow{border-top:none}
.brow input[type=checkbox]{width:17px;height:17px;margin:0 0 0 16px;cursor:pointer;accent-color:#005653}
.lhead .bcell{display:flex;align-items:center}
.lhead.bulk-head{grid-template-columns:36px 140px 1fr 170px 150px 120px}
.list--arch .lhead.bulk-head{grid-template-columns:36px 140px 1fr 170px 150px 120px}
@media(max-width:760px){
 .brow{grid-template-columns:30px 1fr}
 .brow input[type=checkbox]{margin-left:10px}
 .lhead.bulk-head{grid-template-columns:30px 1fr 130px}
 .lhead.bulk-head span:nth-child(n+4){display:none}}
"""

JS = """
// Панель массовых действий появляется, когда отмечена хотя бы одна заявка.
(function () {
  var form = document.getElementById('bulk-form');
  if (!form) return;
  var bar = form.querySelector('.bulk');
  var cnt = bar && bar.querySelector('.cnt');
  var all = document.getElementById('bulk-all');
  var boxes = function () { return form.querySelectorAll('input[name="id"]'); };
  function refresh() {
    var n = 0;
    boxes().forEach(function (b) { if (b.checked) n++; });
    if (cnt) cnt.textContent = n === 1 ? 'Выбрана 1 заявка' : 'Выбрано заявок: ' + n;
    if (bar) bar.classList.toggle('on', n > 0);
    if (all) {
      all.checked = n > 0 && n === boxes().length;
      all.indeterminate = n > 0 && n < boxes().length;
    }
  }
  form.addEventListener('change', function (e) {
    if (e.target === all) boxes().forEach(function (b) { b.checked = all.checked; });
    refresh();
  });
  refresh();
})();
"""


def head_cell(view: str) -> str:
    """Ячейка шапки с галочкой «выбрать все». В архиве и списке одинаковая."""
    return '<span class="bcell"><input type="checkbox" id="bulk-all" title="Выбрать все"></span>'


def row(lead_id, inner: str) -> str:
    """Строку списка оборачиваем так, чтобы галочка была вне ссылки:
    иначе клик по ней открывал бы заявку вместо выбора."""
    return (f'<div class="brow"><input type="checkbox" name="id" value="{int(lead_id)}">'
            f'{inner}</div>')


def panel(view: str, stages) -> str:
    """Кнопки действий. Удаления здесь нет намеренно – см. docstring модуля."""
    buttons = "".join(
        f'<button type="submit" name="action" value="{k}">{html.escape(t)}</button>'
        for k, t in stages
    )
    if view == "archive":
        buttons += (f'<button class="arch" type="submit" name="action" value="{UNARCHIVE}">'
                    f'Вернуть на доску</button>')
    else:
        buttons += (f'<button class="arch" type="submit" name="action" value="{ARCHIVE}">'
                    f'В архив</button>')
    return (f'<div class="bulk"><span class="cnt">Ничего не выбрано</span>'
            f'<span style="font-size:13px;color:#77817e">Этап:</span>{buttons}</div>')


def open_form(view: str) -> str:
    return (f'<form id="bulk-form" method="post" action="/admin/bulk">'
            f'<input type="hidden" name="view" value="{html.escape(view)}">')


def close_form() -> str:
    return "</form>"


def apply_bulk(ids, action: str, stage_keys) -> int:
    """Применить действие к набору заявок. Возвращает число изменённых строк.

    Неизвестное действие и нечисловые id молча отбрасываем: в SQL уходит
    только то, что прошло проверку.
    """
    clean = []
    for raw in ids:
        try:
            clean.append(int(str(raw)))
        except (TypeError, ValueError):
            continue
    if not clean:
        return 0
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    marks = ",".join("?" * len(clean))
    with lead.db() as conn:
        if action == ARCHIVE:
            conn.execute(f"UPDATE leads SET archived_at=?, updated_at=? WHERE id IN ({marks})",
                         [now, now, *clean])
        elif action == UNARCHIVE:
            conn.execute(f"UPDATE leads SET archived_at='', updated_at=? WHERE id IN ({marks})",
                         [now, *clean])
        elif action in stage_keys:
            # Смена этапа возвращает заявку на доску: иначе она сменила бы
            # колонку, но осталась невидимой в архиве (владелец 04.11.2026).
            conn.execute(
                f"UPDATE leads SET stage=?, archived_at='', updated_at=? WHERE id IN ({marks})",
                [action, now, *clean])
        else:
            return 0
    lead.log(f"админка: массово «{action}» для {len(clean)} заявок")
    return len(clean)
