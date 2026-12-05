# Kontekst: zlutowany czujnik – radio i zasilanie z baterii (02–03.12.2026)

Autor: Igor (hardware) z pomocą Claude. Notatka dla zespołu i dla kolejnych sesji agenta.
Szczegóły radia i formatu: [docs/radio_nrf905.md](../../../docs/radio_nrf905.md), [docs/data_format.md](../../../docs/data_format.md).

## Stan na koniec dnia
- **Łącze radiowe działa na zlutowanym układzie** z kodem z repo (`ssl_czuwanie` + `ssl_odbiornik`): czujnik dostaje `ACK OK`, odbiornik wypisuje zdarzenia.
- **Czujnik działa na samej baterii.** Odebrany alarm (reguła 1, kąt 75,9°, `"pobudka":"ruch"`) – budzenie ruchem LIS3DH potwierdzone na sprzęcie.
- **Do zrobienia w tygodniu od 07.12:** stabilizator LDO 3,3 V oraz przelutowanie pomiaru baterii (niżej).

## Co było zepsute i jak to znaleziono
1. **Radio czujnika: nieprzylutowany GND przy nRF905.** Objaw: `BRAK ACK, nadane 2/2` – moduł odpowiada po SPI i kończy nadawanie, ale odbiornik nic nie słyszy. Naprawione przez Igora i drugą osobę z zespołu.
2. **Zasilanie: plus baterii był przylutowany do pinu 3V3 ESP** (do wspólnej szyny z nRF905 i akcelerometrem). Objawy:
   - na baterii świeci dioda PWR, ale czujnik nic nie nadaje (licznik `AM` na odbiorniku stoi);
   - przy USB `bat_mv` ≈ 3350 zamiast ~4000 (stabilizator ESP ściągał szynę baterii do 3,3 V);
   - moduły dostawały ~4 V przy maksimum 3,6 V – przeżyły (sprawdzone po przelutowaniu).
   
   **Poprawka:** plus baterii → pin **5V** ESP (lewy dolny, przy USB); szyna modułów zasilana teraz z pinu **3V3** ESP (wyjście stabilizatora z płytki).

## Obecny układ zasilania czujnika
```
ogniwo 18650 (+) ──► pin 5V ESP ──► AMS1117 na płytce ──► pin 3V3 ──► szyna: nRF905, LIS3DH
ogniwo (−) ──────── GND (wspólne)
dzielnik 100k/100k: górny rezystor jeszcze na szynie 3V3 (do przeniesienia), środek → GPIO35
```
- **USB i bateria nigdy naraz** – USB podaje na pin 5V ok. 4,7 V, prąd szedłby do ogniwa bez kontroli. Przed podłączeniem USB wyjąć ogniwo. Ładować tylko przez USB-C ładowarki HW-373.
- AMS1117 potrzebuje ok. 1 V zapasu: przy ~4 V na ogniwie szyna ma tylko ~3,0 V, a poniżej ~3,7 V na ogniwie czujnik zacznie się resetować.

## Do zrobienia (tydzień od 07.12.2026)
1. **Stabilizator LDO 3,3 V** między ogniwem a szyną (np. AP2112K-3.3 do 600 mA albo HT7333 250 mA, kondensatory wg noty, najlepiej gotowa płytka). Plus ogniwa → LDO → szyna 3V3; ESP przez pin 3V3. Wykorzysta prawie całe ogniwo.
2. **Pomiar baterii:** przenieść górny rezystor dzielnika z szyny 3V3 na plus ogniwa (przed stabilizatorem). Teraz `bat_mv` pokazuje napięcie szyny, nie ogniwa. Potem porównać `bat_mv` z multimetrem; przy różnicy > 50 mV poprawić `SSL_BAT_DIV`.
3. Próg niskiej baterii ustalić po zmianie zasilania. W repo jest 3400 mV (`SSL_LOW_BATT_MV` w `ssl_radio.h`); flaga `niska_bateria` pojawia się, gdy na GPIO35 jest mniej niż połowa progu (dzielnik 1:2). Od 05.12 `ssl_czuwanie.ino` ustawia próg **2500 mV** (dzielnik mierzy jeszcze szynę 3V3 ~3,0 V, więc przy 3400 flaga byłaby zawsze); po przeniesieniu dzielnika na ogniwo ustalić próg od nowa.

## Inne ustalenia z tych dni
- **Na czujniku był nowszy firmware spoza repo** (profil „POKAZ (dzwig LEGO)”, nasłuch co 1 s, watchdog, dziennik `DIAG`, aktualizacja przez kabel `SSLUPD`). Źródła nie ma w repo. Igor zdecydował wgrać kod z repo; pełne kopie pamięci obu płytek sprzed wgrania są lokalnie u Igora (nie w repo – zawierają klucz). **Autor tej wersji: proszę wrzucić jej źródło do repo.**
- Wgrywanie bez Arduino IDE: `arduino-cli` z instalacji Arduino IDE (kompilacja, płytka `esp32:esp32:esp32`) i `esptool` z rdzenia esp32 (zapis pod 0x1000 / 0x8000 / 0xe000 / 0x10000, bez kasowania NVS, więc liczniki zostają).
- Płytka czujnika nie wchodzi sama w tryb wgrywania: trzymać BOOT, kliknąć EN, puścić BOOT. Płytka odbiornika działa z esptool tylko przy 115200 bodów.
- Port szeregowy odbiornika przy otwarciu wypluwa kilkaset powtórzonych fragmentów starej linii – to zachowanie sterownika USB, nie błąd odbiornika; po chwili linie są poprawne.
- `Core dump data check failed` przy starcie ESP jest niegroźne (pusty obszar zrzutu awarii).
