# SuperSecureLog (SSL)

IoT system that detects theft of timber stored in the forest.

A sensor hidden inside a log at the bottom of the stack wakes up on movement, analyses motion and sound for 5 seconds
and decides on the device whether it is a theft (e.g. loading with a crane truck) or just wind or a passing car.
Only the result is sent over 433 MHz radio, in a signed frame, to a receiver. A server stores every event in a local
database and forwards it to a ThingsBoard dashboard with a map for the forester.

Student team project · Internet of Things 2026/27 · AGH University of Krakow

## How it works

```
LIS3DH accelerometer + microphone
        │
        ▼
ESP32 sensor in the log ── nRF905, 433.2 MHz ──► ESP32 receiver ── USB ──► server (Python)
  deep sleep, wake on motion     signed frame + ACK       verifies the frame        │
  5 s analysis, decision rules                                                     ├──► local database (PostgreSQL + TimescaleDB)
                                                                                   └──► ThingsBoard (MQTT) ──► forester
```

## Repository

| Folder | Contents | Owner |
| --- | --- | --- |
| [`firmware/node/`](./firmware/node/) | sensor firmware (`ssl_czuwanie`), hardware test sketches | Igor, Filip, Łukasz |
| [`firmware/receiver/`](./firmware/receiver/) | receiver firmware (`ssl_odbiornik`), frame decoder tool | Filip, Igor |
| [`algorithm/`](./algorithm/) | Python version of the detection algorithm (motion and sound features, decision rules) | Łukasz |
| [`server/`](./server/) | server script, database in Docker, forwarding to ThingsBoard | Sebastian |
| [`dashboard/`](./dashboard/) | ThingsBoard dashboard export | Maciej |
| [`enclosure/`](./enclosure/) | service capsule design and 3D models (STL) | Mateusz |
| [`docs/`](./docs/) | [data format](./docs/data_format.md), [radio and wiring](./docs/radio_nrf905.md), [security](./docs/security.md) | Igor, Mateusz |

## Getting started

1. **Hardware** – ESP32 DevKit, nRF905, LIS3DH, Waveshare sound sensor, 18650 cell with a TP4056 charger.
   Wiring: [`docs/radio_nrf905.md`](./docs/radio_nrf905.md).
2. **Key** – in `ssl_czuwanie/` and `ssl_odbiornik/` copy `ssl_klucz.example.h` to `ssl_klucz.h`
   and paste the same 16-byte key in both.
3. **Firmware** – Arduino IDE with the *esp32 by Espressif* core, board *ESP32 Dev Module*.
   Upload `ssl_czuwanie` to the sensor and `ssl_odbiornik` to the receiver. Details: [`firmware/node/`](./firmware/node/).
4. **Server** – Docker and Python 3:
   ```bash
   cd server
   ./uruchom_baze.sh              # Windows: .\uruchom_baze.ps1
   pip install -r requirements.txt
   python ssl_serwer.py --port COM6   # or --symuluj to test without hardware
   ```
   ThingsBoard host and token go to `server/.env`. Details: [`server/README.md`](./server/README.md).
5. **Dashboard** – import the JSON from [`dashboard/`](./dashboard/) in ThingsBoard (*Dashboards → Import*).
6. **Enclosure** – assembly in [`enclosure/README.md`](./enclosure/README.md).

> ⚠️ Never connect USB and the battery to the sensor at the same time – remove the cell before plugging in USB.

## Rules

- Never commit keys, passwords or tokens (`ssl_klucz.h`, `.env`).
- The data format changes only together with [`docs/data_format.md`](./docs/data_format.md).

## Team

Antoni Ulmaniec (project manager) · Igor Kosakowski · Filip Mach · Mateusz Miszczyński ·
Sebastian Bochenek · Maciej Kubasiak · Łukasz Bukowiec
