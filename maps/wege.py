"""Wege mit Auto, Rad und zu Fuss: Valhalla, fuer sehr weite Wege (und bei Ausfall) OSRM.

Beide Server betreibt der Verein FOSSGIS fuer alle. Valhalla kennt deutsche Saetze, Alternativen und
Sperren, lehnt aber weite Fuss- und Radwege ab (Fehler 154). Berlin--Muenchen zu Fuss rechnet OSRM.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence
from typing import Any

from maps import anweisung, linie, netz, sperrungen
from maps.gemeinsam import Fehler, Punkt, abstand
from maps.orte import Ort

ARTEN = {"auto": ("auto", "car"), "rad": ("bicycle", "bike"), "fuss": ("pedestrian", "foot")}
VERMEIDEN = {"autobahn": {"use_highways": 0.0}, "maut": {"use_tolls": 0.0}, "faehre": {"use_ferry": 0.0}}
MAX_SCHRITTE = 1500
MAX_HALTE = 6
#: Ab hier sind es mehr als ein paar Stunden am Stueck: Dann steht dabei, dass Pausen fehlen.
LANGE = {"fuss": 6 * 3600, "rad": 8 * 3600}
_AUTOBAHN = re.compile(r"\bA ?(\d{1,3})\b")
KEIN_WEG = Fehler("Zwischen diesen Orten finde ich keinen Weg.", "I can’t find a way between these places.", 404)


def _toleranz(meter: float) -> float:
    return 2.0 if meter < 60_000 else 6.0 if meter < 300_000 else 15.0


def _fertig(punkte: list[Punkt], schritte: list[dict[str, Any]], dauer: float, meter: float) -> dict[str, Any]:
    """Vereinfacht die Linie. ``ab`` eines Schritts zeigt danach auf den richtigen Punkt."""
    bleibt = linie.vereinfachen(punkte, _toleranz(meter), {s["ab"] for s in schritte})
    neu = {alt: i for i, alt in enumerate(bleibt)}
    for s in schritte:
        s["ab"] = neu.get(min(s["ab"], len(punkte) - 1), 0)
    strassen: Counter[str] = Counter()
    for s in schritte:
        if s.get("strasse"):
            strassen[s["strasse"]] += s["meter"]
    ueber = [name for name, weite in strassen.most_common(2) if weite > meter * 0.12]
    return {"dauer": round(dauer), "meter": round(meter), "ueber": ueber,
            "linie": linie.schreiben([punkte[i] for i in bleibt]), "schritte": schritte[:MAX_SCHRITTE]}


def _aus_valhalla(fahrt: dict[str, Any]) -> dict[str, Any]:
    punkte: list[Punkt] = []
    schritte: list[dict[str, Any]] = []
    beine = fahrt["legs"]
    for nummer, bein in enumerate(beine):
        start = len(punkte)
        punkte += linie.lesen(bein["shape"])
        for m in bein["maneuvers"]:
            pfeil = anweisung.VALHALLA.get(m["type"], "gerade")
            letzter = nummer == len(beine) - 1
            schritte.append({
                "art": "halt" if pfeil == "ziel" and not letzter else pfeil,
                "text": str(m.get("instruction") or "")[:300], "strasse": (m.get("street_names") or [""])[0][:80],
                "sagen": str(m.get("verbal_pre_transition_instruction") or m.get("instruction") or "")[:300],
                "meter": round(m["length"] * 1000), "dauer": round(m["time"]),
                "ab": start + int(m["begin_shape_index"])})
    if len(punkte) < 2:
        raise KEIN_WEG
    return _fertig(punkte, schritte, fahrt["summary"]["time"], fahrt["summary"]["length"] * 1000)


def _valhalla(halte: Sequence[Punkt], art: str, sprache: str, vermeiden: Sequence[str],
              sperren: Sequence[Punkt] = ()) -> list[dict[str, Any]]:
    kosten = ARTEN[art][0]
    frage: dict[str, Any] = {
        "locations": [{"lat": p[0], "lon": p[1], "type": "break"} for p in halte], "costing": kosten,
        "units": "kilometers", "language": "de-DE" if sprache == "de" else "en-US"}
    if len(halte) == 2:
        frage["alternates"] = 2
    mehr: dict[str, float] = {}
    for v in vermeiden:
        mehr |= VERMEIDEN.get(v, {})
    if art != "auto":
        mehr = {k: w for k, w in mehr.items() if k == "use_ferry"}
    if mehr:
        frage["costing_options"] = {kosten: mehr}
    if sperren:
        frage["exclude_locations"] = [{"lat": p[0], "lon": p[1]} for p in sperren[:10]]
    daten = netz.als_json(f"{netz.VALHALLA}/route", daten=frage, halten=600, frist=20)
    return [_aus_valhalla(t["trip"]) for t in [daten, *(daten.get("alternates") or [])[:2]]]


def _osrm(halte: Sequence[Punkt], art: str, sprache: str) -> list[dict[str, Any]]:
    stellen = ";".join(f"{p[1]:.6f},{p[0]:.6f}" for p in halte)
    daten = netz.als_json(f"{netz.OSRM}/routed-{ARTEN[art][1]}/route/v1/driving/{stellen}"
                          "?overview=full&steps=true&geometries=polyline6", halten=600, frist=25)
    if any(float(w.get("distance") or 0) > 5000 for w in daten.get("waypoints") or []):
        raise KEIN_WEG  # Der naechste Weg liegt zu weit weg, zum Beispiel auf dem Meer.
    aus = []
    for fahrt in daten["routes"][:2]:
        punkte: list[Punkt] = []
        schritte: list[dict[str, Any]] = []
        for nummer, bein in enumerate(fahrt["legs"]):
            for s in bein["steps"]:
                pfeil, text = anweisung.satz(s, sprache == "de")
                if pfeil == "ziel" and nummer < len(fahrt["legs"]) - 1:
                    pfeil, text = "halt", "Zwischenziel." if sprache == "de" else "Stop reached."
                name = anweisung.strasse(s)
                ab = len(punkte)
                punkte += linie.lesen(s["geometry"])
                vorher = schritte[-1] if schritte else None
                if vorher and pfeil == "gerade" and (not name or name == vorher["strasse"]):
                    vorher["meter"] += round(s["distance"])
                    vorher["dauer"] += round(s["duration"])
                    continue
                schritte.append({"art": pfeil, "text": text, "sagen": text, "strasse": name[:80],
                                 "meter": round(s["distance"]), "dauer": round(s["duration"]), "ab": ab})
        if len(punkte) < 2:
            raise KEIN_WEG
        aus.append(_fertig(punkte, schritte, fahrt["duration"], fahrt["distance"]))
    return aus


def _rechnen(halte: Sequence[Punkt], art: str, sprache: str,
             vermeiden: Sequence[str]) -> tuple[list[dict[str, Any]], str]:
    try:
        return _valhalla(halte, art, sprache, vermeiden), "Valhalla"
    except netz.Ausfall as exc:
        fehler = exc.daten.get("error_code") if isinstance(exc.daten, dict) else None
        if fehler in (170, 171, 442):  # Der Dienst laeuft, aber dort gibt es keinen Weg.
            raise KEIN_WEG from exc
    try:
        return _osrm(halte, art, sprache), "OSRM"
    except netz.Ausfall as exc:
        if isinstance(exc.daten, dict) and exc.daten.get("code") in ("NoRoute", "NoSegment"):
            raise KEIN_WEG from exc
        raise


def autobahnen(weg: dict[str, Any]) -> list[str]:
    weite: Counter[str] = Counter()
    for s in weg["schritte"]:
        for nummer in _AUTOBAHN.findall(f"{s['strasse']} {s['text']}"):
            weite[f"A{int(nummer)}"] += s["meter"]
    return [name for name, _ in weite.most_common(12)]


def berechnen(orte: Sequence[Ort], art: str, sprache: str = "de", *, vermeiden: Sequence[str] = (),
              mit_schritten: bool = True, mit_sperrungen: bool = True) -> dict[str, Any]:
    if art not in ARTEN:
        raise Fehler("Diese Art zu reisen kenne ich nicht.", "I don’t know this way of travelling.")
    if not 2 <= len(orte) <= MAX_HALTE:
        raise Fehler(f"Ein Weg braucht 2 bis {MAX_HALTE} Orte.", f"A route needs 2 to {MAX_HALTE} places.")
    halte = [o.punkt for o in orte]
    if all(abstand(a, b) < 10 for a, b in zip(halte, halte[1:], strict=False)):
        raise Fehler("Start und Ziel sind derselbe Ort.", "Start and destination are the same place.")
    de = sprache == "de"
    wege, dienst = _rechnen(halte, art, sprache, vermeiden)
    hinweise: list[str] = []
    if mit_sperrungen:
        for weg in wege:
            weg["sperrungen"] = []
        gefunden = sperrungen.am_weg(linie.lesen(wege[0]["linie"]), art, autobahnen(wege[0]), de)
        zu = [s for s in gefunden if s["gesperrt"] and s["art"] == "sperrung"]
        if zu and dienst == "Valhalla":
            # Nur der Hauptweg wird geprueft und, wenn noetig, einmal neu um die Sperrung herum gerechnet.
            neu = netz.versuchen(lambda: _valhalla(halte, art, sprache, vermeiden,
                                                   [(s["lat"], s["lon"]) for s in zu]))
            if neu:
                wege = [neu[0], *wege[:1]]
                wege[0]["sperrungen"] = sperrungen.am_weg(linie.lesen(neu[0]["linie"]), art,
                                                          autobahnen(neu[0]), de)
                wege[1]["sperrungen"] = gefunden
                hinweise.append(f"Dieser Weg umfährt eine Sperrung: {zu[0]['titel']}" if de
                                else f"This route avoids a closure: {zu[0]['titel']}")
            else:
                wege[0]["sperrungen"] = gefunden
        else:
            wege[0]["sperrungen"] = gefunden
    if wege[0]["dauer"] > LANGE.get(art, 10 ** 9):
        tage = f"{wege[0]['dauer'] / 86400 * 3:.0f}"  # bei 8 Stunden am Tag
        hinweise.append(f"Das ist die reine Zeit unterwegs, ohne Pausen und Schlaf. Mit 8 Stunden am Tag sind "
                        f"das etwa {tage} Tage." if de else
                        f"This is pure travel time, without breaks or sleep. At 8 hours a day, that is about "
                        f"{tage} days.")
    if art == "auto":
        hinweise.append("Die Zeit gilt ohne Stau. Live-Verkehr kennt Aquaticy Maps nicht." if de
                        else "Times assume no traffic jams. Aquaticy Maps has no live traffic.")
    if not mit_schritten:
        for weg in wege:
            weg["schritte"] = []
    return {"orte": [o.als_json() for o in orte], "art": art, "wege": wege, "hinweise": hinweise,
            "quellen": ["© OpenStreetMap", f"{dienst} (FOSSGIS)",
                        *(["Autobahn GmbH"] if art == "auto" else [])]}
