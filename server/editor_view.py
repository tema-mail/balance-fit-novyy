"""Кабинет → Редактор: правка текста, картинок и ссылок кнопок на странице сайта (модуль site-editor, как на Balance).

Интерфейс и данные редактора кладёт в сборку шаг `site-editor build` (dist/admin/editor/assets и /data).
Здесь – страница вкладки и отдача этих файлов только вошедшим в кабинет. Сохранение – коммит в GitHub
ключом владельца из браузера; выкладку на сервер делает .github/workflows/deploy.yml.
"""

import os
import pathlib

import site_config

REPO = os.environ.get("EDITOR_REPO", "tema-mail/angela-pmu-krasnodar")
TYPES = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".json": "application/json; charset=utf-8"}


def render() -> str:
    return (
        '<link rel="stylesheet" href="/admin/editor/assets/editor.css">'
        # кабинет EV задаёт светлый текст по умолчанию – редактору свой тёмный, иначе кнопки белые на белом
        '<style>#site-editor{color:#1c201f;background:#fff}#site-editor select,#site-editor input,#site-editor .se-seg button:not(.on),#site-editor .se-btn:not(.se-primary):not(.se-on){color:#1c201f}</style>'
        f'<div id="site-editor" data-repo="{REPO}" data-branch="main" data-edits="editor/edits.json" '
        'data-uploads="public/uploads/editor" data-base=""></div>'
        '<script src="/admin/editor/assets/editor.js"></script>'
    )
# Balance: кнопка «Блоки» нажата – светлый текст на тёмном (стиль .se-on модуля site-editor).


def static(path: str):
    """(тип, байты) для /admin/editor/assets|data/*, иначе None. Выход за папку редактора запрещён."""
    if not (path.startswith("/admin/editor/assets/") or path.startswith("/admin/editor/data/")):
        return None
    root = pathlib.Path(site_config.SITE_ROOT, "admin", "editor").resolve()
    f = pathlib.Path(site_config.SITE_ROOT, path.lstrip("/")).resolve()
    if root not in f.parents or not f.is_file() or f.suffix not in TYPES:
        return None
    return TYPES[f.suffix], f.read_bytes()
