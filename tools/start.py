"""Startet Aquaticy Maps am eigenen Rechner: ``python tools/start.py [Port]``."""

from __future__ import annotations

import sys
from pathlib import Path
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class Server(ThreadingMixIn, WSGIServer):
    daemon_threads = True


class Leise(WSGIRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        return


def main() -> None:
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8790
    from maps.app import app

    with make_server("127.0.0.1", port, app, Server, Leise) as server:
        print(f"Aquaticy Maps: http://localhost:{port}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
