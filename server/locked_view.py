"""Закрытый раздел кабинета – «Рекомендации» (владелец 17.10.2026: «проверяем рекламу, SEO, всю историю; раздел
закрытый – только для тех, кто у нас на постоянном ведении по SEO на расширенных тарифах; нарисую – потом пойдём его
делать»). За замком – размытый каркас раздела без цифр, данных нет и не грузятся.
Образец – кабинет TEYES Sibir (~/Documents/teyes-sibir-kod/site/src/components/admin/Locked.astro), цвета – EV."""
import html

CSS = """
.locked{position:relative;min-height:560px;border-radius:12px;overflow:hidden;background:#fff;border:1px solid #dfe4e3}
.locked__ghost{position:absolute;inset:0;padding:22px;display:grid;gap:18px;align-content:start;filter:blur(5px);opacity:.55;pointer-events:none}
.locked__kpis{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:10px}
.locked__kpis div{height:74px;border-radius:10px;background:#f1f3f2;display:grid;gap:8px;padding:12px;align-content:start}
.locked__kpis i,.locked__rows i{display:block;height:10px;border-radius:5px;background:#d9dedc;width:60%}
.locked__kpis b{display:block;height:20px;border-radius:6px;background:#c9cfcc;width:45%}
.locked__rows{display:grid;gap:10px}
.locked__rows div{display:grid;grid-template-columns:minmax(0,1fr) 70px 70px 70px;gap:14px;align-items:center;height:34px;border-bottom:1px solid #eef0ef}
.locked__rows b{display:block;height:12px;border-radius:5px;background:#e3e7e5}
.locked__card{position:relative;max-width:560px;margin:70px auto;background:#fff;border:1px solid #dfe4e3;border-radius:16px;padding:30px 28px;box-shadow:0 20px 60px rgba(0,86,83,.12);text-align:center}
.locked__icon{color:#005653;margin:0 auto 12px;display:block}
.locked__card h1{margin:0 0 8px;font-size:22px;font-weight:600}
.locked__lead{margin:0 0 16px;font-size:15px;color:#1e1e1e}
.locked__about{margin:0 0 6px;font-size:13px;color:#77817e;text-align:left}
.locked__card ul{margin:0;padding-left:18px;text-align:left;font-size:13px;line-height:1.55;color:#55605d}
@media(max-width:700px){.locked__kpis{grid-template-columns:repeat(2,minmax(0,1fr))}.locked__card{margin:40px 14px;padding:24px 18px}.locked{min-height:620px}}
"""

ICON = (
    '<svg class="locked__icon" width="56" height="56" viewBox="0 0 24 24" aria-hidden="true" fill="none" '
    'stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">'
    '<rect x="4.5" y="10.5" width="15" height="10" rx="2.5"></rect><path d="M8 10.5V7.5a4 4 0 0 1 8 0v3"></path>'
    '<circle cx="12" cy="15.2" r="1.3"></circle><path d="M12 16.5v1.6"></path></svg>'
)

SEO = {
    "title": "SEO-аналитика",
    "lead": "Это расширенная аналитика. Доступ – только клиентам на постоянном SEO-обслуживании.",
    "about": "Что будет в разделе – как сайт находят в поиске:",
    "items": [
        "Запросы, по которым показывается каждая страница, и спрос по ним в городе",
        "Показы и клики в Яндексе и Google",
        "Каких страниц не хватает под спрос",
        "Ответы поисковиков и нейросетей (AEO и GEO)",
    ],
}

TOCHKA = {
    "title": "Точка А",
    "lead": "Срез «было – стало» открывается вместе с позициями и SEO-аналитикой – при постоянном SEO-обслуживании.",
    "about": "Что будет в разделе – с чем сравниваем результат работы:",
    "items": [
        "Трафик, заявки и источники на дату старта",
        "Позиции и видимость в поиске на дату старта",
        "Сравнение месяц к месяцу",
    ],
}

POSITIONS = {
    "title": "Позиции",
    "lead": "Это расширенная аналитика. Доступ – только клиентам на постоянном SEO-обслуживании.",
    "about": "Что будет в разделе – где сайт стоит в поиске и как это меняется:",
    "items": [
        "Места в Яндексе и Google по запросам со спросом в городе",
        "Какие запросы подтянуть, где нас нет, что держать",
        "Ответы нейросетей: называют ли мастера и откуда берут",
        "Сравнение месяц к месяцу",
    ],
}

RECOMMENDATIONS = {
    "title": "Рекомендации",
    "lead": "Раздел закрыт. Доступен клиентам на постоянном SEO-ведении по расширенным тарифам.",
    "about": "Что будет в разделе – что сделать, чтобы росли заявки, по проверке всего, что есть:",
    "items": [
        "Реклама: на что уходят деньги, какие объявления и запросы дают заявки, а какие сливают бюджет",
        "SEO: какие страницы и запросы поднять в первую очередь, каких страниц не хватает под спрос",
        "История сайта: что меняли и как это сказалось на трафике, позициях и заявках",
        "Нейросети и карты: где о компании говорят и где её не видно",
        "Список задач по важности – с ожидаемым эффектом и сроком",
    ],
}


def render(title: str, lead: str, about: str, items: list[str]) -> str:
    e = html.escape
    kpis = "".join("<div><i></i><b></b></div>" for _ in range(5))
    rows = "".join(f'<div><i style="width:{38 + (n * 17) % 40}%"></i><b></b><b></b><b></b></div>' for n in range(9))
    lis = "".join(f"<li>{e(i)}</li>" for i in items)
    return (
        f'<style>{CSS}</style><main><section class="locked" aria-labelledby="locked-h">'
        f'<div class="locked__ghost" aria-hidden="true"><div class="locked__kpis">{kpis}</div>'
        f'<div class="locked__rows">{rows}</div></div>'
        f'<div class="locked__card">{ICON}<h1 id="locked-h">{e(title)}: раздел закрыт</h1>'
        f'<p class="locked__lead">{e(lead)}</p><p class="locked__about">{e(about)}</p><ul>{lis}</ul></div>'
        "</section></main>"
    )
