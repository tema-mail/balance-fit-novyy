#!/usr/bin/env python3
"""Экран «Настройки» кабинета – шестерёнка рядом с адресом сайта.

Владелец 07.11.2026: «после адреса сайта с края такое колесико, шестереночка,
на нее нажимаю, становится настройки… там написано, что это за сайт, добавление
HTML-кода, добавление OpenRouter и все, что там надо будет – это все вот там
будет привязываться. Плюс сброс логина, пароля, который сбрасывает на почту.
Ну и привязка, наверное, почта какая-то».

Четыре панели:
  1. Этот сайт – адрес, название, описание и факты, которые владелец не меняет
     (счётчик Метрики, где лежит, как собираются бесплатные данные).
  2. Код в <head> – вставка счётчиков и проверочных кодов, с выключателем.
  3. Платные сервисы – привязки XMLRiver и OpenRouter: съём только по кнопке и
     только при живой привязке.
  4. Доступ и почта – почта для писем и сброс логина с паролем. Сброс пока не
     работает по-настоящему, и на экране это написано прямо: логика – в тексте
     панели и в докстринге _access().

Поля для ключей – по правилу владельца 17.10.2026 («нахуй ты ключ сбрасываешь»):
никогда не type="password", иначе менеджер паролей Chrome подставляет туда пароль
кабинета и затирает рабочий ключ. Поэтому type="text" со скрытым начертанием,
autocomplete off, пустое при открытии, и пустое поле НЕ стирает прежний ключ.
"""

from __future__ import annotations
import site_config

import html
import os

import site_settings as st

E = html.escape

CSS = """
.set{max-width:900px;margin:0 auto;padding:18px 16px 40px;display:grid;gap:14px}
.set h1{margin:0;font-size:22px;font-weight:600}
.set .panel h2{margin:0 0 4px;font-size:16px;font-weight:600}
.set .hint{color:#77817e;font-size:13px;line-height:1.55;margin:0 0 12px}
.set label{display:block;font-size:13px;color:#4a524f;margin:12px 0 5px;font-weight:500}
.set input[type=text],.set input[type=email],.set textarea{width:100%;font:inherit;font-size:14px;
  padding:9px 12px;border:1px solid #dfe4e3;border-radius:8px;background:#fff;color:#1e1e1e}
.set textarea{min-height:120px;font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:13px;line-height:1.5}
.set input:focus,.set textarea:focus{outline:2px solid #0b4442;outline-offset:1px;border-color:#0b4442}
.set .keyinp{-webkit-text-security:disc}
.set .row{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin-top:14px}
.set .save{font:inherit;font-weight:600;border:0;border-radius:8px;background:#ffd43b;color:#1e1e1e;padding:9px 18px;cursor:pointer}
.set .thin{font:inherit;border:1px solid #dfe4e3;border-radius:8px;background:#fff;color:#1e1e1e;padding:8px 14px;cursor:pointer}
.set .thin.bad{border-color:#f3c1bd;color:#c4302b}
.set .facts{display:grid;gap:1px;background:#dfe4e3;border:1px solid #dfe4e3;border-radius:10px;overflow:hidden;margin-top:14px}
.set .facts div{background:#fff;padding:9px 12px;display:flex;flex-wrap:wrap;gap:4px 12px;font-size:13px}
.set .facts span{color:#77817e;min-width:190px}
.set .tag{display:inline-block;font-size:12px;font-weight:600;border-radius:6px;padding:2px 8px}
.set .tag.on{background:#dcf1e2;color:#1a7f37}.set .tag.off{background:#f1f3f2;color:#77817e}
.set .warn{background:#fffaf0;border:1px solid #f0d9a8;border-radius:10px;padding:11px 14px;font-size:13px;line-height:1.5;margin-top:12px}
.set .ok{background:#dcf1e2;border:1px solid #a9d9bb;border-radius:10px;padding:11px 14px;font-size:13px}
.set .svc{border-top:1px solid #eef1f0;padding-top:16px;margin-top:16px}
.set .svc:first-of-type{border-top:0;padding-top:0;margin-top:0}
.set .svc-head{display:flex;flex-wrap:wrap;gap:8px 12px;align-items:baseline}
.set .svc-head b{font-size:15px}
.set .switch{display:flex;gap:8px;align-items:center;font-size:13px;color:#4a524f;margin-top:12px}
.set .back{color:#005653;font-size:13px;text-decoration:none}
.gear{display:inline-flex;align-items:center;justify-content:center;width:30px;height:30px;margin-left:10px;
  border-radius:8px;color:#fff;text-decoration:none;font-size:16px;line-height:1;opacity:.85}
.gear:hover{background:rgba(255,255,255,.15);opacity:1}
"""


