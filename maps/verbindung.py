"""Bahn und Bus von Tuer zu Tuer und Abfahrten an jeder Haltestelle: Transitous.

Transitous ist ein freies Gemeinschaftsprojekt. Es sammelt die offenen Fahrplaene der Unternehmen in
Europa und rechnet ohne Anmeldung. Fuer deutsche Zuege legt ``fahrplan`` die Echtzeit der Bahn darueber.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Any
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from maps import fahrplan, linie, netz
from maps.gemeinsam import BERLIN, Punkt, abstand, iso, jetzt
from maps.orte import Ort

ARTEN = {
    "HIGHSPEED_RAIL": "fern", "LONG_DISTANCE": "fern", "NIGHT_RAIL": "fern", "RAIL": "regional",
    "REGIONAL_FAST_RAIL": "regional", "REGIONAL_RAIL": "regional", "SUBURBAN": "sbahn", "METRO": "sbahn",
    "SUBWAY": "ubahn", "TRAM": "tram", "BUS": "bus", "COACH": "fernbus", "FERRY": "faehre",
    "AIRPLANE": "flug", "FUNICULAR": "seilbahn", "AERIAL_LIFT": "seilbahn", "CABLE_CAR": "seilbahn",
}
ZUEGE = ("fern", "regional", "sbahn")
#: So viele Halte bekommen hoechstens die Echtzeit der Bahn. Jeder kostet eine Anfrage.
MAX_ECHTZEIT = 24


def _zeit(text: Any, zone: str | None) -> datetime | None:
    try:
        wert = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
        return wert.astimezone(ZoneInfo(zone) if zone else BERLIN)
    except (ValueError, KeyError, OSError):
        return None


def _gleis(halt: dict[str, Any]) -> str:
    return str(halt.get("track") or halt.get("scheduledTrack") or "")[:12]


def _unterschied(a: datetime | None, b: datetime | None) -> int | None:
    return round((a - b).total_seconds() / 60) if a and b else None


def _halt(halt: dict[str, Any], was: str) -> dict[str, Any]:
    zone = halt.get("tz")
    zeit = _zeit(halt.get(was), zone)
    plan = _zeit(halt.get("scheduled" + was[0].upper() + was[1:]), zone) or zeit
    return {"name": str(halt.get("name") or "")[:160], "lat": halt.get("lat"), "lon": halt.get("lon"),
            "zeit": iso(zeit), "plan": iso(plan), "gleis": _gleis(halt), "_plan": plan, "_zeit": zeit}


def _linie(form: dict[str, Any]) -> str:
    """Die Linie auf der Karte: einheitlich mit 6 Stellen und ohne ueberfluessige Punkte."""
    punkte = linie.lesen(str((form or {}).get("points") or ""), int((form or {}).get("precision") or 6))
    weite = abstand(punkte[0], punkte[-1]) if punkte else 0
    bleibt = linie.vereinfachen(punkte, 3 if weite < 5000 else 15 if weite < 100_000 else 40)
    return linie.schreiben([punkte[i] for i in bleibt])


def _name(fahrt: dict[str, Any]) -> str:
    """„RB31 (81602)“ wird zu „RB31“: Die Zugnummer in Klammern hilft niemandem."""
    name = str(fahrt.get("displayName") or fahrt.get("tripShortName") or fahrt.get("routeShortName") or "")
    return re.sub(r" \(\d+\)$", "", name)[:60]


def _teil(bein: dict[str, Any], start: Ort, ziel: Ort) -> dict[str, Any]:
    art = "fuss" if bein["mode"] == "WALK" else ARTEN.get(bein["mode"], "bahn")
    von, nach = _halt(bein["from"], "departure"), _halt(bein["to"], "arrival")
    if von["name"] == "START":
        von["name"] = start.name
    if nach["name"] == "END":
        nach["name"] = ziel.name
    teil = {"art": art, "von": von, "nach": nach, "dauer": round(float(bein.get("duration") or 0)),
            "linie": netz.versuchen(lambda: _linie(bein.get("legGeometry") or {}), "") or ""}
    if art == "fuss":
        teil["meter"] = round(float(bein.get("distance") or 0))
        return teil
    echt = bool(bein.get("realTime"))
    for h in (von, nach):
        h["verspaetung"] = _unterschied(h["_zeit"], h["_plan"]) if echt else None
    zwischen = [str(h.get("name") or "")[:120] for h in bein.get("intermediateStops") or []]
    return teil | {"zug": _name(bein),
                   "richtung": str(bein.get("headsign") or "")[:160],
                   "betreiber": str(bein.get("agencyName") or "")[:120], "halte": zwischen[:60],
                   "faellt_aus": bool(bein.get("cancelled")), "echtzeit": echt, "quelle": "Transitous"}


def _echtzeit(teile: list[dict[str, Any]]) -> bool:
    """Legt Gleis, Verspaetung und Ausfall der Bahn ueber die Zuege. Gibt zurueck, ob es etwas gab."""
    fragen = []
    for t in teile:
        if t["art"] in ZUEGE and not t["echtzeit"]:
            fragen += [(t, "von", False), (t, "nach", True)]
    fragen = [f for f in fragen if f[0][f[1]]["_plan"]][:MAX_ECHTZEIT]

    def fragen_bahn(frage: tuple[dict[str, Any], str, bool]) -> Any:
        t, seite, ankunft = frage
        return netz.versuchen(lambda: fahrplan.zug_am((t[seite]["lat"], t[seite]["lon"]), t["zug"],
                                                      t[seite]["_plan"], ankunft=ankunft))
    with ThreadPoolExecutor(6) as pool:
        antworten = list(pool.map(fragen_bahn, fragen))
    for (t, seite, _), a in zip(fragen, antworten, strict=True):
        if a:
            t[seite] |= {"zeit": a["zeit"], "gleis": a["gleis"] or t[seite]["gleis"],
                         "verspaetung": a["verspaetung"], "gleis_neu": a["gleis_neu"]}
            t["faellt_aus"] = t["faellt_aus"] or a["faellt_aus"]
            t["echtzeit"], t["quelle"] = True, "Deutsche Bahn"
    return any(antworten)


def suchen(von: Ort, nach: Ort, *, ab: datetime | None = None, ankunft: bool = False, zahl: int = 5,
           arten: Sequence[str] = ()) -> dict[str, Any]:
    fragen: dict[str, Any] = {
        "fromPlace": f"{von.breite:.6f},{von.laenge:.6f}", "toPlace": f"{nach.breite:.6f},{nach.laenge:.6f}",
        "numItineraries": zahl, "language": "de"}
    if ab or ankunft:
        fragen["time"] = (ab or jetzt()).astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ")
    if ankunft:
        fragen["arriveBy"] = "true"
    if arten:
        fragen["transitModes"] = ",".join(k for k, w in ARTEN.items() if w in arten)
    daten = netz.als_json(f"{netz.TRANSITOUS}/api/v5/plan?{urlencode(fragen)}", halten=60, frist=20)
    reisen: list[dict[str, Any]] = []
    for r in (daten.get("itineraries") or [])[:zahl]:
        teile = [_teil(b, von, nach) for b in r["legs"]]
        # „Umsteigen zu Fuss, 0 Meter“ sagt niemandem etwas.
        teile = [t for t in teile if t["art"] != "fuss" or t["dauer"] >= 60 or t.get("meter", 0) > 50]
        if teile:
            reisen.append({"umstiege": int(r.get("transfers") or 0), "teile": teile})
    gab_bahn = _echtzeit([t for r in reisen for t in r["teile"]])
    for r in reisen:
        erster, letzter = r["teile"][0]["von"], r["teile"][-1]["nach"]
        r["ab"], r["an"] = erster["zeit"], letzter["zeit"]
        r["dauer"] = round((datetime.fromisoformat(r["an"]) - datetime.fromisoformat(r["ab"])).total_seconds())
        r["faellt_aus"] = any(t.get("faellt_aus") for t in r["teile"])
        r["anschluss_weg"] = _anschluss_weg(r["teile"])
        for t in r["teile"]:
            for seite in ("von", "nach"):
                t[seite] = {k: w for k, w in t[seite].items() if not k.startswith("_")}
    return {"orte": [von.als_json(), nach.als_json()], "reisen": reisen,
            "quellen": ["Transitous", "© OpenStreetMap", *(["Deutsche Bahn"] if gab_bahn else [])]}


def _anschluss_weg(teile: list[dict[str, Any]]) -> bool:
    """Kommt ein Zug heute erst an, wenn der naechste schon weg ist?"""
    bisher: datetime | None = None
    for t in teile:
        ab = datetime.fromisoformat(t["von"]["zeit"]) if t["von"]["zeit"] else None
        if t["art"] != "fuss" and bisher and ab and ab < bisher:
            return True
        an = datetime.fromisoformat(t["nach"]["zeit"]) if t["nach"]["zeit"] else None
        bisher = (an if t["art"] != "fuss" or not bisher or not an else max(an, bisher)) or bisher
    return False


def haltestellen(punkt: Punkt) -> list[dict[str, Any]]:
    fragen = urlencode({"place": f"{punkt[0]:.6f},{punkt[1]:.6f}", "type": "STOP"})
    daten = netz.als_json(f"{netz.TRANSITOUS}/api/v1/reverse-geocode?{fragen}", halten=3600, frist=8)
    return [h for h in daten if h.get("id") and abstand((h["lat"], h["lon"]), punkt) < 800]


def haltestelle(text: str, sprache: str = "de") -> dict[str, Any] | None:
    fragen = urlencode({"text": text[:200], "type": "STOP", "language": sprache})
    daten = netz.als_json(f"{netz.TRANSITOUS}/api/v1/geocode?{fragen}", halten=3600, frist=8)
    return next((h for h in daten if h.get("id")), None)


def tafel(halt: dict[str, Any], *, ab: datetime | None = None, zahl: int = 15,
          ankunft: bool = False) -> dict[str, Any]:
    """Abfahrten an einer Haltestelle, die nicht in der Liste der Bahn steht (Bus, Tram, Ausland)."""
    fragen: dict[str, Any] = {"stopId": halt["id"], "n": zahl, "radius": 200}
    if ab:
        fragen["time"] = ab.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ")
    if ankunft:
        fragen["arriveBy"] = "true"
    daten = netz.als_json(f"{netz.TRANSITOUS}/api/v5/stoptimes?{urlencode(fragen)}", halten=45, frist=12)
    was = "arrival" if ankunft else "departure"
    zuege = []
    for s in daten.get("stopTimes") or []:
        h = _halt(s["place"], was)
        if not h["zeit"]:
            continue
        echt = bool(s.get("realTime"))
        zuege.append({
            "zug": _name(s),
            "art": ARTEN.get(s.get("mode", ""), "bahn"), "plan": h["plan"], "zeit": h["zeit"],
            "verspaetung": _unterschied(h["_zeit"], h["_plan"]) if echt else None, "gleis": h["gleis"],
            "gleis_neu": False, "halte": [], "echtzeit": echt, "haltestelle": h["name"],
            "von" if ankunft else "ziel": str((s.get("tripFrom") or {}).get("name") if ankunft
                                              else s.get("headsign") or "")[:160],
            "faellt_aus": bool(s.get("cancelled") or s.get("tripCancelled")),
            "betreiber": str(s.get("agencyName") or "")[:120]})
    ort = Ort(str(halt.get("name") or "")[:160], float(halt["lat"]), float(halt["lon"]), "", "haltestelle")
    return {"bahnhof": ort.als_json(), "ab": iso(ab or jetzt()), "zuege": zuege[:zahl], "quelle": "Transitous",
            "echtzeit": any(z["echtzeit"] for z in zuege)}
