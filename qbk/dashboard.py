"""QBK browser dashboard for historical paper replay; no live execution."""
from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from decimal import Decimal, localcontext
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from qbk_paper import FIXTURE, Settings, load_ticks, number, replay

WEB = Path(__file__).resolve().parent / "web"
FIELDS = {
    "capital": ("1", "1000000"), "sol_usd": ("0.01", "100000"),
    "order_usd": ("0.01", "50000"), "fee_rate": ("0", "0.2"),
    "slippage_rate": ("0", "0.5"), "network_usd": ("0", "100"),
    "stop_loss": ("0.001", "0.99"), "take_profit": ("0.001", "10"),
}


def simulate(data):
    # Decimal contexts are thread-local; HTTP requests must match the CLI.
    with localcontext() as context:
        context.prec = 40
        if not isinstance(data, dict) or set(data) - (set(FIELDS) | {"max_hold_seconds"}):
            raise ValueError("Unknown or invalid settings")
        values = asdict(Settings())
        for key, (low, high) in FIELDS.items():
            if key in data:
                v = number(data[key])
                if not Decimal(low) <= v <= Decimal(high):
                    raise ValueError(f"{key}: must be between {low} and {high}")
                values[key] = v
        if "max_hold_seconds" in data:
            v = number(data["max_hold_seconds"])
            if not 1 <= v <= 86400 or v != v.to_integral_value():
                raise ValueError("Hold time must be a whole number of seconds (1-86400)")
            values["max_hold_seconds"] = int(v)
        # Canonicalize equivalent input spellings (0.10 vs 0.1).
        for key in FIELDS:
            values[key] = Decimal(format(values[key].normalize(), 'f'))
        mint, ticks = load_ticks(FIXTURE)
        return replay(mint, ticks, Settings(**values))


class Handler(BaseHTTPRequestHandler):
    def send_data(self, status, content_type, body):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; script-src 'self'; style-src 'self'; "
                         "connect-src 'self'; img-src 'self' data:; base-uri 'none'; "
                         "form-action 'self'; frame-ancestors 'self'")
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, status, data):
        self.send_data(status, "application/json; charset=utf-8",
                       json.dumps(data, default=str, allow_nan=False).encode("utf-8"))

    def do_GET(self):
        path = urlsplit(self.path).path
        assets = {"/": ("index.html", "text/html; charset=utf-8"),
                  "/app.js": ("app.js", "text/javascript; charset=utf-8"),
                  "/experience.js": ("experience.js", "text/javascript; charset=utf-8"),
                  "/performance.js": ("performance.js", "text/javascript; charset=utf-8"),
                  "/style.css": ("style.css", "text/css; charset=utf-8")}
        if path in assets:
            file, mime = assets[path]
            self.send_data(200, mime, (WEB / file).read_bytes())
        elif path == "/api/replay":
            self.send_json(200, simulate({}))
        elif path == "/api/health":
            self.send_json(200, {"status": "ok", "mode": "PAPER_REPLAY", "live_execution": False})
        else:
            self.send_json(404, {"error": "Not found"})

    def do_POST(self):
        if urlsplit(self.path).path != "/api/replay":
            self.send_json(404, {"error": "Not found"})
            return
        if self.headers.get("Sec-Fetch-Site") == "cross-site":
            self.close_connection = True
            self.send_json(403, {"error": "Cross-site request rejected"})
            return
        if self.headers.get_content_type() != "application/json":
            self.close_connection = True
            self.send_json(415, {"error": "Expected application/json"})
            return
        try:
            size = int(self.headers.get("Content-Length", "-1"))
            if not 0 < size <= 4096:
                self.close_connection = True
                self.send_json(413, {"error": "Invalid request size"})
                return
            self.send_json(200, simulate(json.loads(self.rfile.read(size))))
        except (ValueError, TypeError, KeyError, ArithmeticError) as exc:
            self.send_json(400, {"error": str(exc)})


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--port", type=int, default=8000)
    a = p.parse_args()
    if not 1024 <= a.port <= 65535:
        p.error("Port must be 1024-65535")
    with ThreadingHTTPServer(("127.0.0.1", a.port), Handler) as server:
        print(f"QBK PAPER DASHBOARD: http://127.0.0.1:{a.port}", flush=True)
        print("Historical replay only. Keep Codespaces port PRIVATE. Ctrl+C to stop.", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
