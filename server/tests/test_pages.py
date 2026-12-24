"""Раздел «Страницы»: каждая страница сборки Balance разложена в свою группу, служебные – вниз.

Запуск: python3 -m pytest server/tests  (или python3 server/tests/test_pages.py). Если рядом есть собранный dist/ –
проверяются настоящие страницы сайта, иначе – образцы адресов.
"""

import os
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[1]))
os.environ.setdefault("SITE_ROOT", str(HERE.parents[2] / "dist"))

import site_balance as sb  # noqa: E402

DIST = pathlib.Path(os.environ["SITE_ROOT"])
SAMPLE = ["/", "/imperial/", "/imperial/kids/", "/imperial/kids/services/", "/imperial/blog/bal-bassejn-krasnodar/",
          "/abricosovo/cards/", "/admiral/rekvizity/", "/imperial/pravila-bezopasnosty/", "/abricosovo/account/",
          "/admiral/metrika/", "/old/imperial/", "/hero/admiral/", "/hero-variants/", "/imperial2/", "/imperial-ekran/"]


def routes():
    if not DIST.exists():
        return SAMPLE
    out = []
    for f in DIST.rglob("index.html"):
        rel = f.parent.relative_to(DIST).as_posix()
        if rel.split("/")[0] in ("admin", "_astro", "_t"):
            continue
        out.append("/" if rel == "." else f"/{rel}/")
    return out


def test_every_page_has_one_group():
    rs = routes()
    groups = sb.group_pages([{"route": r} for r in rs])
    placed = [p["route"] for _, rows, _ in groups for p, _ in rows]
    assert sorted(placed) == sorted(rs)
    assert [k for _, _, k in groups] == ["main", "imperial", "abricosovo", "admiral", "legal", "tech"]


def test_service_pages_are_tech():
    for r in ["/old/imperial/", "/hero/admiral/", "/hero-variants/", "/imperial2/", "/imperial3/", "/imperial4/",
              "/imperial-ekran/", "/abricosovo/account/", "/admiral/metrika/"]:
        assert sb.group_of(r) == "tech", r
    assert sb.page_kind("/old/imperial/") == "Служебная"


def test_clubs_docs_and_kinds():
    assert sb.group_of("/") == "main" and sb.page_kind("/") == "Главная сети"
    assert sb.group_of("/imperial/") == "imperial" and sb.page_kind("/imperial/") == "Главная клуба"
    assert sb.group_of("/abricosovo/cards/") == "abricosovo" and sb.page_kind("/abricosovo/cards/") == "Страница"
    assert sb.page_kind("/imperial/blog/bal-bassejn-krasnodar/") == "Статья"
    for r in ["/admiral/rekvizity/", "/imperial/pravila-bezopasnosty/", "/abricosovo/dogovor/"]:
        assert sb.group_of(r) == "legal" and sb.page_kind(r) == "Документ", r


def test_club_home_first_and_nested_level():
    rows = dict((k, rows) for _, rows, k in sb.group_pages([{"route": r} for r in SAMPLE]))["imperial"]
    assert rows[0][0]["route"] == "/imperial/" and rows[0][1] == 0
    lv = {p["route"]: n for p, n in rows}
    assert lv["/imperial/kids/"] == 0 and lv["/imperial/kids/services/"] == 1


def test_install_into_admin():
    import admin
    sb.install(admin)
    assert admin.GROUPS[0] == ("main", "Сеть")
    pages = admin.scan_pages()
    if DIST.exists():
        assert len(pages) == len(routes())
        assert all(p["kind"] for p in pages)
        tech = [p["route"] for p in pages if p["kind"] == "Служебная"]
        assert "/imperial2/" in tech and not any(r.startswith("/imperial/") and r.count("/") == 3 and "metrika" not in r for r in tech)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
