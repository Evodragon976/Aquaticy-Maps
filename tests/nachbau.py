"""Antwortet wie die echten Dienste. Die Formen stammen aus echten Antworten vom 1.1.2027.

``Dienste`` ersetzt nur ``netz._laden``: Alles darueber (Zwischenspeicher, Grenzen, Lesen) laeuft echt.
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any
from urllib.parse import parse_qs, unquote

from maps import linie, netz
from maps.gemeinsam import BERLIN, abstand

JETZT = datetime(2027, 1, 1, 8, 10, tzinfo=BERLIN)
ORTE = {
    "berlin": ("Berlin", 52.517, 13.3889, "place", "city", "R62422"),
    "münchen": ("München", 48.1371, 11.5754, "place", "city", "R62428"),
    "hamburg": ("Hamburg", 53.5503, 10.0007, "place", "city", "R62782"),
    "brandenburger tor": ("Brandenburger Tor", 52.51628, 13.37771, "tourism", "attraction", "W518071791"),
    "alexanderplatz": ("Alexanderplatz", 52.52198, 13.41332, "place", "square", "W4401700"),
}
PLAN = {
    # Berlin Hbf (tief), 8 Uhr: ein Zug nach Hamburg, einer aus Hamburg, einer, der nur so heisst.
    ("8098160", 8): """
<s id="-111-2701010731-3"><tl f="F" t="p" o="80" c="ICE" n="1704"/><ar pt="2701010830" pp="6" fb="ICE 1704" ppth="München Hbf|Berlin Südkreuz"/><dp pt="2701010837" pp="6" fb="ICE 1704" ppth="Berlin-Spandau|Hamburg Hbf|Hamburg Dammtor|Hamburg-Altona"/></s>
<s id="-222-2701010617-5"><tl f="F" t="p" o="80" c="ICE" n="505"/><ar pt="2701010821" pp="3" fb="ICE 505" ppth="Hamburg-Altona|Hamburg Hbf|Berlin-Spandau"/><dp pt="2701010829" pp="3" fb="ICE 505" ppth="Berlin Südkreuz|Leipzig Hbf|München Hbf"/></s>
<s id="333-2701010740-7"><tl f="N" t="p" o="800158" c="RE" n="3348"/><dp pt="2701010845" pp="5" l="RE3" fb="RE3" ppth="Berlin Gesundbrunnen|Bernau(b Berlin)|Eberswalde Hbf"/></s>""",
    ("8098160", 7): """
<s id="-444-2701010700-2"><tl f="F" t="p" o="80" c="ICE" n="800"/><dp pt="2701010737" pp="7" fb="ICE 800" ppth="Berlin-Spandau|Hamburg Hbf"/></s>""",
    ("8098160", 9): """
<s id="-555-2701010930-1"><tl f="F" t="p" o="80" c="ICE" n="606"/><dp pt="2701010938" pp="6" fb="ICE 606" ppth="Berlin-Spandau|Hamburg Hbf|Hamburg-Altona"/></s>
<s id="-666-2701010931-1"><tl f="F" t="p" o="80" c="EC" n="174"/><dp pt="2701010916" pp="8" fb="EC 174" ppth="Berlin-Spandau|Hamburg Hbf"/></s>""",
    ("8011160", 8): """
<s id="777-2701010801-4"><tl f="S" t="p" o="08" c="S" n="5012"/><dp pt="2701010822" pp="15" l="5" fb="S 5" ppth="Berlin Friedrichstraße|Berlin Alexanderplatz|Strausberg Nord"/></s>""",
    ("8002549", 10): """
<s id="-111-2701010731-5"><tl f="F" t="p" o="80" c="ICE" n="1704"/><ar pt="2701011025" pp="8" fb="ICE 1704" ppth="München Hbf|Berlin Südkreuz|Berlin Hbf|Berlin-Spandau"/><dp pt="2701011028" pp="8" fb="ICE 1704" ppth="Hamburg Dammtor|Hamburg-Altona"/></s>""",
}
AENDERUNG = {
    # ICE 800 ist 40 Minuten zu spaet und faehrt erst noch; EC 174 faellt aus; ICE 606 faehrt von Gleis 1
    # und haelt nicht in Hamburg Hbf; ein Sonderzug steht nur in den Aenderungen.
    "8098160": """
