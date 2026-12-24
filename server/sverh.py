"""Вход «СВЕРХ админ» – отдельный логин и пароль владельца студии (Артём, 17.11.2026).

Стоит рядом со старым входом по ADMIN_PASSWORD и его не заменяет.
Хранение – в окружении (lead.env, права 600):
  SVERH_LOGIN      – логин;
  SVERH_PASS_HASH  – scrypt:<n>:<r>:<p>:<соль hex>:<хэш hex>.
Разделитель – двоеточие, а не «$»: docker compose подставляет переменные
в значениях env_file, и «$» в хэше превратился бы в пустоту.
Пароль открытым текстом нигде не хранится.

Хэш для env: python3 server/sverh.py < файл_с_паролем
Копия модуля из ~/Sites/ev-sibir/server/sverh.py.
"""

import hashlib
import hmac
import os
import secrets
import sys

N, R, P, DKLEN = 16384, 8, 1, 32


def make_hash(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=N, r=R, p=P, dklen=DKLEN)
    return f"scrypt:{N}:{R}:{P}:{salt.hex()}:{dk.hex()}"


def check_hash(password: str, stored: str) -> bool:
    try:
        kind, n, r, p, salt, want = stored.split(":")
        if kind != "scrypt":
            return False
        want_b = bytes.fromhex(want)
        dk = hashlib.scrypt(password.encode("utf-8"), salt=bytes.fromhex(salt),
                            n=int(n), r=int(r), p=int(p), dklen=len(want_b))
        return hmac.compare_digest(dk, want_b)
    except (ValueError, TypeError):
        return False


def check(login: str, password: str, env=None) -> bool:
    """True, если логин и пароль – СВЕРХ админа. Без настроек в env – всегда False."""
    env = os.environ if env is None else env
    want_login = env.get("SVERH_LOGIN", "").strip()
    stored = env.get("SVERH_PASS_HASH", "").strip()
    if not want_login or not stored or not password:
        return False
    same_login = hmac.compare_digest(login.strip().encode("utf-8"), want_login.encode("utf-8"))
    # хэш считаем и при чужом логине – чтобы время ответа не выдавало логин
    same_pass = check_hash(password, stored)
    return same_login and same_pass


if __name__ == "__main__":
    pw = sys.stdin.read().rstrip("\n")
    if not pw:
        sys.exit("пустой пароль")
    print(make_hash(pw))
