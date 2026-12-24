#!/usr/bin/env python3
"""Настройки кабинета: что за сайт, код для <head>, привязки платных сервисов, почта.

Владелец 07.11.2026: «добавь настройки… после адреса сайта с края шестерёночка,
нажимаю – настройки, там написано, что это за сайт, добавление HTML-кода,
добавление OpenRouter и всё, что там надо будет – это всё вот там будет
привязываться. Плюс сброс логина, пароля, который сбрасывает на почту».

Где лежит. Файл settings.json в томе данных рядом с базой заявок
(DATA_DIR, том данных), а НЕ рядом с кодом: /app смонтирован только для чтения,
запись туда падает с «Read-only file system». Права 600: внутри ключи.

Что считается привязкой платного сервиса. Платные съёмы запускаются только по
кнопке и только при живой привязке – иначе кабинет честно говорит, что её нет
(владелец: «если нет привязки XMLRiver, то сказать, что её нет»). XMLRiver
исторически приходит из окружения контейнера, поэтому проверяем и окружение, и
настройки: ключ, введённый в кабинете, главнее, потому что его владелец видел
последним.

Ключи наружу не отдаём никогда – ни в экран, ни в журнал. Экран получает только
«привязан да/нет», когда и чем, и четыре последних знака, чтобы владелец узнал
свой ключ.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import pathlib
import re
import tempfile

PATH = pathlib.Path(os.environ.get("SITE_SETTINGS", os.path.join(os.environ.get("DATA_DIR", "/opt/angela-pmu-data"), "settings.json")))

# Код в <head> идёт на ВСЕ публичные страницы сайта, поэтому ограничиваем размер:
# вставка на 100 КБ замедлит каждую страницу, а опечатка в теге сломает вёрстку
# всего сайта сразу. Вставить может только вошедший в кабинет, но ошибиться может
# и он – поэтому рядом с полем стоит предупреждение и выключатель.
HEAD_LIMIT = 8 * 1024

# Поля, которые можно менять из кабинета. Значение – подпись для журнала правок.
TEXT_FIELDS = {
    "site_name": "название сайта",
    "site_about": "о сайте",
    "head_html": "код в <head>",
    "notify_email": "почта для писем",
}
# Платные сервисы: ключ в настройках -> (название, какие поля, переменные окружения)
PAID = {
    "xmlriver": {
        "title": "XMLRiver",
        "what": "съём позиций в Яндексе и Google",
        "fields": ("user", "key"),
        "env": ("XMLRIVER_USER", "XMLRIVER_KEY"),
    },
    "openrouter": {
        "title": "OpenRouter",
        "what": "видимость в ответах нейросетей",
        "fields": ("key",),
        "env": ("OPENROUTER_KEY",),
    },
}


def _blank() -> dict:
    return {"site_name": "", "site_about": "", "head_html": "", "head_on": False,
            "notify_email": "", "paid": {}, "log": []}


def load() -> dict:
    """Настройки с диска. Файла нет или он битый – пустые настройки, без падения."""
    try:
        data = json.loads(PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return _blank()
    out = _blank()
    if isinstance(data, dict):
        for k in out:
            if k in data and isinstance(data[k], type(out[k])):
                out[k] = data[k]
    return out


def save(data: dict) -> None:
    """Запись целиком и сразу: сначала во временный файл рядом, потом замена.

    Так при обрыве (место на диске, перезапуск) на месте остаётся прежний файл,
    а не половина нового – иначе можно потерять все привязки разом.
    """
    PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = tempfile.NamedTemporaryFile("w", dir=PATH.parent, delete=False,
                                      encoding="utf-8", suffix=".tmp")
    try:
        with tmp:
            json.dump(data, tmp, ensure_ascii=False, indent=1)
        os.chmod(tmp.name, 0o600)   # внутри ключи – читать может только владелец процесса
        os.replace(tmp.name, PATH)
    except BaseException:
        pathlib.Path(tmp.name).unlink(missing_ok=True)
        raise


def note(data: dict, text: str) -> None:
    """Строка в журнал правок: что изменили и когда. Значений не пишем."""
    data["log"] = ([{"at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                     "what": text}] + list(data.get("log") or []))[:30]


def tail(value: str) -> str:
    """Последние знаки ключа, чтобы владелец узнал свой – но не прочитал целиком."""
    value = (value or "").strip()
    return f"…{value[-4:]}" if len(value) > 7 else "…"


def paid_status(name: str, data: dict | None = None) -> dict:
    """Привязан ли платный сервис: откуда ключ, когда введён, последние знаки.

    Порядок важен: ключ из кабинета главнее переменной окружения, потому что его
    владелец вводил последним и видит в этом экране.
    """
    spec = PAID[name]
    data = load() if data is None else data
    saved = (data.get("paid") or {}).get(name) or {}
    values = {f: (saved.get(f) or "").strip() for f in spec["fields"]}
    source = "кабинет"
    if not all(values.values()):
        env = {f: (os.environ.get(e) or "").strip() for f, e in zip(spec["fields"], spec["env"])}
        if all(env.values()):
            values, source = env, "окружение сервера"
    ok = all(values.values())
    main = values.get("key") or next(iter(values.values()), "")
    return {"name": name, "title": spec["title"], "what": spec["what"], "ok": ok,
            "source": source if ok else "", "tail": tail(main) if ok else "",
            "since": saved.get("since", "") if ok and source == "кабинет" else "",
            "fields": spec["fields"]}


def credentials(name: str) -> dict:
    """Значения ключей для самого съёма. Только для серверного кода, не для экрана."""
    spec = PAID[name]
    saved = (load().get("paid") or {}).get(name) or {}
    values = {f: (saved.get(f) or "").strip() for f in spec["fields"]}
    if all(values.values()):
        return values
    return {f: (os.environ.get(e) or "").strip() for f, e in zip(spec["fields"], spec["env"])}


def set_paid(data: dict, name: str, values: dict) -> str:
    """Сохранить ключи сервиса. Пустое поле оставляет прежнее значение.

    Правило владельца 17.10.2026 («нахуй ты ключ сбрасываешь»): неподошедший или
    пустой новый ключ НЕ стирает рабочий. Поэтому пустые поля игнорируем, а
    снятие привязки делается отдельной кнопкой, осознанно.
    """
    spec = PAID[name]
    cur = dict((data.setdefault("paid", {})).get(name) or {})
    changed = [f for f in spec["fields"] if (values.get(f) or "").strip()]
    for f in changed:
        cur[f] = values[f].strip()
    if not changed:
        return ""
    cur["since"] = dt.date.today().isoformat()
    data["paid"][name] = cur
    return f'{spec["title"]}: обновлено ({", ".join(changed)})'


def drop_paid(data: dict, name: str) -> str:
    if (data.get("paid") or {}).pop(name, None) is None:
        return ""
    return f'{PAID[name]["title"]}: привязка снята'


# Домены из вставленного кода – чтобы он реально заработал на сайте.
# Защитный заголовок Content-Security-Policy в site_server.py разрешает грузить
# скрипты только с перечисленных адресов. Если владелец вставит код чужого
# счётчика, браузер его молча заблокирует, и человек будет думать, что настройка
# не сработала. Поэтому домены из кода собираем и отдаём серверу, чтобы он их
# дописал в заголовок.
_HOST_RE = re.compile(r"""(?:src|href)\s*=\s*["']https://([a-z0-9.-]+)""", re.I)


def head_hosts(head_html: str) -> list[str]:
    """Домены, на которые ссылается вставленный код (только https)."""
    out = []
    for host in _HOST_RE.findall(head_html or ""):
        host = host.lower().strip(".")
        if host and host not in out and "." in host:
            out.append(host)
    return out[:20]
