#!/usr/bin/env python3
"""301 со старых адресов на страницы сайта.

Balance: таблица «старый адрес Тильды → новый» ещё не составлена (site-map, до боя – docs/ТЕХДОЛГ.md, 24.12.2026).
На стенде balance.deford.ru старых ссылок нет, поэтому таблица пуста и сервер переадресаций не делает.
"""

# Ключ – старый путь без слеша на конце, значение – новый адрес.
TILDA_REDIRECTS: dict[str, str] = {}


def target(path: str) -> str | None:
    """Новый адрес для старого пути, или None – значит это не адрес Тильды.

    Сравниваем без завершающего слеша и без строки запроса: робот и люди
    приходят и с /terms.html, и с /terms.html/, и со старой utm-меткой.
    """
    clean = path.split("?", 1)[0].split("#", 1)[0].rstrip("/")
    if not clean:
        return None
    return TILDA_REDIRECTS.get(clean.lower())
