"""Baut ``maps/daten/bahnhoefe.tsv`` aus dem npm-Paket ``db-hafas-stations``.

Aufruf: ``python tools/bahnhoefe.py <entpackter Ordner des Pakets>``. Die Daten stammen von DB InfraGO
(CC BY 4.0) und OpenStreetMap (ODbL). Behalten werden nur deutsche Bahnhoefe, an denen Zuege halten:
Nummer, Name, Breite, Laenge, Gewicht (wie viel dort faehrt).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ZIEL = Path(__file__).resolve().parents[1] / "maps" / "daten" / "bahnhoefe.tsv"
ZUEGE = ("nationalExpress", "national", "regionalExpress", "regional", "suburban")


def main() -> int:
    zeilen = []
    with (Path(sys.argv[1]) / "full.ndjson").open(encoding="utf-8") as quelle:
        for roh in quelle:
            s = json.loads(roh)
            nummer = str(s.get("id", ""))
            if len(nummer) != 7 or not nummer.startswith("80") or not s.get("location"):
                continue
            if not any((s.get("products") or {}).get(z) for z in ZUEGE):
                continue
            ort = s["location"]
            if ort.get("latitude") is None or ort.get("longitude") is None:
                continue
            name = " ".join(str(s["name"]).split())
            zeilen.append((nummer, name, round(ort["latitude"], 5), round(ort["longitude"], 5),
                           round(float(s.get("weight") or 0))))
    zeilen.sort()
    ZIEL.parent.mkdir(exist_ok=True)
    ZIEL.write_text("".join("\t".join(map(str, z)) + "\n" for z in zeilen), encoding="utf-8")
    print(len(zeilen), "Bahnhoefe,", ZIEL.stat().st_size, "Byte")
    return 0


if __name__ == "__main__":
    sys.exit(main())
