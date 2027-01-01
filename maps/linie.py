"""Linien auf der Karte: Polylinien lesen und schreiben, vereinfachen, Abstand zu einem Weg."""

from __future__ import annotations

import math
from collections.abc import Sequence

from maps.gemeinsam import Punkt


def lesen(text: str, stellen: int = 6) -> list[Punkt]:
    """Liest eine Google-Polylinie (Valhalla, OSRM und Transitous nutzen sie)."""
    punkte: list[Punkt] = []
    i = breite = laenge = 0
    faktor = 10.0 ** stellen
    while i < len(text):
        werte = []
        for _ in range(2):
            wert = schub = 0
            while True:
                if i >= len(text):
                    return punkte
                b = ord(text[i]) - 63
                i += 1
                wert |= (b & 31) << schub
                schub += 5
                if b < 32:
                    break
            werte.append(~(wert >> 1) if wert & 1 else wert >> 1)
        breite += werte[0]
        laenge += werte[1]
        punkte.append((breite / faktor, laenge / faktor))
    return punkte


def schreiben(punkte: Sequence[Punkt], stellen: int = 6) -> str:
    aus: list[str] = []
    faktor = 10 ** stellen
    vorher = (0, 0)
    for p in punkte:
        neu = (round(p[0] * faktor), round(p[1] * faktor))
        for a, b in zip(vorher, neu, strict=True):
            wert = (b - a) << 1
            if b < a:
                wert = ~wert
            while wert >= 32:
                aus.append(chr((32 | (wert & 31)) + 63))
                wert >>= 5
            aus.append(chr(wert + 63))
        vorher = neu
    return "".join(aus)


def eben(p: Punkt, mitte: float) -> tuple[float, float]:
    """Breite und Laenge als Meter auf einer Flaeche. Genau genug fuer kurze Abstaende."""
    return p[1] * 111_320 * math.cos(math.radians(mitte)), p[0] * 110_540


def zur_strecke(p: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    laenge = dx * dx + dy * dy
    t = 0.0 if not laenge else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / laenge))
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def vereinfachen(punkte: Sequence[Punkt], meter: float, fest: set[int] | None = None) -> list[int]:
    """Douglas-Peucker ohne Rekursion. Gibt die Nummern der Punkte, die bleiben (``fest`` immer)."""
    if len(punkte) < 3:
        return list(range(len(punkte)))
    mitte = punkte[len(punkte) // 2][0]
    flach = [eben(p, mitte) for p in punkte]
    bleibt = {0, len(punkte) - 1} | {i for i in (fest or set()) if 0 <= i < len(punkte)}
    # Sehr lange Stuecke zerlegen: Sonst wird ein Weg mit 100.000 Punkten zu langsam.
    bleibt |= set(range(0, len(punkte), 1000))
    grenzen = sorted(bleibt)
    offen = list(zip(grenzen, grenzen[1:], strict=False))
    while offen:
        a, b = offen.pop()
        weit, stelle = meter, -1
        for i in range(a + 1, b):
            d = zur_strecke(flach[i], flach[a], flach[b])
            if d > weit:
                weit, stelle = d, i
        if stelle >= 0:
            bleibt.add(stelle)
            offen += [(a, stelle), (stelle, b)]
    return sorted(bleibt)


class Naehe:
    """Findet schnell, wie nah ein Punkt an einem Weg liegt: ein Raster mit rund 1 km Kante."""

    def __init__(self, punkte: Sequence[Punkt]) -> None:
        self.punkte = punkte
        self.mitte = punkte[len(punkte) // 2][0] if punkte else 0.0
        self.flach = [eben(p, self.mitte) for p in punkte]
        self.feld: dict[tuple[int, int], set[int]] = {}
        for i in range(len(self.flach) - 1):
            (ax, ay), (bx, by) = self.flach[i], self.flach[i + 1]
            schritte = int(math.hypot(bx - ax, by - ay) // 500) + 1
            for k in range(schritte + 1):
                x, y = ax + (bx - ax) * k / schritte, ay + (by - ay) * k / schritte
                self.feld.setdefault((int(x // 1000), int(y // 1000)), set()).add(i)

    def suchen(self, p: Punkt) -> tuple[float, int]:
        """Abstand in Metern (unendlich, wenn weiter als etwa 1 km) und Nummer des Wegstuecks."""
        x, y = eben(p, self.mitte)
        fx, fy = int(x // 1000), int(y // 1000)
        bester, stelle = math.inf, -1
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for i in self.feld.get((fx + dx, fy + dy), ()):
                    d = zur_strecke((x, y), self.flach[i], self.flach[i + 1])
                    if d < bester:
                        bester, stelle = d, i
        return bester, stelle

    def richtung(self, stelle: int) -> tuple[float, float]:
        a, b = self.flach[stelle], self.flach[stelle + 1]
        return b[0] - a[0], b[1] - a[1]
