# Data format: what the sensor sends and what the receiver outputs

Status 2026-11-15 (Igor). Tested on hardware: the node (`ssl_czuwanie`) and the receiver (`ssl_odbiornik`) exchange
frames with ACK, and alarms reach the laptop. This page is for everyone who **reads** the data
(server – Sebastian, dashboard – Maciej). Radio details and the byte layout are in [radio_nrf905.md](./radio_nrf905.md),
security in [security.md](./security.md). Format version: **1**. Changes only after agreeing with Antoni.

## Data path
```
sensor in the log ──nRF905 433.2 MHz, 32-byte signed frame──▶ receiver ESP32 ──USB serial──▶ laptop / server
```
The receiver checks the signature and the counter, sends the ACK and prints **one line per event**
on USB serial, **115200 baud, 8N1**. Lines end with `\n` or `\r\n` – strip trailing whitespace before parsing.

- Line starting with `{` – one event as JSON. **Read only these.**
- Line starting with `#` – diagnostics for a human, ignore.
- Anything else (boot messages of the ESP32) – ignore.

JSON keys and text values are in Polish and without Polish characters (pure ASCII).

## What a sensor sends and when
| `ev` | When | Typical frequency |
|---|---|---|
| `alarm` | theft detected (rules 1–3) | on event; an unacknowledged alarm is resent on every following wake-up |
| `podejrzane` | suspicious, not yet theft (rules 4–5) | on event |
| `info` | engine heard nearby, log not moving (rule 6) | at most once per wake-up; the listening timer wakes the sensor every 60 s in tests, 600 s in the field |
| `zyje` | heartbeat: sensor alive | right after power-on, then every 6 h |
| `test` | range/link test sketch `ssl_nadajnik_ciagly` | every 0.5 s while that sketch runs; **not real data** |

Rule 7 ("nothing happened") is **not** sent. A sensor that is fine and undisturbed is silent apart from heartbeats.

## Sensor event fields (`alarm`, `podejrzane`, `info`, `zyje`, `test`)
Keys always come in this order and are always present.

| Key | Type | Unit / values | Meaning |
|---|---|---|---|
| `ev` | string | see table above | event type |
| `wezel` | int | 1–254 | sensor id (set in the sensor firmware, `NODE_ID`) |
| `boot` | int | 1–65535 | sensor power-on counter, grows after every reset or battery change |
| `seq` | int | 1–65535 | frame number since that power-on |
| `regula` | int | 0–7 | rule that fired, 0 = not applicable (`zyje`, `test`) |
| `opis` | string | see rules table | human-readable rule description, `""` for rule 0 |
| `bat_mv` | int | mV | battery voltage, **0 = not measured** (measured through a 100 kΩ / 100 kΩ divider on GPIO35; 0 when the sensor has no divider) |
| `kat` | number | degrees, 1 decimal | orientation change of the log compared to rest |
| `drgania_ms` | int | ms, 0–5000 in practice | total vibration time in the 5 s analysis window |
| `silnik_pct` | int | % 0–100 | share of sound frames classified as an engine |
| `pik_hz` | int | Hz | engine peak frequency, 0 = no engine |
| `pobudka` | string | `ruch`, `nasluch`, `kontrola`, `wlaczenie`, `?` | why the sensor woke up |
| `pobudki` | int | count | wake-ups since power-on |
| `flagi` | array of strings | see flags table, may be `[]` | extra information |
| `utracone` | int | count | frames of this sensor missing since the previous one (same `boot`) |
| `restart` | bool | | `true` = the sensor rebooted since its previous event (`boot` changed) |
| `t_ms` | int | ms | **receiver** uptime when the line was printed – not a clock |
| `raw` | string | 64 hex chars | the whole 32-byte radio frame, for debugging / `tools/ssl_ramka.py dekoduj` |

### Rules (`regula`)
| `regula` | `ev` | `opis` | Meaning |
|---|---|---|---|
| 1 | `alarm` | `kat >= 15 st.` | log tilted by 15° or more |
| 2 | `alarm` | `drgania >= 2 s i silnik` | vibration ≥ 2 s and an engine |
| 3 | `alarm` | `drgania >= 2 s trzeci raz z rzedu` | vibration ≥ 2 s for the third time in a row |
| 4 | `podejrzane` | `drgania >= 2 s bez silnika` | vibration ≥ 2 s without an engine |
| 5 | `podejrzane` | `kat 5-15 st.` | tilt between 5° and 15° |
| 6 | `info` | `silnik w poblizu` | engine heard, log not moving |
| 0 | `zyje`, `test` | `""` | no rule |

