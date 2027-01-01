"""Was alle Teile brauchen: Fehler mit Status, Sprache, Zeit und Entfernungen."""

from __future__ import annotations

import math
from datetime import datetime
from zoneinfo import ZoneInfo

BERLIN = ZoneInfo("Europe/Berlin")
Punkt = tuple[float, float]  # Breite, Laenge


class Fehler(Exception):
    """Eine Meldung fuer den Menschen. ``englisch`` steht fuer die englische Seite bereit."""

    def __init__(self, text: str, englisch: str, status: int = 400) -> None:
        super().__init__(text)
        self.text, self.englisch, self.status = text, englisch, status


def jetzt() -> datetime:
    """Die Zeit in Deutschland. Eine eigene Funktion, damit Tests eine feste Zeit setzen."""
    return datetime.now(BERLIN)


def iso(zeit: datetime | None) -> str | None:
    return zeit.isoformat(timespec="minutes") if zeit else None


def abstand(a: Punkt, b: Punkt) -> float:
    """Luftlinie in Metern."""
    breite = math.radians(b[0] - a[0])
    laenge = math.radians(b[1] - a[1])
    h = (math.sin(breite / 2) ** 2
         + math.cos(math.radians(a[0])) * math.cos(math.radians(b[0])) * math.sin(laenge / 2) ** 2)
    return 12_742_000 * math.asin(min(1.0, math.sqrt(h)))


def gueltig(breite: float, laenge: float) -> bool:
    return math.isfinite(breite) and math.isfinite(laenge) and abs(breite) <= 85 and abs(laenge) <= 180
