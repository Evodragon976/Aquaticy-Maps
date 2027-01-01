"""Fragt die echten Dienste: ``python tools/quellen.py``. Braucht Netz und laeuft nie in den Tests.

Zeigt, ob jede Quelle noch so antwortet, wie Aquaticy Maps es erwartet. Rueckgabe: Zahl der Fehler.
"""

from __future__ import annotations

import io
import json
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from maps.app import app

FRAGEN: list[tuple[str, dict[str, Any], str]] = [
    ("abfahrten", {"ort": "Berlin Hbf", "nach": "Hamburg", "zahl": 3}, "zuege"),
    ("abfahrten", {"ort": "Uelzen", "zahl": 3}, "zuege"),
    ("abfahrten", {"ort": "Wien Stephansplatz", "zahl": 3}, "zuege"),
    ("weg", {"von": "Berlin", "nach": "München", "art": "fuss", "schritte": False}, "wege"),
    ("weg", {"von": "Berlin", "nach": "München", "art": "auto"}, "wege"),
    ("weg", {"von": "Brandenburger Tor", "nach": "Alexanderplatz Berlin", "art": "fuss"}, "wege"),
    ("weg", {"von": "Berlin", "nach": "München", "art": "rad", "schritte": False}, "wege"),
    ("verbindungen", {"von": "Uelzen", "nach": "Garmisch-Partenkirchen", "zahl": 3}, "reisen"),
    ("suche", {"q": "Marienplatz Mün"}, "orte"),
    ("ort", {"lat": 52.5163, "lon": 13.3777}, "ort"),
    ("ort", {"osm": "N2459919675"}, "angaben"),
    ("umgebung", {"gruppe": "cafe", "lat": 52.5251, "lon": 13.3694}, "orte"),
]


def fragen(pfad: str, felder: dict[str, Any]) -> Any:
    roh = json.dumps(felder).encode()
    stand = [0]

    def start(status: str, _kopf: Any) -> None:
        stand[0] = int(status[:3])
    env = {"REQUEST_METHOD": "POST", "PATH_INFO": f"/api/{pfad}", "CONTENT_LENGTH": str(len(roh)),
           "wsgi.input": io.BytesIO(roh), "REMOTE_ADDR": "probe"}
    return json.loads(b"".join(app(env, start))) | {"_stand": stand[0]}


def kurz(pfad: str, d: Any) -> str:
    if pfad == "weg":
        return " | ".join(f"{w['dauer'] / 3600:.1f} h, {w['meter'] / 1000:.0f} km, über {w['ueber']}, "
                          f"{len(w['schritte'])} Schritte, {len(w['linie'])} Zeichen, "
                          f"{[s['titel'][:40] for s in w['sperrungen']][:4]}" for w in d["wege"]) \
            + f" {d['quellen']} {d['hinweise']}"
    if pfad == "abfahrten":
        return f"{d['bahnhof']['name']} ({d['quelle']}): " + " | ".join(
            f"{z['plan'][11:16]} {z['zug']} → {z.get('ziel')} Gl. {z['gleis']} {z['verspaetung']} "
            f"{(z.get('ankunft') or {}).get('zeit', '')[11:16]}" for z in d["zuege"]) + str(
            [r["ab"] for r in d.get("verbindungen", {}).get("reisen", [])])
    if pfad == "verbindungen":
        return " | ".join(f"{r['ab'][11:16]}–{r['an'][11:16]} " + ", ".join(
            f"{t.get('zug', 'zu Fuß')}[{t['von']['gleis']}{'*' if t.get('echtzeit') else ''}]"
            for t in r["teile"]) for r in d["reisen"]) + f" {d['quellen']}"
    return json.dumps(d, ensure_ascii=False)[:420]


def main() -> int:
    fehler = 0
    for pfad, felder, muss in FRAGEN:
        seit = time.monotonic()
        d = fragen(pfad, felder)
        gut = d["_stand"] == 200 and bool(d.get(muss))
        fehler += not gut
        print(f"{'ok    ' if gut else 'FEHLER'} {pfad} {felder} {time.monotonic() - seit:.1f} s")
        print("   ", kurz(pfad, d) if gut else json.dumps(d, ensure_ascii=False)[:300], flush=True)
    return fehler


if __name__ == "__main__":
    sys.exit(main())
