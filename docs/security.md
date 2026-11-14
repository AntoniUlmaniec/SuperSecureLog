# Bezpieczeństwo łącza radiowego

- Ramka nRF905 ma 32 bajty: 24 bajty danych i 8 bajtów MAC.
- Bajt 0 zawiera wersję/typ, bajt 1 ID węzła, bajty 2–3 `boot`, a 4–5 `seq` (little-endian).
- Bajty 6–23 zawierają regułę, flagi, pomiary i pola zarezerwowane.
- Bajty 24–31 zawierają pierwsze 8 bajtów HMAC-SHA256 z bajtów 0–23.
- Nadajnik i odbiornik współdzielą lokalny klucz HMAC 16 B; nie wolno go commitować ani publikować.
- HMAC uwierzytelnia wszystkie pola ramki, ale ich nie szyfruje.
- Odbiornik odrzuca złą wersję, następnie weryfikuje HMAC przed odczytaniem pól.
- Porównanie MAC jest stałoczasowe; błędny MAC kończy się zdarzeniem `odrzucona`.
- `boot` rośnie po restarcie czujnika i jest przechowywany w jego NVS.
- `seq` jest zerowany i zwiększany przed wysyłką (pierwsza ramka ma `seq=1`); parę `(boot, seq)` porównuje się leksykograficznie.
- Odbiornik zapisuje ostatnią parę dla każdego węzła w swoim NVS.
- Po restarcie wyższy `boot` jest nowszy i akceptowany; pierwsza ramka ma w nim `seq=1`.
- Ograniczenie: poprawna, wcześniej nieodebrana ramka z wyższym licznikiem może przesunąć stan odbiornika.
- Niższy licznik kończy się `powtorka_odrzucona` i nie otrzymuje ACK.
- Identyczny licznik jest traktowany jako retransmisja: odbiornik odsyła ACK, bez ponownego zdarzenia.
- Test replay należy wykonać ramką o liczniku niższym od ostatnio zapisanego; sam duplikat jest retry.
- Zmiana klucza tylko po stronie nadajnika powinna wywołać `odrzucona` z powodem `mac`.
- Audyt kodu potwierdził powyższe ścieżki; testy radiowe i zrzuty z monitora szeregowego pozostają do wykonania.
