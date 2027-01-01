"""Was ist in der Naehe? Und was weiss OpenStreetMap ueber einen Ort (Oeffnungszeiten, Telefon)?"""

from __future__ import annotations

import re
from typing import Any

from maps import netz
from maps.gemeinsam import Fehler, Punkt, abstand

GRUPPEN: dict[str, str] = {
    "essen": '["amenity"~"^(restaurant|fast_food|biergarten)$"]', "cafe": '["amenity"~"^(cafe|ice_cream)$"]',
    "supermarkt": '["shop"~"^(supermarket|convenience)$"]', "baecker": '["shop"="bakery"]',
    "tanken": '["amenity"="fuel"]', "laden": '["amenity"="charging_station"]',
    "parken": '["amenity"="parking"]["access"!~"^(private|no)$"]', "apotheke": '["amenity"="pharmacy"]',
    "arzt": '["amenity"~"^(hospital|doctors|clinic)$"]', "geld": '["amenity"~"^(atm|bank)$"]',
    "hotel": '["tourism"~"^(hotel|hostel|guest_house)$"]', "toilette": '["amenity"="toilets"]',
    "halt": '["public_transport"="station"]', "sehen": '["tourism"~"^(attraction|museum|viewpoint)$"]',
}
WEIT = 3000


def _ort(e: dict[str, Any]) -> dict[str, Any] | None:
    mitte = e if "lat" in e else e.get("center") or {}
    if "lat" not in mitte or "lon" not in mitte:
        return None
    t = e.get("tags") or {}
    strasse = " ".join(x for x in (t.get("addr:street"), t.get("addr:housenumber")) if x)
    stadt = " ".join(x for x in (t.get("addr:postcode"), t.get("addr:city")) if x)
    aus = {"osm": f"{e['type'][0].upper()}{e['id']}", "lat": mitte["lat"], "lon": mitte["lon"],
           "name": str(t.get("name") or t.get("brand") or t.get("operator") or "")[:160],
           "zusatz": ", ".join(x for x in (strasse, stadt) if x)[:200]}
    felder = {"oeffnung": t.get("opening_hours"), "telefon": t.get("phone") or t.get("contact:phone"),
              "web": t.get("website") or t.get("contact:website"), "kueche": t.get("cuisine"),
              "rollstuhl": t.get("wheelchair")}
    for name, wert in felder.items():
        if wert:
            aus[name] = str(wert)[:300]
    if not re.match(r"https?://[^\s\"<>]+$", aus.get("web", "https://x")):
        del aus["web"]
    if not re.fullmatch(r"[+\d ()/;.-]{3,60}", aus.get("telefon", "+49 30")):
        del aus["telefon"]
    return aus


def suchen(gruppe: str, punkt: Punkt, zahl: int = 40) -> list[dict[str, Any]]:
    wahl = GRUPPEN.get(gruppe)
    if not wahl:
        raise Fehler("Diese Auswahl kenne ich nicht.", "I don’t know this category.")
    # Auf rund 100 m gerundet: So antwortet der Zwischenspeicher oefter.
    wo = f"{punkt[0]:.3f},{punkt[1]:.3f}"
    frage = f"[out:json][timeout:8];nwr{wahl}(around:{WEIT},{wo});out tags center {zahl * 5};"
    daten = netz.als_json(netz.OVERPASS, formular={"data": frage}, halten=1800, frist=9)
    orte = [o for o in map(_ort, daten.get("elements") or []) if o]
    for o in orte:
        o["meter"] = round(abstand((o["lat"], o["lon"]), punkt))
    # Ohne Namen hilft nur, was man auch so erkennt: Toilette, Parkplatz, Ladesaeule.
    orte = [o for o in orte if o["name"] or gruppe in ("toilette", "parken", "laden", "geld")]
    return sorted(orte, key=lambda o: o["meter"])[:zahl]


def angaben(osm: str) -> dict[str, Any]:
    if not re.fullmatch(r"[NWR]\d{1,15}", osm):
        raise Fehler("Diesen Ort kenne ich nicht.", "I don’t know this place.")
    art = {"N": "node", "W": "way", "R": "relation"}[osm[0]]
    daten = netz.als_json(netz.OVERPASS, halten=3600, frist=8,
                          formular={"data": f"[out:json][timeout:6];{art}({osm[1:]});out tags center 1;"})
    return next((o for o in map(_ort, daten.get("elements") or []) if o), {})
