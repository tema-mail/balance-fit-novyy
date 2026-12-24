"""Настройки сайта в одном месте: всё, что в коде эталона EV было зашито под evolutioncarservice.ru.

Сервер и кабинет перенесены с EV SIBIR (~/Documents/ev-sibir/server); здесь – данные Анжелы.
Секреты (пароль кабинета, токен бота, ключи API) – только в окружении, не здесь.
"""

import os

DOMAIN = "permanentbogatyryova.ru"
SITE_URL = os.environ.get("SITE_URL", f"https://{DOMAIN}")
BRAND = "Анжела Богатырёва – перманентный макияж"
BRAND_SHORT = "Анжела Богатырёва"

# Город – для SEO-проверок и подписей кабинета. Падежи нужны в текстах.
CITY = "Краснодар"
CITY_IN = "в Краснодаре"
CITY_GEN = "Краснодара"
YANDEX_REGION = 35  # Краснодар в кодах регионов Яндекса

# Краснодар живёт по московскому времени; база заявок хранит UTC.
TZ = "Europe/Moscow"

# Search Console: ресурс «префикс URL», подтверждение метатегом (шаг 12 плана).
GSC_SITE = f"https://{DOMAIN}/"

# Счётчик Метрики заводится на шаге 12 плана; до него – 0 («не подключён»).
METRIKA_COUNTER = int(os.environ.get("METRIKA_COUNTER", "0") or 0)

# Пути внутри контейнера (тома – в deploy/compose.yml).
SITE_ROOT = os.environ.get("SITE_ROOT", "/var/www/angela-pmu")
DATA_DIR = os.environ.get("DATA_DIR", "/opt/angela-pmu-data")

# Разделы кабинета, открытые клиенту. Базовый ЛК (владелец 11.11.2026): страницы, редактор, заявки, метрика.
# Остальное – под замком: seo (SEO-аналитика и блоки AEO/GEO/кластер в карточке страницы), positions, tochka,
# recommendations. Точка А открывается только вместе с positions и seo – когда ведём сайт по SEO.
OPEN = {s.strip() for s in os.environ.get("CABINET_OPEN", "pages,editor,leads,metrika").split(",") if s.strip()}
