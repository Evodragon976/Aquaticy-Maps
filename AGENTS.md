# Hinweise für KI-Agenten

## Prüfen

```bash
python -m pip install -c constraints.txt -e ".[dev]" && python -m playwright install chromium
python tools/pruefung.py     # ruff, mypy, bandit, pytest, JavaScript. Rückgabe: Zahl der Fehler
python tools/quellen.py      # fragt die echten Dienste (braucht Netz, läuft nie in den Tests)
```

Vor jedem Commit muss `tools/pruefung.py` mit 0 enden. Kein Test braucht Netz: `tests/nachbau.py` antwortet wie die
echten Dienste. Ändert ein Dienst seine Form, zuerst `tools/quellen.py`, dann den Nachbau anpassen.

## Aufbau

- `maps/app.py` Seite und API (WSGI). `netz.py` der einzige Weg ins Netz, `gemeinsam.py` Fehler und Zeit.
- `orte.py` Suche (Photon) und Bahnhöfe (`daten/bahnhoefe.tsv`, neu bauen mit `tools/bahnhoefe.py`).
- `wege.py` Valhalla, für weite Wege OSRM; `anweisung.py` Sätze zu OSRM; `linie.py` Linien; `sperrungen.py`.
- `fahrplan.py` Abfahrten der Deutschen Bahn (IRIS), `verbindung.py` Transitous, `umgebung.py` Orte in der Nähe.
- `web/`: `app.js` Oberfläche, `bild.js` Karte, `fuehren.js` Navigation, `karte.js` Einbettung, `sw.js` ohne Netz.

## Regeln

- **Nichts speichern, nichts verraten.** Keine Konten, keine Zähler. Orte nie in ein Protokoll und nie in eine
  Adresse, die ein Server sieht: Die Seite schickt sie per POST, Links tragen sie hinter dem `#`.
- **Nur feste Ziele:** Neue Dienste nur in `netz.ERLAUBT`. Eine Adresse kommt nie aus einer Anfrage, Umleitungen
  werden nicht befolgt. Der User-Agent nennt die Website, nie eine Person.
- **Keine Anmeldung, kein Schlüssel.** Dienste schonen: Antworten kurz merken, Overpass nur für kurze Wege, Photon
  statt Nominatim für Vorschläge (Nominatim verbietet sie).
- **Ehrlich bleiben:** Kein Plan heißt nicht „kein Zug“. Ohne Echtzeit steht „nach Plan“ da. Live-Verkehr gibt es nicht.
- **Beigaben dürfen ausfallen:** Ohne Autobahn oder Overpass kommt der Weg trotzdem (`netz.versuchen`).
- **Nur `/karte` ist einbettbar** und kennt nie den Standort. Alles andere steht nie in einer fremden Seite.
- **Oberfläche:** nur `textContent`, kein Inline-Code und -Stil (CSP). Texte mit `t("deutsch", "english")`, einfache
  Sprache mit „du“. Ansagen nur mit Stimmen auf dem Gerät. Farbe: das Aquaticy-Blau `#374760` mit `#a4c6e8`.
- Felder in Antworten nicht streichen: Aquaticy-Ai liest sie (`aquaticy/maps.py` dort).
- Zeilen höchstens 120 Zeichen, sichtbare Texte mit Umlauten, Kommentare und Namen mit ae/oe/ue.
- Neue Fassung: `maps/__init__.py`, `pyproject.toml`, README-Titel, CHANGELOG (`tests/test_version.py`).