def gear(active: bool = False) -> str:
    """Шестерёнка для шапки – рядом с адресом сайта, как просил владелец."""
    style = ' style="background:rgba(255,255,255,.18);opacity:1"' if active else ""
    return (f'<a class="gear" href="/admin/settings" title="Настройки" '
            f'aria-label="Настройки"{style}>⚙</a>')


def _field(name: str, label: str, value: str, kind: str = "text", hint: str = "") -> str:
    h = f'<p class="hint" style="margin:4px 0 0">{hint}</p>' if hint else ""
    return (f'<label for="f-{name}">{label}</label>'
            f'<input id="f-{name}" type="{kind}" name="{name}" value="{E(value)}">{h}')


def _keyfield(name: str, label: str, filled: bool) -> str:
    """Поле для ключа. Не password – см. докстринг модуля."""
    ph = "ключ уже подключён – оставьте пустым, чтобы не менять" if filled else "вставьте ключ"
    return (f'<label for="f-{name}">{label}</label>'
            f'<input id="f-{name}" class="keyinp" type="text" name="{name}" value="" '
            f'placeholder="{ph}" autocomplete="off" spellcheck="false" '
            f'data-1p-ignore data-lpignore="true" data-form-type="other">')


def _about(data: dict, site: str) -> str:
    """Панель «Этот сайт»: что меняется владельцем и что просто факты."""
    counter = str(site_config.METRIKA_COUNTER or "не подключён")
    return f"""<section class="panel"><h2>Этот сайт</h2>
<p class="hint">Название и описание видит только кабинет – они нужны, чтобы не путать сайты между собой.</p>
<form method="post" action="/admin/settings">
<input type="hidden" name="act" value="about">
{_field("site_name", "Название", data.get("site_name") or "")}
{_field("site_about", "Чем занимается", data.get("site_about") or "",
        hint="Одна строка: кому и что продаём. Например «мастер перманентного макияжа, Краснодар».")}
<div class="row"><button class="save" type="submit">Сохранить</button></div></form>
<div class="facts">
<div><span>Адрес сайта</span><a href="{E(site)}" target="_blank" rel="noopener">{E(site)}</a></div>
<div><span>Счётчик Метрики</span>{E(counter)}</div>
<div><span>Бесплатные данные</span>собираются сами раз в неделю, в ночь на понедельник</div>
<div><span>Платные съёмы</span>только по кнопке и только с подтверждением</div>
</div></section>"""


def _head(data: dict) -> str:
    code = data.get("head_html") or ""
    on = bool(data.get("head_on"))
    hosts = st.head_hosts(code)
    hosts_txt = (f'Из кода видны адреса: {", ".join(E(h) for h in hosts)} – им разрешена загрузка.'
                 if hosts else "Внешних адресов в коде нет.")
    return f"""<section class="panel"><h2>Код в &lt;head&gt;</h2>
<p class="hint">Сюда вставляют счётчики, пиксели и проверочные коды поисковиков. Код попадает на все страницы сайта.</p>
<form method="post" action="/admin/settings">
<input type="hidden" name="act" value="head">
<label for="f-head_html">Код</label>
<textarea id="f-head_html" name="head_html" spellcheck="false">{E(code)}</textarea>
<div class="switch"><input type="checkbox" id="f-head_on" name="head_on" value="1"{" checked" if on else ""}>
<label for="f-head_on" style="margin:0">Подключён к сайту</label></div>
<div class="warn"><b>Осторожно.</b> Ошибка в коде ломает сразу все страницы сайта: сначала сохраните,
откройте главную и проверьте. Если что-то пошло не так – снимите галочку «Подключён к сайту», код
останется здесь, но на сайт не попадёт. Предел – {st.HEAD_LIMIT // 1024} КБ: больше замедлит каждую страницу.
<br>{hosts_txt}</div>
<div class="row"><button class="save" type="submit">Сохранить</button>
<span class="tag {"on" if on and code.strip() else "off"}">{"на сайте" if on and code.strip() else "не подключён"}</span></div>
</form></section>"""


