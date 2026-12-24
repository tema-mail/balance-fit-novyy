# Состояние – новый сайт Balance (Deford2027/balance-fit)

Репо https://github.com/Deford2027/balance-fit, клон на маке `~/Sites/balance-fit-novyy`.
Показ https://deford2027.github.io/balance-fit/ (noindex, robots Disallow), выкладка – push в main → Actions.
Не путать с `~/Sites/balance-fit` (tema-mail/balance-fit – старая копия Тильды с редактором и СВЕРХ админом).

## Ход работ
- 09.12.2026 – последние правки по владельцу (галерея Империала, подвал, попап раз в сутки) – см. docs/РЕШЕНИЯ.md.
- 19.12.2026 – Артём: «подними сайт баланса новый, который на deford2027, собирай». Склонирован в ~/Sites/balance-fit-novyy,
  `npm ci` + `PUBLIC_BASE=/balance-fit npm run build` – 144 страницы за 4 с, без ошибок. Просмотр сборки (`astro preview`)
  отвечает 200 на главной, трёх клубах и внутренних, 404 на несуществующем. Живой Pages совпадает с последним коммитом 36f5fd1.
  `astro dev` падает по памяти (куча 2 ГБ за 15 с) – в ТЕХДОЛГ. Смотреть локально – через build + preview.
- 22.12.2026 – Артём: «не нравятся главные экраны клуба, на главной показать сам клуб, по 3 варианта на клуб отдельной страницей, текст поменять». Сделаны /hero/imperial, /hero/abricosovo, /hero/admiral (подробно – РЕШЕНИЯ.md). Пуш в Deford2027/balance-fit по-прежнему запрещён (push:false у tema-mail) – показ с зеркала https://tema-mail.github.io/balance-fit-novyy/hero/imperial/ (репо tema-mail/balance-fit-novyy, remote `tema`). Ждём выбор варианта по каждому клубу.
- 24.12.2026 – Артём: «делай админку полную к балансу по всем новым стандартам» (с редактором блоков). Чат переехал: выжимка ~/.claude/vyzhimki/balance-adminka-2026-12-24.md, работа – в новом чате.
