"""Der einzige Weg ins Netz: feste oeffentliche Dienste, mit Groessen- und Zeitgrenze und Zwischenspeicher.

Kein Dienst braucht ein Konto oder einen Schluessel. Ein Ziel kommt nie aus einer Anfrage, und eine
Umleitung wird nicht befolgt: So laesst sich der Server nicht auf fremde Adressen lenken.
"""

from __future__ import annotations

import json
import os
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from typing import Any
from xml.etree.ElementTree import Element  # nosec B405 - nur der Typ, gelesen wird mit defusedxml

import httpx
from defusedxml import ElementTree

from maps import __version__

PHOTON = "https://photon.komoot.io"
VALHALLA = "https://valhalla1.openstreetmap.de"
OSRM = "https://routing.openstreetmap.de"
TRANSITOUS = "https://api.transitous.org"
IRIS = "https://iris.noncd.db.de/iris-tts/timetable"
AUTOBAHN = "https://verkehr.autobahn.de/o/autobahn"
OVERPASS = "https://overpass-api.de/api/interpreter"
ERLAUBT = frozenset(httpx.URL(u).host for u in
                    (PHOTON, VALHALLA, OSRM, TRANSITOUS, IRIS, AUTOBAHN, OVERPASS))
MAX_BYTES = 12 * 1024 * 1024
MAX_EINTRAEGE = 800
#: Grosse Antworten (lange Wege) bleiben nicht im Speicher liegen.
MAX_MERKEN = 600_000


class Ausfall(Exception):
    """Ein Dienst antwortet nicht oder unbrauchbar. ``status``: was er sagte (0: gar nichts)."""

    def __init__(self, dienst: str, status: int = 0, daten: Any = None) -> None:
        super().__init__(f"{dienst}: {status}")
        self.dienst, self.status, self.daten = dienst, status, daten


def kennung() -> str:
    """Die Dienste wollen wissen, wer fragt. Dort steht nur die Adresse der Seite, nie eine Person."""
    seite = os.environ.get("VERCEL_PROJECT_PRODUCTION_URL") or "github.com/Evodragon976/Aquaticy-Maps"
    return f"Aquaticy-Maps/{__version__} (+https://{seite})"


_schloss = threading.Lock()
_speicher: OrderedDict[str, tuple[float, bytes]] = OrderedDict()
_klient: httpx.Client | None = None


def _verbindung() -> httpx.Client:
    global _klient
    with _schloss:
        if _klient is None:
            _klient = httpx.Client(follow_redirects=False, headers={"User-Agent": kennung()},
                                   limits=httpx.Limits(max_connections=40, max_keepalive_connections=20))
        return _klient


def leeren() -> None:
    with _schloss:
        _speicher.clear()


def holen(url: str, *, halten: float = 0, frist: float = 10, daten: dict[str, Any] | None = None,
          formular: dict[str, str] | None = None) -> bytes:
    """Holt ``url`` (mit ``daten`` als JSON oder ``formular`` per POST). ``halten``: Sekunden im Speicher."""
    ziel = httpx.URL(url)
    if ziel.scheme != "https" or ziel.host not in ERLAUBT:
        raise Ausfall(ziel.host or "?", 0)
    marke = url + "\0" + json.dumps(daten or formular, sort_keys=True) if daten or formular else url
    if halten:
        with _schloss:
            alt = _speicher.get(marke)
            if alt and alt[0] > time.monotonic():
                _speicher.move_to_end(marke)
                return alt[1]
    try:
        inhalt = _laden(ziel, daten, formular, frist)
    except httpx.HTTPError as exc:
        raise Ausfall(ziel.host) from exc
    if halten and len(inhalt) <= MAX_MERKEN:
        with _schloss:
            _speicher[marke] = (time.monotonic() + halten, inhalt)
            _speicher.move_to_end(marke)
            while len(_speicher) > MAX_EINTRAEGE:
                _speicher.popitem(last=False)
    return inhalt


def _laden(ziel: httpx.URL, daten: dict[str, Any] | None, formular: dict[str, str] | None,
           frist: float) -> bytes:
    methode = "POST" if daten is not None or formular is not None else "GET"
    ende = time.monotonic() + frist * 2
    with _verbindung().stream(methode, ziel, json=daten, data=formular, timeout=frist) as antwort:
        stuecke, menge = [], 0
        for stueck in antwort.iter_bytes():
            menge += len(stueck)
            if menge > MAX_BYTES or time.monotonic() > ende:
                raise Ausfall(ziel.host, antwort.status_code)
            stuecke.append(stueck)
        inhalt = b"".join(stuecke)
        if antwort.status_code != 200:
            try:
                mehr = json.loads(inhalt[:20_000])
            except ValueError:
                mehr = None
            raise Ausfall(ziel.host, antwort.status_code, mehr)
        return inhalt


def als_json(url: str, **mehr: Any) -> Any:
    roh = holen(url, **mehr)
    try:
        return json.loads(roh)
    except ValueError as exc:
        raise Ausfall(httpx.URL(url).host) from exc


def als_xml(url: str, **mehr: Any) -> Element:
    roh = holen(url, **mehr)
    try:
        wurzel: Element = ElementTree.fromstring(roh)
    except Exception as exc:  # defusedxml und Expat kennen viele Arten von "unlesbar"
        raise Ausfall(httpx.URL(url).host) from exc
    return wurzel


def versuchen(tun: Callable[[], Any], sonst: Any = None) -> Any:
    """Fuer Beigaben: Faellt der Dienst aus, kommt ``sonst`` statt eines Fehlers."""
    try:
        return tun()
    except (Ausfall, KeyError, TypeError, ValueError, IndexError, AttributeError):
        return sonst
