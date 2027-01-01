"""Aus den Angaben von OSRM werden Saetze. Valhalla schreibt seine Anweisungen selbst."""

from __future__ import annotations

from typing import Any

_SEITE = {
    "left": ("links", "links", "left"), "right": ("rechts", "rechts", "right"),
    "slight left": ("leicht_links", "leicht links", "slightly left"),
    "slight right": ("leicht_rechts", "leicht rechts", "slightly right"),
    "sharp left": ("scharf_links", "scharf links", "sharp left"),
    "sharp right": ("scharf_rechts", "scharf rechts", "sharp right"),
    "straight": ("gerade", "geradeaus", "straight on"), "uturn": ("wenden", "wenden", "make a U-turn"),
}
#: Die Nummern der Manoever von Valhalla und der Pfeil dazu.
VALHALLA = {
    1: "start", 2: "start", 3: "start", 4: "ziel", 5: "ziel", 6: "ziel", 7: "gerade", 8: "gerade",
    9: "leicht_rechts", 10: "rechts", 11: "scharf_rechts", 12: "wenden", 13: "wenden",
    14: "scharf_links", 15: "links", 16: "leicht_links", 17: "gerade", 18: "leicht_rechts",
    19: "leicht_links", 20: "leicht_rechts", 21: "leicht_links", 22: "gerade", 23: "leicht_rechts",
    24: "leicht_links", 25: "gerade", 26: "kreisel", 27: "gerade", 28: "faehre", 29: "faehre",
    37: "leicht_rechts", 38: "leicht_links", 39: "treppe", 40: "treppe", 41: "treppe",
}


def strasse(schritt: dict[str, Any]) -> str:
    name, nummer = str(schritt.get("name") or ""), str(schritt.get("ref") or "")
    if name and nummer and nummer not in name:
        return f"{name} ({nummer})"
    return name or nummer


def satz(schritt: dict[str, Any], deutsch: bool) -> tuple[str, str]:
    """Der Pfeil und der Satz zu einem Schritt von OSRM."""
    m = schritt.get("maneuver") or {}
    art, seite = str(m.get("type") or ""), str(m.get("modifier") or "straight")
    pfeil, links, left = _SEITE.get(seite, _SEITE["straight"])
    weg = strasse(schritt)
    auf, onto = (f" auf {weg}", f" onto {weg}") if weg else ("", "")
    if art == "depart":
        return "start", (f"Starte auf {weg}." if weg else "Starte hier.") if deutsch else (
            f"Start on {weg}." if weg else "Start here.")
    if art == "arrive":
        return "ziel", "Du bist am Ziel." if deutsch else "You have arrived."
    if art in ("roundabout", "rotary", "roundabout turn"):
        zahl = m.get("exit")
        if deutsch:
            return "kreisel", (f"Nimm im Kreisverkehr die {zahl}. Ausfahrt{auf}." if zahl
                               else f"Fahre in den Kreisverkehr{auf}.")
        return "kreisel", (f"At the roundabout, take exit {zahl}{onto}." if zahl
                           else f"Enter the roundabout{onto}.")
    if art in ("exit roundabout", "exit rotary"):
        return pfeil, f"Verlasse den Kreisverkehr{auf}." if deutsch else f"Leave the roundabout{onto}."
    if seite == "uturn":
        return "wenden", f"Wende{auf}." if deutsch else f"Make a U-turn{onto}."
    if art == "on ramp":
        return pfeil, f"Nimm die Auffahrt{auf}." if deutsch else f"Take the ramp{onto}."
    if art == "off ramp":
        return pfeil, f"Nimm die Ausfahrt{auf}." if deutsch else f"Take the exit{onto}."
    if art == "merge":
        return pfeil, f"Ordne dich ein{auf}." if deutsch else f"Merge{onto}."
    if art == "fork":
        return pfeil, (f"Halte dich {links}{auf}." if seite != "straight" else f"Bleib geradeaus{auf}.") \
            if deutsch else (f"Keep {left}{onto}." if seite != "straight" else f"Keep straight{onto}.")
    if seite == "straight" or art in ("new name", "notification"):
        return "gerade", f"Weiter{auf or ' geradeaus'}." if deutsch else f"Continue{onto or ' straight on'}."
    return pfeil, f"Biege {links} ab{auf}." if deutsch else f"Turn {left}{onto}."