def _paid(data: dict) -> str:
    """Панель привязок. Платный съём без привязки запускать нечем – и кабинет
    говорит об этом здесь, а не ошибкой после нажатия кнопки."""
    blocks = []
    for name in st.PAID:
        s = st.paid_status(name, data)
        tag = (f'<span class="tag on">привязан</span>' if s["ok"]
               else '<span class="tag off">не привязан</span>')
        where = ""
        if s["ok"]:
            bits = [f'источник: {E(s["source"])}']
            if s["tail"] and s["tail"] != "…":
                bits.append(f'ключ {E(s["tail"])}')
            if s["since"]:
                bits.append(f'введён {E(s["since"])}")'.rstrip(')"'))
            where = f'<p class="hint" style="margin:6px 0 0">{" · ".join(bits)}</p>'
        extra = ""
        if name == "openrouter":
            extra = ('<p class="hint" style="margin:6px 0 0">Съём по нейросетям запускается с рабочего '
                     'компьютера: российский сервер OpenRouter не пускает. Ключ здесь нужен, чтобы '
                     'кабинет знал, что привязка есть, и считал смету.</p>')
        fields = "".join(
            _keyfield(f"{name}_{f}", {"user": "Логин (user)", "key": "Ключ"}.get(f, f), s["ok"])
            for f in s["fields"])
        drop = ("" if not s["ok"] or s["source"] != "кабинет" else
                f'<button class="thin bad" type="submit" name="act" value="drop:{name}">Снять привязку</button>')
        blocks.append(f"""<div class="svc"><div class="svc-head"><b>{E(s["title"])}</b>{tag}
<span class="hint" style="margin:0">{E(s["what"])}</span></div>{where}{extra}
<form method="post" action="/admin/settings">{fields}
<div class="row"><button class="save" type="submit" name="act" value="paid:{name}">Сохранить ключ</button>{drop}</div>
</form></div>""")
    return (f'<section class="panel"><h2>Платные сервисы</h2>'
            f'<p class="hint">Съём с этих сервисов стоит денег, поэтому он никогда не идёт сам: '
            f'только по кнопке в разделе и только после подтверждения.</p>{"".join(blocks)}</section>')


