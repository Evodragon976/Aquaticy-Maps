"""Wege: Valhalla, der Ersatz ueber OSRM, Sperrungen, und was bei Ausfaellen passiert."""

from __future__ import annotations

import random

import pytest

from maps import anweisung, linie, netz, sperrungen
from tests.conftest import rufen
from tests.nachbau import Dienste


def weg(**felder):
    return rufen("/api/weg", {"von": "Berlin", "nach": "München", "art": "auto"} | felder)


def test_lines_survive_writing_and_reading():
    zufall = random.Random(3)
    punkte = [(zufall.uniform(-80, 80), zufall.uniform(-179, 179)) for _ in range(300)]
    zurueck = linie.lesen(linie.schreiben(punkte))
    assert all(abs(a[0] - b[0]) < 1e-6 and abs(a[1] - b[1]) < 1e-6 for a, b in zip(punkte, zurueck, strict=True))
    assert linie.lesen("_p~iF~ps|U_ulLnnqC_mqNvxq`@", 5) == [(38.5, -120.2), (40.7, -120.95), (43.252, -126.453)]
    assert linie.lesen("_p~iF") == []  # abgeschnitten: kein Absturz


def test_simplifying_keeps_the_shape_and_the_fixed_points():
    punkte = [(52 + i / 10000, 13 + (0.01 if i == 500 else 0)) for i in range(3000)]
    bleibt = linie.vereinfachen(punkte, 5, {77})
    assert {0, 77, 500, 2999} <= set(bleibt) and len(bleibt) < 20


def test_the_way_by_car_has_steps_alternatives_and_only_real_closures(dienste: Dienste):
    d = weg().json()
    haupt = d["wege"][0]
    assert d["orte"][0]["name"] == "Berlin" and d["quellen"][1] == "Valhalla (FOSSGIS)"
    assert [s["art"] for s in haupt["schritte"]] == ["start", "rechts", "links", "ziel"]
    assert haupt["ueber"][0] == "A 9" and len(d["wege"]) == 2
    # Die Gegenrichtung, eine spaetere und eine weit entfernte Sperrung betreffen diesen Weg nicht.
    assert [s["titel"] for s in haupt["sperrungen"]] == ["A9 | Nord - Süd", "A9 | Baustelle"]
    punkte = linie.lesen(haupt["linie"])
    assert haupt["schritte"][-1]["ab"] == len(punkte) - 1


def test_a_real_closure_is_bypassed_and_named(dienste: Dienste):
    dienste.sperre_zu = True
    d = weg().json()
    frage = [f for u, f in dienste.anfragen if "valhalla" in u][-1]
    assert frage["exclude_locations"] and "umfährt eine Sperrung" in d["hinweise"][0]
    assert not any(s["gesperrt"] for s in d["wege"][0]["sperrungen"])
    assert any(s["gesperrt"] for s in d["wege"][1]["sperrungen"])  # der alte Weg bleibt zum Vergleich


@pytest.mark.parametrize("art,tempo", [("fuss", "foot"), ("rad", "bike")])
def test_long_ways_on_foot_or_bike_use_osrm(dienste: Dienste, art: str, tempo: str):
    d = weg(art=art).json()
    assert d["quellen"][1] == "OSRM (FOSSGIS)" and any(f"routed-{tempo}" in u for u, _ in dienste.anfragen)
    assert 120 < d["wege"][0]["dauer"] / 3600 < 150 and "ohne Pausen" in d["hinweise"][0]
    texte = [s["text"] for s in d["wege"][0]["schritte"]]
    assert texte == ["Starte auf Hauptstraße.", "Biege links ab auf Feldweg.", "Biege leicht rechts ab auf Zielweg.",
                     "Du bist am Ziel."]


def test_english_directions():
    d = weg(art="fuss", sprache="en").json()
    assert d["wege"][0]["schritte"][1]["text"] == "Turn left onto Feldweg." and "without breaks" in d["hinweise"][0]


def test_short_walks_show_building_sites(dienste: Dienste):
    d = weg(von="Brandenburger Tor", nach="Alexanderplatz", art="fuss").json()
    assert d["quellen"][1] == "Valhalla (FOSSGIS)"
    assert d["wege"][0]["sperrungen"][0]["titel"] == "Baustelle am Weg: Spreeufer"


def test_stops_on_the_way_and_things_to_avoid(dienste: Dienste):
    d = weg(ueber=["Hamburg"], vermeiden=["autobahn", "quatsch"]).json()
    assert [o["name"] for o in d["orte"]] == ["Berlin", "Hamburg", "München"] and len(d["wege"]) == 1
    assert [s["art"] for s in d["wege"][0]["schritte"]].count("halt") == 1
    frage = next(f for u, f in dienste.anfragen if "valhalla" in u)
    assert frage["costing_options"] == {"auto": {"use_highways": 0.0}} and "alternates" not in frage


def test_side_services_may_fail_but_the_way_still_comes(dienste: Dienste):
    dienste.aus = {"verkehr.autobahn.de", "overpass-api.de"}
    assert weg().status == 200 and weg().json()["wege"][0]["sperrungen"] == []
    netz.leeren()
    dienste.aus = {"valhalla1.openstreetmap.de"}
    assert weg().json()["quellen"][1] == "OSRM (FOSSGIS)"
    netz.leeren()
    dienste.aus |= {"routing.openstreetmap.de"}
    a = weg()
    assert a.status == 502 and "antwortet gerade nicht" in a.json()["fehler"]


@pytest.mark.parametrize("felder,status", [
    ({"nach": ""}, 400), ({"nach": "Gibtesnicht"}, 404), ({"nach": "Berlin"}, 400), ({"art": "rakete"}, 400),
    ({"von": {"lat": "x"}}, 400), ({"von": {"lat": 99, "lon": 0}}, 400), ({"von": {"lat": float("nan"), "lon": 0}}, 400),
    ({"ueber": ["Berlin"] * 50}, 200), ({"von": ["Berlin"]}, 400)])
def test_wrong_questions_get_a_clear_answer(felder, status):
    a = weg(**felder)
    assert a.status == status, a.json()
    assert status == 200 or a.json()["fehler"]


def test_no_steps_when_nobody_needs_them():
    assert weg(schritte=False).json()["wege"][0]["schritte"] == []


@pytest.mark.parametrize("art", ["depart", "arrive", "turn", "new name", "merge", "on ramp", "off ramp", "fork", "end of road",
                                 "continue", "roundabout", "rotary", "exit rotary", "notification", "etwas neues"])
def test_every_osrm_step_becomes_a_sentence(art: str):
    for seite in [None, "uturn", "sharp right", "right", "slight right", "straight", "slight left", "left", "sharp left"]:
        for deutsch in (True, False):
            pfeil, text = anweisung.satz({"maneuver": {"type": art, "modifier": seite, "exit": 2}, "name": "Weg", "ref": "B 1"}, deutsch)
            assert pfeil and text.endswith(".") and "  " not in text


def test_broken_notices_are_skipped():
    weg_ = [(52.0, 13.0), (52.1, 13.0)]
    assert sperrungen.am_weg([], "auto", ["A9"]) == []
    naehe = linie.Naehe(weg_)
    assert naehe.suchen((60.0, 1.0))[1] == -1
    assert sperrungen._stelle({"coordinate": {"lat": "kaputt"}}) is None
