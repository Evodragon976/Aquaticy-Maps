"""Abfahrten direkt von der Bahn, Verbindungen ueber Transitous. „Jetzt“ ist 1.1.2027, 8:10 Uhr."""

from __future__ import annotations

import pytest

from maps import fahrplan, netz, orte
from tests.conftest import rufen
from tests.nachbau import Dienste


def tafel(**felder):
    return rufen("/api/abfahrten", {"ort": "Berlin Hbf"} | felder)


def test_trains_from_berlin_to_hamburg():
    """Die Frage aus dem Auftrag: „Wann fährt am Berlin Hbf ein Zug nach Hamburg?“"""
    d = tafel(nach="Hamburg").json()
    zuege = {z["zug"]: z for z in d["zuege"]}
    assert d["bahnhof"]["name"] == "Berlin Hbf" and d["quelle"] == "Deutsche Bahn" and d["echtzeit"]
    # ICE 505 kommt nur aus Hamburg, RE 3 faehrt nach Bernau(b Berlin): beide gehoeren nicht hierher.
    assert list(zuege) == ["ICE 800", "ICE 1704", "EC 174", "ICE 606", "ICE 2900"]
    spaet = zuege["ICE 800"]
    assert (spaet["plan"][11:16], spaet["zeit"][11:16], spaet["verspaetung"]) == ("07:37", "08:17", 40)
    puenktlich = zuege["ICE 1704"]
    assert puenktlich["verspaetung"] is None and puenktlich["gleis"] == "6" and puenktlich["halt"] == "Hamburg Hbf"
    assert puenktlich["ankunft"] == {"plan": "2027-01-01T10:25+01:00", "zeit": "2027-01-01T10:32+01:00",
                                     "verspaetung": 7, "gleis": "7"}
    assert zuege["EC 174"]["faellt_aus"] and zuege["ICE 2900"]["verspaetung"] == 5
    assert zuege["ICE 606"]["gleis"] == "1" and zuege["ICE 606"]["gleis_neu"]


def test_a_stop_that_is_dropped_today_is_said():
    zuege = {z["zug"]: z for z in tafel(nach="Hamburg Hauptbahnhof").json()["zuege"]}
    assert zuege["ICE 606"]["haelt_nicht"] and not zuege["ICE 1704"]["haelt_nicht"]


def test_the_plain_board_has_all_parts_of_the_station():
    zuege = [z["zug"] for z in tafel().json()["zuege"]]
    assert "S 5" in zuege and "RE 3" in zuege and "ICE 505" in zuege
    assert [z["zug"] for z in tafel(arten=["sbahn"]).json()["zuege"]] == ["S 5"]


def test_arrivals_know_where_trains_come_from():
    zuege = tafel(ankunft=True).json()["zuege"]
    assert ("ICE 505", "Hamburg-Altona") in [(z["zug"], z["von"]) for z in zuege]


def test_without_a_direct_train_a_connection_helps(dienste: Dienste):
    d = tafel(nach="München Ost").json()
    assert d["zuege"] == [] and d["verbindungen"]["reisen"][0]["umstiege"] == 0


def test_a_missing_plan_is_not_called_no_train(dienste: Dienste):
    dienste.aus = {"iris.noncd.db.de"}
    d = tafel().json()
    assert d["quelle"] == "Transitous" and d["zuege"][0]["zug"] == "M41" and d["zuege"][0]["verspaetung"] == 5


def test_other_stops_use_transitous():
    d = tafel(ort="Rathaus Kleinkleckersdorf").json()
    assert d["bahnhof"]["name"] == "Rathaus Kleinkleckersdorf" and d["zuege"][0]["ziel"] == "Rathaus"
    a = tafel(ort="nirgends im nichts")
    assert a.status == 404 and "nirgends im nichts" in a.json()["fehler"]


