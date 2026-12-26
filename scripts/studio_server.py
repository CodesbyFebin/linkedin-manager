#!/usr/bin/env python3
"""Serve the Studio PWA on localhost, exporting fresh data on start.

Usage:
  python3 scripts/studio_server.py [--port 8787] [--host 127.0.0.1] [--no-export]

A service worker (offline shell) needs http://localhost or https, so the
Studio is served from here rather than opened as a file:// URL. The server is
read-only: it serves the static files in studio/ and nothing else.
"""
from __future__ import annotations

import argparse
import json
import sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STUDIO = ROOT / "studio"
sys.path.insert(0, str(ROOT))


class StudioHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):  # keep the console quiet
        return

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        super().end_headers()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Serve the Studio PWA on localhost")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument("--no-export", action="store_true", help="do not refresh data.json on start")
    args = parser.parse_args(argv)

    if not args.no_export:
        from scripts.export_studio import main as export_main  # noqa: PLC0415

        export_main(["--out", str(STUDIO / "data.json")])

    handler = partial(StudioHandler, directory=str(STUDIO))
    server = ThreadingHTTPServer((args.host, args.port), handler)
    print(f"Studio: http://{args.host}:{args.port}/  (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
