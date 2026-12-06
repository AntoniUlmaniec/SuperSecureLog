"""
cechy_ruchu.py - cechy ruchu w oknie analizy. Odpowiednik części analitycznej
ssl_czuwanie.ino (accelSample, angleDeg, currentOrientation).

Wejście: próbki akcelerometru 100 Hz w g (x, y, z), z grawitacją.
Próbki są grupowane w bloki po 10 (100 ms). Dla każdego bloku:
  * średnia = kierunek grawitacji (ułożenie kłody),
  * drgania = RMS odchyleń od tej średniej, liczony z 3 osi naraz,
  * blok jest „drganiami”, gdy RMS >= MOTION_RMS_G,
  * kąt średniej względem położenia spoczynku -> największy kąt w oknie.
Orientacja „teraz” = średnia z 5 ostatnich bloków (0,5 s).
Niepełny blok na końcu okna jest pomijany, jak w C++.
"""

import numpy as np

from algorytm import MOTION_RMS_G

PROBEK_W_BLOKU = 10          # 100 ms przy 100 Hz
OSTATNICH_BLOKOW = 5         # orientacja teraz = średnia z 0,5 s


def kat_deg(v, ref):
    """Kąt w stopniach między wektorem v a położeniem spoczynku ref (angleDeg)."""
    v, ref = np.asarray(v, float), np.asarray(ref, float)
    d = np.dot(v, ref) / (np.linalg.norm(v) * np.linalg.norm(ref) + 1e-9)
    return float(np.degrees(np.arccos(np.clip(d, -1.0, 1.0))))


class AnalizaRuchu:
    """Zbiera próbki z jednego okna analizy i liczy statystyki ruchu."""

    def __init__(self, spoczynek):
        self.spoczynek = np.asarray(spoczynek, float)
        self.bloki = 0
        self.bloki_ruchu = 0
        self.max_dyn = 0.0
        self.max_tilt = 0.0
        self.ostatnie = []           # średnie ostatnich bloków (do 5)
        self._bufor = []             # próbki bieżącego, niepełnego bloku

    def dodaj(self, probki):
        """Dodaje próbki [n, 3] w g. Można wołać wiele razy (jak czytanie FIFO)."""
        for p in np.asarray(probki, float).reshape(-1, 3):
            self._bufor.append(p)
            if len(self._bufor) == PROBEK_W_BLOKU:
                self._zamknij_blok(np.array(self._bufor))
                self._bufor = []

    def _zamknij_blok(self, b):
        m = b.mean(axis=0)
        # wariancja z 3 osi: średnia |a|^2 minus |średnia a|^2 (jak w C++, jednym przebiegiem)
        var = np.mean(np.sum(b * b, axis=1)) - np.dot(m, m)
        dyn = float(np.sqrt(max(0.0, var)))
        self.bloki += 1
        if dyn >= MOTION_RMS_G:
            self.bloki_ruchu += 1
        self.max_dyn = max(self.max_dyn, dyn)
        self.max_tilt = max(self.max_tilt, kat_deg(m, self.spoczynek))
        self.ostatnie = (self.ostatnie + [m])[-OSTATNICH_BLOKOW:]

    def orientacja_teraz(self):
        """Średnia z ostatnich (do 5) bloków; None, gdy nie ma pełnego bloku."""
        return np.mean(self.ostatnie, axis=0) if self.ostatnie else None

    @property
    def motion_sec(self):
        return self.bloki_ruchu * PROBEK_W_BLOKU / 100.0