def test_connections_carry_the_live_data_of_deutsche_bahn():
    d = rufen("/api/verbindungen", {"von": "Brandenburger Tor", "nach": "Hamburg"}).json()
    reise = d["reisen"][0]
    zu_fuss, zug, _ = reise["teile"]
    assert zu_fuss["von"]["name"] == "Brandenburger Tor" and zu_fuss["art"] == "fuss"
    assert zug["zug"] == "ICE 1704" and zug["echtzeit"] and zug["quelle"] == "Deutsche Bahn"
    assert zug["nach"]["verspaetung"] == 7 and zug["nach"]["gleis"] == "7" and zug["halte"] == ["Berlin-Spandau"]
    assert "Deutsche Bahn" in d["quellen"] and reise["ab"].endswith("+01:00") and reise["dauer"] == 133 * 60
    assert not any(k.startswith("_") for t in reise["teile"] for k in t["von"])


def test_connections_still_come_without_deutsche_bahn(dienste: Dienste):
    dienste.aus = {"iris.noncd.db.de"}
    d = rufen("/api/verbindungen", {"von": "Brandenburger Tor", "nach": "Hamburg"}).json()
    assert d["reisen"][0]["teile"][1]["echtzeit"] is False and "Deutsche Bahn" not in d["quellen"]


@pytest.mark.parametrize("zeit,status", [("2027-01-01T09:30", 200), ("2027-01-01T08:30:00Z", 200), ("morgen", 400),
                                         ("1900-01-01T00:00", 400), ("9999-12-31T23:59", 400)])
def test_times(zeit: str, status: int):
    a = tafel(zeit=zeit, nach="Hamburg")
    assert a.status == status
    if status == 200:
        assert [z["zug"] for z in a.json()["zuege"]][:2] == ["ICE 606", "ICE 2900"]


@pytest.mark.parametrize("text,name", [
    ("Berlin Hbf", "Berlin Hbf"), ("berlin hauptbahnhof", "Berlin Hbf"), ("Hamburg", "Hamburg Hbf"), ("München", "München Hbf"),
    ("Muenchen Hbf", "München Hbf"), ("Frankfurt", "Frankfurt(Main)Hbf"), ("Frankfurt (Oder)", "Frankfurt(Oder)"),
    ("Halle", "Halle(Saale)Hbf"), ("Bahnhof Uelzen", "Uelzen"), ("Flughafen Frankfurt", "Frankfurt(M) Flughafen Fernbf"),
    ("Hauptbahnhof", None), ("", None), ("🚆", None), ("Kleinkleckersdorf", None)])
def test_station_names(text: str, name: str | None):
    treffer = orte.bahnhof(text)
    assert (treffer.name if treffer else None) == name


def test_big_stations_have_several_numbers():
    berlin = orte.bahnhof("Berlin Hbf")
    assert berlin and {"8011160", "8098160"} <= set(berlin.eva)
    muenchen = orte.bahnhof("München Hbf")
    assert muenchen and len(muenchen.eva) == 4


@pytest.mark.parametrize("ziel,halt,ja", [
    ("Hamburg", "Hamburg-Altona", True), ("Hamburg", "Hamburg Hbf", True), ("Berlin", "Bernau(b Berlin)", False),
    ("Frankfurt (Main)", "Frankfurt(Main)Hbf", True), ("Essen", "Essenbach", False), ("Altona", "Hamburg-Altona", True),
    ("Hamburg Hauptbahnhof", "Hamburg Hbf", True), ("", "Hamburg Hbf", False)])
def test_which_stops_belong_to_a_place(ziel: str, halt: str, ja: bool):
    assert orte.passt(ziel, halt) is ja


def test_answers_are_kept_for_a_moment(dienste: Dienste):
    tafel(nach="Hamburg")
    vorher = len(dienste.anfragen)
    tafel(nach="Hamburg")
    assert len(dienste.anfragen) == vorher
    assert fahrplan.WEIT < 24 and netz.MAX_EINTRAEGE
