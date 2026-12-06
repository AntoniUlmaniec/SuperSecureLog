"""
algorytm.py - progi i logika alarmów. Odpowiednik algorytm.h.

Nazwy progów są takie same jak w C++, żeby łatwo porównywać oba pliki.
Funkcje: frameIsEngine -> ramka_to_silnik, engineDetected -> silnik_w_oknie,
decideRule -> regula, verdictOfRule -> werdykt_reguly, decide -> decyzja.
"""

from dataclasses import dataclass
from enum import IntEnum

# ======================================================= PARAMETRY: DŹWIĘK
LOW_BAND_MIN_HZ = 40.0       # pasmo „silnikowe” od...
LOW_BAND_MAX_HZ = 300.0      # ...do
TOTAL_BAND_MAX_HZ = 2000.0   # całe analizowane pasmo: LOW_BAND_MIN_HZ..2000 Hz
LOW_RATIO_MIN = 0.5          # min. udział energii pasma niskiego
PROMINENCE_MIN = 8.0         # pik min. 8x ponad otoczenie +-40 Hz (ok. 9 dB) = „ton”, nie szum
HARMONICS_MIN = 1            # ile harmonicznych (2*f0, 3*f0) musi być widać
LEVEL_FACTOR = 2.0           # ramka min. 2x głośniejsza (RMS) niż cisza
ENGINE_FRACTION_MIN = 0.6    # silnik = min. 60% ramek „silnikowych” w oknie
ENGINE_MIN_FRAMES = 5        # poniżej tylu ramek nie oceniamy

# ======================================================= PARAMETRY: RUCH
TILT_ALARM_DEG = 15.0        # zmiana orientacji = kradzież
TILT_SUSPECT_DEG = 5.0       # 5..15 st. = podejrzane
MOTION_RMS_G = 0.1           # blok 100 ms liczy się jako „drgania”, gdy RMS >= 0,1 g
MOTION_ALARM_S = 2.0         # drgania łącznie >= 2 s w oknie analizy
MOTION_REPEATS_ALARM = 3     # długie drgania bez silnika: alarm dopiero za tym razem z rzędu


# ======================================================= TYPY
class Przyczyna(IntEnum):           # WakeCause
    PIERWSZE_URUCHOMIENIE = 0       # WAKE_FIRST_BOOT
    RUCH = 1                        # WAKE_MOTION
    NASLUCH = 2                     # WAKE_LISTEN
    PONOWNE_SPRAWDZENIE = 3         # WAKE_RECHECK


class Werdykt(IntEnum):             # Verdict
    NIC = 0                         # V_NOTHING
    PODEJRZANE = 1                  # V_SUSPICIOUS
    KRADZIEZ = 2                    # V_THEFT_ALARM
    SILNIK_W_POBLIZU = 3            # V_ENGINE_NEARBY


@dataclass
class Obserwacje:                   # Observations: raport z jednego okna analizy (5 s)
    przyczyna: Przyczyna
    accel_ok: bool = False          # czy akcelerometr dał dane
    final_tilt_deg: float = 0.0     # kąt względem spoczynku na końcu okna
    max_tilt_deg: float = 0.0       # największy kąt w trakcie
    motion_sec: float = 0.0         # łączny czas drgań (bloki 100 ms z RMS >= MOTION_RMS_G)
    max_dyn_g: float = 0.0          # największy RMS drgań [g]
    frames: int = 0                 # ile ramek dźwięku przeanalizowano
    engine_frames: int = 0          # ile z nich uznano za „silnikowe”
    engine: bool = False            # decyzja: pracuje silnik
    engine_f0_hz: float = 0.0       # średnia częstotliwość piku w ramkach silnikowych
    median_rms: float = 0.0         # mediana głośności ramek
    noise_rms: float = 1.0          # aktualny poziom ciszy
    suspect_count: int = 0          # ile razy z rzędu poprzednio wyszło „podejrzane”


# ======================================================= LOGIKA

def ramka_to_silnik(c, noise_rms):
    """Czy jedna ramka (0,256 s) brzmi jak silnik? (frameIsEngine)
    c: CechyRamki. Ramka obcięta jest oceniana tak samo jak inne."""
    glosna = c.rms >= noise_rms * LEVEL_FACTOR
    niska = c.low_ratio >= LOW_RATIO_MIN
    tonalna = c.prominence >= PROMINENCE_MIN and c.harmonics >= HARMONICS_MIN
    return glosna and niska and tonalna


def silnik_w_oknie(engine_frames, frames):
    """Czy w całym oknie analizy pracował silnik? (engineDetected)"""
    if frames < ENGINE_MIN_FRAMES:
        return False
    return engine_frames / frames >= ENGINE_FRACTION_MIN


def regula(o):
    """Numer reguły 1..7 - pierwsza pasująca od góry (decideRule)."""
    if o.accel_ok:
        # 1. kłoda zmieniła położenie
        if o.final_tilt_deg >= TILT_ALARM_DEG:
            return 1
        # 2. długie drgania + silnik (np. załadunek dźwigiem)
        if o.motion_sec >= MOTION_ALARM_S and o.engine:
            return 2
        # 3. długie drgania bez silnika trzeci raz z rzędu
        if o.motion_sec >= MOTION_ALARM_S and o.suspect_count >= MOTION_REPEATS_ALARM - 1:
            return 3
        # 4. długie drgania bez silnika -> sprawdź ponownie
        if o.motion_sec >= MOTION_ALARM_S:
            return 4
        # 5. lekkie przechylenie 5..15 st. -> sprawdź ponownie (spokój przy ponownym
        #    sprawdzeniu = osiadanie stosu, nowe położenie spoczynku)
        if o.final_tilt_deg >= TILT_SUSPECT_DEG and o.przyczyna != Przyczyna.PONOWNE_SPRAWDZENIE:
            return 5
    # 6. bez ruchu, ale słychać silnik -> informacja
    if o.engine:
        return 6
    # 7. nic ciekawego (krótkie drgania: zwierzę, gałąź, wiatr)
    return 7


def werdykt_reguly(r):
    """Reguła -> werdykt (verdictOfRule)."""
    if r <= 3:
        return Werdykt.KRADZIEZ
    if r <= 5:
        return Werdykt.PODEJRZANE
    if r == 6:
        return Werdykt.SILNIK_W_POBLIZU
    return Werdykt.NIC


def decyzja(o):
    """Werdykt dla obserwacji z jednego okna (decide)."""
    return werdykt_reguly(regula(o))


NAZWY_WERDYKTOW = {
    Werdykt.KRADZIEZ: "ALARM: KRADZIEZ",
    Werdykt.PODEJRZANE: "PODEJRZANE - ponowne sprawdzenie",
    Werdykt.SILNIK_W_POBLIZU: "INFORMACJA: silnik w poblizu",
    Werdykt.NIC: "NIC",
}