<s id="-444-2701010700-2" eva="8098160"><dp ct="2701010817"><m id="1" t="d" c="36" ts="2701010750"/></dp></s>
<s id="-666-2701010931-1" eva="8098160"><dp cpth="" cs="c" clt="2701010700"/></s>
<s id="-555-2701010930-1" eva="8098160"><dp ct="2701010938" cp="1" cpth="Berlin-Spandau|Hamburg-Altona"/></s>
<s id="-888-2701011000-1" eva="8098160"><tl f="F" t="e" o="80" c="ICE" n="2900"/><dp pt="2701011002" ct="2701011007" pp="7" fb="ICE 2900" ppth="Hamburg Hbf"/></s>""",
    "8002549": """<s id="-111-2701010731-5" eva="8002549"><ar ct="2701011032" cp="7"/></s>""",
}


def _ms(pfad: str) -> str:
    return f"<?xml version='1.0' encoding='UTF-8'?><timetable>{pfad}</timetable>"


def _luft(a: dict[str, float], b: dict[str, float], stuecke: int = 60) -> list[tuple[float, float]]:
    """Ein Weg mit Kurven: So gibt es beim Vereinfachen auch etwas zu tun."""
    return [(a["lat"] + (b["lat"] - a["lat"]) * i / stuecke + (0.0004 if i % 7 == 3 else 0),
             a["lon"] + (b["lon"] - a["lon"]) * i / stuecke) for i in range(stuecke + 1)]


class Dienste:
    def __init__(self) -> None:
        self.anfragen: list[tuple[str, Any]] = []
        self.aus: set[str] = set()
        self.sperre_zu = False
        self.valhalla_grenze = 200.0  # km, danach sagt das echte Valhalla bei Rad und zu Fuss Nein

    def __call__(self, ziel: Any, daten: Any, formular: Any, frist: float) -> bytes:
        self.anfragen.append((str(ziel), daten or formular))
        if ziel.host in self.aus:
            raise netz.Ausfall(ziel.host)
        fragen = {k: v[0] for k, v in parse_qs(ziel.query.decode()).items()}
        antwort = {"photon.komoot.io": self.photon, "iris.noncd.db.de": self.iris,
                   "valhalla1.openstreetmap.de": self.valhalla, "routing.openstreetmap.de": self.osrm,
                   "verkehr.autobahn.de": self.autobahn, "overpass-api.de": self.overpass,
                   "api.transitous.org": self.transitous}[ziel.host](ziel.path, fragen, daten or formular)
        return antwort.encode() if isinstance(antwort, str) else json.dumps(antwort).encode()

    def photon(self, pfad: str, f: dict[str, str], _: Any) -> Any:
        if pfad == "/reverse":
            return {"features": [{"geometry": {"coordinates": [float(f["lon"]), float(f["lat"])]}, "properties": {
                "name": "Nebenan", "street": "Testweg", "housenumber": "3", "city": "Berlin", "country": "Deutschland",
                "osm_type": "N", "osm_id": 7}}]}
        text = f["q"].lower()
        treffer = [o for name, o in ORTE.items() if name.startswith(text) or text.startswith(name)]
        return {"type": "FeatureCollection", "features": [{
            "type": "Feature", "geometry": {"type": "Point", "coordinates": [o[2], o[1]]},
            "properties": {"osm_type": o[5][0], "osm_id": int(o[5][1:]), "osm_key": o[3], "osm_value": o[4],
                           "name": o[0], "city": "Berlin", "country": "Deutschland"}} for o in treffer]}

    def iris(self, pfad: str, _: Any, __: Any) -> str:
        plan = re.fullmatch(r"/iris-tts/timetable/plan/(\d+)/(\d{6})/(\d\d)", pfad)
        if plan:
            if plan[2] != "270101":
                raise netz.Ausfall("iris.noncd.db.de", 404)
            return _ms(PLAN.get((plan[1], int(plan[3])), ""))
        return _ms(AENDERUNG.get(pfad.rsplit("/", 1)[1], ""))

    def valhalla(self, _: str, __: Any, d: Any) -> Any:
        orte = d["locations"]
        gesamt = sum(netz_km(a, b) for a, b in zip(orte, orte[1:], strict=False))
        if d["costing"] != "auto" and gesamt > self.valhalla_grenze:
            raise netz.Ausfall("valhalla1.openstreetmap.de", 400, {"error_code": 154, "error": "Path distance exceeds"})
        umweg = 0.02 if d.get("exclude_locations") else 0.0

        def fahrt(versatz: float) -> Any:
            beine = []
            for a, b in zip(orte, orte[1:], strict=False):
                punkte = [(p[0], p[1] + (versatz if 0 < i < 60 else 0)) for i, p in enumerate(_luft(a, b))]
                km = netz_km(a, b)
                tempo = {"auto": 90, "bicycle": 17, "pedestrian": 4.5}[d["costing"]]
                beine.append({"shape": linie.schreiben(punkte), "maneuvers": [
                    {"type": 1, "instruction": "Auf Heidestraße Richtung Norden fahren.", "street_names": ["Heidestraße"],
                     "length": km * .1, "time": km * .1 / tempo * 3600, "begin_shape_index": 0},
                    {"type": 10, "instruction": "Rechts auf A 9 abbiegen.", "verbal_pre_transition_instruction": "Rechts auf A 9.",
                     "street_names": ["A 9"], "length": km * .7, "time": km * .7 / tempo * 3600, "begin_shape_index": 6},
                    {"type": 15, "instruction": "Links auf Ringstraße abbiegen.", "street_names": ["Ringstraße"],
                     "length": km * .2, "time": km * .2 / tempo * 3600, "begin_shape_index": 48},
                    {"type": 4, "instruction": "Sie haben Ihr Ziel erreicht.", "length": 0, "time": 0, "begin_shape_index": 60}]})
            strecke = sum(m["length"] for b in beine for m in b["maneuvers"])
            return {"trip": {"legs": beine, "summary": {
                "time": sum(m["time"] for b in beine for m in b["maneuvers"]), "length": strecke}}}
        aus = fahrt(umweg)
        if d.get("alternates"):
            aus["alternates"] = [fahrt(0.05)]
        return aus

    def osrm(self, pfad: str, _: Any, __: Any) -> Any:
        orte = [dict(zip(("lon", "lat"), map(float, p.split(",")), strict=True)) for p in pfad.rsplit("/", 1)[1].split(";")]
        a, b = orte[0], orte[-1]
        punkte = _luft(a, b)
        meter = netz_km(a, b) * 1000
        def schritt(art: str, seite: str | None, von: int, bis: int, name: str, teil: float) -> Any:
            m: dict[str, Any] = {"type": art, "location": [0, 0]}
            return {"maneuver": m | ({"modifier": seite} if seite else {}), "name": name, "distance": meter * teil,
                    "duration": meter * teil / 1.2334, "geometry": linie.schreiben(punkte[von:bis + 1]), "mode": "walking"}
        return {"code": "Ok", "waypoints": [{"distance": 3.0}, {"distance": 5.0}], "routes": [{
            "distance": meter, "duration": meter / 1.2334, "geometry": "", "legs": [{"steps": [
                schritt("depart", None, 0, 10, "Hauptstraße", .2), schritt("turn", "left", 10, 40, "Feldweg", .5),
                schritt("new name", "straight", 40, 50, "", .1), schritt("turn", "slight right", 50, 60, "Zielweg", .2),
                schritt("arrive", None, 60, 60, "Zielweg", 0)]}]}]}

    def autobahn(self, pfad: str, _: Any, __: Any) -> Any:
        name, dienst = re.fullmatch(r"/o/autobahn/(A\d+)/services/(\w+)", pfad).groups()  # type: ignore[union-attr]
        if name != "A9":
            return {dienst: []}
        a, b = {"lat": 52.517, "lon": 13.3889}, {"lat": 48.1371, "lon": 11.5754}
        weg = _luft(a, b)

        def e(titel: str, punkte: list[tuple[float, float]], zu: str, kuenftig: bool = False) -> Any:
            return {"title": titel, "subtitle": " Berlin -> München", "isBlocked": zu, "future": kuenftig,
                    "coordinate": {"lat": punkte[0][0], "long": punkte[0][1]}, "description": ["Beginn: 01.01.27", "", "Gesperrt"],
                    "geometry": {"type": "LineString", "coordinates": [[p[1], p[0]] for p in punkte]}}
        zu = "true" if self.sperre_zu else "false"
        return {dienst: {
            "closure": [e("A9 | Nord - Süd", weg[20:23], zu), e("A9 | Gegenrichtung", weg[32:29:-1], "true"),
                        e("A9 | erst morgen", weg[30:33], "true", True),
                        e("A9 | weit weg", [(50.0, 9.0), (50.1, 9.0), (50.2, 9.0)], "true")],
            "roadworks": [e("A9 | Baustelle", weg[40:44], "false")], "warning": []}[dienst]}

    def overpass(self, _: str, __: Any, formular: dict[str, str]) -> Any:
        frage = formular["data"]
        if "construction" in frage:
            return {"elements": [{"type": "way", "id": 1, "center": {"lat": 52.519, "lon": 13.395},
                                  "tags": {"highway": "construction", "name": "Spreeufer"}}]}
        kaffee = {"type": "node", "id": 5, "lat": 52.5255, "lon": 13.37, "tags": {
            "name": "Testcafé", "opening_hours": "Mo-Fr 08:00-18:00; Su off", "website": "https://example.org/",
            "phone": "+49 30 123", "addr:street": "Testweg", "addr:housenumber": "1", "addr:city": "Berlin"}}
        boese = {"type": "way", "id": 6, "center": {"lat": 52.5256, "lon": 13.371},
                 "tags": {"name": "<img src=x onerror=alert(1)>", "website": "javascript:alert(1)", "phone": "x<b>"}}
        return {"elements": [boese, kaffee, {"type": "node", "id": 7, "lat": 52.5, "lon": 13.3, "tags": {}}]}

    def transitous(self, pfad: str, f: dict[str, str], _: Any) -> Any:
        halt = {"type": "STOP", "name": "Testplatz", "id": "de-TEST_1", "lat": 52.5255, "lon": 13.3695}
        if "geocode" in pfad:
            return [] if "nirgends" in f.get("text", "") else [halt | {"name": f.get("text", "Testplatz").title()}]
        if pfad.endswith("stoptimes"):
            return {"stopTimes": [{"place": {"name": "Testplatz", "lat": 52.5, "lon": 13.4, "tz": "Europe/Berlin",
                                             "departure": "2027-01-01T07:25:00Z", "scheduledDeparture": "2027-01-01T07:20:00Z"},
                                   "mode": "BUS", "realTime": True, "headsign": "Rathaus", "displayName": "M41",
                                   "agencyName": "BVG"}]}
        von, nach = ([float(x) for x in unquote(f[k]).split(",")] for k in ("fromPlace", "toPlace"))

        def ort(name: str, p: list[float], **mehr: Any) -> Any:
            return {"name": name, "lat": p[0], "lon": p[1], "tz": "Europe/Berlin", **mehr}
        def form(a: list[float], b: list[float]) -> Any:
            return {"points": linie.schreiben(_luft({"lat": a[0], "lon": a[1]}, {"lat": b[0], "lon": b[1]}, 12)), "precision": 6}
        hbf, ziel = [52.52559, 13.36955], [53.55274, 10.00691]
        return {"itineraries": [{"transfers": 0, "legs": [
            {"mode": "WALK", "from": ort("START", von, departure="2027-01-01T07:20:00Z"),
             "to": ort("S+U Berlin Hauptbahnhof", hbf, arrival="2027-01-01T07:30:00Z", track="6"),
             "duration": 600, "distance": 700.0, "legGeometry": form(von, hbf)},
            {"mode": "HIGHSPEED_RAIL", "displayName": "ICE 1704 (1704)", "headsign": "Hamburg-Altona", "realTime": False,
             "agencyName": "DB Fernverkehr AG", "duration": 6480, "cancelled": False,
             "from": ort("S+U Berlin Hauptbahnhof", hbf, departure="2027-01-01T07:37:00Z", scheduledDeparture="2027-01-01T07:37:00Z"),
             "to": ort("Hamburg Hauptbahnhof", ziel, arrival="2027-01-01T09:25:00Z", scheduledArrival="2027-01-01T09:25:00Z"),
             "intermediateStops": [ort("Berlin-Spandau", [52.53, 13.19])], "legGeometry": form(hbf, ziel)},
            {"mode": "WALK", "from": ort("Hamburg Hauptbahnhof", ziel, departure="2027-01-01T09:25:00Z"),
             "to": ort("END", nach, arrival="2027-01-01T09:33:00Z"), "duration": 480, "distance": 500.0,
             "legGeometry": form(ziel, nach)}]}]}


def netz_km(a: dict[str, float], b: dict[str, float]) -> float:
    return abstand((a["lat"], a["lon"]), (b["lat"], b["lon"])) / 1000 * 1.2


#: Ein kleiner Stil statt der echten Karte: Tests brauchen kein Netz.
STIL = {"version": 8, "glyphs": "https://tiles.openfreemap.org/schrift/{fontstack}/{range}.pbf",
        "sources": {"namen": {"type": "geojson", "data": {"type": "FeatureCollection", "features": []}}},
        "layers": [{"id": "grund", "type": "background", "paint": {"background-color": "#dfe7ee"}},
                   {"id": "orte", "type": "symbol", "source": "namen",
                    "layout": {"text-field": ["coalesce", ["get", "name_en"], ["get", "name"]]}}]}
