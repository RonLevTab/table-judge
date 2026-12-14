"""Receives video frames from the local page and writes them to one folder. Loopback only."""

import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

OUT = Path(sys.argv[1]).resolve()
OUT.mkdir(parents=True, exist_ok=True)


class Frames(BaseHTTPRequestHandler):
    def _done(self, code):
        self.send_response(code)
        self.send_header("Access-Control-Allow-Origin", "http://127.0.0.1:8765")
        self.send_header("Access-Control-Allow-Methods", "POST")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_OPTIONS(self):
        self._done(204)

    def do_POST(self):
        name = self.path.lstrip("/")
        if not re.fullmatch(r"f\d{4}\.png", name):
            return self._done(404)
        (OUT / name).write_bytes(self.rfile.read(int(self.headers["Content-Length"])))
        self._done(204)

    def log_message(self, *args):
        pass


ThreadingHTTPServer(("127.0.0.1", 8766), Frames).serve_forever()
