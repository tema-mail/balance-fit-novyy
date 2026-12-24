"""Сущности страниц Balance для раздела «Страницы сайта»: группы и тип каждой страницы.

Эталон (admin.py Анжелы) знает только «Главная / Служебные / Документы» – у лендинга так и есть. У Balance сеть и три
клуба, поэтому группы свои: Сеть, Империал, Абрикосово, Адмирал, Документы, Служебные (техничка вниз – правило
владельца 24.10.2026). admin.py не правим: install() подставляет сюда его переменные модуля, вызывается из
маршрутов Balance (шаг 3е). Число страниц – по сборке (scan_pages читает выложенную статику).
"""

CLUBS = (("imperial", "Империал"), ("abricosovo", "Абрикосово"), ("admiral", "Адмирал"))
GROUPS = [("main", "Сеть")] + [(slug, f"Клуб {name}") for slug, name in CLUBS] + [("legal", "Документы"), ("tech", "Служебные")]

# Последний сегмент адреса клуба – юридическая страница (договор, оферта, правила, реквизиты, политика).
LEGAL_SLUGS = {"dogovor", "oferta_case", "pravila", "pravila-bezopasnosty", "privacy", "rekvizity", "security"}
# Служебные: черновики и копии оригинала (/old/), варианты первого экрана (/hero/, /imperial2–4/, /imperial-ekran/),
# страницы, которые живут ради сторонних виджетов (/metrika/ – код счётчика с Тильды, /account/ – кабинет клуба).
TECH_PREFIXES = ("/old/", "/hero/", "/hero-variants/", "/imperial-ekran/", "/imperial2/", "/imperial3/", "/imperial4/")
TECH_SLUGS = {"metrika", "account"}
CLUB_SLUGS = {slug for slug, _ in CLUBS}


def _parts(route: str) -> list[str]:
    return [p for p in route.split("/") if p]


def group_of(route: str) -> str:
    if route == "/":
        return "main"
    if route.startswith(TECH_PREFIXES):
        return "tech"
    parts = _parts(route)
    if parts and parts[0] in CLUB_SLUGS:
        if parts[-1] in TECH_SLUGS:
            return "tech"
        if len(parts) > 1 and parts[-1] in LEGAL_SLUGS:
            return "legal"
        return parts[0]
    return "tech"  # всё, что не разложено, – вниз, чтобы не мешало содержательным


def page_kind(route: str) -> str:
    """Сущность страницы – подпись в строке списка."""
    g = group_of(route)
    if route == "/":
        return "Главная сети"
    if g == "legal":
        return "Документ"
    if g == "tech":
        return "Служебная"
    parts = _parts(route)
    if len(parts) == 1:
        return "Главная клуба"
    if "blog" in parts:
        return "Статья"
    return "Страница"


def group_pages(pages):
    """(название группы, [(страница, уровень)], ключ). Главная клуба первой, вложенные страницы – уровнем ниже."""
    buckets = {key: [] for key, _ in GROUPS}
    for p in pages:
        buckets[group_of(p["route"])].append(p)
    out = []
    for key, title in GROUPS:
        rows = sorted(buckets[key], key=lambda x: (len(_parts(x["route"])) > 1, x["route"]))
        if key in CLUB_SLUGS:
            out.append((title, [(p, max(0, len(_parts(p["route"])) - 2)) for p in rows], key))
        else:
            out.append((title, [(p, 0) for p in rows], key))
    return out


def install(admin) -> None:
    """Подставить группы и типы Balance в модуль кабинета эталона."""
    admin.GROUPS = GROUPS
    admin._group_of = group_of
    admin._page_kind = page_kind
    admin.group_pages = group_pages
