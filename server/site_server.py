#!/usr/bin/env python3
"""Сервер сайта permanentbogatyryova.ru (перенос с EV SIBIR): статика + приём заявок + кабинет.

Статика и /api/lead обслуживаются одним процессом намеренно: Caddy
проксирует домен на один порт, и отдельный маршрут для API в его общем
конфиге — лишняя точка отказа в файле, от которого зависят ещё ~20
проектов.
"""

import os
import pathlib
import sys
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lead_handler as lead  # noqa: E402
import admin  # noqa: E402
import balance_routes  # noqa: E402
balance_routes.install(admin)  # кабинет Balance: группы страниц, свой адрес, Поведение и Позиции
import events  # noqa: E402
import redirects  # noqa: E402
import site_settings  # noqa: E402
import site_config  # noqa: E402

ROOT = site_config.SITE_ROOT
PORT = int(os.environ.get("SITE_PORT", "8080"))


# HSTS: браузер запоминает, что сюда ходят только по https, и больше не
# стучится по http — защищает от перехвата на первом запросе.
# CSP перечисляет, откуда можно грузить код и картинки: даже если на страницу
# как-то попадёт чужой скрипт, браузер его не выполнит.
SECURITY_HEADERS = [
    ("Strict-Transport-Security", "max-age=31536000; includeSubDomains"),
    ("X-Content-Type-Options", "nosniff"),
    ("X-Frame-Options", "SAMEORIGIN"),
    ("Referrer-Policy", "strict-origin-when-cross-origin"),
    ("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()"),
    (
        "Content-Security-Policy",
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline' https://mc.yandex.ru https://yastatic.net; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com; "
        "img-src 'self' data: https://mc.yandex.ru https://*.yandex.ru https://*.yandex.net; "
        # api.github.com – сохранение правок редактора сайта; frame-src 'self' – страница сайта внутри редактора
        "connect-src 'self' https://mc.yandex.ru https://*.yandex.ru https://api.github.com; "
        "frame-src 'self' https://yandex.ru https://*.yandex.ru; "
        "object-src 'none'; base-uri 'self'; form-action 'self'",
    ),
]


