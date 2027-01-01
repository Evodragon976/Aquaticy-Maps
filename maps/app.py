"""Der Einstieg: Seite und API als WSGI-Anwendung (Vercel und am eigenen Rechner).

Aquaticy Maps kennt keine Konten und speichert nichts. Orte und Wege stehen nie in einer Adresse: Die
Seite schickt sie per POST, und Links tragen sie hinter dem ``#`` -- das sendet kein Browser mit.
``GET`` geht fuer eigene Programme auch, dann stehen die Angaben aber in der Adresse.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Iterable, Sequence
from datetime import datetime, timedelta
from functools import lru_cache
from http import HTTPStatus
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

from maps import __version__, fahrplan, netz, orte, umgebung, verbindung, wege
from maps.gemeinsam import BERLIN, Fehler, Punkt, abstand, gueltig, jetzt

Umgebung = dict[str, Any]
Start = Callable[..., Any]

WEB = Path(__file__).with_name("web")
_JS, _CSS, _PNG = "text/javascript; charset=utf-8", "text/css; charset=utf-8", "image/png"
SEITEN = {
    "/": ("index.html", "text/html; charset=utf-8"), "/karte": ("karte.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", _JS), "/karte.js": ("karte.js", _JS), "/bild.js": ("bild.js", _JS),
    "/fuehren.js": ("fuehren.js", _JS), "/gemeinsam.js": ("gemeinsam.js", _JS), "/farbe.js": ("farbe.js", _JS),
    "/sw.js": ("sw.js", _JS), "/app.css": ("app.css", _CSS),
    "/maplibre/maplibre-gl.mjs": ("maplibre/maplibre-gl.mjs", _JS),
    "/maplibre/maplibre-gl-worker.mjs": ("maplibre/maplibre-gl-worker.mjs", _JS),
    "/maplibre/maplibre-gl.css": ("maplibre/maplibre-gl.css", _CSS),
    "/maplibre/LICENSE.txt": ("maplibre/LICENSE.txt", "text/plain; charset=utf-8"),
    "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
    "/logo.png": ("logo.png", _PNG), "/favicon.ico": ("favicon-32.png", _PNG),
    "/favicon-32.png": ("favicon-32.png", _PNG), "/apple-touch-icon.png": ("apple-touch-icon.png", _PNG),
    "/icon-192.png": ("icon-192.png", _PNG), "/icon-512.png": ("icon-512.png", _PNG),
}
KACHELN = "https://tiles.openfreemap.org"
#: Nur ``/karte`` darf in einer fremden Seite stehen: Sie zeigt nur an und fragt nie nach dem Standort.
EINBETTBAR = "/karte"


def _schutz(pfad: str) -> list[tuple[str, str]]:
    offen = pfad == EINBETTBAR
    csp = (f"default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob: data: {KACHELN}; "
           f"connect-src 'self' {KACHELN}; worker-src 'self' blob:; manifest-src 'self'; form-action 'none'; "
           f"base-uri 'none'; frame-ancestors {'*' if offen else chr(39) + 'none' + chr(39)}")
    kopf = [("Content-Security-Policy", csp), ("X-Content-Type-Options", "nosniff"),
            ("Referrer-Policy", "no-referrer"), ("Strict-Transport-Security", "max-age=31536000"),
            ("Permissions-Policy", "camera=(), microphone=(), "
                                   + ("geolocation=()" if offen else "geolocation=(self), screen-wake-lock=(self)"))]
    if not offen:
        kopf += [("X-Frame-Options", "DENY"), ("Cross-Origin-Opener-Policy", "same-origin"),
                 ("Cross-Origin-Resource-Policy", "same-origin")]
    return kopf


MAX_JSON = 16 * 1024
#: Anfragen je Minute und Adresse. Die Dienste dahinter gehoeren allen.
GRENZE = 90
_schloss = threading.Lock()
_zaehler: OrderedDict[str, tuple[float, int]] = OrderedDict()


def _bremse(ip: str) -> None:
    nun = time.monotonic()
    with _schloss:
        seit, zahl = _zaehler.get(ip, (nun, 0))
        if nun - seit >= 60:
            seit, zahl = nun, 0
        _zaehler[ip] = (seit, zahl + 1)
        _zaehler.move_to_end(ip)
        while len(_zaehler) > 5000:
            _zaehler.popitem(last=False)
    if zahl >= GRENZE:
        raise Fehler("Das waren viele Anfragen. Warte eine Minute.", "Too many requests. Wait a minute.", 429)


class Anfrage:
    def __init__(self, env: Umgebung) -> None:
        self.env = env
        self.methode = str(env.get("REQUEST_METHOD", "GET")).upper()
        self.pfad = str(env.get("PATH_INFO") or "/")
        self.felder: dict[str, Any] = {k: v[0] for k, v in parse_qs(str(env.get("QUERY_STRING", ""))).items()}

    def kopf(self, name: str) -> str:
        return str(self.env.get("HTTP_" + name.upper().replace("-", "_"), "") or "")

    @property
    def ip(self) -> str:
        """Die Adresse des Besuchers. ``x-real-ip`` setzt Vercel selbst."""
        if os.environ.get("VERCEL"):
            return self.kopf("x-real-ip") or "unbekannt"
        return str(self.env.get("REMOTE_ADDR") or "unbekannt")

    def lesen(self) -> None:
        unlesbar = Fehler("Die Anfrage ist unlesbar.", "The request can’t be read.")
        try:
            laenge = int(self.env.get("CONTENT_LENGTH") or 0)
        except ValueError:
            laenge = -1
        if not 0 <= laenge <= MAX_JSON:
            raise Fehler("Die Anfrage ist zu groß.", "The request is too large.", 413)
        try:
            wert = json.loads(self.env["wsgi.input"].read(laenge) or b"{}")
        except (ValueError, RecursionError) as exc:
            raise unlesbar from exc
        if not isinstance(wert, dict):
            raise unlesbar
        self.felder = wert

    # Felder, schon geprueft ------------------------------------------------------------------------

    @property
    def sprache(self) -> str:
        return "en" if self.felder.get("sprache") == "en" else "de"

    def text(self, name: str, laenge: int = orte.MAX_TEXT) -> str:
        wert = self.felder.get(name)
        if wert is None or isinstance(wert, (dict, list, bool)):
            return ""
        sauber = str(wert).encode("utf-8", "ignore").decode("utf-8")
        return " ".join(re.sub(r"[\x00-\x1f\x7f]", " ", sauber).split())[:laenge]

    def liste(self, name: str) -> list[str]:
        wert = self.felder.get(name)
        teile = wert.split(",") if isinstance(wert, str) else wert if isinstance(wert, list) else []
        return [str(t).strip()[:40] for t in teile[:20] if isinstance(t, (str, int))]

    def ja(self, name: str, sonst: bool = False) -> bool:
        wert = self.felder.get(name)
        return sonst if wert is None else str(wert).lower() in ("1", "true", "ja", "yes")

    def zahl(self, name: str, sonst: int, hoechstens: int) -> int:
        try:
            return max(1, min(hoechstens, int(self.felder.get(name) or sonst)))
        except (TypeError, ValueError, OverflowError):
            return sonst

    def zeit(self, name: str = "zeit") -> datetime | None:
        roh = self.text(name, 40)
        if not roh:
            return None
        falsch = Fehler("Diese Zeit verstehe ich nicht. Schreibe zum Beispiel 2027-01-31T14:30.",
                        "I don’t understand this time. Write it like 2027-01-31T14:30.")
        try:
            wert = datetime.fromisoformat(roh.replace("Z", "+00:00"))
            wert = wert if wert.tzinfo else wert.replace(tzinfo=BERLIN)
            if abs(wert - jetzt()) > timedelta(days=366):
                raise falsch
        except (ValueError, OverflowError) as exc:
            raise falsch from exc
        return wert

    def nah(self) -> Punkt | None:
        try:
            p = (float(self.felder["lat"]), float(self.felder["lon"]))
        except (KeyError, TypeError, ValueError):
            return None
        return p if gueltig(*p) else None

    def stelle(self) -> Punkt:
        p = self.nah()
        if p is None:
            raise Fehler("Da fehlt die Stelle auf der Karte.", "The point on the map is missing.")
        return p

    def ort(self, name: str) -> orte.Ort:
        """Ein Ort: eigener Text oder, von der Seite, ``{"name": …, "lat": …, "lon": …}``."""
        return self._ort(self.felder.get(name))

    def _ort(self, wert: Any) -> orte.Ort:
        if isinstance(wert, dict):
            try:
                breite, laenge = float(wert["lat"]), float(wert["lon"])
            except (KeyError, TypeError, ValueError):
                breite, laenge = 999.0, 999.0
            if not gueltig(breite, laenge):
                raise Fehler("Da fehlt noch ein Ort.", "A place is missing.")
            name = " ".join(str(wert.get("name") or "").split())[:200]
            return orte.Ort(name or f"{breite:.5f}, {laenge:.5f}", breite, laenge, art="punkt")
        text = wert if isinstance(wert, str) else ""
        return orte.finden(re.sub(r"[\x00-\x1f\x7f]", " ", text), self.sprache, self.nah())

    def halte(self) -> list[orte.Ort]:
        ueber = self.felder.get("ueber") or []
        if isinstance(ueber, (str, dict)):
            ueber = [ueber]
        return [self.ort("von"), *(self._ort(u) for u in list(ueber)[:wege.MAX_HALTE - 2]), self.ort("nach")]


class Antwort:
    def __init__(self, status: int, kopf: list[tuple[str, str]], inhalt: bytes = b"") -> None:
        self.status, self.kopf, self.inhalt = status, kopf, inhalt


def _json(daten: Any, status: int = 200) -> Antwort:
    roh = json.dumps(daten, ensure_ascii=False, separators=(",", ":")).encode("utf-8", "replace")
    return Antwort(status, [("Content-Type", "application/json; charset=utf-8"), ("Cache-Control", "no-store"),
                            ("Content-Length", str(len(roh)))], roh)


# -- API ------------------------------------------------------------------------------------------

def _status(a: Anfrage) -> Any:
    return {"dienst": "aquaticy-maps", "version": __version__}


def _suche(a: Anfrage) -> Any:
    text = a.text("q")
    try:
        gefunden = orte.vorschlaege(text, a.sprache, a.nah(), a.zahl("zahl", 8, 15))
    except netz.Ausfall:
        gefunden = []
    bahnhof = orte.bahnhof(text) if len(text) >= 3 else None
    gewollt = re.search(r"\b(hbf|hauptbahnhof|bahnhof|bhf)\b", text, re.I)
    if bahnhof and (gewollt or not gefunden):
        gefunden = [bahnhof, *(o for o in gefunden if orte.kern(o.name) != orte.kern(bahnhof.name))]
    return {"orte": [o.als_json() for o in gefunden]}


def _ort(a: Anfrage) -> Any:
    if a.text("osm"):
        return {"angaben": umgebung.angaben(a.text("osm", 20))}
    return {"ort": orte.an_der_stelle(a.stelle(), a.sprache).als_json()}


def _umgebung(a: Anfrage) -> Any:
    return {"orte": umgebung.suchen(a.text("gruppe", 20), a.stelle())}


def _weg(a: Anfrage) -> Any:
    art = a.text("art", 20) or "auto"
    return wege.berechnen(a.halte(), art, a.sprache, vermeiden=a.liste("vermeiden"),
                          mit_schritten=a.ja("schritte", True), mit_sperrungen=a.ja("sperrungen", True))


def _verbindungen(a: Anfrage) -> Any:
    return verbindung.suchen(a.ort("von"), a.ort("nach"), ab=a.zeit(), ankunft=a.ja("ankunft"),
                             zahl=a.zahl("zahl", 5, 8), arten=a.liste("arten"))


def _bahnhof(a: Anfrage) -> tuple[orte.Ort | None, str]:
    """Der deutsche Bahnhof zur Frage, sonst der Text fuer die Suche nach einer Haltestelle."""
    wert = a.felder.get("ort")
    if isinstance(wert, dict):
        ort = a.ort("ort")
        genau = orte.bahnhof(ort.name, genau=True)
        if genau and abstand(genau.punkt, ort.punkt) < 1500:
            return genau, ort.name
        nah = orte.naechste(ort.punkt, 250, 1) if wert.get("art") == "bahnhof" else []
        return (nah[0] if nah else None), ort.name
    text = a.text("ort")
    if not text:
        raise Fehler("Da fehlt der Bahnhof oder die Haltestelle.", "The station or stop is missing.")
    return orte.bahnhof(text), text


def _abfahrten(a: Anfrage) -> Any:
    bahnhof, text = _bahnhof(a)
    nach, ab, zahl = a.text("nach"), a.zeit(), a.zahl("zahl", 12, 40)
    ankunft = a.ja("ankunft")
    tafel = None
    if bahnhof:
        tafel = fahrplan.tafel(bahnhof, nach=nach, ab=ab, zahl=zahl, ankunft=ankunft, arten=a.liste("arten"))
        if tafel and tafel["zuege"]:
            return tafel
    if nach:
        # Kein Zug faehrt direkt: Dann hilft eine Verbindung mit Umsteigen.
        start = bahnhof or orte.finden(text, a.sprache)
        ziel = orte.finden(nach, a.sprache)
        leer = tafel or {"bahnhof": start.als_json(), "zuege": [], "quelle": "Transitous", "echtzeit": False}
        return leer | {"verbindungen": verbindung.suchen(start, ziel, ab=ab, zahl=4)}
    wert = a.felder.get("ort")
    if isinstance(wert, dict):
        ort = a.ort("ort")
        halt = next(iter(verbindung.haltestellen(ort.punkt)), None)
    elif bahnhof:
        halt = next(iter(verbindung.haltestellen(bahnhof.punkt)), None)
    else:
        halt = verbindung.haltestelle(text, a.sprache)
    if not halt:
        raise Fehler(f"Ich finde keine Haltestelle „{text[:80]}“.", f"I can’t find a stop “{text[:80]}”.", 404)
    return verbindung.tafel(halt, ab=ab, zahl=zahl, ankunft=ankunft)


API: dict[str, Callable[[Anfrage], Any]] = {
    "/api/status": _status, "/api/suche": _suche, "/api/ort": _ort, "/api/umgebung": _umgebung,
    "/api/weg": _weg, "/api/verbindungen": _verbindungen, "/api/abfahrten": _abfahrten,
}


def _api(a: Anfrage) -> Antwort:
    tun = API.get(a.pfad)
    if not tun:
        raise Fehler("Das gibt es hier nicht.", "This does not exist here.", 404)
    if a.methode not in ("GET", "POST"):
        raise Fehler("Das geht hier nicht.", "This is not possible here.", 405)
    if a.methode == "POST":
        a.lesen()
    if a.pfad != "/api/status":
        _bremse(a.ip)
    try:
        return _json(tun(a))
    except netz.Ausfall as exc:
        print(f"Dienst ohne Antwort: {exc.dienst} ({exc.status})", file=sys.stderr)  # nie, wonach gefragt war
        raise Fehler("Der Kartendienst antwortet gerade nicht. Versuche es gleich noch einmal.",
                     "The map service isn’t responding right now. Try again in a moment.", 502) from exc


# -- Seite ----------------------------------------------------------------------------------------

@lru_cache(maxsize=40)
def _seite(datei: str) -> tuple[bytes, str]:
    roh = (WEB / datei).read_bytes()
    if datei.endswith(".html") or datei == "sw.js":
        roh = roh.replace(b"__VERSION__", __version__.encode("ascii"))
    return roh, '"' + hashlib.sha256(roh).hexdigest()[:20] + '"'


def _statisch(a: Anfrage) -> Antwort:
    if a.methode not in ("GET", "HEAD"):
        raise Fehler("Das geht hier nicht.", "This is not possible here.", 405)
    datei, typ = SEITEN[a.pfad]
    roh, marke = _seite(datei)
    kopf = [("Content-Type", typ), ("ETag", marke), ("Cache-Control", "public, max-age=0, must-revalidate")]
    if a.kopf("if-none-match").removeprefix("W/") == marke:
        return Antwort(304, kopf)
    return Antwort(200, [*kopf, ("Content-Length", str(len(roh)))], roh)


def bearbeiten(a: Anfrage) -> Antwort:
    try:
        if a.pfad.startswith("/api/"):
            return _api(a)
        if a.pfad in SEITEN:
            return _statisch(a)
        raise Fehler("Diese Seite gibt es nicht.", "This page does not exist.", 404)
    except Fehler as exc:
        return _json({"fehler": exc.englisch if a.sprache == "en" else exc.text}, exc.status)
    except Exception as exc:  # Die Ursache ins Protokoll, aber nie, wohin jemand wollte.
        ort = exc.__traceback__
        while ort and ort.tb_next:
            ort = ort.tb_next
        wo = f"{Path(ort.tb_frame.f_code.co_filename).name}:{ort.tb_lineno}" if ort else "?"
        print(f"Fehler bei {a.pfad}: {type(exc).__name__} in {wo}", file=sys.stderr)
        return _json({"fehler": "Da ist etwas schiefgegangen." if a.sprache == "de"
                      else "Something went wrong."}, 500)


def app(env: Umgebung, start: Start) -> Iterable[bytes]:
    a = Anfrage(env)
    antwort = bearbeiten(a)
    kopf: Sequence[tuple[str, str]] = [*antwort.kopf, *_schutz(a.pfad)]
    start(f"{antwort.status} {HTTPStatus(antwort.status).phrase}", list(kopf))
    return [] if a.methode == "HEAD" or antwort.status == 304 else [antwort.inhalt]
