"""Orte finden: Adressen und Staedte ueber Photon, deutsche Bahnhoefe aus der mitgelieferten Liste."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from maps import netz
from maps.gemeinsam import Fehler, Punkt, abstand, gueltig

LISTE = Path(__file__).with_name("daten") / "bahnhoefe.tsv"
MAX_TEXT = 200
_ZAHLEN = re.compile(r"\s*(-?\d{1,2}(?:\.\d+)?)\s*[,;]\s*(-?\d{1,3}(?:\.\d+)?)\s*")
_KLAMMER = re.compile(r"\([^)]*\)?")
_KURZ = (
    (re.compile(r"\((m|main)\)"), "(main)"), (re.compile(r"\bhauptbahnhof\b"), "hbf"),
    (re.compile(r"\bfernbahnhof\b"), "fernbf"), (re.compile(r"\bregionalbahnhof\b"), "regionalbf"),
    (re.compile(r"\b(am|a\.?) main\b"), "main"), (re.compile(r"\b(an der|a\.? ?d\.?) "), " "),
    (re.compile(r"\bst(?:r\.|rasse)"), "str"), (re.compile(r"\bsankt\b|\bst\."), "st"),
)


@dataclass(frozen=True)
class Ort:
    name: str
    breite: float
    laenge: float
    zusatz: str = ""
    art: str = "ort"
    #: EVA-Nummern der Bahn. Ein grosser Bahnhof hat mehrere (Berlin Hbf: oben, unten, S-Bahn).
    eva: tuple[str, ...] = ()
    osm: str = ""

    @property
    def punkt(self) -> Punkt:
        return self.breite, self.laenge

    def als_json(self) -> dict[str, Any]:
        aus: dict[str, Any] = {"name": self.name, "lat": round(self.breite, 6),
                               "lon": round(self.laenge, 6), "art": self.art}
        if self.zusatz:
            aus["zusatz"] = self.zusatz
        if self.osm:
            aus["osm"] = self.osm
        return aus


def kern(text: str) -> str:
    """Ein Name zum Vergleichen: klein, ohne Akzente, „Hauptbahnhof“ und „Hbf“ sind dasselbe."""
    klein = text.lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")
    klein = "".join(z for z in unicodedata.normalize("NFKD", klein) if not unicodedata.combining(z))
    for muster, neu in _KURZ:
        klein = muster.sub(neu, klein)
    return klein


def worte(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text)


def _enthaelt(teil: list[str], ganz: list[str]) -> bool:
    n = len(teil)
    return any(ganz[i:i + n] == teil for i in range(len(ganz) - n + 1))


def passt(gesucht: str, halt: str) -> bool:
    """Liegt der Halt in dem Ort, nach dem jemand fragt? „Hamburg“ passt zu „Hamburg-Altona“.

    Ein Ort in Klammern zaehlt nur am Anfang: „Bernau(b Berlin)“ liegt nicht in Berlin, „Frankfurt
    (Main)“ meint aber „Frankfurt(Main)Hbf“.
    """
    g, h = worte(kern(gesucht)), kern(halt)
    if not g:
        return False
    ganz = worte(h)
    return _enthaelt(g, worte(_KLAMMER.sub(" ", h))) or ganz[:len(g)] == g


@dataclass
class Bahnhof:
    eva: str
    name: str
    breite: float
    laenge: float
    gewicht: int
    worte: list[str] = field(default_factory=list)
    lage: str = ""


@lru_cache(maxsize=1)
def bahnhoefe() -> list[Bahnhof]:
    alle = []
    for zeile in LISTE.read_text(encoding="utf-8").splitlines():
        eva, name, breite, laenge, gewicht = zeile.split("\t")
        b = Bahnhof(eva, name, float(breite), float(laenge), int(gewicht))
        b.worte = worte(kern(name))
        b.lage = " ".join(worte(re.sub(r"\bgl\.? ?[\d-]+|\btief\b|\bs-bahn\b", " ", kern(name))))
        alle.append(b)
    return alle


def _gruppe(b: Bahnhof) -> Ort:
    """Alle Teile eines Bahnhofs: gleicher Name (ohne „S-Bahn“, „Gl.27-36“) und hoechstens 1 km weit."""
    teile = [x for x in bahnhoefe() if x.lage == b.lage
             and abstand((x.breite, x.laenge), (b.breite, b.laenge)) < 1000]
    teile.sort(key=lambda x: -x.gewicht)
    return Ort(b.name, b.breite, b.laenge, "Bahnhof", "bahnhof", tuple(x.eva for x in teile[:5]))


def bahnhof(text: str, *, genau: bool = False) -> Ort | None:
    """Der wichtigste deutsche Bahnhof zu einem Namen. ``genau``: nur, wenn der ganze Name stimmt."""
    gesucht = worte(re.sub(r"\bbahnhof\b|\bbhf\b", " ", kern(text)[:MAX_TEXT]))
    if not gesucht or gesucht == ["hbf"]:
        return None
    bester: tuple[int, int, Bahnhof] | None = None
    for b in bahnhoefe():
        if b.worte == gesucht or b.lage.split() == gesucht:
            rang = 4
        elif genau:
            continue
        elif b.worte == [*gesucht, "hbf"]:
            rang = 3
        elif b.worte[:len(gesucht)] == gesucht:
            rang = 2
        elif _enthaelt(gesucht, b.worte):
            rang = 1
        elif len(gesucht) > 1 and set(gesucht) <= set(b.worte):  # „Flughafen Frankfurt“
            rang = 0
        else:
            continue
        # „Halle“ meint Halle(Saale)Hbf und nicht „Halle(Westf)“: Ein grosser Bahnhof gewinnt.
        if rang == 2 and b.gewicht >= 300_000:
            rang = 3
        if bester is None or (rang, b.gewicht) > bester[:2]:
            bester = (rang, b.gewicht, b)
    return _gruppe(bester[2]) if bester else None


def naechste(punkt: Punkt, meter: float = 1500, zahl: int = 3) -> list[Ort]:
    nah = sorted((abstand((b.breite, b.laenge), punkt), -b.gewicht, b.eva, b) for b in bahnhoefe()
                 if abs(b.breite - punkt[0]) < 0.03 and abs(b.laenge - punkt[1]) < 0.05)
    aus: list[Ort] = []
    gesehen: set[str] = set()
    for weite, _, _, b in nah:
        if weite <= meter and b.lage not in gesehen and len(aus) < zahl:
            gesehen.add(b.lage)
            aus.append(_gruppe(b))
    return aus


def _aus_photon(merkmal: dict[str, Any]) -> Ort | None:
    try:
        laenge, breite = (float(w) for w in merkmal["geometry"]["coordinates"][:2])
        e = merkmal["properties"]
    except (KeyError, TypeError, ValueError):
        return None
    if not gueltig(breite, laenge):
        return None
    strasse = " ".join(str(w) for w in (e.get("street"), e.get("housenumber")) if w)
    name = str(e.get("name") or strasse or e.get("city") or "")
    if not name:
        return None
    stadt = " ".join(str(w) for w in (e.get("postcode"), e.get("city") or e.get("county")) if w)
    teile = [strasse if strasse != name else "", stadt if e.get("city") != name else str(e.get("state") or ""),
             str(e.get("country") or "")]
    zusatz = ", ".join(dict.fromkeys(t for t in teile if t and t != name))
    art = str(e.get("osm_value") or "ort")
    if e.get("osm_key") == "railway" and art in ("station", "halt"):
        art = "bahnhof"
    elif e.get("osm_key") == "place":
        art = "stadt"
    osm = f"{e.get('osm_type', '')}{e.get('osm_id', '')}"
    return Ort(name[:200], breite, laenge, zusatz[:200], art[:40], (),
               osm if re.fullmatch(r"[NWR]\d{1,15}", osm) else "")


def vorschlaege(text: str, sprache: str = "de", nah: Punkt | None = None, zahl: int = 8) -> list[Ort]:
    text = " ".join(str(text or "").split())[:MAX_TEXT]
    if not text:
        return []
    fragen: dict[str, Any] = {"q": text, "limit": zahl, "lang": sprache}
    if nah and gueltig(*nah):
        # Nur ungefaehr (rund 1 km): Der Suchdienst braucht den genauen Standort nicht.
        fragen |= {"lat": round(nah[0], 2), "lon": round(nah[1], 2)}
    daten = netz.als_json(f"{netz.PHOTON}/api/?{urlencode(fragen)}", halten=3600, frist=6)
    gefunden = [o for o in map(_aus_photon, daten.get("features") or []) if o]
    aus: list[Ort] = []
    for o in gefunden:
        # Dieselbe Stelle nennt OpenStreetMap oft mehrmals (Haltestelle, Gebaeude, Eingang).
        if not any(a.name == o.name and abstand(a.punkt, o.punkt) < 400 for a in aus):
            aus.append(o)
    return aus


def finden(text: str, sprache: str = "de", nah: Punkt | None = None) -> Ort:
    """Aus eigenen Worten wird genau ein Ort: „52.5,13.4“, ein Bahnhof, sonst das beste Ergebnis."""
    text = " ".join(str(text or "").split())[:MAX_TEXT]
    if not text:
        raise Fehler("Da fehlt noch ein Ort.", "A place is missing.")
    zahlen = _ZAHLEN.fullmatch(text)
    if zahlen:
        breite, laenge = float(zahlen[1]), float(zahlen[2])
        if gueltig(breite, laenge):
            return Ort("Punkt auf der Karte" if sprache == "de" else "Point on the map", breite, laenge,
                       f"{breite:.5f}, {laenge:.5f}", "punkt")
    # Eine Stadt ist eine Stadt: „Berlin“ meint die Mitte, erst „Berlin Hbf“ den Bahnhof.
    if re.search(r"\b(hbf|hauptbahnhof|bahnhof|bhf|station)\b", text, re.I):
        treffer = bahnhof(text)
        if treffer:
            return treffer
    try:
        liste = vorschlaege(text, sprache, nah, 3)
    except netz.Ausfall:
        treffer = bahnhof(text)  # Die Ortssuche ist weg: Der Bahnhof des Ortes ist besser als nichts.
        if treffer:
            return treffer
        raise
    if not liste:
        raise Fehler(f"Ich finde „{text[:80]}“ nicht.", f"I can’t find “{text[:80]}”.", 404)
    return liste[0]


def an_der_stelle(punkt: Punkt, sprache: str = "de") -> Ort:
    """Was liegt hier? Ohne Antwort bleibt es bei den Zahlen."""
    fragen = urlencode({"lat": round(punkt[0], 6), "lon": round(punkt[1], 6), "lang": sprache})
    daten = netz.versuchen(lambda: netz.als_json(f"{netz.PHOTON}/reverse?{fragen}", halten=3600, frist=5),
                           {}) or {}
    for merkmal in daten.get("features") or []:
        o = _aus_photon(merkmal)
        if o and abstand(o.punkt, punkt) < 300:
            return Ort(o.name, punkt[0], punkt[1], o.zusatz, "punkt", (), o.osm)
    return Ort("Punkt auf der Karte" if sprache == "de" else "Point on the map", punkt[0], punkt[1],
               f"{punkt[0]:.5f}, {punkt[1]:.5f}", "punkt")
