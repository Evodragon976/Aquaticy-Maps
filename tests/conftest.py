"""Kein Test braucht Netz: Die Dienste antworten aus ``nachbau.py``, die Uhr steht auf 1.1.2027, 8:10 Uhr."""

from __future__ import annotations

import io
import json
import threading
from collections.abc import Iterator
from typing import Any

import pytest

from maps import app as maps_app
from maps import fahrplan, netz, verbindung
from tests.nachbau import JETZT, Dienste


@pytest.fixture(autouse=True)
def dienste(monkeypatch: pytest.MonkeyPatch) -> Dienste:
    nachbau = Dienste()
    monkeypatch.setattr(netz, "_laden", nachbau)
    for modul in (fahrplan, verbindung, maps_app):
        monkeypatch.setattr(modul, "jetzt", lambda: JETZT)
    netz.leeren()
    maps_app._zaehler.clear()
    return nachbau


class Antwort:
    def __init__(self, status: int, kopf: dict[str, str], roh: bytes) -> None:
        self.status, self.kopf, self.roh = status, kopf, roh

    def json(self) -> Any:
        return json.loads(self.roh)


def rufen(pfad: str, felder: Any = None, methode: str | None = None, frage: str = "", **kopf: str) -> Antwort:
    roh = b"" if felder is None else felder if isinstance(felder, bytes) else json.dumps(felder).encode()
    env = {"REQUEST_METHOD": methode or ("GET" if felder is None else "POST"), "PATH_INFO": pfad, "QUERY_STRING": frage,
           "CONTENT_LENGTH": str(len(roh)), "wsgi.input": io.BytesIO(roh), "REMOTE_ADDR": "192.0.2.1"}
    env |= {"HTTP_" + k.upper(): w for k, w in kopf.items()}
    stand: list[Any] = []
    inhalt = b"".join(maps_app.app(env, lambda s, k: stand.extend([int(s[:3]), dict(k)])))
    return Antwort(stand[0], stand[1], inhalt)


@pytest.fixture
def seite() -> Iterator[str]:
    from wsgiref.simple_server import make_server

    from tools.start import Leise, Server

    with make_server("127.0.0.1", 0, maps_app.app, Server, Leise) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        yield f"http://localhost:{server.server_port}"
        server.shutdown()
