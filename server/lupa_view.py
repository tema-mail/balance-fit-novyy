"""Раздел кабинета «Поведение» – сайтовая версия Лупы одним окном (владелец 15.11.2026: «Лупа в ЛК EV Sibir…
как Игнат засунул её в одно окно; лишнее можно вырезать, саму Лупу как сервис не менять»).

Что внутри окна: каждый визит с ярлыками и строкой ИИ («кто, откуда, что искал, почему ушёл») и записью;
по каждой странице – вывод на каждые 100 заходов людей с «было – стало»; карта кликов.
Данные живут в Лупе (lupa.168.113.179.49.nip.io, репо tema-mail/lupa), сюда приходит только окно.
Адрес окна с токеном только для чтения – переменная LUPA_SITE_URL в /opt/ev-sibir/lead.env (600):
токен даёт чтение визитов сайта, поэтому в git его нет. Окно открывается только в админке за паролем, а Лупа
разрешает встраивать его только на evolutioncarservice.ru (frame-ancestors).
Счётчик Лупы на сайте грузится после согласия на cookie – src/layouts/BaseLayout.astro, evInitMetrika."""
import html
import os
import re

CSS = """
.lupa-wrap{display:grid;gap:8px}
.lupa-head{display:flex;gap:12px;align-items:center;justify-content:space-between;flex-wrap:wrap;font-size:13px;color:#55605d}
.lupa-head a{color:#005653}
.lupa-frame{width:100%;height:calc(100vh - 120px);min-height:640px;border:1px solid #dfe4e3;border-radius:12px;background:#f4f6f5}
.lupa-off{max-width:560px;margin:60px auto;background:#fff;border:1px solid #dfe4e3;border-radius:16px;padding:28px;text-align:center}
@media(max-width:700px){.lupa-frame{height:calc(100vh - 150px);min-height:560px;border-radius:8px}}
"""


def site_url() -> str:
    """Адрес окна из окружения; принимаем только https-адрес вида …/s/<токен>/."""
    url = (os.environ.get("LUPA_SITE_URL") or "").strip()
    return url if re.fullmatch(r"https://[a-z0-9.-]+/s/[A-Za-z0-9_-]{8,60}/?", url) else ""


def render() -> str:
    url = site_url()
    if not url:
        return (f"<style>{CSS}</style><main><div class=\"lupa-off\"><h1>Поведение</h1>"
                "<p>Окно Лупы не подключено: на сервере не задан адрес LUPA_SITE_URL.</p></div></main>")
    src = html.escape(url if url.endswith("/") else url + "/")
    return (
        f"<style>{CSS}</style><main><div class=\"lupa-wrap\">"
        f"<div class=\"lupa-head\"><span>Каждый визит разобран, по каждой странице – вывод на каждые 100 заходов людей. "
        f"Записи хранятся 14 дней.</span><a href=\"{src}\" target=\"_blank\" rel=\"noopener noreferrer\">Открыть во всё окно</a></div>"
        f"<iframe class=\"lupa-frame\" src=\"{src}\" title=\"Поведение на сайте\" loading=\"lazy\" "
        f"referrerpolicy=\"no-referrer\"></iframe></div></main>"
    )
