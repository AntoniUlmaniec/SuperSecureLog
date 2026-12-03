# Kapsuła serwisowa czujnika

Projekt obudowy czujnika ukrytego w kłodzie. Założenia: zamaskowanie urządzenia,
ograniczenie kontaktu elektroniki z wilgocią i żywicą oraz dostęp do ładowania
akumulatora i serwisowania układu.

Poniżej opisano projekt Mateusza i dołączone modele 3D. Przed wykonaniem
należy zweryfikować pasowanie elementów, szczelność i sposób ładowania.

## Konstrukcja: wysuwana kapsuła

- Drewniany czop: średnica 80 mm, grubość 25 mm. Wchodzi na wcisk w otwór
  w czole kłody i zakrywa elementy znajdujące się za nim.
- Drewniana deska nośna: 225 × 60 × 10 mm, zamocowana do tylnej ścianki
  czopa dwoma stalowymi kątownikami; pod nią podpora dystansowa
  225 × 44 × 15 mm. Stelaż przewidziano na elektronikę i ogniwa.
- Osłonowa rura PCV: średnica zewnętrzna 75 mm, wewnętrzna 71 mm, długość
  240 mm. Rura jest nasuwana od tyłu na stelaż; płaska gumowa uszczelka
  znajduje się na styku rury z czopem.
- Dwie śruby od spodu przechodzą przez ściankę rury, podporę i deskę;
  mają unieruchamiać osłonę i dociskać uszczelkę.
- Otwór pilotujący w czole czopa: średnica 2,5 mm, głębokość 12 mm.
  Ma imitować ślad po korniku i umożliwiać wysunięcie kapsuły po wkręceniu
  wkrętu. Po odkręceniu dwóch dolnych śrub można zsunąć rurę.

Konstrukcja ma zakrywać plastik od frontu i zapewniać dostęp do całego układu
po zdjęciu osłony. Odporność na wilgoć i żywicę zależy od wykonania oraz
szczelności i nie została tu potwierdzona testami.

## Modele 3D

Modele STL są zapisane we wspólnym układzie współrzędnych; wymiary są podane
w milimetrach.

1. [Czop drewniany](./1_czop_drewniany_80mm.stl)
2. [Uszczelka płaska](./2_uszczelka_plaska.stl)
3. [Kątowniki wewnętrzne](./3_narozniki_wewnetrzne.stl)
4. [Deska główna i podpora](./4_deski_montazowe_glowna_i_podpora.stl)
5. [Rura PCV](./5_rurka_PCV_75x240mm.stl)
6. [Wkręty mocujące i serwisowy](./6_wkrety_dolne_i_serwisowy.stl)
7. [Elektronika poglądowa](./7_elektronika_pogladowa.stl)

Dostępny jest także [widok rozstrzelony całości](./calosc_widok_rozstrzelony.stl)
oraz [notatka do modelu](./README_Tinkercad_v3.txt).

## Do sprawdzenia

- Sprawdzić pasowanie czopa do otworu w drewnie, montaż wkrętów, szczelność
  uszczelki i dostęp do elektroniki na prototypie. W repozytorium nie ma
  wyników tych testów.

## Zasilanie i serwis

Przed ustaleniem sposobu ładowania kapsuły należy sprawdzić rzeczywiste
okablowanie oraz zastosowaną ładowarkę i zabezpieczenia ogniw. Aktualny stan
zasilania prototypu opisuje
[notatka sprzętowa](../firmware/node/kontekst/2026-12-03_lutowanie_radio_bateria.md);
zgodnie z nią w opisanym układzie nie należy podłączać USB i baterii jednocześnie.
