#!/usr/bin/env python3
"""Magenta live audio control panel. PipeWire audio stays on localhost."""
import argparse
import http.server
import json
import math
from pathlib import Path
import signal
import subprocess
import threading
import urllib.parse
from live_audio import Live

DIR = Path(__file__).resolve().parent
ROOT = DIR.parent
SLOTS = threading.BoundedSemaphore(12)
MUTATION = threading.Lock()
MEDIA = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.css": ("app.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "application/javascript; charset=utf-8"),
}
NAMES = ("piano", "organ", "guitar", "pads", "strings")

def params(query):
    values = urllib.parse.parse_qs(query, keep_blank_values=True, max_num_fields=16,
                                  errors="strict")
    defaults = dict(input="", output="", bass="0", drums="0", other="0", named="",
                    style="", seed="0", temperature="1", top_k="30", threads="4", device="0")
    if any(k not in defaults or len(v) != 1 for k, v in values.items()):
        raise ValueError("Unrecognized or duplicate rehearsal settings.")
    opts = defaults | {k: v[0] for k, v in values.items()}
    endpoints = (opts["input"], opts["output"])
    if any(not v.isascii() or not v.isdecimal() or len(v) > 20 for v in endpoints):
        raise ValueError("Select an audio input and output before starting.")
    if any(opts[k] not in ("0", "1") for k in ("bass", "drums", "other")):
        raise ValueError("Invalid instrument selection.")
    chosen = set(opts["named"].split(",")) if opts["named"] else set()
    if not chosen.issubset(NAMES):
        raise ValueError("Invalid instrument selection.")
    roles = [k for k in ("bass", "drums", "other")
             if opts[k] == "1" or (k == "other" and chosen)]
    if not roles:
        raise ValueError("Select at least one instrument.")
    style = opts["style"].strip()
    if len(style) > 240 or any(ord(c) < 32 or ord(c) == 127 for c in style):
        raise ValueError("Keep the style to 240 characters on one line.")
    parts = [k for k in ("bass", "drums") if opts[k] == "1"]
    parts += [k for k in NAMES if k in chosen]
    if opts["other"] == "1" and not chosen:
        parts.append("other")
    arranger = ROOT / "stage-core" / "target" / "release" / "magenta-arrangement"
    try:
        arrangement = subprocess.run([arranger, style, *parts], check=True, timeout=2,
                                     stdout=subprocess.PIPE, text=True)
        role, prompt = arrangement.stdout.strip().split("\n", 1)
    except (OSError, subprocess.SubprocessError) as error:
        raise RuntimeError("Could not start the Magenta arrangement core.") from error
    args = ["--role", role, "--prompt=" + prompt]
    for key, label, parse, low, high in (
        ("seed", "Seed", int, 0, 2**32 - 1), ("temperature", "Temperature", float, 0, 2),
        ("top_k", "Top-k", int, 0, 1024), ("threads", "Threads", int, 1, 32),
        ("device", "Vulkan device", int, 0, 16),
    ):
        try:
            value = parse(opts[key])
            if not math.isfinite(value) or not low <= value <= high:
                raise ValueError()
        except (ValueError, OverflowError) as error:
            raise ValueError(f"{label} must be between {low} and {high}.") from error
        args.extend(("--" + key.replace("_", "-"), str(value)))
    return *endpoints, args


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 8

    def process_request(self, request, address):
        if not SLOTS.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, address)
        except Exception:
            SLOTS.release()
            raise

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            SLOTS.release()


class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "MagentaRehearsal"
    sys_version = ""

    def setup(self):
        super().setup()
        self.connection.settimeout(12)

    def send(self, status, data, content_type="text/plain; charset=utf-8"):
        if isinstance(data, str):
            data = data.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; script-src 'self'; style-src 'self'; "
                         "media-src 'self' blob:; img-src 'self' data:; connect-src 'self'; "
                         "base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            pass

    def log_request(self, code="-", size="-"):
        print(f"{self.command} {self.path.split('?', 1)[0]} {code}", flush=True)

    def host_ok(self):
        if self.headers.get_all("Host") != [self.server.host]:
            self.send(403, "Open the exact loopback URL shown in the launcher.")
            return False
        return True

    def json(self, value):
        self.send(200, json.dumps(value), "application/json; charset=utf-8")

    def do_GET(self):
        if not self.host_ok():
            return
        if self.path == "/health":
            return self.send(200, "magenta-rehearsal-v1")
        if self.path in MEDIA:
            filename, content = MEDIA[self.path]
            return self.send(200, (DIR / "web" / filename).read_bytes(), content)
        try:
            if self.path == "/api/devices":
                return self.json(self.server.live.devices())
            if self.path == "/api/live/status":
                return self.json(self.server.live.status())
        except (OSError, RuntimeError, ValueError) as error:
            return self.send(503, str(error))
        self.send(404, "Not found.")

    def do_POST(self):
        if not self.host_ok():
            return
        if self.headers.get_all("Origin") != ["http://" + self.server.host]:
            return self.send(403, "Start from the app on this computer.")
        if self.headers.get_all("Content-Type") != ["application/octet-stream"] or \
                self.headers.get_all("Transfer-Encoding") or \
                self.headers.get_all("Content-Length", ["0"]) != ["0"]:
            return self.send(415, "Invalid control request.")
        path, _, query = self.path.partition("?")
        if len(query) > 2048:
            return self.send(400, "Invalid control request.")
        live = self.server.live
        try:
            if path == "/api/live/start":
                with MUTATION:
                    live.start(*params(query))
            elif path == "/api/live/stop" and not query:
                live.stop()
            elif path == "/api/live/mute" and query in ("muted=0", "muted=1"):
                live.mute(query.endswith("1"))
            elif path == "/api/live/level" and query.startswith("level="):
                level = float(query[6:])
                if not math.isfinite(level) or not 0 <= level <= 1:
                    raise ValueError("Return level must be between 0 and 1.")
                live.level(level)
            else:
                return self.send(404, "Unknown control.")
        except ValueError as error:
            return self.send(400, str(error))
        except (RuntimeError, OSError) as error:
            return self.send(409, str(error))
        self.json(live.status())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default=4188, type=int)
    args = parser.parse_args()
    def terminate(_sig, _frame):
        raise SystemExit(0)
    signal.signal(signal.SIGTERM, terminate)
    with Server(("127.0.0.1", args.port), Handler) as server:
        server.host = f"127.0.0.1:{server.server_port}"
        server.live = Live(ROOT)
        print("Magenta Live at http://" + server.host, flush=True)
        try:
            server.serve_forever()
        finally:
            server.live.stop()


if __name__ == "__main__":
    main()
