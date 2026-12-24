#!/bin/zsh
# Выкладка стенда Balance на FirstVDS Москва (ssh firstvds-msk). Запуск из корня репо: zsh deploy/deploy.sh
# Секреты (lead.env) создаются один раз на сервере, скрипт их не трогает.
set -euo pipefail
cd "${0:A:h}/.."
export PATH="$HOME/.local/node/bin:$PATH"
HOST=firstvds-msk
fail() { print -u2 "СТОП: $1"; exit 1; }
# 1. Сборка под корень домена + редактор, гейты
PUBLIC_BASE= npm run build >/dev/null
node ../site-editor/bin/site-editor.mjs build --dist dist --edits editor/edits.json --base '' >/dev/null
grep -rq 'href="/balance-fit' dist --include='*.html' && fail "в сборке ссылки на подпапку Pages"
grep -q 'noindex' dist/index.html || fail "стенд должен быть закрыт от поисковиков"
python3 -I -m py_compile server/*.py || fail "серверный код не компилируется"
python3 server/tests/test_pages.py >/dev/null || fail "тест групп страниц"
# 2. Заливка: сборка и код; данные и секреты не трогаем
ssh $HOST "mkdir -p /opt/balance/app/data /opt/balance/web /opt/balance/data/app-data && chown -R 10520:10520 /opt/balance/data && chmod 750 /opt/balance/data && test -f /opt/balance/lead.env" \
  || fail "на сервере нет /opt/balance/lead.env"
rsync -az --delete dist/ $HOST:/opt/balance/web/
rsync -az --delete --exclude='__pycache__' --exclude='data/' --exclude='tests/' server/ $HOST:/opt/balance/app/
rsync -az deploy/compose.yml deploy/caddy.block deploy/nginx.conf $HOST:/opt/balance/
# 3. Контейнер, блок Caddy (заменяется целиком), 301 с http
ssh $HOST 'set -e
  cd /opt/balance && docker compose up -d --force-recreate >/dev/null
  F=/opt/caddy/Caddyfile
  cp $F $F.bak-balance-$(date +%s)
  awk "/^# >>> balance:/{skip=1} !skip{print} /^# <<< balance/{skip=0}" $F > /tmp/Caddyfile.new
  cat /opt/balance/caddy.block >> /tmp/Caddyfile.new
  docker run --rm -v /tmp/Caddyfile.new:/etc/caddy/Caddyfile:ro caddy:2-alpine caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile >/dev/null 2>&1
  cat /tmp/Caddyfile.new > $F
  docker exec caddy caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile
  cp /opt/balance/nginx.conf /etc/nginx/conf.d/balance-stend.conf && nginx -t 2>/dev/null && systemctl reload nginx'
print "залито"
