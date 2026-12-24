"""Экран раздела «Позиции» – версия TEYES Sibir (владелец 18.10.2026: «самая правильная – как в TEYES Сибирь… все
регионы и Новосибирск… по нейросетям всё то же самое»). Главный счётчик «Яндекс + Google» за месяц по регионам («Все»,
«Новосибирск»), снимок выдачи Новосибирска, месяц к прошлому месяцу по поисковику, списки «подтянуть / нас нет /
держать» с прогнозом трафика, вкладка «Нейросети». Данные – positions_month.py, отрисовка – positions_js.py.
Платных съёмов экран не запускает: XMLRiver и нейросети – только по слову владельца.
"""

from __future__ import annotations

import json

import positions
import positions_js
import positions_month
import site_settings as st

ENGINE_NAMES = {"yandex": "Яндекс", "google": "Google"}
LLM_FILE = positions.HERE / "data" / "llm-visibility.json"

CSS = """
.ps{max-width:1400px;margin:0 auto;display:grid;grid-template-columns:minmax(0,1fr);gap:14px;--line:#dfe4e3;--muted:#646b68}
.ps>*{min-width:0}
.ps>nav.ps-seg{justify-self:start}
.ps-bar{display:flex;flex-wrap:wrap;align-items:center;gap:12px 16px}
.ps-bar h1{margin:0;font-size:22px;font-weight:600}
.ps-muted{color:var(--muted);font-size:13px}
.ps-btn{font:inherit;font-weight:600;border:0;border-radius:8px;background:#ffd43b;color:#1e1e1e;padding:8px 16px;cursor:pointer}
.ps-btn[disabled]{opacity:.6;cursor:progress}
.ps-fresh{display:flex;align-items:center;gap:10px;margin-left:auto}
.ps-seg{display:inline-flex;flex-wrap:wrap;gap:4px;padding:4px;border-radius:10px;background:#e6ebe9}
.ps-seg a{padding:7px 14px;border-radius:7px;color:#1e1e1e;text-decoration:none;font-size:14px;white-space:nowrap}
.ps-seg a.on{background:#0b4442;color:#fff;font-weight:600}
.ps-row{display:flex;flex-wrap:wrap;gap:10px 16px;align-items:center}
.ps-kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:1px;background:var(--line);border:1px solid var(--line);border-radius:10px;overflow:hidden}
.ps-kpi{background:#fff;padding:12px 14px;display:grid;gap:2px}
@media(max-width:483px){.ps-kpi:last-child:nth-child(odd){grid-column:1/-1}}
.ps-kpi b{font-size:22px;font-variant-numeric:tabular-nums}
.ps-d{font-size:12px;color:var(--muted)}.ps-d.up{color:#1a7f37}.ps-d.down{color:#c4302b}
.ps-wrap{overflow-x:auto;border:1px solid var(--line);border-radius:10px;background:#fff}
.ps table{border-collapse:collapse;font-size:13px;font-variant-numeric:tabular-nums;width:100%}
.ps th{background:#f7f8f6;color:var(--muted);font-weight:500;font-size:12px;padding:8px 10px;border-bottom:1px solid var(--line);white-space:nowrap;text-align:center;position:sticky;top:0}
.ps th.l,.ps td.l{text-align:left}
.ps td{padding:7px 10px;border-bottom:1px solid var(--line);text-align:center;white-space:nowrap}
.ps td.q{white-space:normal;min-width:220px;max-width:340px}
.ps td.q small{display:block;color:var(--muted);font-size:11px}
.ps td.q .main{font-weight:600}
.ps td.p{min-width:58px;font-weight:600}
.ps td.p sup{font-weight:500;font-size:10px;margin-left:2px}
.ps .t3{background:#dbe8ff}.ps .t10{background:#dcf1e2}.ps .t30{background:#f2f7f3}.ps .out{color:var(--muted);font-weight:400}
.ps .err{color:#c4302b;font-weight:400}
.ps .mark{display:inline-block;font-size:10px;font-weight:700;border-radius:4px;padding:0 4px;margin-left:3px;vertical-align:1px}
.ps .mark.ai{background:#0b4442;color:#fff}.ps .mark.other{background:#fde2b8;color:#6e4a00}
.ps .mark.brand{background:#1c201f;color:#fff}.ps .mark.rare{background:#e6ebe9;color:var(--muted)}
.ps tr.ps-rare td{color:var(--muted)}.ps tr.ps-rare td.p{font-weight:400}
.ps-note{background:#fffaf0;border:1px solid #f0d9a8;border-radius:10px;padding:12px 16px;font-size:13px;line-height:1.5}
.ps-err{background:#fdecea;border:1px solid #f3c1bd;border-radius:10px;padding:12px 16px;font-size:13px}
.ps .panel{margin:0}
.ps-thin{font:inherit;border:1px solid #dfe4e3;border-radius:8px;background:#fff;color:#1e1e1e;padding:8px 14px;cursor:pointer}
dialog.ps-ask{border:0;border-radius:14px;padding:22px 24px;max-width:460px;box-shadow:0 18px 50px rgba(0,0,0,.22)}
dialog.ps-ask::backdrop{background:rgba(16,24,22,.45)}
dialog.ps-ask h3{margin:0 0 10px;font-size:18px}
dialog.ps-ask p{margin:0 0 10px;font-size:14px;line-height:1.55}
.ps-ask-row{display:flex;flex-wrap:wrap;gap:10px;margin-top:16px}
"""


def _clean(params: dict) -> dict:
    """Поисковик для кнопки съёма в admin.py (POST /admin/positions/run) – по белому списку."""
    return {"e": params.get("e") if params.get("e") in ENGINE_NAMES else "yandex"}


def _ai() -> dict | None:
    try:
        data = json.loads(LLM_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return {k: data.get(k) for k in ("date", "models", "summary", "rows", "cost_usd")} if data.get("rows") else None


def render(params: dict, site: str) -> str:
    """Оболочка раздела: данные одним JSON (без «<», чтобы не закрыть script), отрисовка – скриптом в браузере."""
    # Смета и статус привязки – чтобы кнопка «Обновить» показала окно с настоящими
    # числами, а при отсутствии ключа была заблокирована с пояснением, а не
    # выдавала ошибку после нажатия (владелец 07.11.2026: «если нет привязки
    # XMLRiver, то сказать, что её нет»).
    data = {"months": positions_month.months(), "nsk": positions_month.nsk(), "ai": _ai(),
            "paid": {"xmlriver": positions.credentials_quiet(),
                     "openrouter": st.paid_status("openrouter")["ok"]},
            "cost": positions.estimate(),
            "run": positions.status(),
            "msg": (params.get("msg") or "")[:200]}
    blob = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    return (f'<style>{CSS}</style><main><div class="ps" id="ps-root"><p class="ps-muted">Загружаю…</p></div></main>'
            f'<script type="application/json" id="ps-data">{blob}</script><script>{positions_js.SCRIPT}</script>')
