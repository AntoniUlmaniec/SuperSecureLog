#!/usr/bin/env bash
# SuperSecureLog – tworzy i uruchamia bazę PostgreSQL + TimescaleDB w Dockerze.
#   ./uruchom_baze.sh           start (tworzy bazę i tabele, jeśli ich nie ma)
#   ./uruchom_baze.sh schemat   wgraj ponownie db/init/01_schema.sql (bezpieczne, IF NOT EXISTS)
#   ./uruchom_baze.sh logi      ostatnie logi kontenera
#   ./uruchom_baze.sh stop      zatrzymanie (dane zostają)
#   ./uruchom_baze.sh reset     USUWA wszystkie dane i tworzy bazę od nowa
#   ./uruchom_baze.sh psql      konsola SQL
set -euo pipefail
cd "$(dirname "$0")"
C=ssl_timescaledb

command -v docker >/dev/null || { echo "Brak Dockera - zainstaluj Docker Desktop / Docker Engine."; exit 1; }
docker compose version >/dev/null 2>&1 || { echo "Brak 'docker compose' (wtyczka Compose v2)."; exit 1; }

if [[ ! -f .env ]]; then
  cp .env.example .env
  pass=$(LC_ALL=C tr -dc 'A-Za-z0-9' </dev/urandom | head -c 20 || true)
  sed -i.bak "s/^DB_PASSWORD=.*/DB_PASSWORD=${pass}/" .env && rm -f .env.bak
  echo "Utworzono .env z losowym hasłem bazy. Uzupełnij w nim TB_HOST i TB_TOKEN."
fi
set -a; source .env; set +a
U=${DB_USER:-ssl}; D=${DB_NAME:-ssl}

wgraj_schemat() {
  echo "Wgrywam db/init/01_schema.sql ..."
  docker cp db/init/01_schema.sql "$C:/tmp/01_schema.sql" >/dev/null
  docker exec "$C" psql -v ON_ERROR_STOP=1 -U "$U" -d "$D" -f /tmp/01_schema.sql \
    || { echo "Błąd w schemacie (wyżej komunikat ERROR z psql)."; exit 1; }
}

czekaj() {
  echo -n "Czekam na bazę"
  st="?"
  for _ in $(seq 1 90); do
    st=$(docker inspect -f '{{.State.Health.Status}}' "$C" 2>/dev/null || echo "?")
    [[ "$st" == "healthy" ]] && break
    echo -n "."; sleep 2
  done
  echo
  [[ "$st" == "healthy" ]] || { docker logs --tail 40 "$C"; echo "Baza nie wstała - logi powyżej."; exit 1; }
}

case "${1:-start}" in
  start)
    docker compose up -d
    czekaj
    if [[ "$(docker exec "$C" psql -U "$U" -d "$D" -At -c "SELECT to_regclass('public.zdarzenia') IS NOT NULL")" != "t" ]]; then
      echo "Brak tabel (inicjalizacja nie przeszła) - wgrywam schemat ręcznie."
      wgraj_schemat
    fi
    docker exec "$C" psql -U "$U" -d "$D" \
      -c "SELECT extversion AS timescaledb FROM pg_extension WHERE extname='timescaledb';" \
      -c "SELECT hypertable_name FROM timescaledb_information.hypertables;"
    echo "Baza gotowa: postgresql://$U@localhost:${DB_PORT:-5432}/$D"
    ;;
  schemat) wgraj_schemat ;;
  logi)  docker logs --tail 80 "$C" ;;
  stop)  docker compose stop ;;
  reset)
    read -rp "Usunąć WSZYSTKIE dane bazy? wpisz TAK: " ok
    [[ "$ok" == "TAK" ]] || exit 1
    docker compose down -v && "$0" start
    ;;
  psql)  docker exec -it "$C" psql -U "$U" -d "$D" ;;
  *) echo "użycie: $0 [start|schemat|logi|stop|reset|psql]"; exit 1 ;;
esac