### Wake-up reason (`pobudka`)
| Value | Meaning |
|---|---|
| `ruch` | the accelerometer woke the sensor (movement) |
| `nasluch` | regular listening timer |
| `kontrola` | re-check timer after a suspicious event |
| `wlaczenie` | power-on / reset |

### Flags (`flagi`)
| Value | Meaning |
|---|---|
| `ponowienie` | the frame was resent (also used for an alarm repeated on a later wake-up) |
| `niska_bateria` | battery below 3.4 V |
| `test` | frame from a test sketch – **the server should not treat it as real data** |
| `wlaczenie` | first frame after power-on / reset |
| `brak_pomiaru_baterii` | battery not measured (`bat_mv` is 0) |

## Receiver events (no sensor data)
| `ev` | Keys | Meaning |
|---|---|---|
| `start` | `opis` | receiver started and the radio is ready |
| `blad` | `opis` | radio module not responding; repeated every 2 s until it does |
| `odrzucona` | `powod` (`mac` or `wersja`), `raw` | frame with a wrong signature (other key / forged) or unknown version; **possible attack, worth showing** |
| `powtorka_odrzucona` | `wezel`, `boot`, `seq`, `ostatni_boot`, `ostatni_seq` | old frame replayed; **possible attack, worth showing** |
| `reset_licznikow` | – | someone pressed `R` on the receiver: stored sensor counters cleared |

## Examples
Real line format; `raw` shortened here (the real one has 64 hex characters).
```json
{"ev":"start","opis":"odbiornik gotowy, 433.2 MHz, uklad 0: TX_EN 17, TRX_CE 16, PWR_UP 4, DR 27"}
{"ev":"zyje","wezel":1,"boot":3,"seq":1,"regula":0,"opis":"","bat_mv":0,"kat":0.0,"drgania_ms":0,"silnik_pct":0,"pik_hz":0,"pobudka":"wlaczenie","pobudki":0,"flagi":["wlaczenie","brak_pomiaru_baterii"],"utracone":0,"restart":false,"t_ms":5321,"raw":"1401..."}
{"ev":"alarm","wezel":1,"boot":3,"seq":2,"regula":1,"opis":"kat >= 15 st.","bat_mv":0,"kat":17.3,"drgania_ms":1200,"silnik_pct":0,"pik_hz":0,"pobudka":"ruch","pobudki":1,"flagi":["brak_pomiaru_baterii"],"utracone":0,"restart":false,"t_ms":64210,"raw":"1101..."}
{"ev":"info","wezel":1,"boot":3,"seq":3,"regula":6,"opis":"silnik w poblizu","bat_mv":0,"kat":0.4,"drgania_ms":0,"silnik_pct":72,"pik_hz":98,"pobudka":"nasluch","pobudki":2,"flagi":["brak_pomiaru_baterii"],"utracone":0,"restart":false,"t_ms":131877,"raw":"1301..."}
{"ev":"odrzucona","powod":"mac","raw":"1101..."}
{"ev":"powtorka_odrzucona","wezel":1,"boot":3,"seq":2,"ostatni_boot":3,"ostatni_seq":3}
```
Diagnostic lines look like `# odbiornik zyje, radio ok, ramek: 12, zle MAC: 0, AM (pasujacy adres w eterze): 12` (every 20 s).

## Notes for the server and the dashboard
- **Time:** frames carry no date or time. Stamp each line with the laptop/server clock when it is read. `t_ms` only orders lines within one receiver run and restarts from 0 when the receiver resets.
- **Location:** frames carry no GPS position. Keep a table `wezel → stack name, latitude, longitude` on the server for the map.
- **Duplicates:** the receiver prints each `(wezel, boot, seq)` once; resent frames only get another ACK. Still, use `(wezel, boot, seq)` as the unique key – after `reset_licznikow` an old frame could be printed again.
- **Missing sensor:** no `zyje` from a sensor for more than 6 h (plus margin) means it is dead, out of range or destroyed – worth an alarm on the dashboard.
- **Repeated alarm:** an alarm with the `ponowienie` flag and a new `seq` is the same alarm sent again on a later wake-up (the first attempt got no ACK); the measured values are those of the original event.
- `test` events and frames with the `test` flag are not real data.
- `bat_mv` is 0 on a sensor without the battery divider (`SSL_BAT_PIN -1`). Below 3400 mV the frame also carries the `niska_bateria` flag.
- No encryption: the frame is signed (HMAC), not hidden. Anyone with a 433 MHz receiver can read the values but cannot forge them without the key.
- To log the receiver to CSV without the server: `python firmware/receiver/tools/ssl_ramka.py loguj --port COM6` (needs `pyserial`).
