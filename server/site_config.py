"""Настройки сайта в одном месте: всё, что в коде эталона EV было зашито под evolutioncarservice.ru.

Сервер и кабинет перенесены с сервера Анжелы (~/Sites/angela-pmu-krasnodar/server, основа – EV SIBIR) и модулей EV;
здесь – данные Balance (сеть фитнес-клубов, Краснодар).
Секреты (пароль кабинета, токен бота, ключи API) – только в окружении, не здесь.
"""

import os

# Боевой домен сайта; стенд – balance.deford.ru (SITE_URL в окружении).
DOMAIN = "balance-fit.ru"
SITE_URL = os.environ.get("SITE_URL", f"https://{DOMAIN}")
BRAND = "Balance – сеть фитнес-клубов"
BRAND_SHORT = "Balance"

# Город – для SEO-проверок и подписей кабинета. Падежи нужны в текстах.
CITY = "Краснодар"
CITY_IN = "в Краснодаре"
CITY_GEN = "Краснодара"
YANDEX_REGION = 35  # Краснодар в кодах регионов Яндекса

# Краснодар живёт по московскому времени; база заявок хранит UTC.
TZ = "Europe/Moscow"

# Search Console: ресурс «префикс URL», подтверждение метатегом (шаг 12 плана).
GSC_SITE = f"https://{DOMAIN}/"

# Счётчик Метрики сайта balance-fit.ru (доступ на просмотр, решение 24.12.2026).
METRIKA_COUNTER = int(os.environ.get("METRIKA_COUNTER", "71090701") or 0)

# Пути внутри контейнера (тома – в deploy/compose.yml).
SITE_ROOT = os.environ.get("SITE_ROOT", "/var/www/balance")
DATA_DIR = os.environ.get("DATA_DIR", "/opt/balance-data")

# Разделы кабинета, открытые клиенту (Артём 24.12.2026, «полная админка по новым стандартам»): страницы, редактор,
# заявки, метрика, поведение, SEO-аналитика, позиции (без нейросетей). Рекомендации – под замком.
# «Точки А» в кабинетах нет с 11.12.2026.
OPEN = {s.strip() for s in os.environ.get("CABINET_OPEN", "pages,editor,leads,metrika,behavior,seo,positions").split(",") if s.strip()}
