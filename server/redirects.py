#!/usr/bin/env python3
"""301 со старых адресов на страницы сайта.

Источник сайта (Deford2027/permanent-makeup) был плоским HTML: privacy.html, terms.html, thanks.html.
Ссылки на эти адреса могли разойтись (соцсети, мессенджеры, копия на GitHub Pages), поэтому
на новом домене они ведут на свои страницы, а не в 404. Таблица – docs/karta-sayta.md.
"""

# Ключ – старый путь без слеша на конце, значение – новый адрес.
TILDA_REDIRECTS = {
    "/index.html": "/",
    "/privacy.html": "/privacy-policy/",
    "/terms.html": "/terms/",
    "/thanks.html": "/thanks/",
}


def target(path: str) -> str | None:
    """Новый адрес для старого пути, или None – значит это не адрес Тильды.

    Сравниваем без завершающего слеша и без строки запроса: робот и люди
    приходят и с /terms.html, и с /terms.html/, и со старой utm-меткой.
    """
    clean = path.split("?", 1)[0].split("#", 1)[0].rstrip("/")
    if not clean:
        return None
    return TILDA_REDIRECTS.get(clean.lower())
