"""Seite und API von aussen: Schutz, Grenzen, Suche und was nie verraten wird."""

from __future__ import annotations

import re
from pathlib import Path

import httpx
import pytest

from maps import __version__, netz
from maps import app as maps_app
from tests.conftest import rufen
from tests.nachbau import Dienste

WEB = Path(maps_app.__file__).with_name("web")


def test_every_page_file_is_served_and_exists():
    for pfad, (datei, _) in maps_app.SEITEN.items():
        a = rufen(pfad)
        assert a.status == 200 and a.roh and (WEB / datei).is_file(), pfad
        assert rufen(pfad, if_none_match=a.kopf["ETag"]).status == 304
    ausgeliefert = {d for d, _ in maps_app.SEITEN.values()}
    assert {str(p.relative_to(WEB)) for p in WEB.rglob("*") if p.is_file()} == ausgeliefert
    assert __version__ in rufen("/").roh.decode() and rufen("/../app.py").status == 404


def test_only_the_small_map_may_be_embedded():
    haupt, klein = rufen("/").kopf, rufen("/karte").kopf
    assert "frame-ancestors 'none'" in haupt["Content-Security-Policy"] and haupt["X-Frame-Options"] == "DENY"
    assert "frame-ancestors *" in klein["Content-Security-Policy"] and "X-Frame-Options" not in klein
    assert "geolocation=(self)" in haupt["Permissions-Policy"] and "geolocation=()" in klein["Permissions-Policy"]
    for kopf in (haupt, klein, rufen("/api/status").kopf, rufen("/nichts").kopf):
        csp = kopf["Content-Security-Policy"]
        assert "unsafe" not in csp and "script-src 'self'" in csp and kopf["X-Content-Type-Options"] == "nosniff"


def test_pages_have_no_inline_code():
    for datei in ("index.html", "karte.html"):
        html = (WEB / datei).read_text(encoding="utf-8")
        assert not re.search(r"<script(?![^>]*\bsrc=)|\son\w+=|\sstyle=|<style", html)
    for datei in ("app.js", "bild.js", "gemeinsam.js", "fuehren.js", "karte.js"):
        js = (WEB / datei).read_text(encoding="utf-8")
        assert "innerHTML" not in js and "insertAdjacentHTML" not in js and "setHTML" not in js


def test_every_symbol_exists():
    for datei, skripte in (("index.html", ("app.js", "bild.js")), ("karte.html", ("bild.js",))):
        da = set(re.findall(r'id="i-([\w-]+)"', (WEB / datei).read_text(encoding="utf-8")))
        for skript in skripte:
            js = (WEB / skript).read_text(encoding="utf-8")
            assert set(re.findall(r'(?:\bbild|\bknopf|\brund)\("([\w-]+)"', js)) - {"p-"} <= da, skript
    pfeile = {"gerade", "links", "leicht_links", "scharf_links", "wenden", "kreisel", "ziel"}
    assert {"p-" + p for p in pfeile} <= set(re.findall(r'id="i-([\w-]+)"', (WEB / "index.html").read_text("utf-8")))


def test_the_status_names_the_service():
    """Daran erkennt Aquaticy, dass hinter einer Adresse wirklich Aquaticy Maps steckt."""
    assert rufen("/api/status").json() == {"dienst": "aquaticy-maps", "version": __version__}


def test_get_works_for_other_programs():
    a = rufen("/api/weg", methode="GET", frage="von=Berlin&nach=M%C3%BCnchen&art=fuss&schritte=0")
    assert a.status == 200 and a.json()["wege"][0]["schritte"] == []


@pytest.mark.parametrize("roh", [b"{", b"[]", b"[" * 9000, b"\xff", b'"x"', b"null"])
def test_broken_requests(roh: bytes):
    assert rufen("/api/weg", roh).status == 400


def test_limits():
    assert rufen("/api/weg", b"x" * 20_000).status == 413
    assert rufen("/api/weg", {}, methode="DELETE").status == 405 and rufen("/", {}, methode="POST").status == 405
    assert rufen("/api/unbekannt").status == 404
    stand = [rufen("/api/suche", {"q": "Berlin"}).status for _ in range(maps_app.GRENZE + 1)]
    assert stand[0] == 200 and stand[-1] == 429


