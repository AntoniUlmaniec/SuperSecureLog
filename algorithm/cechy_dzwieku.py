"""
cechy_dzwieku.py - cechy jednej ramki dźwięku. Odpowiednik dsp.h.

Wejście: jedna ramka = 1024 surowe próbki z 12-bitowego ADC ESP32 (0..4095),
próbkowanie 4000 Hz, czyli 0,256 s dźwięku.

Wyjście: CechyRamki
  rms         głośność ramki (jednostki ADC, bez składowej stałej)
  low_ratio   energia pasma niskiego (domyślnie 40-300 Hz) / energia 40-2000 Hz
  prominence  ile razy najwyraźniejszy pik pasma niskiego przewyższa swoje otoczenie (+-40 Hz)
  f0          częstotliwość tego piku [Hz], z interpolacją paraboliczną
  harmonics   ile z 2*f0 i 3*f0 to też wyraźne piki (0..2)
  clipped     czy ponad 1% próbek leży na krańcach zakresu ADC

Różnice względem C++ (nie zmieniają metody):
  * FFT z numpy (float64) zamiast własnej radix-2 na float32 - wyniki różnią się
    tylko błędami zaokrągleń,
  * pominięta pierwsza pętla szukająca kPeak w dsp.h (linie 102-108): jej wynik
    i tak jest nadpisywany przed użyciem.
"""

from dataclasses import dataclass

import numpy as np

N = 1024                 # próbek w ramce
FS = 4000.0              # próbek na sekundę
BIN_HZ = FS / N          # ok. 3,9 Hz na prążek FFT


@dataclass
class CechyRamki:
    rms: float
    low_ratio: float
    prominence: float
    f0: float
    harmonics: int
    clipped: bool


def _lround(x):
    """Zaokrąglenie jak lroundf w C: połówki od zera (Python round() zaokrągla do parzystej)."""
    return int(np.sign(x) * np.floor(abs(x) + 0.5))


def okno_hanna():
    """Okno Hanna liczone raz (makeHann)."""
    i = np.arange(N)
    return 0.5 - 0.5 * np.cos(2.0 * np.pi * i / (N - 1))


def hz_na_prazek(hz):
    """Herce -> numer prążka FFT, ograniczony do 1..N/2-1 (hzToBin)."""
    k = _lround(hz / BIN_HZ)
    return min(max(k, 1), N // 2 - 1)


def tlo_lokalne(p, k):
    """Średnia moc w prążkach k-10..k+10 z pominięciem samego piku k-2..k+2 (localBackground).
    p = widmo mocy dla prążków 0..N/2-1."""
    j = np.arange(k - 10, k + 11)
    j = j[(j >= 1) & (j < N // 2) & ((j < k - 2) | (j > k + 2))]
    return float(p[j].mean()) if j.size else 1e-9


def analizuj_ramke(probki, okno, low_min_hz, low_max_hz, total_max_hz):
    """Cechy jednej ramki (analyzeFrame). probki: 1024 wartości ADC."""
    x = np.asarray(probki, dtype=np.float64)
    if x.size != N:
        raise ValueError(f"ramka musi mieć {N} próbek, ma {x.size}")

    # 1. składowa stała, obcięcie, głośność (RMS liczony PRZED oknem)
    obciete = int(np.count_nonzero((x <= 5) | (x >= 4090)))
    v = x - x.mean()
    rms = float(np.sqrt(np.mean(v * v)))
    clipped = obciete > N // 100

    # 2. okno Hanna, FFT, widmo mocy re^2 + im^2 dla prążków 0..N/2-1
    X = np.fft.fft(v * okno)
    p = (X.real ** 2 + X.imag ** 2)[: N // 2]

    # 3. energia pasma niskiego i całego pasma
    k_lo, k_lo_max, k_tot_max = hz_na_prazek(low_min_hz), hz_na_prazek(low_max_hz), hz_na_prazek(total_max_hz)
    e_tot = float(p[k_lo:k_tot_max + 1].sum())
    e_low = float(p[k_lo:min(k_lo_max, k_tot_max) + 1].sum())
    low_ratio = e_low / e_tot if e_tot > 0 else 0.0

    # 4. prążek najbardziej wystający ponad SWOJE otoczenie (nie najgłośniejszy):
    #    szum wiatru ma dużo energii w basie, ale bez pików, więc tu przegrywa
    prominence, k_pik = 0.0, k_lo
    for k in range(k_lo, k_lo_max + 1):
        r = p[k] / (tlo_lokalne(p, k) + 1e-9)
        if r > prominence:
            prominence, k_pik = float(r), k

    # 5. dokładne położenie piku: najwyższy prążek w pobliżu.
    #    Jak w C++: granica pętli liczona jest od BIEŻĄCEGO k_pik, więc pętla
    #    może "wspinać się" dalej, gdy znajdzie wyższy prążek.
    k = k_pik - 2
    while k <= k_pik + 2:
        if 1 <= k < N // 2 - 1 and p[k] > p[k_pik]:
            k_pik = k
        k += 1
    #    interpolacja paraboliczna przez prążek i dwóch sąsiadów
    kf = float(k_pik)
    a, b, c = p[k_pik - 1], p[k_pik], p[k_pik + 1]
    den = a - 2 * b + c
    if den < 0:                      # środkowy prążek jest szczytem
        kf += 0.5 * (a - c) / den
    f0 = kf * BIN_HZ

    # 6. harmoniczne: czy przy 2*f0 i 3*f0 jest pik > 4x lokalne tło (ok. 6 dB)
    harmonics = 0
    for h in (2, 3):
        kh = _lround(kf * h)
        if kh + 3 >= N // 2:
            break
        k_max = kh
        for k in range(kh - 2, kh + 3):
            if p[k] > p[k_max]:
                k_max = k
        if p[k_max] > 4.0 * tlo_lokalne(p, k_max):
            harmonics += 1

    return CechyRamki(rms, low_ratio, prominence, f0, harmonics, clipped)