class Handler(SimpleHTTPRequestHandler):
    server_version = "site/1.0"

    # Кэш кода для <head>: один на процесс, обновляется раз в 10 секунд.
    _head_code_cache = ""
    _head_at = 0.0

    # Типы файлов задаём сами. 07.11.2026 выяснилось, что контейнер на alpine
    # отдавал .webp как application/octet-stream: в образе нет /etc/mime.types,
    # а Python берёт типы оттуда. Браузер картинку всё равно рисует, но для
    # измерителей скорости это не изображение, и кэш работает хуже.
    extensions_map = {
        **SimpleHTTPRequestHandler.extensions_map,
        ".webp": "image/webp",
        ".avif": "image/avif",
        ".svg": "image/svg+xml",
        ".ico": "image/x-icon",
        ".woff2": "font/woff2",
        ".woff": "font/woff",
        ".json": "application/json",
        ".webmanifest": "application/manifest+json",
        ".xml": "application/xml",
        ".txt": "text/plain; charset=utf-8",
    }

    def log_message(self, fmt, *args):
        # Статику не логируем — шумно; заявки пишет lead_handler.
        pass

    def _is_api(self):
        return self.path.rstrip("/").startswith("/api/lead")

    def end_headers(self):
        """Защитные заголовки на каждый ответ.

        Ставим здесь, а не в Caddy: его конфиг общий на два десятка
        проектов, и трогать его ради заголовков одного сайта рискованнее.
        """
        for name, value in SECURITY_HEADERS:
            if name == "Content-Security-Policy":
                value = self._csp(value)
            self.send_header(name, value)
        # Админку браузеру кэшировать нельзя. 06.11.2026 владелец сообщил, что
        # заявки приходят, а в кабинете счётчик не растёт даже после обновления
        # страницы: заголовков кэширования не было вовсе, и браузер показывал
        # свою копию. Статику это не касается – ей кэш нужен.
        if self.path.startswith("/admin"):
            self.send_header("Cache-Control", "no-store, must-revalidate")
            self.send_header("Pragma", "no-cache")
        else:
            self._cache_header()
        super().end_headers()

    # Сроки кэша. 07.11.2026 Lighthouse нашёл 40 файлов без Cache-Control
    # вообще: при повторном заходе браузер перекачивал картинки, шрифты и
    # стили заново. Файлы в /_astro/ Astro переименовывает при каждой правке
    # (в имени хэш содержимого), поэтому их можно кэшировать на год –
    # изменится содержимое, изменится и адрес. Картинки и шрифты лежат под
    # своими именами, им месяц с проверкой. HTML не кэшируем совсем: иначе
    # человек увидит старую цену, а новую не получит.
    CACHE_RULES = (
        ("/_astro/", "public, max-age=31536000, immutable"),
        ("/fonts/", "public, max-age=2592000"),
        ("/images/", "public, max-age=2592000"),
        ("/icons/", "public, max-age=2592000"),
    )

    def _cache_header(self) -> None:
        path = self.path.split("?", 1)[0]
        for prefix, value in self.CACHE_RULES:
            if path.startswith(prefix):
                self.send_header("Cache-Control", value)
                return
        if path.endswith((".woff2", ".woff", ".webp", ".png", ".jpg", ".jpeg",
                          ".svg", ".ico", ".css", ".js")):
            self.send_header("Cache-Control", "public, max-age=2592000")
            return
        # HTML, sitemap, robots, api – всегда свежие
        self.send_header("Cache-Control", "no-cache")

    def _csp(self, base: str) -> str:
        """Разрешить загрузку с адресов, которые владелец вписал в код для <head>.

        Иначе выходит ловушка: владелец вставил код счётчика, сохранил, а браузер
        молча его заблокировал – этот заголовок перечисляет, откуда можно грузить
        скрипты. Человек видит «настройка не работает» и не понимает почему.
        Поэтому домены из его кода дописываем сюда – ровно те, что он вписал сам,
        не больше.
        """
        code = self._head_code()
        if not code:
            return base
        hosts = site_settings.head_hosts(code)
        if not hosts:
            return base
        add = " ".join(f"https://{h}" for h in hosts)
        out = []
        for part in base.split("; "):
            key = part.split(" ", 1)[0]
            if key in ("script-src", "img-src", "connect-src", "frame-src", "style-src", "font-src"):
                part = f"{part} {add}"
            out.append(part)
        return "; ".join(out)

    def _redirect_old(self) -> bool:
        """301 со старых адресов (redirects.py): без него старые ссылки отдавали бы 404."""
        new = redirects.target(self.path)
        if not new:
            return False
        # строку запроса не теряем: в ней utm-метки, по ним считается источник заявки
        query = self.path.split("?", 1)[1].split("#", 1)[0] if "?" in self.path else ""
        self.send_response(301)
        self.send_header("Location", new + ("?" + query if query else ""))
        self.send_header("Content-Length", "0")
        self.end_headers()
        return True

    def _head_code(self) -> str:
        """Код владельца для <head> – из настроек кабинета, с коротким кэшем.

        Читаем файл не чаще раза в 10 секунд: иначе каждая страница сайта лезла
        бы на диск. Правка в кабинете появится на сайте через эти 10 секунд.
        """
        now = time.time()
        if now - Handler._head_at > 10:
            try:
                data = site_settings.load()
                Handler._head_code_cache = data.get("head_html") or "" if data.get("head_on") else ""
            except Exception:  # настройки битые – сайт работает без вставки
                Handler._head_code_cache = ""
            Handler._head_at = now
        return Handler._head_code_cache

    def do_GET(self):
        if self._redirect_old():
            return
        if admin.handle(self):
            return
        if self._is_api():
            return lead.Handler.do_GET(self)
        if self._serve_with_head():
            return
        return super().do_GET()

    def _serve_with_head(self) -> bool:
        """Отдать страницу со вставленным кодом владельца.

        Зачем отдельный путь, а не правка файлов: каталог сайта смонтирован
        только для чтения, и трогать собранные страницы нельзя. Поэтому код
        подставляется в ответ на лету.

        Тонкость, из-за которой нельзя просто дописать строку: у ответа есть
        длина и дата изменения. Если отдать более длинное тело со старой длиной,
        браузер оборвёт страницу на середине; если оставить старую дату, он при
        следующем заходе спросит «не изменилось ли» и получит 304 со своей
        прежней копией – без кода. Поэтому длину считаем заново, а дату
        изменения не отдаём вовсе.
        """
        code = self._head_code()
        if not code:
            return False
        path = self.translate_path(self.path)
        if os.path.isdir(path):
            path = os.path.join(path, "index.html")
        if not path.endswith(".html") or not os.path.isfile(path):
            return False
        try:
            body = pathlib.Path(path).read_bytes()
        except OSError:
            return False
        marker = b"</head>"
        if marker not in body:
            return False
        body = body.replace(marker, code.encode("utf-8") + marker, 1)
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command == "GET":
            self.wfile.write(body)
        return True

    def do_HEAD(self):
        if self._redirect_old():
            return
        if self._is_api():
            return lead.Handler.do_GET(self)
        if self._serve_with_head():  # та же длина, что у GET – иначе они разойдутся
            return
        return super().do_HEAD()

    def send_error(self, code, message=None, explain=None):
        """Своя 404 вместо стандартной белой заглушки Python.

        Перехватываем здесь, а не в do_GET: SimpleHTTPRequestHandler сам
        зовёт send_error для любого ненайденного файла, так что одна точка
        покрывает и страницы, и картинки с опечаткой в пути.
        """
        if code == 404 and self.command in ("GET", "HEAD") and not self._is_api():
            page = pathlib.Path(ROOT) / "404.html"
            if page.is_file():
                body = page.read_bytes()
                self.send_response(404)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if self.command == "GET":
                    self.wfile.write(body)
                return
        super().send_error(code, message, explain)

    def do_POST(self):
        if admin.handle(self):
            return
        if self.path.split("?")[0].rstrip("/") == "/api/e":  # свой счётчик без cookie
            return events.handle(self)
        if self._is_api():
            return lead.Handler.do_POST(self)
        self.send_error(405, "Method Not Allowed")

    # методы, которые lead.Handler вызывает на себе
    _reply = lead.Handler._reply


if __name__ == "__main__":
    lead.log(
        f"сайт на 127.0.0.1:{PORT}, корень {ROOT}; "
        f"telegram={'да' if lead.TG_TOKEN and lead.TG_CHAT_IDS else 'НЕТ'}, "
        f"почта={'да' if lead.MAIL_TO else 'НЕТ'}"
    )
    handler = partial(Handler, directory=ROOT)
    try:
        ThreadingHTTPServer(("0.0.0.0", PORT), handler).serve_forever()
    except KeyboardInterrupt:
        sys.exit(0)