def test_search_finds_places_and_stations(dienste: Dienste):
    assert rufen("/api/suche", {"q": "Brandenb"}).json()["orte"][0]["name"] == "Brandenburger Tor"
    assert rufen("/api/suche", {"q": "Berlin Hbf"}).json()["orte"][0]["art"] == "bahnhof"
    dienste.aus = {"photon.komoot.io"}
    netz.leeren()
    assert rufen("/api/suche", {"q": "Uelzen"}).json()["orte"][0]["name"] == "Uelzen"
    assert rufen("/api/suche", {"q": ""}).json() == {"orte": []}


def test_the_search_service_only_learns_roughly_where_someone_is(dienste: Dienste):
    rufen("/api/suche", {"q": "Alexanderplatz", "lat": 52.123456, "lon": 13.654321})
    url = next(u for u, _ in dienste.anfragen if "photon" in u)
    assert "lat=52.12&lon=13.65" in url


def test_places_nearby_are_clean():
    orte = rufen("/api/umgebung", {"gruppe": "cafe", "lat": 52.5251, "lon": 13.3694}).json()["orte"]
    cafe, boese = orte
    assert cafe["name"] == "Testcafé" and cafe["web"] == "https://example.org/" and cafe["meter"] < 100
    assert "web" not in boese and "telefon" not in boese  # javascript: und Unsinn fallen weg
    assert rufen("/api/umgebung", {"gruppe": "waffen", "lat": 1, "lon": 1}).status == 400
    assert rufen("/api/umgebung", {"gruppe": "cafe"}).status == 400
    assert rufen("/api/ort", {"osm": "N5"}).json()["angaben"]["name"]
    assert rufen("/api/ort", {"osm": "N5;out;"}).status == 400


def test_a_point_gets_a_name():
    assert rufen("/api/ort", {"lat": 52.5, "lon": 13.4}).json()["ort"]["name"] == "Nebenan"


def test_the_server_only_talks_to_known_services():
    for url in ("http://photon.komoot.io/", "https://example.org/", "https://photon.komoot.io.example.org/", "https://127.0.0.1/"):
        with pytest.raises(netz.Ausfall):
            netz.holen(url)


def test_errors_never_say_what_was_asked(monkeypatch, capsys):
    def kaputt(*_a, **_k):
        raise RuntimeError("Geheimstraße 1")
    monkeypatch.setattr(maps_app.orte, "finden", kaputt)
    a = rufen("/api/weg", {"von": "Geheimstraße 1", "nach": "b"})
    assert a.status == 500 and "Geheim" not in a.roh.decode() and "Geheim" not in capsys.readouterr().err


def test_real_downloads_stop_at_the_limit_and_ignore_redirects(monkeypatch):
    """Hier laeuft das echte ``_laden`` -- mit einem gestellten Netz darunter."""
    import importlib

    frisch = importlib.util.module_from_spec(spec := importlib.util.find_spec("maps.netz"))  # type: ignore[arg-type]
    spec.loader.exec_module(frisch)  # type: ignore[union-attr]

    def antwort(anfrage: httpx.Request) -> httpx.Response:
        assert anfrage.headers["user-agent"].startswith("Aquaticy-Maps/") and "@" not in anfrage.headers["user-agent"]
        if anfrage.url.path == "/weg":
            return httpx.Response(302, headers={"location": "http://127.0.0.1/"})
        if anfrage.url.path == "/gross":
            return httpx.Response(200, content=b"x" * 2000)
        return httpx.Response(200, json={"ok": True})
    frisch._klient = httpx.Client(transport=httpx.MockTransport(antwort), headers={"User-Agent": frisch.kennung()})
    monkeypatch.setattr(frisch, "MAX_BYTES", 1000)
    assert frisch.als_json("https://photon.komoot.io/gut") == {"ok": True}
    for pfad in ("/weg", "/gross"):
        with pytest.raises(frisch.Ausfall):
            frisch.holen("https://photon.komoot.io" + pfad)
