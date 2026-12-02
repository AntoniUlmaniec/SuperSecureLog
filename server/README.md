# Server
Script receiving JSON messages from the receiver and storing them in the local database and in ThingsBoard at the same time.
Test data generator.
Owner: Sebastian.

## Pliki
| Plik | Co robi |
|---|---|
| `docker-compose.yml` | kontener PostgreSQL 16 + TimescaleDB (`timescale/timescaledb:latest-pg16`) z trwałym wolumenem |
| `db/init/01_schema.sql` | tabele, hypertabele, widoki, agregat godzinowy, kompresja – wykonuje się przy pierwszym starcie |
| `uruchom_baze.sh` / `uruchom_baze.ps1` | tworzy `.env`, uruchamia bazę i czeka aż wstanie (`start`, `stop`, `reset`, `psql`) |
| `ssl_serwer.py` | odbiornik USB → baza + ThingsBoard (MQTT), wykrywanie utraty kontaktu, generator danych testowych |
| `.env.example` | wzór konfiguracji (hasło bazy, host i token ThingsBoard, port COM) |

## Szybki start
```bash
cd server
./uruchom_baze.sh                 # Windows: .\uruchom_baze.ps1
pip install -r requirements.txt
# uzupełnij TB_HOST i TB_TOKEN w .env
python ssl_serwer.py --symuluj    # test bez sprzętu
python ssl_serwer.py --port COM6  # prawdziwy odbiornik
```
`--bez-tb` / `--bez-bazy` wyłącza jedno z wyjść, `--stdin` odtwarza zapisany log, `-v` pokazuje linie `#`.

## Baza
- `wezly` – **położenie stosów** (wezel → nazwa, lat, lon). Ramki nie mają GPS, więc mapa w ThingsBoard bierze współrzędne stąd.
  Dodanie czujnika: `INSERT INTO wezly VALUES (2, 'Stos przy drodze', 50.06, 19.94);` i restart serwera.
- `zdarzenia` (hypertabela) – zdarzenia czujników `alarm/podejrzane/info/zyje/test`, wszystkie pola z `docs/data_format.md`,
  `czas` = zegar serwera, `testowe` = `ev=test` albo flaga `test`.
- `ramki_odebrane` – klucz unikalny `(wezel, boot, seq)`; duplikaty nie trafiają ani do bazy, ani do ThingsBoard.
- `zdarzenia_odbiornika` (hypertabela) – `start/blad/odrzucona/powtorka_odrzucona/reset_licznikow`, cała linia w `dane` (JSONB).
- Widoki: `ostatni_kontakt` (czujnik milczy > 6,5 h), `alarmy`; agregat `zdarzenia_godzinowo` do wykresów.
- Kompresja danych starszych niż 30 dni.

## ThingsBoard (MQTT, Gateway API)
1. W ThingsBoard: *Devices → + Add device*, nazwa np. `Odbiornik SSL`, zaznacz **Is gateway**, skopiuj *Access token* do `TB_TOKEN`.
2. Serwer łączy się na `TB_HOST:1883` (TLS: `TB_TLS=1`, port 8883) i sam tworzy urządzenia `Czujnik 1`, `Czujnik 2`…
   (typ `czujnik_ssl`) z atrybutami `nazwa_stosu`, `latitude`, `longitude` – gotowe pod widżet mapy.

Telemetria czujnika: `ev, regula, opis, kat, drgania_ms, silnik_pct, pik_hz, pobudka, pobudki, utracone, restart, boot, seq,
flagi` (tekst), `bat_mv` (tylko gdy zmierzone), oraz pomocnicze `alarm`, `podejrzane`, `silnik_w_poblizu` (0/1),
`ponowienie`, `niska_bateria`, `testowe`, `brak_kontaktu` (bool) – do reguł alarmów w profilu urządzenia.

Telemetria bramki (zdarzenia odbiornika): `odb_ev`, `odb_opis`, `radio_ok`, a przy odrzuconych ramkach `atak=1`,
`atak_typ` (`odrzucona:mac`, `powtorka_odrzucona`…), `atak_wezel`.

Zdarzenia testowe idą tylko do bazy (`TB_WYSYLAJ_TESTOWE=1` wysyła je też do ThingsBoard).

## Odporność
- Baza niedostępna → zdarzenia czekają w buforze w pamięci (do 50 000) i zapisują się po powrocie bazy; ThingsBoard działa dalej.
- ThingsBoard niedostępny → paho-mqtt kolejkuje wiadomości (QoS 1) i wysyła po ponownym połączeniu.
- Odłączony odbiornik USB → ponowna próba otwarcia portu co 5 s.
