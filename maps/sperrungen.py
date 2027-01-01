"""Sperrungen und Baustellen an einem Weg: Autobahn GmbH und OpenStreetMap.

Alles hier ist Beigabe: Faellt ein Dienst aus, kommt der Weg trotzdem -- ohne diese Hinweise.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from maps import linie, netz
from maps.gemeinsam import Punkt, abstand, gueltig

DIENSTE = {"closure": "sperrung", "warning": "warnung", "roadworks": "baustelle"}
NAH = 120
#: Baustellen aus OpenStreetMap nur an kurzen Wegen: Der Dienst gehoert allen.
KURZ = 30_000
ZAHL = {"sperrung": 15, "warnung": 15, "baustelle": 12}
_TAGS = {"construction": ("Baustelle am Weg", "Construction near the route")}


def _wahr(wert: Any) -> bool:
    return str(wert).strip().lower() == "true"  # Der Dienst schickt "false" als Text.


def _stelle(eintrag: dict[str, Any]) -> Punkt | None:
    k = eintrag.get("coordinate") or {}
    try:
        p = (float(k["lat"]), float(k["long"]))
    except (KeyError, TypeError, ValueError):
        return None
    return p if gueltig(*p) else None


def _linie(eintrag: dict[str, Any]) -> list[Punkt]:
    form = eintrag.get("geometry") or {}
    roh = form.get("coordinates") if form.get("type") == "LineString" else None
    return [(float(p[1]), float(p[0])) for p in (roh or []) if len(p) >= 2]


def _auf_dem_weg(eintrag: dict[str, Any], stelle: Punkt, naehe: linie.Naehe) -> tuple[bool, int]:
    """Liegt es auf dem Weg und in der eigenen Richtung? Die Gegenfahrbahn betrifft niemanden."""
    form = netz.versuchen(lambda: _linie(eintrag), []) or []
    if len(form) >= 2:
        proben = [form[0], form[len(form) // 2], form[-1]]
        treffer = [naehe.suchen(p) for p in proben]
        if sum(d <= NAH for d, _ in treffer) < 2:
            return False, -1
        weit, wo = min(treffer)
        wx, wy = naehe.richtung(wo)
        ax, ay = linie.eben(form[0], naehe.mitte)
        bx, by = linie.eben(form[-1], naehe.mitte)
        return (bx - ax) * wx + (by - ay) * wy > 0, wo
    weit, wo = naehe.suchen(stelle)
    return weit <= NAH, wo


def _autobahn(name: str, dienst: str) -> list[dict[str, Any]]:
    daten = netz.versuchen(lambda: netz.als_json(f"{netz.AUTOBAHN}/{name}/services/{dienst}",
                                                 halten=300, frist=4), {})
    liste = (daten or {}).get(dienst) if isinstance(daten, dict) else None
    return [e for e in liste or [] if isinstance(e, dict)]


def _text(eintrag: dict[str, Any]) -> str:
    zeilen = [" ".join(str(z).split()) for z in eintrag.get("description") or []]
    return "\n".join(z for z in zeilen if z)[:500]


def autobahnen(naehe: linie.Naehe, namen: Sequence[str]) -> list[dict[str, Any]]:
    fragen = [(n, d) for n in namen if re.fullmatch(r"A\d{1,3}", n) for d in DIENSTE]
    if not fragen:
        return []
    with ThreadPoolExecutor(10) as pool:
        antworten = list(pool.map(lambda f: _autobahn(*f), fragen))
    aus: list[dict[str, Any]] = []
    for (_, dienst), liste in zip(fragen, antworten, strict=True):
        art = DIENSTE[dienst]
        for e in liste:
            stelle = _stelle(e)
            if not stelle or _wahr(e.get("future")):
                continue
            nah, wo = _auf_dem_weg(e, stelle, naehe)
            if nah:
                aus.append({"art": art, "gesperrt": _wahr(e.get("isBlocked")), "lat": stelle[0], "lon": stelle[1],
                            "titel": " ".join(str(e.get("title") or "").split())[:160],
                            "richtung": " ".join(str(e.get("subtitle") or "").split())[:160],
                            "text": _text(e), "wo": wo, "quelle": "Autobahn GmbH"})
    return aus


def baustellen(punkte: Sequence[Punkt], deutsch: bool) -> list[dict[str, Any]]:
    """Strassen und Wege im Bau, hoechstens 25 m neben dem Weg."""
    auswahl = [punkte[i] for i in linie.vereinfachen(punkte, 15)]
    while len(auswahl) > 80:
        auswahl = [*auswahl[:-1:2], auswahl[-1]]
    kette = ",".join(f"{p[0]:.5f},{p[1]:.5f}" for p in auswahl)
    frage = f"[out:json][timeout:6];way[highway=construction](around:25,{kette});out tags center 12;"
    daten = netz.versuchen(lambda: netz.als_json(netz.OVERPASS, formular={"data": frage}, halten=1800, frist=5),
                           {}) or {}
    aus = []
    for e in daten.get("elements") or []:
        mitte, tags = e.get("center") or {}, e.get("tags") or {}
        if "lat" in mitte and "lon" in mitte:
            name = str(tags.get("name") or "")[:80]
            text = _TAGS["construction"][0 if deutsch else 1]
            aus.append({"art": "baustelle", "gesperrt": False, "lat": mitte["lat"], "lon": mitte["lon"],
                        "titel": f"{text}: {name}" if name else text, "richtung": "", "text": "", "wo": 0,
                        "quelle": "OpenStreetMap"})
    return aus


def am_weg(punkte: list[Punkt], art: str, namen: Sequence[str], deutsch: bool = True) -> list[dict[str, Any]]:
    if len(punkte) < 2:
        return []
    naehe = linie.Naehe(punkte)
    gefunden = autobahnen(naehe, namen) if art == "auto" else []
    if sum(abstand(a, b) for a, b in zip(punkte, punkte[1:], strict=False)) <= KURZ:
        gefunden += baustellen(punkte, deutsch)
    gefunden.sort(key=lambda s: (not s["gesperrt"], s["wo"]))
    aus: list[dict[str, Any]] = []
    zahl: dict[str, int] = {}
    for s in gefunden:
        doppelt = any(a["art"] == s["art"] and a["titel"] == s["titel"]
                      and abstand((a["lat"], a["lon"]), (s["lat"], s["lon"])) < 300 for a in aus)
        if not doppelt and zahl.get(s["art"], 0) < ZAHL[s["art"]]:
            zahl[s["art"]] = zahl.get(s["art"], 0) + 1
            aus.append(s)
    aus.sort(key=lambda s: s.pop("wo"))
    return aus
