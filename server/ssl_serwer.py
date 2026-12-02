"""SuperSecureLog – serwer: odbiornik (USB) -> TimescaleDB + ThingsBoard (MQTT).

Czyta linie JSON z odbiornika (docs/data_format.md, format v1), stempluje je zegarem
serwera i JEDNOCZEŚNIE:
  * zapisuje do lokalnej bazy PostgreSQL/TimescaleDB (db/init/01_schema.sql),
  * wysyła na ThingsBoard przez MQTT (Gateway API: jeden token bramki,
    każdy czujnik = osobne urządzenie "Czujnik <wezel>" tworzone automatycznie).

Użycie:
  python ssl_serwer.py --port COM6           # prawdziwy odbiornik
  python ssl_serwer.py --symuluj             # generator danych testowych (bez sprzętu)
  python ssl_serwer.py --stdin < log.txt     # odtworzenie zapisanego logu
Opcje: --bez-bazy, --bez-tb (wyłącza jedno z wyjść), --interwal S (tempo symulacji).
Konfiguracja w pliku .env obok skryptu (wzór: .env.example).
Pakiety: pip install -r requirements.txt
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import logging
import os
import random
import ssl as tls
import sys
import threading
import time
from typing import Iterator

log = logging.getLogger("ssl")

SENSOR_EVENTS = {"alarm", "podejrzane", "info", "zyje", "test"}
GATEWAY_EVENTS = {"start", "blad", "odrzucona", "powtorka_odrzucona", "reset_licznikow"}
SENSOR_COLS = ["ev", "wezel", "boot", "seq", "regula", "opis", "bat_mv", "kat", "drgania_ms",
               "silnik_pct", "pik_hz", "pobudka", "pobudki", "flagi", "utracone", "restart",
               "t_ms", "raw"]


# ============================================================== konfiguracja
def load_env(path: str) -> None:
    """Prosty parser .env (bez dodatkowego pakietu). Zmienne środowiska mają pierwszeństwo."""
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default)


def now_utc() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def is_test(ev: dict) -> bool:
    return ev.get("ev") == "test" or "test" in (ev.get("flagi") or [])


# ============================================================== baza danych
class Database:
    """Zapis do TimescaleDB. Gdy baza nie odpowiada – bufor w pamięci i ponowna próba."""

    def __init__(self) -> None:
        import psycopg2  # pip install psycopg2-binary
        import psycopg2.extras
        self._pg = psycopg2
        self._json = psycopg2.extras.Json
        self.conn = None
        self.buffer: collections.deque = collections.deque(maxlen=50_000)
        self._next_try = 0.0

    def _connect(self) -> bool:
        if self.conn is not None and not self.conn.closed:
            return True
        if time.monotonic() < self._next_try:
            return False
        try:
            self.conn = self._pg.connect(
                host=env("DB_HOST", "localhost"), port=int(env("DB_PORT", "5432")),
                dbname=env("DB_NAME", "ssl"), user=env("DB_USER", "ssl"),
                password=env("DB_PASSWORD"), connect_timeout=5, application_name="ssl_serwer")
            self.conn.autocommit = False
            log.info("baza: połączono z %s:%s/%s", env("DB_HOST", "localhost"),
                     env("DB_PORT", "5432"), env("DB_NAME", "ssl"))
            return True
        except self._pg.Error as e:
            log.warning("baza: brak połączenia (%s), ponowię za 10 s", str(e).strip())
            self.conn = None
            self._next_try = time.monotonic() + 10
            return False

    # ---------------------------------------------------------------- odczyt
    def nodes(self) -> dict[int, dict]:
        """Tabela wezly -> {wezel: {nazwa_stosu, lat, lon}} (położenie do mapy)."""
        if not self._connect():
            return {}
        try:
            with self.conn.cursor() as c:
                c.execute("SELECT wezel, nazwa_stosu, lat, lon FROM wezly")
                rows = c.fetchall()
            self.conn.commit()
            return {r[0]: {"nazwa_stosu": r[1], "lat": r[2], "lon": r[3]} for r in rows}
        except self._pg.Error as e:
            log.warning("baza: nie odczytano tabeli wezly: %s", e)
            self._drop()
            return {}

    def last_seen(self) -> dict[int, dt.datetime]:
        if not self._connect():
            return {}
        try:
            with self.conn.cursor() as c:
                c.execute("SELECT wezel, max(czas) FROM zdarzenia WHERE NOT testowe GROUP BY wezel")
                rows = c.fetchall()
            self.conn.commit()
            return {r[0]: r[1] for r in rows}
        except self._pg.Error as e:
            log.warning("baza: nie odczytano ostatnich kontaktów: %s", e)
            self._drop()
            return {}

    # ---------------------------------------------------------------- zapis
    def save(self, ev: dict, czas: dt.datetime) -> bool | None:
        """True = zapisano, False = duplikat (wezel, boot, seq), None = baza niedostępna (zbuforowano)."""
        self.flush()
        if self.buffer or not self._connect():
            self.buffer.append((ev, czas))
            return None
        try:
            new = self._insert(ev, czas)
            self.conn.commit()
            return new
        except self._pg.OperationalError as e:
            log.warning("baza: utracono połączenie (%s) – buforuję", str(e).strip())
            self._drop()
            self.buffer.append((ev, czas))
            return None
        except self._pg.Error as e:            # błąd danych – nie blokujemy kolejki
            log.error("baza: odrzucono zdarzenie %s: %s", ev, e)
            self.conn.rollback()
            return False

    def flush(self) -> None:
        if not self.buffer or not self._connect():
            return
        n = 0
        try:
            while self.buffer:
                ev, czas = self.buffer[0]
                try:
                    self._insert(ev, czas)
                    self.conn.commit()
                except self._pg.OperationalError:
                    raise
                except self._pg.Error as e:
                    log.error("baza: pomijam zbuforowane zdarzenie %s: %s", ev, e)
                    self.conn.rollback()
                self.buffer.popleft()
                n += 1
        except self._pg.OperationalError as e:
            log.warning("baza: przerwano opróżnianie bufora: %s", str(e).strip())
            self._drop()
        if n:
            log.info("baza: zapisano %d zbuforowanych zdarzeń (zostało %d)", n, len(self.buffer))

    def _insert(self, ev: dict, czas: dt.datetime) -> bool:
        with self.conn.cursor() as c:
            if ev.get("ev") in SENSOR_EVENTS:
                c.execute("INSERT INTO ramki_odebrane (wezel, boot, seq, czas) VALUES (%s,%s,%s,%s) "
                          "ON CONFLICT DO NOTHING", (ev["wezel"], ev["boot"], ev["seq"], czas))
                if c.rowcount == 0:
                    return False
                vals = [ev.get(k) for k in SENSOR_COLS]
                c.execute(f"INSERT INTO zdarzenia (czas, {', '.join(SENSOR_COLS)}, testowe) "
                          f"VALUES (%s, {', '.join(['%s'] * len(SENSOR_COLS))}, %s)",
                          [czas, *vals, is_test(ev)])
            else:
                c.execute("INSERT INTO zdarzenia_odbiornika (czas, ev, opis, powod, wezel, boot, seq, "
                          "ostatni_boot, ostatni_seq, raw, dane) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                          (czas, ev.get("ev"), ev.get("opis"), ev.get("powod"), ev.get("wezel"),
                           ev.get("boot"), ev.get("seq"), ev.get("ostatni_boot"), ev.get("ostatni_seq"),
                           ev.get("raw"), self._json(ev)))
        return True

    def _drop(self) -> None:
        try:
            if self.conn is not None:
                self.conn.close()
        except Exception:
            pass
        self.conn = None
        self._next_try = time.monotonic() + 10

    def close(self) -> None:
        self.flush()
        if self.buffer:
            log.warning("baza: %d zdarzeń nie zapisano (baza niedostępna przy zamykaniu)", len(self.buffer))
        self._drop()


# ============================================================== ThingsBoard (MQTT)
class ThingsBoard:
    """MQTT Gateway API ThingsBoard. Wiadomości QoS 1; paho buforuje je przy zerwanym łączu."""

    def __init__(self, nodes: dict[int, dict]) -> None:
        import paho.mqtt.client as mqtt  # pip install paho-mqtt
        token = env("TB_TOKEN")
        if not token:
            sys.exit("Brak TB_TOKEN w .env (token urządzenia-bramki z ThingsBoard). Albo uruchom z --bez-tb.")
        self.prefix = env("TB_PREFIKS", "Czujnik")
        self.nodes = nodes
        self.connected_devices: set[str] = set()
        self._lock = threading.Lock()
        try:                                          # paho-mqtt 2.x
            self.c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="ssl_serwer")
        except AttributeError:                        # paho-mqtt 1.x
            self.c = mqtt.Client(client_id="ssl_serwer")
        self.c.username_pw_set(token)
        if env("TB_TLS", "0") == "1":
            self.c.tls_set(cert_reqs=tls.CERT_REQUIRED)
        self.c.max_queued_messages_set(0)             # bez limitu kolejki offline
        self.c.reconnect_delay_set(min_delay=1, max_delay=60)
        self.c.on_connect = self._on_connect
        self.c.on_disconnect = self._on_disconnect
        host, port = env("TB_HOST", "localhost"), int(env("TB_PORT", "1883"))
        log.info("TB: łączę z %s:%d", host, port)
        self.c.connect_async(host, port, keepalive=60)
        self.c.loop_start()

    def _on_connect(self, client, userdata, flags, rc, properties=None) -> None:
        code = getattr(rc, "value", rc)
        if code == 0:
            log.info("TB: połączono")
            with self._lock:
                devices = list(self.connected_devices)
                self.connected_devices.clear()
            for d in devices:                         # po ponownym połączeniu ogłoś czujniki jeszcze raz
                self._ensure_device(int(d.rsplit(" ", 1)[-1]))
        else:
            log.error("TB: odmowa połączenia (kod %s) – sprawdź TB_TOKEN i czy urządzenie ma 'Is gateway'", rc)

    def _on_disconnect(self, client, userdata, *args) -> None:
        log.warning("TB: rozłączono – paho spróbuje ponownie, wiadomości czekają w kolejce")

    def device(self, wezel: int) -> str:
        return f"{self.prefix} {wezel}"

    def _pub(self, topic: str, payload: dict) -> None:
        self.c.publish(topic, json.dumps(payload, ensure_ascii=False), qos=1)

    def _ensure_device(self, wezel: int) -> str:
        name = self.device(wezel)
        with self._lock:
            if name in self.connected_devices:
                return name
            self.connected_devices.add(name)
        self._pub("v1/gateway/connect", {"device": name, "type": "czujnik_ssl"})
        n = self.nodes.get(wezel)
        attrs = {"wezel": wezel}
        if n:
            attrs.update({"nazwa_stosu": n["nazwa_stosu"], "latitude": n["lat"], "longitude": n["lon"]})
        else:
            log.warning("TB: węzeł %d nie ma wpisu w tabeli wezly – brak położenia na mapie", wezel)
        self._pub("v1/gateway/attributes", {name: attrs})
        return name

    def sensor_event(self, ev: dict, czas: dt.datetime) -> None:
        name = self._ensure_device(int(ev["wezel"]))
        flagi = ev.get("flagi") or []
        values = {
            "ev": ev["ev"], "regula": ev.get("regula", 0), "opis": ev.get("opis", ""),
            "kat": ev.get("kat"), "drgania_ms": ev.get("drgania_ms"), "silnik_pct": ev.get("silnik_pct"),
            "pik_hz": ev.get("pik_hz"), "pobudka": ev.get("pobudka"), "pobudki": ev.get("pobudki"),
            "utracone": ev.get("utracone", 0), "restart": ev.get("restart", False),
            "boot": ev.get("boot"), "seq": ev.get("seq"),
            "flagi": ",".join(flagi),
            "alarm": 1 if ev["ev"] == "alarm" else 0,
            "podejrzane": 1 if ev["ev"] == "podejrzane" else 0,
            "silnik_w_poblizu": 1 if ev["ev"] == "info" else 0,
            "ponowienie": "ponowienie" in flagi,
            "niska_bateria": "niska_bateria" in flagi,
            "testowe": is_test(ev),
            "brak_kontaktu": False,
        }
        if ev.get("bat_mv"):                          # 0 = brak pomiaru – nie psujemy wykresu
            values["bat_mv"] = ev["bat_mv"]
        self._pub("v1/gateway/telemetry", {name: [{"ts": int(czas.timestamp() * 1000), "values": values}]})

    def gateway_event(self, ev: dict, czas: dt.datetime) -> None:
        """Zdarzenia odbiornika -> telemetria samej bramki (odrzucone ramki = możliwy atak)."""
        values = {"odb_ev": ev.get("ev"), "odb_opis": ev.get("opis") or ev.get("powod") or ""}
        if ev.get("ev") in ("odrzucona", "powtorka_odrzucona"):
            values["atak"] = 1
            values["atak_typ"] = ev["ev"] + (f":{ev['powod']}" if ev.get("powod") else "")
            if ev.get("wezel") is not None:
                values["atak_wezel"] = ev["wezel"]
        if ev.get("ev") == "blad":
            values["radio_ok"] = False
        if ev.get("ev") == "start":
            values["radio_ok"] = True
        self._pub("v1/devices/me/telemetry", {"ts": int(czas.timestamp() * 1000), "values": values})

    def lost_contact(self, wezel: int, lost: bool, czas: dt.datetime) -> None:
        name = self._ensure_device(wezel)
        self._pub("v1/gateway/telemetry",
                  {name: [{"ts": int(czas.timestamp() * 1000), "values": {"brak_kontaktu": lost}}]})

    def close(self) -> None:
        time.sleep(1)                                 # daj czas na wysłanie ostatnich wiadomości
        self.c.loop_stop()
        self.c.disconnect()


# ============================================================== źródła linii
def lines_serial(port: str, baud: int) -> Iterator[str]:
    import serial  # pip install pyserial
    while True:
        try:
            with serial.Serial(port, baud, timeout=1) as s:
                log.info("odbiornik: czytam %s @ %d", port, baud)
                while True:
                    raw = s.readline()
                    if raw:
                        yield raw.decode("utf-8", "replace")
                    else:
                        yield ""                      # pusta linia = okazja na zadania okresowe
        except serial.SerialException as e:
            log.warning("odbiornik: %s – ponowię za 5 s", e)
            time.sleep(5)
            yield ""


def lines_stdin() -> Iterator[str]:
    for line in sys.stdin:
        yield line


def lines_simulated(interval: float) -> Iterator[str]:
    """Generator danych testowych w formacie odbiornika. Z SSL_KEY_HEX pole raw ma poprawny MAC."""
    encode, key = None, None
    tools = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "firmware", "receiver", "tools")
    if os.environ.get("SSL_KEY_HEX") and os.path.isdir(tools):
        sys.path.insert(0, os.path.abspath(tools))
        try:
            from ssl_ramka import encode  # type: ignore
            key = bytes.fromhex(os.environ["SSL_KEY_HEX"])
        except Exception as e:
            log.warning("symulacja: nie użyję ssl_ramka.encode (%s), raw będzie zerowy", e)
            encode = None
    rules = {1: ("alarm", "kat >= 15 st."), 2: ("alarm", "drgania >= 2 s i silnik"),
             3: ("alarm", "drgania >= 2 s trzeci raz z rzedu"), 4: ("podejrzane", "drgania >= 2 s bez silnika"),
             5: ("podejrzane", "kat 5-15 st."), 6: ("info", "silnik w poblizu")}
    state = {w: {"boot": random.randint(1, 20), "seq": 0, "pobudki": 0, "bat": random.randint(3700, 4150)}
             for w in (1, 2, 3)}
    t0 = time.monotonic()
    yield '{"ev":"start","opis":"odbiornik gotowy (symulacja)"}\n'

    def frame(w: int, ev: str, regula: int, opis: str, pobudka: str, flagi: list[str], **m) -> str:
        s = state[w]
        s["seq"] += 1
        s["pobudki"] += 1
        s["bat"] = max(3300, s["bat"] - random.randint(0, 3))
        if s["bat"] < 3400:
            flagi = flagi + ["niska_bateria"]
        d = {"ev": ev, "wezel": w, "boot": s["boot"], "seq": s["seq"], "regula": regula, "opis": opis,
             "bat_mv": s["bat"], "kat": m.get("kat", round(random.uniform(0, 1.5), 1)),
             "drgania_ms": m.get("drgania_ms", 0), "silnik_pct": m.get("silnik_pct", 0),
             "pik_hz": m.get("pik_hz", 0), "pobudka": pobudka, "pobudki": s["pobudki"], "flagi": flagi,
             "utracone": 0, "restart": False, "t_ms": int((time.monotonic() - t0) * 1000)}
        d["raw"] = encode(d, key).hex() if encode else "00" * 32
        return json.dumps(d, separators=(",", ":")) + "\n"

    for w in state:
        yield frame(w, "zyje", 0, "", "wlaczenie", ["wlaczenie"])
    while True:
        time.sleep(interval)
        w = random.choice(list(state))
        r = random.random()
        if r < 0.45:
            yield frame(w, "zyje", 0, "", "nasluch", [])
        elif r < 0.65:
            yield frame(w, "info", 6, rules[6][1], "nasluch", [], silnik_pct=random.randint(40, 95),
                        pik_hz=random.randint(60, 140))
        elif r < 0.85:
            reg = random.choice([4, 5])
            yield frame(w, "podejrzane", reg, rules[reg][1], "ruch", [],
                        kat=round(random.uniform(5, 14.9), 1) if reg == 5 else round(random.uniform(0, 3), 1),
                        drgania_ms=random.randint(2000, 4000) if reg == 4 else random.randint(0, 1500))
        elif r < 0.97:
            reg = random.choice([1, 2, 3])
            yield frame(w, "alarm", reg, rules[reg][1], "ruch", [],
                        kat=round(random.uniform(15, 40), 1) if reg == 1 else round(random.uniform(0, 4), 1),
                        drgania_ms=random.randint(2000, 5000), silnik_pct=random.randint(50, 100) if reg == 2 else 0,
                        pik_hz=random.randint(60, 140) if reg == 2 else 0)
        else:
            yield '{"ev":"odrzucona","powod":"mac","raw":"' + "%064x" % random.getrandbits(256) + '"}\n'
        if random.random() < 0.3:
            yield "# odbiornik zyje, radio ok (symulacja)\n"


# ============================================================== główna pętla
class Server:
    def __init__(self, use_db: bool, use_tb: bool) -> None:
        self.db = Database() if use_db else None
        nodes = self.db.nodes() if self.db else {}
        log.info("węzły z bazy: %s", ", ".join(f"{k}={v['nazwa_stosu']}" for k, v in nodes.items()) or "brak")
        self.tb = ThingsBoard(nodes) if use_tb else None
        self.send_tests = env("TB_WYSYLAJ_TESTOWE", "0") == "1"
        self.recent = collections.OrderedDict()       # zapas deduplikacji, gdy baza nie odpowiada
        self.last_seen: dict[int, dt.datetime] = self.db.last_seen() if self.db else {}
        self.lost: set[int] = set()
        self.lost_after = dt.timedelta(hours=float(env("BRAK_KONTAKTU_H", "6.5")))
        self._next_check = 0.0
        self.stats = collections.Counter()

    def handle_line(self, line: str) -> None:
        line = line.strip()
        if not line.startswith("{"):                  # '#' diagnostyka i komunikaty ESP32 – pomijamy
            if line:
                log.debug("odbiornik: %s", line)
            return
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            log.warning("zła linia JSON: %s", line[:200])
            self.stats["zle_linie"] += 1
            return
        if not isinstance(ev, dict) or "ev" not in ev:
            log.warning("linia bez pola ev: %s", line[:200])
            return
        czas = now_utc()
        kind = ev["ev"]

        if kind in SENSOR_EVENTS:
            for k in ("wezel", "boot", "seq"):
                if not isinstance(ev.get(k), int):
                    log.warning("zdarzenie czujnika bez %s: %s", k, line[:200])
                    return
            key = (ev["wezel"], ev["boot"], ev["seq"])
            saved = self.db.save(ev, czas) if self.db else None
            if saved is False or (saved is None and key in self.recent):
                log.info("duplikat %s – pomijam", key)
                self.stats["duplikaty"] += 1
                return
            self.recent[key] = True
            if len(self.recent) > 5000:
                self.recent.popitem(last=False)
            test = is_test(ev)
            if not test:
                self.last_seen[ev["wezel"]] = czas
                if ev["wezel"] in self.lost:
                    self.lost.discard(ev["wezel"])
                    log.info("węzeł %d znów się odzywa", ev["wezel"])
            if self.tb and (not test or self.send_tests):
                self.tb.sensor_event(ev, czas)
            lvl = logging.WARNING if kind == "alarm" else logging.INFO
            log.log(lvl, "%-10s węzeł %s seq %s %s%s", kind, ev["wezel"], ev["seq"], ev.get("opis", ""),
                    " [test]" if test else "")
        else:
            if kind not in GATEWAY_EVENTS:
                log.info("nieznany typ zdarzenia '%s' – zapisuję jako zdarzenie odbiornika", kind)
            if self.db:
                self.db.save(ev, czas)
            if self.tb:
                self.tb.gateway_event(ev, czas)
            lvl = logging.WARNING if kind in ("odrzucona", "powtorka_odrzucona", "blad") else logging.INFO
            log.log(lvl, "odbiornik: %s %s", kind, ev.get("opis") or ev.get("powod") or "")
        self.stats[kind] += 1

    def periodic(self) -> None:
        if time.monotonic() < self._next_check:
            return
        self._next_check = time.monotonic() + 60
        if self.db:
            self.db.flush()
        now = now_utc()
        for wezel, seen in self.last_seen.items():
            lost = now - seen > self.lost_after
            if lost and wezel not in self.lost:
                self.lost.add(wezel)
                log.warning("węzeł %d: brak kontaktu od %s", wezel, seen.astimezone().isoformat(timespec="seconds"))
                if self.tb:
                    self.tb.lost_contact(wezel, True, now)

    def run(self, source: Iterator[str]) -> None:
        try:
            for line in source:
                self.handle_line(line)
                self.periodic()
        except KeyboardInterrupt:
            pass
        finally:
            log.info("koniec, statystyka: %s", dict(self.stats))
            if self.db:
                self.db.close()
            if self.tb:
                self.tb.close()


def main() -> None:
    here = os.path.dirname(os.path.abspath(__file__))
    load_env(os.path.join(here, ".env"))
    ap = argparse.ArgumentParser(description="SuperSecureLog: odbiornik -> TimescaleDB + ThingsBoard (MQTT)")
    src = ap.add_mutually_exclusive_group()
    src.add_argument("--port", help="port szeregowy odbiornika, np. COM6 albo /dev/ttyUSB0 (domyślnie SERIAL_PORT z .env)")
    src.add_argument("--stdin", action="store_true", help="czytaj linie ze standardowego wejścia")
    src.add_argument("--symuluj", action="store_true", help="generuj dane testowe zamiast czytać odbiornik")
    ap.add_argument("--interwal", type=float, default=3.0, help="odstęp zdarzeń w symulacji [s]")
    ap.add_argument("--bez-bazy", action="store_true", help="nie zapisuj do bazy")
    ap.add_argument("--bez-tb", action="store_true", help="nie wysyłaj do ThingsBoard")
    ap.add_argument("-v", "--verbose", action="store_true", help="pokazuj też linie diagnostyczne '#'")
    a = ap.parse_args()
    logging.basicConfig(level=logging.DEBUG if a.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)-7s %(message)s", datefmt="%H:%M:%S")

    if a.symuluj:
        source = lines_simulated(a.interwal)
    elif a.stdin:
        source = lines_stdin()
    else:
        source = lines_serial(a.port or env("SERIAL_PORT", "COM6"), int(env("SERIAL_BAUD", "115200")))
    Server(use_db=not a.bez_bazy, use_tb=not a.bez_tb).run(source)


if __name__ == "__main__":
    main()