def _access(data: dict) -> str:
    """Панель «Доступ и почта».

    Сброс пароля сейчас НЕ работает, и это написано на экране. Почему: пароль
    кабинета приходит из переменной ADMIN_PASSWORD при запуске контейнера, в
    работе его подменить нечем, а почта с сервера не настроена – нужен пароль
    приложения у почтового ящика.

    Как это будет работать, когда включим (логика, которую просил объяснить
    владелец):
      1. Владелец вводит здесь почту и подтверждает её – на адрес уходит письмо
         со ссылкой, по ней почта помечается подтверждённой. Неподтверждённая
         почта в сбросе не участвует, иначе опечатка в адресе отрежет вход.
      2. На странице входа появляется «Забыли пароль» – там спрашивают только
         почту. Если она совпала с подтверждённой, уходит письмо со ссылкой;
         если не совпала, ответ тот же самый, чтобы по ответу нельзя было
         узнать рабочий адрес.
      3. Ссылка – одноразовая, живёт 30 минут: внутри случайный код, его хэш
         лежит в настройках, сам код только в письме. Перешли по ссылке –
         задаёте новый пароль, в настройки пишется его хэш, старая ссылка
         сгорает, все прежние входы разлогиниваются.
      4. Пароль с этого момента проверяется по хэшу из настроек, а
         ADMIN_PASSWORD остаётся запасным входом на случай потери почты.
      5. Ограничение: не больше трёх писем в час на адрес, иначе ящик можно
         завалить письмами с чужой стороны.
    """
    mail = data.get("notify_email") or ""
    return f"""<section class="panel"><h2>Доступ и почта</h2>
<p class="hint">Почта нужна для сброса пароля и как второй канал для заявок, если Телеграм молчит.</p>
<form method="post" action="/admin/settings">
<input type="hidden" name="act" value="mail">
{_field("notify_email", "Почта", mail, kind="email",
        hint="Пока только сохраняется: отправка писем с сервера не настроена, нужен пароль приложения у ящика.")}
<div class="row"><button class="save" type="submit">Сохранить</button></div></form>
<div class="warn"><b>Сброс логина и пароля – пока не работает.</b> Кнопка ниже ничего не отправляет:
пароль кабинета задаётся при запуске сервера, а почта с сервера не подключена. Как это будет
работать: вы подтверждаете почту письмом, на странице входа появляется «Забыли пароль», оттуда
уходит одноразовая ссылка на 30 минут, по ней задаётся новый пароль – и все прежние входы
сбрасываются. Запасной вход по старому паролю сервера остаётся, чтобы не потерять кабинет.</div>
<div class="row"><button class="thin" type="button" disabled>Сбросить логин и пароль</button>
<span class="hint" style="margin:0">включим вместе с почтой</span></div></section>"""


def render(params: dict, site: str, saved: str = "") -> str:
    data = st.load()
    done = f'<div class="ok">{E(saved)}</div>' if saved else ""
    return (f'<style>{CSS}</style><main class="set"><h1>Настройки</h1>'
            f'<a class="back" href="/admin">← к страницам сайта</a>{done}'
            f'{_about(data, site)}{_head(data)}{_paid(data)}{_access(data)}</main>')


def apply(form: dict) -> str:
    """Сохранить присланную форму. Возвращает строку для сообщения владельцу."""
    act = (form.get("act") or "").strip()
    data = st.load()
    msg = ""

    if act == "about":
        for f in ("site_name", "site_about"):
            data[f] = (form.get(f) or "").strip()[:200]
        msg = "Название и описание сохранены"

    elif act == "head":
        code = form.get("head_html") or ""
        if len(code.encode("utf-8")) > st.HEAD_LIMIT:
            return f"Код больше {st.HEAD_LIMIT // 1024} КБ – не сохранён"
        data["head_html"] = code
        data["head_on"] = bool(form.get("head_on"))
        msg = ("Код сохранён и подключён к сайту" if data["head_on"] and code.strip()
               else "Код сохранён, к сайту не подключён")

    elif act == "mail":
        mail = (form.get("notify_email") or "").strip()[:120]
        if mail and "@" not in mail:
            return "Это не похоже на адрес почты – не сохранено"
        data["notify_email"] = mail
        msg = "Почта сохранена" if mail else "Почта убрана"

    elif act.startswith("paid:"):
        name = act.split(":", 1)[1]
        if name not in st.PAID:
            return "Неизвестный сервис"
        values = {f: (form.get(f"{name}_{f}") or "") for f in st.PAID[name]["fields"]}
        msg = st.set_paid(data, name, values)
        if not msg:  # ничего не ввели – и записывать нечего, прежний ключ цел
            return "Поля пустые – прежний ключ оставлен"

    elif act.startswith("drop:"):
        name = act.split(":", 1)[1]
        if name not in st.PAID:
            return "Неизвестный сервис"
        msg = st.drop_paid(data, name)
        if not msg:
            return "Привязки и не было"

    else:
        return ""

    st.note(data, msg)
    st.save(data)
    return msg
