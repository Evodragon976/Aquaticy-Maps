"""Abfahrten und Ankuenfte an deutschen Bahnhoefen, direkt von der Deutschen Bahn, mit Verspaetung.

Die Bahn zeigt diese Daten auf ihren eigenen Anzeigetafeln (IRIS): je Bahnhof und Stunde der Plan
(``plan``) und alle bekannten Aenderungen (``fchg``). Eine Anmeldung braucht es dafuer nicht.

Wichtig: ``ar`` ist die Ankunft mit den Halten davor, ``dp`` die Abfahrt mit den Halten danach. Wer „nach
Hamburg“ fragt, meint ``dp``. Ein Zug steht in der Stunde seines Plans, auch wenn er zu spaet kommt.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Any
from xml.etree.ElementTree import Element  # nosec B405 - nur der Typ

from maps import netz, orte
from maps.gemeinsam import BERLIN, Punkt, abstand, iso, jetzt
from maps.orte import Ort

#: So viele Stunden reicht eine Suche hoechstens voraus.
WEIT = 14
#: Ein Zug mit grosser Verspaetung steht noch in einer frueheren Stunde.
ZURUECK = 2


def _zeit(text: str | None) -> datetime | None:
    try:
        return datetime.strptime(text or "", "%y%m%d%H%M").replace(tzinfo=BERLIN)
    except ValueError:
        return None


def _halte(text: str | None) -> list[str] | None:
    return None if text is None else [h for h in text.split("|") if h]


def _art(gattung: str, klasse: str) -> str:
    if gattung == "S":
        return "sbahn"
    if gattung.startswith("Bus") or gattung == "SEV":
        return "bus"
    if klasse == "F" or gattung in ("ICE", "IC", "EC", "ECE", "RJ", "RJX", "TGV", "NJ", "EN", "FLX", "THA", "ES"):
        return "fern"
    return "regional"


def _name(tl: Element, seite: Element) -> str:
    gattung, nummer, linie = tl.get("c") or "", tl.get("n") or "", seite.get("l") or ""
    if seite.get("fb"):
        name = str(seite.get("fb"))
    elif linie:
        name = linie if linie.startswith(gattung) else f"{gattung} {linie}"
    else:
        name = f"{gattung} {nummer}"
    # „RE3“ liest sich als „RE 3“ besser.
    i = next((i for i, z in enumerate(name) if z.isdigit()), 0)
    return f"{name[:i]} {name[i:]}" if i and name[i - 1].isalpha() else name.strip()


def _plan(eva: str, stunde: datetime) -> list[Element] | None:
    """``None``: Fuer diese Stunde gibt es (noch) keinen Plan. Das heisst nicht, dass nichts faehrt."""
    try:
        return list(netz.als_xml(f"{netz.IRIS}/plan/{eva}/{stunde:%y%m%d/%H}", halten=1800, frist=6).iter("s"))
    except netz.Ausfall:
        return None


def _aenderungen(eva: str) -> dict[str, Element] | None:
    try:
        return {str(s.get("id")): s for s in
                netz.als_xml(f"{netz.IRIS}/fchg/{eva}", halten=45, frist=6).iter("s")}
    except netz.Ausfall:
        return None


def _eintrag(s: Element, neu: Element | None, richtung: str, echtzeit: bool) -> dict[str, Any] | None:
    seite, tl = s.find(richtung), s.find("tl")
    if seite is None or tl is None:
        return None
    anders = neu.find(richtung) if neu is not None else None
    jetzt_ = anders if anders is not None else seite
    plan = _zeit(seite.get("pt")) or _zeit(jetzt_.get("pt"))
    if plan is None:
        return None
    wirklich = _zeit(jetzt_.get("ct"))
    weg = _halte(jetzt_.get("cpth")) or []
    alt = _halte(seite.get("ppth")) or []
    weg = weg or alt
    faellt_aus = (jetzt_.get("cs") or seite.get("cs")) == "c"
    gleis_plan = seite.get("pp") or ""
    gleis = jetzt_.get("cp") or gleis_plan
    ende = weg[-1] if richtung == "dp" else weg[0]
    return {
        "zug": _name(tl, seite), "nummer": tl.get("n") or "", "art": _art(tl.get("c") or "", tl.get("f") or ""),
        "plan": iso(plan), "zeit": iso(wirklich or plan),
        "verspaetung": round((wirklich - plan).total_seconds() / 60) if wirklich else None,
        "gleis": gleis, "gleis_neu": bool(gleis_plan and gleis != gleis_plan),
        "ziel" if richtung == "dp" else "von": ende, "halte": weg,
        # Halte, die heute wegfallen: Wer dorthin will, muss das wissen.
        "entfaellt": [h for h in alt if h not in weg], "faellt_aus": faellt_aus, "echtzeit": echtzeit,
        "fahrt": str(s.get("id") or "").rsplit("-", 1)[0],
    } if weg else None


def _sammeln(evas: Iterable[str], stunden: Sequence[datetime], richtung: str) -> tuple[list[dict[str, Any]], bool]:
    """Alle Zuege dieser Stunden. Der zweite Wert sagt, ob es ueberhaupt einen Plan gab."""
    evas = list(evas)
    with ThreadPoolExecutor(12) as pool:
        neues = dict(zip(evas, pool.map(_aenderungen, evas), strict=True))
        fragen = [(eva, h) for eva in evas for h in stunden]
        plaene = list(pool.map(lambda f: _plan(*f), fragen))
    aus: dict[str, dict[str, Any]] = {}
    for (eva, _), plan in zip(fragen, plaene, strict=True):
        anders = neues[eva]
        for s in plan or []:
            e = _eintrag(s, (anders or {}).get(str(s.get("id"))), richtung, anders is not None)
            if e:
                aus[str(s.get("id"))] = e
    for anders in neues.values():
        for marke, s in (anders or {}).items():  # Zusaetzliche Zuege stehen nur in den Aenderungen.
            if marke not in aus and s.find("tl") is not None:
                e = _eintrag(s, None, richtung, True)
                if e:
                    aus[marke] = e
    return list(aus.values()), any(p is not None for p in plaene)


def tafel(bahnhof: Ort, *, nach: str = "", ab: datetime | None = None, zahl: int = 12,
          ankunft: bool = False, arten: Sequence[str] = ()) -> dict[str, Any] | None:
    """Die Abfahrtstafel. ``None``: Die Bahn hat fuer diesen Bahnhof gerade keinen Plan."""
    richtung = "ar" if ankunft else "dp"
    ab = (ab or jetzt()).astimezone(BERLIN)
    erste = ab.replace(minute=0, second=0, microsecond=0)
    gefunden: list[dict[str, Any]] = []
    gab_plan = False
    fruehestens = str(iso(ab - timedelta(minutes=1)))
    fertig = -ZURUECK
    while fertig <= WEIT and len([g for g in gefunden if not g["faellt_aus"]]) < zahl:
        bis = min(fertig + (ZURUECK + 3 if fertig < 0 else 4), WEIT + 1)
        # Ueber die UTC-Zeit rechnen: So stimmt es auch in der Nacht der Zeitumstellung.
        stunden = [(erste.timestamp() + 3600 * n) for n in range(fertig, bis)]
        liste, da = _sammeln(bahnhof.eva, [datetime.fromtimestamp(t, BERLIN) for t in stunden], richtung)
        if not da:
            break
        gab_plan = True
        for e in liste:
            if e["zeit"] < fruehestens:
                continue
            if arten and e["art"] not in arten:
                continue
            if nach:
                treffer = [h for h in e["halte"] if orte.passt(nach, h)]
                weg = [h for h in e["entfaellt"] if orte.passt(nach, h)]
                if not treffer and not weg:
                    continue
                e = {**e, "halt": treffer[0] if treffer else weg[0], "haelt_nicht": not treffer}
            if not any(g["fahrt"] == e["fahrt"] and g["plan"] == e["plan"] for g in gefunden):
                gefunden.append(e)
        fertig = bis
    if not gab_plan:
        return None
    gefunden.sort(key=lambda e: (e["zeit"], e["zug"]))
    auswahl = gefunden[:zahl]
    if nach and not ankunft:
        _ankuenfte(bahnhof, auswahl)
    for e in auswahl:
        e.pop("fahrt")
    return {"bahnhof": bahnhof.als_json(), "ab": iso(ab), "zuege": auswahl, "quelle": "Deutsche Bahn",
            "echtzeit": any(e["echtzeit"] for e in auswahl)}


def _ankuenfte(start: Ort, zuege: list[dict[str, Any]]) -> None:
    """Wann ist der Zug am Ziel? Dieselbe Fahrt hat an jedem Bahnhof dieselbe Kennung."""
    offen: dict[str, list[dict[str, Any]]] = {}
    for e in zuege:
        if not e["faellt_aus"] and not e["haelt_nicht"]:
            offen.setdefault(e["halt"], []).append(e)
    for halt, liste in list(offen.items())[:3]:
        ziel = orte.bahnhof(halt, genau=True)
        if not ziel:
            continue
        weite = abstand(start.punkt, ziel.punkt) / 1000
        von = datetime.fromisoformat(min(e["plan"] for e in liste))
        bis = datetime.fromisoformat(max(e["plan"] for e in liste)) + timedelta(hours=1 + weite / 70)
        zahl = min(int((bis - von).total_seconds() // 3600) + 2, 16)
        anfang = von.replace(minute=0).timestamp()
        da, _ = _sammeln(ziel.eva, [datetime.fromtimestamp(anfang + 3600 * n, BERLIN) for n in range(zahl)], "ar")
        nach_fahrt = {a["fahrt"]: a for a in da}
        for e in liste:
            a = nach_fahrt.get(e["fahrt"])
            if a and not a["faellt_aus"] and a["plan"] > e["plan"]:
                e["ankunft"] = {"plan": a["plan"], "zeit": a["zeit"], "verspaetung": a["verspaetung"],
                                "gleis": a["gleis"]}


def zug_am(stelle: Punkt, zug: str, plan: datetime, *, ankunft: bool = False) -> dict[str, Any] | None:
    """Was die Bahn gerade ueber genau diesen Zug sagt (Gleis, Verspaetung, Ausfall).

    Gesucht wird nach der Lage: Andere Fahrplaene schreiben „S+U Berlin Hauptbahnhof“.
    """
    evas = [eva for ort in orte.naechste(stelle, 500, 2) for eva in ort.eva]
    if not evas:
        return None
    plan = plan.astimezone(BERLIN)
    liste, _ = _sammeln(evas, [plan.replace(minute=0, second=0, microsecond=0)], "ar" if ankunft else "dp")
    name = "".join(orte.worte(orte.kern(zug)))
    treffer = [e for e in liste if e["plan"] == iso(plan) and name in (
        "".join(orte.worte(orte.kern(e["zug"]))),
        "".join(orte.worte(orte.kern(e["zug"].split(" ")[0]))) + e["nummer"])]
    return treffer[0] if len(treffer) == 1 else None
