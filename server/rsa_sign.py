#!/usr/bin/env python3
"""Подпись RS256 без внешних зависимостей – для JWT сервисного аккаунта Google.

Зачем. 07.11.2026 в кабинете было: «Search Console: не удалось подписать запрос
к Google (openssl)». Причина: сайт работает в контейнере python:3.12-alpine, а в
этом образе нет ни openssl, ни пакета cryptography. Поставить их руками нельзя –
при пересоздании контейнера (а оно бывает при каждой правке конфигурации)
установленное пропадает, и Search Console отвалится снова, молча.

Поэтому подпись считается здесь, на одном стандартном Python: hashlib для SHA-256
и возведение в степень по модулю для самой RSA. Внешнего ничего не нужно, значит
ломаться нечему.

Что такое RS256: JWT подписывается RSASSA-PKCS1-v1_5 с SHA-256 (RFC 8017, §8.2).
Шаги: посчитать SHA-256 от сообщения, обернуть хэш в ASN.1-структуру DigestInfo,
дописать слева отступ из байтов 0xFF до длины ключа (это EMSA-PKCS1-v1_5), и
возвести получившееся число в степень d по модулю n – это и есть подпись.

Ключ сервисного аккаунта Google приходит в PEM формата PKCS#8
(«BEGIN PRIVATE KEY»), внутри которого лежит RSAPrivateKey. Разбираем ASN.1
ровно настолько, чтобы достать модуль n и секретную экспоненту d.

Проверка: scripts/proverka_podpisi.py – сверяет результат с openssl на маке.
"""

import base64
import hashlib

# Префикс DigestInfo для SHA-256 (RFC 8017, приложение B.1): это ASN.1-обёртка
# «алгоритм sha-256, дальше 32 байта хэша». Константа, а не вычисление.
SHA256_PREFIX = bytes.fromhex("3031300d060960864801650304020105000420")


class SignError(Exception):
    """Ключ не разобрался или не подходит для RS256."""


def _read_len(data: bytes, i: int) -> tuple[int, int]:
    """Длина ASN.1-элемента. Возвращает (длина, индекс после неё)."""
    n = data[i]
    i += 1
    if n < 0x80:            # короткая форма: длина записана одним байтом
        return n, i
    count = n & 0x7F        # длинная форма: дальше count байтов длины
    if count == 0 or count > 4:
        raise SignError("неожиданная длина в ASN.1")
    return int.from_bytes(data[i:i + count], "big"), i + count


def _elements(data: bytes, i: int, end: int):
    """Перебор элементов ASN.1 по порядку: отдаёт (тег, содержимое)."""
    while i < end:
        tag = data[i]
        length, i = _read_len(data, i + 1)
        yield tag, data[i:i + length]
        i += length


def _unwrap_pkcs8(der: bytes) -> bytes:
    """Из PKCS#8 (PrivateKeyInfo) достаём вложенный RSAPrivateKey.

    Структура: SEQUENCE { INTEGER version, SEQUENCE algorithm, OCTET STRING key }.
    Нас интересует третий элемент – в нём лежит RSAPrivateKey как есть.
    """
    if not der or der[0] != 0x30:
        raise SignError("ключ не похож на ASN.1 SEQUENCE")
    total, start = _read_len(der, 1)
    for tag, body in _elements(der, start, start + total):
        if tag == 0x04:                      # OCTET STRING
            return body
    raise SignError("в PKCS#8 не нашлось вложенного ключа")


def _rsa_numbers(der: bytes) -> tuple[int, int]:
    """Модуль n и секретная экспонента d из RSAPrivateKey.

    Структура: SEQUENCE { version, n, e, d, p, q, ... } – нужны второй и
    четвёртый INTEGER.
    """
    if not der or der[0] != 0x30:
        raise SignError("RSAPrivateKey не похож на ASN.1 SEQUENCE")
    total, start = _read_len(der, 1)
    ints = [body for tag, body in _elements(der, start, start + total) if tag == 0x02]
    if len(ints) < 4:
        raise SignError("в ключе меньше чисел, чем нужно для RSA")
    n = int.from_bytes(ints[1], "big")
    d = int.from_bytes(ints[3], "big")
    if n <= 0 or d <= 0:
        raise SignError("в ключе нет модуля или секретной экспоненты")
    return n, d


def load_pem(pem: str) -> tuple[int, int]:
    """PEM вида «BEGIN PRIVATE KEY» или «BEGIN RSA PRIVATE KEY» -> (n, d)."""
    lines = [l.strip() for l in pem.strip().splitlines()]
    body = "".join(l for l in lines if l and not l.startswith("-----"))
    if not body:
        raise SignError("в ключе нет тела PEM")
    try:
        der = base64.b64decode(body)
    except Exception:
        raise SignError("тело ключа не раскодировалось из base64") from None
    header = next((l for l in lines if l.startswith("-----BEGIN")), "")
    if "RSA PRIVATE KEY" in header:          # PKCS#1 – RSAPrivateKey сразу
        return _rsa_numbers(der)
    return _rsa_numbers(_unwrap_pkcs8(der))  # PKCS#8 – сначала развернуть


def sign_rs256(message: bytes, pem: str) -> bytes:
    """Подпись RS256: тот же результат, что `openssl dgst -sha256 -sign key`."""
    n, d = load_pem(pem)
    size = (n.bit_length() + 7) // 8
    digest_info = SHA256_PREFIX + hashlib.sha256(message).digest()
    # EMSA-PKCS1-v1_5: 0x00 0x01, затем 0xFF до нужной длины, 0x00, затем хэш.
    # Отступ должен быть не меньше 8 байтов – иначе ключ слишком короткий.
    pad = size - len(digest_info) - 3
    if pad < 8:
        raise SignError("ключ слишком короткий для подписи SHA-256")
    block = b"\x00\x01" + b"\xff" * pad + b"\x00" + digest_info
    return pow(int.from_bytes(block, "big"), d, n).to_bytes(size, "big")
