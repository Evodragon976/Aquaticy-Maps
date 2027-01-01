"""Bildschirmfotos der echten Website: ``python tools/bilder.py ORDNER [ADRESSE]``. Braucht Netz und Playwright."""

from __future__ import annotations

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ANSICHTEN = {
    "start": "#karte=12.5/52.517/13.39",
    "auto": "#von=Berlin&nach=München&art=auto",
    "fuss": "#von=Brandenburger Tor&nach=Alexanderplatz&art=fuss",
    "bahn": "#von=Brandenburger Tor&nach=Hamburg&art=bahn",
    "abfahrten": "#abfahrten=Berlin Hbf&nach=Hamburg",
    "einbettung": "karte#von=Berlin&nach=München&art=fuss",
}


def main() -> int:
    ordner = Path(sys.argv[1])
    adresse = sys.argv[2] if len(sys.argv) > 2 else "https://aquaticy-maps.vercel.app/"
    ordner.mkdir(parents=True, exist_ok=True)
    fehler: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
        for geraet, breite, hoehe, farbe in (("hell", 1200, 760, "light"), ("handy", 390, 780, "dark")):
            kontext = browser.new_context(viewport={"width": breite, "height": hoehe}, locale="de-DE",
                                          timezone_id="Europe/Berlin", bypass_csp=True, color_scheme=farbe)  # type: ignore[arg-type]
            for name, hash_ in ANSICHTEN.items():
                seite = kontext.new_page()
                seite.on("pageerror", lambda e, n=name: fehler.append(f"{n}: {e}"))
                seite.goto(adresse + hash_)
                seite.wait_for_function("!window.aquaticyMaps || aquaticyMaps.karte.loaded()", timeout=90_000)
                seite.wait_for_timeout(9000)
                seite.screenshot(path=ordner / f"{name}-{geraet}.jpg", type="jpeg", quality=80)
                seite.close()
        browser.close()
    print("\n".join(fehler) or "keine Fehler")
    return len(fehler)


if __name__ == "__main__":
    sys.exit(main())
