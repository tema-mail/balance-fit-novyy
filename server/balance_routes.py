"""Подключение кабинета Balance к серверу эталона: одна строка в site_server.py – balance_routes.install(admin).

- Группы и типы страниц Balance (site_balance).
- Кабинет живёт на своём имени (ADMIN_HOST, стенд – admin.balance.deford.ru): корень ведёт в кабинет,
  а /admin на адресе сайта отвечает 404 – вход клиента не светится на публичном сайте.
- «Поведение» (Лупа, модуль EV) и «Позиции» – свои маршруты под входом. Позиции до настройки источников
  показывают честную заглушку, а не чужие цифры EV.
"""

import os

import lupa_view
import site_balance

ADMIN_HOST = os.environ.get("ADMIN_HOST", "").strip().lower()

POS_SOON = """<style>.bal-soon{max-width:620px;margin:60px auto;background:#fff;border:1px solid #dfe4e3;border-radius:16px;
padding:28px}.bal-soon h1{margin:0 0 10px;font-size:22px}.bal-soon p{margin:8px 0;color:#4a5552;line-height:1.5}</style>
<main><div class="bal-soon"><h1>Позиции</h1>
<p>Раздел подключается: места сайта в Яндексе по запросам со спросом в Краснодаре и Туапсе (клуб Адмирал).</p>
<p>Источник – Яндекс Вебмастер (бесплатно). Google появится, когда сервисный ключ добавят в Search Console ресурса balance-fit.ru.</p>
</div></main>"""


def _host(req) -> str:
    return (req.headers.get("X-Forwarded-Host") or req.headers.get("Host") or "").split(":")[0].strip().lower()


def install(admin) -> None:
    site_balance.install(admin)
    base_handle = admin.handle

    def handle(req) -> bool:
        path = req.path.split("?")[0]
        host = _host(req)
        on_admin = not ADMIN_HOST or host == ADMIN_HOST
        if ADMIN_HOST and not on_admin and path.startswith("/admin"):
            # на адресе сайта кабинета нет; статике не отдаём: в сборке лежат файлы редактора dist/admin/editor
            body = "Не найдено".encode()
            req.send_response(404)
            req.send_header("Content-Type", "text/plain; charset=utf-8")
            req.send_header("Content-Length", str(len(body)))
            req.end_headers()
            req.wfile.write(body)
            return True
        # голый корень – в кабинет; «/?se=…» – окно редактора грузит страницу сайта, его не трогаем
        if ADMIN_HOST and on_admin and path in ("", "/") and "?" not in req.path:
            req.send_response(302)
            req.send_header("Location", "/admin")
            req.send_header("Content-Length", "0")
            req.end_headers()
            return True
        clean = path.rstrip("/")
        if clean in ("/admin/behavior", "/admin/positions") and clean.split("/")[-1] in admin.site_config.OPEN:
            cookies = dict(c.strip().split("=", 1) for c in (req.headers.get("Cookie") or "").split(";") if "=" in c)
            if not admin.token_valid(cookies.get(admin.COOKIE, "")):
                req.send_response(303)
                req.send_header("Location", "/admin")
                req.send_header("Content-Length", "0")
                req.end_headers()
                return True
            if clean == "/admin/behavior":
                body = admin._doc("Поведение", admin._topbar("behavior") + lupa_view.render())
            else:
                body = admin._doc("Позиции", admin._topbar("positions") + POS_SOON)
            req.send_response(200)
            req.send_header("Content-Type", "text/html; charset=utf-8")
            req.send_header("Content-Length", str(len(body)))
            req.send_header("X-Robots-Tag", "noindex, nofollow")
            req.send_header("Cache-Control", "no-store")
            req.end_headers()
            req.wfile.write(body)
            return True
        return base_handle(req)

    admin.handle = handle
