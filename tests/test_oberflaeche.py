"""Die Oberflaeche in einem echten Browser, mit gestellten Diensten und einer leeren Karte."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

from maps import linie
from tests.nachbau import STIL, Dienste

playwright = pytest.importorskip("playwright.sync_api")


@pytest.fixture(scope="module")
def browser() -> Iterator[Any]:
    with playwright.sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


@pytest.fixture
def neu(browser: Any, seite: str) -> Iterator[Any]:
    fehler: list[str] = []
    offen = []

    def machen(hash_: str = "", pfad: str = "/", **mehr: Any) -> Any:
        k = browser.new_context(**({"locale": "de-DE", "viewport": {"width": 1100, "height": 760},
                                    "service_workers": "block"} | mehr))
        offen.append(k)
        k.route("https://tiles.openfreemap.org/**", lambda r: r.fulfill(
            json=STIL, headers={"access-control-allow-origin": "*"}))
        s = k.new_page()
        s.on("pageerror", lambda e: fehler.append(str(e)))
        s.on("console", lambda m: fehler.append(m.text)
             if m.type == "error" and "status of 502" not in m.text else None)
        s.goto(seite + pfad + hash_)
        return s
    yield machen
    for k in offen:
        k.close()
    assert not fehler


def karte_bereit(s: Any) -> None:
    s.wait_for_function("window.aquaticyMaps?.karte.getSource('wege')")


def test_search_place_and_route(neu: Any):
    s = neu()
    feld = s.get_by_role("searchbox")
    feld.fill("Brandenb")
    s.get_by_role("button", name="Brandenburger Tor").click()
    assert s.get_by_role("heading").first.inner_text() == "Brandenburger Tor"
    assert "#ort=" in s.url
    s.get_by_role("button", name="Merken", exact=True).click()
    s.get_by_role("button", name="Weg hierher").click()
    s.get_by_role("searchbox", name="Start").fill("Alexanderplatz")
    s.keyboard.press("Enter")
    s.get_by_role("button", name="Zu Fuß").click()
    s.get_by_text("Auf Heidestraße Richtung Norden fahren.").wait_for()
    assert "art=fuss" in s.url and s.locator(".nadel.ziel").count() == 1
    karte_bereit(s)
    farbe = s.evaluate("aquaticyMaps.karte.getSource('wege').serialize().data.features[0].properties")
    assert farbe["farbe"] == "#374760"  # das Aquaticy-Blau
    s.get_by_role("button", name="Zurück").click()
    assert s.locator(".zeile", has_text="Brandenburger Tor").count() == 1  # gemerkt


def test_the_long_walk_from_berlin_to_munich(neu: Any):
    s = neu("#von=Berlin&nach=München&art=fuss")
    s.get_by_text("ohne Pausen und Schlaf").wait_for()
    assert "Stunden" in s.locator(".wege").inner_text()
    assert "[object" not in s.locator("#inhalt").inner_text() and "false" not in s.locator("#inhalt").inner_text()


def test_departures_to_hamburg(neu: Any):
    s = neu("#abfahrten=Berlin Hbf&nach=Hamburg")
    s.get_by_text("ICE 1704").wait_for()
    text = s.locator("#inhalt").inner_text()
    assert "an 10:32 Hamburg Hbf" in text and "+40" in text and "fällt aus" in text and "Gleis 1" in text


def test_connections_open_and_close(neu: Any):
    s = neu("#von=Brandenburger Tor&nach=Hamburg&art=bahn")
    s.get_by_text("S+U Berlin Hauptbahnhof").wait_for()
    assert s.locator(".reise.offen").count() == 1 and "Deutsche Bahn" in s.locator("#ergebnis").inner_text()


def test_names_from_outside_stay_text(neu: Any):
    s = neu()
    karte_bereit(s)
    s.evaluate("aquaticyMaps.karte.jumpTo({center:[13.37,52.525], zoom:14})")
    s.get_by_role("button", name="Café").click()
    s.get_by_text("<img src=x onerror=alert(1)>").wait_for()
    assert s.locator("img[src='x']").count() == 0


def test_navigation_follows_speaks_up_and_recalculates(neu: Any, dienste: Dienste):
    s = neu("#von=Brandenburger Tor&nach=Alexanderplatz&art=fuss", permissions=["geolocation"],
            geolocation={"latitude": 52.51628, "longitude": 13.37771, "accuracy": 5})
    s.get_by_role("button", name="Start", exact=True).click()
    feld = s.locator("#anweisung")
    feld.get_by_text("Rechts auf A 9 abbiegen.").wait_for()
    punkte = linie.lesen(s.evaluate("aquaticyMaps.stand.antwort.wege[0].linie"))
    mitte = punkte[len(punkte) * 2 // 3]
    s.context.set_geolocation({"latitude": mitte[0], "longitude": mitte[1], "accuracy": 5})
    feld.get_by_text("Links auf Ringstraße abbiegen.").wait_for()
    vorher = sum("valhalla" in u for u, _ in dienste.anfragen)
    for i in range(4):  # weit neben dem Weg
        s.context.set_geolocation({"latitude": 52.512 + i / 10000, "longitude": 13.39, "accuracy": 5})
        s.wait_for_timeout(300)
    s.wait_for_function("document.querySelector('#meldung').textContent.includes('neu')")
    assert sum("valhalla" in u for u, _ in dienste.anfragen) == vorher + 1
    ziel = punkte[-1]
    s.context.set_geolocation({"latitude": ziel[0], "longitude": ziel[1], "accuracy": 5})
    feld.get_by_text("Du bist am Ziel.").wait_for()
    s.get_by_role("button", name="Ende").click()
    assert feld.is_hidden()


def test_the_small_map_for_the_chat(neu: Any):
    s = neu("#von=Berlin&nach=München&art=fuss&farbe=schwarz", "/karte")
    s.locator(".nadel.ziel").wait_for()
    s.wait_for_function("document.querySelector('#meldung').hidden")
    assert s.evaluate("document.documentElement.dataset.farbe") == "schwarz"
    assert s.get_by_role("searchbox").count() == 0


def test_english_and_phone(neu: Any):
    s = neu("#abfahrten=Berlin Hbf&nach=Hamburg", locale="en-GB", viewport={"width": 390, "height": 800}, color_scheme="dark")
    s.get_by_text("arr. 10:32").wait_for()
    text = s.locator("body").inner_text()
    assert "cancelled" in text and "fällt aus" not in text and "Gleis" not in text
    assert s.evaluate("document.documentElement.scrollWidth") <= 390
    griff = s.locator("#griff")
    griff.click()
    assert s.locator("#tafel").get_attribute("data-hoehe") == "gross"


def test_settings_stay_on_the_device(neu: Any, dienste: Dienste):
    s = neu()
    s.get_by_role("button", name="Einstellungen").click()
    s.get_by_label("Aussehen").select_option("schwarz")
    assert s.evaluate("document.documentElement.dataset.farbe") == "schwarz"
    s.get_by_role("button", name="Alle Orte löschen").click()
    s.get_by_text("Datenschutz und Quellen").click()
    s.get_by_text("OpenFreeMap", exact=True).wait_for()
    assert not dienste.anfragen


def test_errors_are_shown_and_not_swallowed(neu: Any, dienste: Dienste):
    dienste.aus = {"photon.komoot.io"}
    s = neu("#von=Musterweg&nach=Alexanderplatz&art=auto")
    # Der Browser meldet die Antwort 502 selbst in der Konsole. Genau diese eine ist hier gewollt.
    s.get_by_role("alert").wait_for()
    assert "antwortet gerade nicht" in s.get_by_role("alert").inner_text()


def test_several_ways_never_make_the_panel_wider_than_the_screen(neu: Any):
    for breite in (390, 1100):
        s = neu("#von=Berlin&nach=München&art=auto", viewport={"width": breite, "height": 780})
        s.locator(".wege .karte").first.wait_for()
        # Drei Wege passen nicht nebeneinander: Dann rollt nur diese Reihe, nicht der Kasten.
        s.evaluate("document.querySelector('.wege').append(...[1, 2, 3, 4].map(() => "
                   "document.querySelector('.wege .karte').cloneNode(true)))")
        mass = s.evaluate("(() => { const f = document.querySelector('.tafel'), w = document.querySelector('.wege');"
                          " return [f.scrollWidth - f.clientWidth, w.scrollWidth - w.clientWidth]; })()")
        assert mass[0] <= 0 < mass[1]


def test_places_on_the_map_have_german_names(neu: Any):
    for sprache, feld in (("de-DE", "name:de"), ("en-GB", "name:en")):
        s = neu(locale=sprache)
        karte_bereit(s)
        text = s.evaluate("JSON.stringify(aquaticyMaps.karte.getLayoutProperty('orte', 'text-field'))")
        assert feld in text
