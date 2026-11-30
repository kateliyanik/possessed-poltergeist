"""Poltergeist backend: a small local web service run by Kiro Crew.

It stores settings and reports, runs hauntings (on demand and once a night), and serves the
dashboard page. Standard library only. Listens on 127.0.0.1; Kiro Crew's reverse proxy puts it
behind the dashboard's own sign-in.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from haunt import compare_reports, haunt  # noqa: E402
from store import Store, clean_config, schedule_due  # noqa: E402

PORT = int(os.environ.get("PORT", 9100))
APP_NAME = os.environ.get("KIROCREW_APP_NAME", "poltergeist")
# Kiro Crew's reverse proxy forwards /apps/<name>/api/<path> from the dashboard page to /api/<path> here.
BASE = "/api"
MAX_BODY = 4096

store = Store()
run_lock = threading.Lock()
state = {"running": False, "since": None, "lastError": ""}


def run_haunting(trigger: str) -> dict | None:
    """Runs one haunting and saves the report. Returns None if one is already running."""
    if not run_lock.acquire(blocking=False):
        return None
    try:
        cfg = store.config()
        if not cfg["target"]:
            state["lastError"] = "No target set. Open the Poltergeist page and enter the server address."
            return None
        state.update(running=True, since=time.time(), lastError="")
        previous = store.latest()
        report = asyncio.run(haunt(cfg["target"], phones=cfg["phones"], seconds=cfg["seconds"]))
        report["trigger"] = trigger
        report["notes"] = compare_reports(previous, report)
        store.add_report(report)
        return report
    except Exception as err:  # noqa: BLE001 - a failed run must not kill the service
        state["lastError"] = f"The haunting could not run: {err}"
        return None
    finally:
        state["running"] = False
        run_lock.release()


def scheduler() -> None:
    """Runs the daily haunting: from the configured hour, once a day, with a catch-up if the computer was off.

    A failed run is retried at most once an hour, so a down server is not hammered.
    """
    last_attempt = -3600.0
    while True:
        time.sleep(30)
        try:
            if time.monotonic() - last_attempt >= 3600 and schedule_due(datetime.now().astimezone(), store.config(), store.latest()) and not state["running"]:
                last_attempt = time.monotonic()
                run_haunting("schedule")
        except Exception as err:  # noqa: BLE001
            state["lastError"] = f"Scheduler: {err}"


class Handler(BaseHTTPRequestHandler):
    def _json(self, code: int, data) -> None:
        body = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _body(self) -> dict | None:
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return None
        if n <= 0 or n > MAX_BODY:
            return None
        try:
            data = json.loads(self.rfile.read(n))
        except ValueError:
            return None
        return data if isinstance(data, dict) else None

    def do_GET(self):  # noqa: N802 - http.server API
        u = urlparse(self.path)
        if u.path == "/health":
            return self._json(200, {"status": "ok", "app": APP_NAME})
        if u.path == f"{BASE}/status":
            return self._json(200, {"app": APP_NAME, "running": state["running"], "since": state["since"], "lastError": state["lastError"]})
        if u.path == f"{BASE}/config":
            return self._json(200, store.config())
        if u.path == f"{BASE}/latest":
            return self._json(200, {"report": store.latest()})
        if u.path == f"{BASE}/reports":
            try:
                limit = int(parse_qs(u.query).get("limit", ["30"])[0])
            except ValueError:
                limit = 30
            return self._json(200, {"reports": store.reports(limit)})
        return self._json(404, {"error": "not found"})

    def do_PUT(self):  # noqa: N802
        if urlparse(self.path).path != f"{BASE}/config":
            return self._json(404, {"error": "not found"})
        raw = self._body()
        if raw is None:
            return self._json(400, {"error": "send a JSON object of at most 4 KB"})
        cfg, why = clean_config(raw, store.config())
        if cfg is None:
            return self._json(400, {"error": why})
        store.save_config(cfg)
        return self._json(200, cfg)

    def do_POST(self):  # noqa: N802
        if urlparse(self.path).path != f"{BASE}/haunt":
            return self._json(404, {"error": "not found"})
        if state["running"]:
            return self._json(409, {"error": "a haunting is already running"})
        if not store.config()["target"]:
            return self._json(400, {"error": "set a target address first"})
        threading.Thread(target=run_haunting, args=("manual",), daemon=True).start()
        return self._json(202, {"started": True})

    def log_message(self, *args):  # keep the gateway log quiet
        pass


class Server(ThreadingHTTPServer):
    allow_reuse_address = not sys.platform.startswith("win")
    daemon_threads = True


if __name__ == "__main__":
    threading.Thread(target=scheduler, daemon=True).start()
    print(f"{APP_NAME} backend on port {PORT}")
    Server(("127.0.0.1", PORT), Handler).serve_forever()
