# ThingsBoard


## Co jest w repo
- `thingsboard/device_profile_czujnik_ssl.json` - profil urządzeń
- `thingsboard/alarm_rules/` - 4 reguły alarmów
- `thingsboard/rule_chain_root.json` - rule chain
- `thingsboard/dashboard.json` - dashboard
- `setup.py` - tworzy urządzenia i atrybuty przez API
- `docker-compose.yml` - lokalny ThingsBoard CE
- `.env.example` - wzór konfiguracji

## Wymagania
- Docker + Docker Compose (albo konto ThingsBoard Cloud)
- Python 3.10+ i `pip install requests python-dotenv`

## Szybki start (lokalnie)
1. `docker compose up -d`, poczekaj parę minut na start
2. Wejdź na http://localhost:8080 (domyślne konto: dane z dokumentacji TB CE)
3. `cp .env.example .env` i uzupełnij adres, login, hasło
4. `python setup.py` - tworzy 3 urządzenia (Czujnik 1/2/3) z atrybutami
5. Zaimportuj w tej kolejności:
   1. profil urządzenia
   2. reguły alarmów (profil -> zakładka Alarm rules -> import)
   3. rule chain (jeśli zmieniany)
   4. dashboard
6. Sprawdź, czy alias w dashboardzie wskazuje typ `czujnik_ssl`

## Konfiguracja (.env)
TB_URL, TB_USER, TB_PASSWORD. Nie commituj `.env`.

## Test działania
Wyślij telemetrię na token urządzenia (token wypisze setup.py):

    curl -X POST http://localhost:8080/api/v1/<TOKEN>/telemetry \
      -H "Content-Type: application/json" \
      -d '{"ev":"podejrzane","podejrzane":1,"alarm":0,"brak_kontaktu":false}'

Powinien pojawić się alarm "Podejrzenie o kradzież" (Warning).
Klucze używane przez reguły: `alarm`, `podejrzane` (liczby 0/1),
`brak_kontaktu`, `niska_bateria` (boolean).

## Znane problemy
- Na ThingsBoard Cloud alarmy mogą być zablokowane limitem planu
  ("Alarms creation is disabled" w debugu reguły). Na lokalnym CE tego nie ma.
- Aliasy po konkretnych urządzeniach po imporcie są puste, trzeba je
  ustawić na nowo albo użyć aliasu po typie urządzenia.
Owner: Maciej.
