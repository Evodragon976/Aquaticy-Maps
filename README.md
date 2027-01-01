# Aquaticy Maps 1.0.1

Karte, Wege, Navigation, Bahn und Bus. Ohne Konto, ohne Werbung, ohne API-Schlüssel. Läuft im Browser auf
Handy, Tablet und Rechner und lässt sich wie eine App installieren.

## Was es kann

- **Suchen:** Orte, Adressen und Bahnhöfe. Dazu Cafés, Tankstellen, Ladesäulen, Apotheken und mehr in der Nähe,
  mit Öffnungszeiten.
- **Wege:** Auto, Rad und zu Fuß, mit anderen Wegen zur Auswahl und bis zu 4 Zwischenzielen. Auf Wunsch ohne
  Autobahn, Maut oder Fähre.
- **Sperrungen und Baustellen:** Ist eine Autobahn auf deinem Weg gesperrt, rechnet Maps einen Weg darum herum.
- **Navigation:** folgt deinem Standort, sagt an und rechnet neu, wenn du abbiegst.
- **Bahn und Bus:** Abfahrten mit Gleis, Verspätung und Ausfall, für deutsche Züge direkt von der Deutschen Bahn.
  Verbindungen von Tür zu Tür in vielen Ländern Europas.
- **Ohne Netz:** Gesehene und gespeicherte Ausschnitte der Karte bleiben auf dem Gerät.
- **Deutsch und Englisch, hell und schwarz.**

## Was es nicht kann

- **Kein Live-Verkehr:** Staus kennt Maps nicht, nur gemeldete Sperrungen und Baustellen der Autobahnen und
  Baustellen aus OpenStreetMap.
- **Wege und Abfahrten brauchen Netz.** Ohne Netz siehst du nur die Karte.
- **Keine Garantie:** Die Daten kommen von freien Diensten. Fällt einer aus, sagt Maps das. Achte immer auf die
  Schilder vor Ort.
- Busse und Bahnen außerhalb der Deutschen Bahn zeigt Maps nach Plan. Echtzeit gibt es dort, wo ein
  Unternehmen sie frei veröffentlicht.

## Datenschutz

Maps hat keine Konten, keine Cookies und keine Zähler. Gemerkte Orte liegen nur auf deinem Gerät. Was du suchst,
schickt die Seite nie in einer Adresse mit, und der Server speichert es nicht. Er fragt damit diese Dienste, ohne
deinen Namen und ohne deine Adresse im Internet:

| Dienst | Wofür |
|---|---|
| [OpenStreetMap](https://www.openstreetmap.org/copyright) (ODbL) | alle Kartendaten |
| [Photon](https://photon.komoot.io) | Suche |
| [Valhalla und OSRM](https://www.fossgis.de) (FOSSGIS e. V.) | Wege |
| Deutsche Bahn | Abfahrten, Verspätungen, Gleise |
| [Transitous](https://transitous.org/sources/) | Bahn und Bus in Europa |
| Autobahn GmbH | Sperrungen und Baustellen |
| [Overpass](https://overpass-api.de) | Orte in der Nähe, Baustellen |

Die Kartenbilder lädt dein Browser direkt von [OpenFreeMap](https://openfreemap.org). OpenFreeMap sieht dabei
deine Adresse im Internet.

Diese Dienste sind für alle da, mehrere betreiben Freiwillige. Maps merkt sich Antworten kurz, begrenzt Anfragen
und ist für den persönlichen Gebrauch gedacht. Wer viele Menschen versorgen will, betreibt die Dienste selbst.

## Selbst betreiben

```bash
python -m pip install -c constraints.txt .
python tools/start.py            # http://localhost:8790
```

Bei Vercel: Repository verbinden, fertig. Es braucht keine Umgebungsvariablen.

## Für andere Programme

Alle Wege unter `/api/` nehmen JSON per `POST` (oder Felder per `GET`) und antworten mit JSON. Ein Ort ist ein
Text wie `"Berlin Hbf"` oder `{"lat": 52.5, "lon": 13.4, "name": "…"}`.

| Weg | Felder |
|---|---|
| `/api/weg` | `von`, `nach`, `ueber`, `art` (`auto`, `rad`, `fuss`), `vermeiden`, `schritte` |
| `/api/abfahrten` | `ort`, `nach`, `zeit`, `ankunft`, `zahl` |
| `/api/verbindungen` | `von`, `nach`, `zeit`, `ankunft` |
| `/api/suche`, `/api/ort`, `/api/umgebung` | `q` · `lat`, `lon` · `gruppe`, `lat`, `lon` |

Eine Karte zum Einbetten: `/karte#von=Berlin&nach=München&art=fuss`. Sie fragt nie nach dem Standort.

## Lizenz

MIT. Mitgeliefert: [MapLibre GL JS](https://maplibre.org) (BSD-3, `maps/web/maplibre/LICENSE.txt`) und eine
Liste deutscher Bahnhöfe aus [db-hafas-stations](https://github.com/derhuerst/db-hafas-stations) (ISC; Daten: DB
InfraGO, CC BY 4.0, und OpenStreetMap, ODbL).
