"""Poltergeist: haunts a PossessionKit server with simulated phones and reports what it finds.

Standard library only. Run it directly:

    python3 backend/haunt.py --url https://example.cloudfront.net --phones 50

or import ``haunt()`` (the Kiro Crew backend does). It never needs a browser: it speaks
the PossessionKit WebSocket protocol itself, as one screen and N phones.

What it checks (each is a named check in the report):
  health        GET /healthz answers ok
  join link     the screen's join link uses the address under test (https stays https)
  joins         every phone joins, and the screen is told about each one
  relay         phone input reaches the screen, with latency and loss measured
  flood         one phone sending 300 messages a second is rate limited, and the
                other phones keep their latency (one phone cannot drown the room)
  reconnect     a phone that reconnects replaces its old connection (higher epoch)
  hostile       malformed, oversized and unknown messages get errors, not a crash
  cleanup       after everyone leaves, the server is healthy and holds no stray phones
"""
from __future__ import annotations

import asyncio
import base64
import json
import math
import os
import re
import ssl
import struct
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from urllib.parse import urlparse

REPORT_VERSION = 1
DEFAULTS = {
    "phones": 50,
    "seconds": 8,
    "hz": 10,
    "flood_rate": 300,
    "flood_seconds": 3,
    # A check on latency fails above this. Generous: a probe far from the server sees a long round trip.
    "max_p95_ms": 800,
    "max_loss_pct": 1.0,
}
MAX_PHONES = 200
LIMITS = {"maxMessageBytes": 2048}  # mirrors kit/shared/protocol.js; the server enforces it


# ---------------------------------------------------------------------------
# A small WebSocket client (RFC 6455): text frames, ping/pong, close.
# ---------------------------------------------------------------------------
class WebSocketClosed(Exception):
    pass


def encode_frame(opcode: int, payload: bytes, mask_key: bytes | None = None) -> bytes:
    """One masked client frame (clients must mask)."""
    mask_key = mask_key if mask_key is not None else os.urandom(4)
    head = bytearray([0x80 | opcode])
    n = len(payload)
    if n < 126:
        head.append(0x80 | n)
    elif n < 65536:
        head.append(0x80 | 126)
        head += struct.pack("!H", n)
    else:
        head.append(0x80 | 127)
        head += struct.pack("!Q", n)
    head += mask_key
    masked = bytes(b ^ mask_key[i % 4] for i, b in enumerate(payload))
    return bytes(head) + masked


async def read_frame(reader: asyncio.StreamReader) -> tuple[int, bytes, bool]:
    """Reads one frame from the server. Returns (opcode, payload, fin)."""
    b1, b2 = await reader.readexactly(2)
    fin = bool(b1 & 0x80)
    opcode = b1 & 0x0F
    length = b2 & 0x7F
    if length == 126:
        (length,) = struct.unpack("!H", await reader.readexactly(2))
    elif length == 127:
        (length,) = struct.unpack("!Q", await reader.readexactly(8))
    if b2 & 0x80:  # servers must not mask, but tolerate it
        key = await reader.readexactly(4)
        data = await reader.readexactly(length)
        data = bytes(b ^ key[i % 4] for i, b in enumerate(data))
    else:
        data = await reader.readexactly(length)
    return opcode, data, fin


class WebSocket:
    def __init__(self, reader, writer):
        self.reader = reader
        self.writer = writer
        self.closed = False
        self.close_code: int | None = None

    @classmethod
    async def connect(cls, url: str, timeout: float = 10.0) -> "WebSocket":
        u = urlparse(url)
        secure = u.scheme in ("wss", "https")
        port = u.port or (443 if secure else 80)
        ctx = ssl.create_default_context() if secure else None
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(u.hostname, port, ssl=ctx, server_hostname=u.hostname if secure else None), timeout
        )
        key = base64.b64encode(os.urandom(16)).decode()
        host = u.netloc
        path = (u.path or "/") + (f"?{u.query}" if u.query else "")
        writer.write(
            (
                f"GET {path} HTTP/1.1\r\nHost: {host}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\nUser-Agent: poltergeist\r\n\r\n"
            ).encode()
        )
        await writer.drain()
        head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout)
        status = head.split(b"\r\n", 1)[0]
        if b" 101 " not in status + b" ":
            writer.close()
            raise ConnectionError(f"WebSocket upgrade refused: {status.decode(errors='replace')}")
        return cls(reader, writer)

    async def send(self, text: str) -> None:
        self.writer.write(encode_frame(0x1, text.encode()))
        await self.writer.drain()

    async def send_binary(self, data: bytes) -> None:
        self.writer.write(encode_frame(0x2, data))
        await self.writer.drain()

    async def recv(self) -> str:
        """Next text message. Answers pings. Raises WebSocketClosed when the socket ends."""
        chunks: list[bytes] = []
        while True:
            try:
                opcode, data, fin = await read_frame(self.reader)
            except (asyncio.IncompleteReadError, ConnectionError, ssl.SSLError, OSError):
                self.closed = True
                raise WebSocketClosed()
            if opcode == 0x8:
                self.closed = True
                self.close_code = struct.unpack("!H", data[:2])[0] if len(data) >= 2 else None
                raise WebSocketClosed()
            if opcode == 0x9:
                self.writer.write(encode_frame(0xA, data))
                await self.writer.drain()
                continue
            if opcode in (0x1, 0x2, 0x0):
                chunks.append(data)
                if fin:
                    return b"".join(chunks).decode("utf-8", errors="replace")

    async def close(self) -> None:
        if not self.closed:
            self.closed = True
            try:
                self.writer.write(encode_frame(0x8, struct.pack("!H", 1000)))
                await self.writer.drain()
            except (ConnectionError, OSError, ssl.SSLError):
                pass
        try:
            self.writer.close()
        except Exception:  # noqa: BLE001 - closing is best effort
            pass


# ---------------------------------------------------------------------------
# Pure helpers (tested without a network)
# ---------------------------------------------------------------------------
def percentile(values: list[float], p: float) -> float | None:
    """Nearest-rank percentile; None for an empty list."""
    if not values:
        return None
    s = sorted(values)
    k = max(0, min(len(s) - 1, int(round(p / 100 * len(s) + 0.5)) - 1))
    return s[k]


def summarize(values: list[float]) -> dict:
    def r(v):
        return None if v is None else round(v, 1)

    return {
        "count": len(values),
        "p50": r(percentile(values, 50)),
        "p95": r(percentile(values, 95)),
        "p99": r(percentile(values, 99)),
        "max": r(max(values)) if values else None,
    }


def base_urls(target: str) -> tuple[str, str]:
    """From 'https://host/' or 'host:8787' returns (http base, ws url)."""
    t = target.strip()
    if "://" not in t:
        t = "http://" + t
    u = urlparse(t)
    if u.scheme not in ("http", "https", "ws", "wss") or not u.hostname:
        raise ValueError("target must be an http(s) address")
    # Only a plain host name or address with an optional port: no login, no odd characters.
    if not re.fullmatch(r"[A-Za-z0-9.-]{1,253}(:\d{1,5})?", u.netloc):
        raise ValueError("target must be a host name with an optional port")
    secure = u.scheme in ("https", "wss")
    netloc = u.netloc
    return f"{'https' if secure else 'http'}://{netloc}", f"{'wss' if secure else 'ws'}://{netloc}/ws"


def make_check(name: str, ok: bool, detail: str, severity: str = "fail") -> dict:
    """severity says what a failure means: 'fail' breaks the verdict, 'warn' only warns."""
    return {"name": name, "ok": bool(ok), "detail": detail, "severity": severity}


def verdict_of(checks: list[dict]) -> str:
    if any(not c["ok"] and c.get("severity", "fail") == "fail" for c in checks):
        return "fail"
    if any(not c["ok"] for c in checks):
        return "warn"
    return "pass"


def compare_reports(previous: dict | None, current: dict) -> list[str]:
    """Plain sentences about what got worse since the previous report. Empty when nothing did."""
    notes: list[str] = []
    if not previous:
        return notes
    prev_checks = {c["name"]: c for c in previous.get("checks", [])}
    for c in current.get("checks", []):
        before = prev_checks.get(c["name"])
        if before and before["ok"] and not c["ok"]:
            notes.append(f"Check '{c['name']}' passed last time and fails now: {c['detail']}")
    pm = previous.get("metrics", {}).get("relay", {})
    cm = current.get("metrics", {}).get("relay", {})
    p, c95 = pm.get("p95"), cm.get("p95")
    if p is not None and c95 is not None and c95 > p * 1.5 and c95 - p > 100:
        notes.append(f"Relay latency p95 rose from {p} ms to {c95} ms.")
    pl, cl = pm.get("lossPct"), cm.get("lossPct")
    if pl is not None and cl is not None and cl > pl + 0.5:
        notes.append(f"Input loss rose from {pl}% to {cl}%.")
    return notes


# ---------------------------------------------------------------------------
# The haunting
# ---------------------------------------------------------------------------
def _get_json(url: str, timeout: float = 10.0) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "poltergeist"})
    with urllib.request.urlopen(req, timeout=timeout) as res:  # noqa: S310 - target is operator-chosen
        return json.loads(res.read().decode())


def bump(seqs: dict, pid: str) -> int:
    """Next sequence number for a phone."""
    seqs[pid] += 1
    return seqs[pid]


async def health(base: str) -> dict:
    return await asyncio.to_thread(_get_json, f"{base}/healthz")


class Probe:
    """One run. Holds the screen, the phones and everything the screen heard."""

    def __init__(self, target: str, **opts):
        self.opts = {**DEFAULTS, **{k: v for k, v in opts.items() if v is not None}}
        self.opts["phones"] = max(2, min(MAX_PHONES, int(self.opts["phones"])))
        self.base, self.ws_url = base_urls(target)
        self.screen: WebSocket | None = None
        self.room = ""
        self.join_url = ""
        self.joined: dict[str, dict] = {}  # id -> last 'joined' message
        self.left: set[str] = set()
        self.sent_at: dict[tuple[str, int], float] = {}
        self.latencies: dict[str, list[float]] = {"steady": [], "flood_others": []}
        self.phase = "steady"
        self.received: dict[str, int] = {}  # per phone id, inputs relayed
        self.relayed_epochs: dict[str, list[int]] = {}
        self.phones: list[tuple[str, WebSocket]] = []
        self.errors_seen: list[str] = []
        self._screen_task: asyncio.Task | None = None
        self.sent_total = 0

    async def _screen_loop(self) -> None:
        assert self.screen
        while True:
            try:
                raw = await self.screen.recv()
            except WebSocketClosed:
                return
            now = time.perf_counter()
            try:
                msg = json.loads(raw)
            except ValueError:
                continue
            t = msg.get("t")
            if t == "joined":
                self.joined[msg["id"]] = msg
            elif t == "left":
                self.left.add(msg["id"])
            elif t == "input":
                pid = msg.get("id")
                self.received[pid] = self.received.get(pid, 0) + 1
                self.relayed_epochs.setdefault(pid, []).append(msg.get("e", 0))
                sent = self.sent_at.pop((pid, msg.get("seq")), None)
                if sent is not None and msg.get("kind") == "tilt":
                    bucket = "steady" if self.phase == "steady" else ("flood_others" if pid != "poltergeist-0" else None)
                    if bucket:
                        self.latencies[bucket].append((now - sent) * 1000)

    async def _phone(self, i: int, room: str, player_id: str | None = None) -> tuple[str, WebSocket, float]:
        pid = player_id or f"poltergeist-{i}"
        t0 = time.perf_counter()
        ws = await WebSocket.connect(self.ws_url)
        await ws.send(json.dumps({"t": "hello", "role": "phone", "room": room, "playerId": pid, "device": "sim"}))
        while True:
            msg = json.loads(await ws.recv())
            if msg.get("t") == "welcome":
                return pid, ws, (time.perf_counter() - t0) * 1000
            if msg.get("t") == "error":
                raise ConnectionError(f"phone {pid} refused: {msg.get('error')}")

    async def _drain(self, ws: WebSocket, errors: list[str] | None = None) -> None:
        """Read and discard what a phone is sent (state, pongs), noting errors."""
        while True:
            try:
                msg = json.loads(await ws.recv())
            except WebSocketClosed:
                return
            except ValueError:
                continue
            if msg.get("t") == "error" and errors is not None:
                errors.append(str(msg.get("error")))

    async def _send_tilt(self, pid: str, ws: WebSocket, seq: int, x: float, y: float) -> None:
        self.sent_at[(pid, seq)] = time.perf_counter()
        self.sent_total += 1
        await ws.send(json.dumps({"t": "input", "kind": "tilt", "seq": seq, "x": x, "y": y}))

    async def run(self) -> dict:
        o = self.opts
        checks: list[dict] = []
        metrics: dict = {}
        started = datetime.now(timezone.utc)
        t_start = time.perf_counter()
        # --- health
        baseline = None
        try:
            baseline = await health(self.base)
            checks.append(make_check("health", baseline.get("ok") is True, f"healthz ok, {baseline.get('phones', '?')} phones, {baseline.get('rooms', '?')} rooms before the run"))
        except (urllib.error.URLError, OSError, ValueError) as err:
            checks.append(make_check("health", False, f"healthz did not answer: {err}"))
            return self._report(started, t_start, checks, metrics)
        # --- screen
        try:
            self.screen = await WebSocket.connect(self.ws_url)
            await self.screen.send(json.dumps({"t": "hello", "role": "screen"}))
            welcome = json.loads(await asyncio.wait_for(self.screen.recv(), 10))
            self.room = welcome["room"]
            self.join_url = welcome.get("joinUrl", "")
        except (OSError, ConnectionError, asyncio.TimeoutError, KeyError, ValueError, WebSocketClosed) as err:
            checks.append(make_check("screen", False, f"could not open a room: {err}"))
            return self._report(started, t_start, checks, metrics)
        self._screen_task = asyncio.create_task(self._screen_loop())
        scheme_ok = self.join_url.startswith(self.base + "/")
        checks.append(make_check("join link", scheme_ok, f"join link {self.join_url!r}" + ("" if scheme_ok else f" does not start with {self.base}/")))
        drains: list[asyncio.Task] = []
        errors_by_phone: dict[str, list[str]] = {}
        try:
            # --- joins
            results = await asyncio.gather(*[self._phone(i, self.room) for i in range(o["phones"])], return_exceptions=True)
            joins_ms = []
            for r in results:
                if isinstance(r, Exception):
                    self.errors_seen.append(str(r))
                else:
                    pid, ws, ms = r
                    self.phones.append((pid, ws))
                    joins_ms.append(ms)
                    errors_by_phone[pid] = []
                    drains.append(asyncio.create_task(self._drain(ws, errors_by_phone[pid])))
            deadline = time.perf_counter() + 5
            while len(self.joined) < len(self.phones) and time.perf_counter() < deadline:
                await asyncio.sleep(0.05)
            metrics["join"] = summarize(joins_ms)
            checks.append(
                make_check(
                    "joins",
                    len(self.phones) == o["phones"] and len(self.joined) == o["phones"],
                    f"{len(self.phones)} of {o['phones']} phones joined; the screen heard about {len(self.joined)}"
                    + (f"; first error: {self.errors_seen[0]}" if self.errors_seen else ""),
                )
            )
            if len(self.phones) < 2:
                return self._report(started, t_start, checks, metrics)
            # --- steady relay
            period = 1 / o["hz"]
            seqs = {pid: 0 for pid, _ in self.phones}
            end = time.perf_counter() + o["seconds"]
            tick = 0
            while time.perf_counter() < end:
                tick += 1
                angle = tick * 0.2
                await asyncio.gather(
                    *[self._send_tilt(pid, ws, bump(seqs, pid), 0.5 * (1 if k % 2 else -1) * abs(math.cos(angle)), 0.1) for k, (pid, ws) in enumerate(self.phones)]
                )
                await asyncio.sleep(period)
            await asyncio.sleep(1.0)  # let the last inputs arrive
            steady_sent = sum(seqs.values())
            steady_received = sum(self.received.get(pid, 0) for pid, _ in self.phones)
            loss = max(0.0, (steady_sent - steady_received) / steady_sent * 100) if steady_sent else 100.0
            lat = summarize(self.latencies["steady"])
            metrics["relay"] = {**lat, "sent": steady_sent, "received": steady_received, "lossPct": round(loss, 2)}
            checks.append(make_check("relay: delivery", loss <= o["max_loss_pct"], f"{steady_received} of {steady_sent} inputs reached the screen ({round(loss, 2)}% lost)"))
            p95 = lat["p95"]
            checks.append(
                make_check(
                    "relay: latency",
                    p95 is not None and p95 <= o["max_p95_ms"],
                    f"p50 {lat['p50']} ms, p95 {p95} ms, max {lat['max']} ms (limit p95 {o['max_p95_ms']} ms)",
                    severity="warn",
                )
            )
            # --- flood: phone 0 floods, the others carry on at their normal rate
            self.phase = "flood"
            flooder_id, flooder = self.phones[0]
            before = self.received.get(flooder_id, 0)
            flood_sent = 0
            others = self.phones[1:]
            flood_end = time.perf_counter() + o["flood_seconds"]
            interval = 1 / o["flood_rate"]
            next_other = time.perf_counter()
            while time.perf_counter() < flood_end and not flooder.closed:
                try:
                    flood_sent += 1
                    await flooder.send(json.dumps({"t": "input", "kind": "tilt", "seq": bump(seqs, flooder_id), "x": 1, "y": 1}))
                except (ConnectionError, OSError, ssl.SSLError):
                    break
                now = time.perf_counter()
                if now >= next_other:
                    next_other = now + period
                    await asyncio.gather(*[self._send_tilt(pid, ws, bump(seqs, pid), 0.3, 0.3) for pid, ws in others])
                await asyncio.sleep(interval)
            await asyncio.sleep(1.0)
            relayed = self.received.get(flooder_id, 0) - before
            # What the server's rate limit allows: burst 90 plus 60 a second, with a margin.
            allowed = int((90 + 60 * o["flood_seconds"]) * 1.25) + 5
            checks.append(
                make_check(
                    "flood: rate limit",
                    relayed <= allowed,
                    f"flooder sent {flood_sent}, the screen received {relayed} (at most about {allowed} are allowed through)",
                )
            )
            flood_lat = summarize(self.latencies["flood_others"])
            base_p95 = lat["p95"] or 0
            fp95 = flood_lat["p95"]
            isolated = fp95 is None or fp95 <= max(base_p95 * 3, base_p95 + 300)
            metrics["flood"] = {"sent": flood_sent, "relayed": relayed, "allowedThrough": allowed, "othersLatency": flood_lat}
            checks.append(make_check("flood: others unaffected", isolated, f"other phones' p95 {fp95} ms during the flood, {base_p95} ms before"))
            # --- reconnect: phone 1 opens a second connection with the same id and a LOW seq
            self.phase = "steady"
            pid1, old_ws = self.phones[1]
            old_epoch = max(self.relayed_epochs.get(pid1, [0]))
            new_pid, new_ws, _ = await self._phone(1, self.room, player_id=pid1)
            drains.append(asyncio.create_task(self._drain(new_ws, [])))
            await asyncio.sleep(0.5)
            # Number its inputs from 1, lower than the old connection's, as a rescanned page would.
            self.latencies["steady"].clear()
            await self._send_tilt(new_pid, new_ws, 1, 0.2, 0.2)
            await asyncio.sleep(0.8)
            new_epochs = [e for e in self.relayed_epochs.get(pid1, []) if e > old_epoch]
            replaced = self.joined.get(pid1, {}).get("replaced") is True
            checks.append(
                make_check(
                    "reconnect",
                    bool(new_epochs) and (old_ws.closed or replaced),
                    f"after a reconnect with lower sequence numbers the screen got the input (epoch {new_epochs[0] if new_epochs else '-'} > {old_epoch}); old connection closed: {old_ws.closed}, join marked replaced: {replaced}",
                )
            )
            self.phones[1] = (pid1, new_ws)
            # --- hostile input from a phone: never crashes the server
            hostile_pid, hostile_ws = self.phones[2] if len(self.phones) > 2 else self.phones[1]
            probe_errors = errors_by_phone.get(hostile_pid, [])
            n_before = len(probe_errors)
            for text in ("this is not json", json.dumps({"t": "wat"}), json.dumps({"t": "input", "kind": "tilt", "seq": 5}), json.dumps({"t": "input", "kind": "tap", "seq": 7, "k": 99})):
                await hostile_ws.send(text)
                await asyncio.sleep(0.05)
            await hostile_ws.send_binary(b"\x00\x01\x02")
            await asyncio.sleep(0.4)
            hostile_errors = probe_errors[n_before:]
            # An oversized message may be answered with an error or by closing that socket. Either is fine.
            await hostile_ws.send("x" * (LIMITS["maxMessageBytes"] + 100))
            await asyncio.sleep(0.6)
            oversize_handled = hostile_ws.closed or "too_large" in probe_errors[n_before:]
            try:
                after_attack = await health(self.base)
                alive = after_attack.get("ok") is True
            except (urllib.error.URLError, OSError, ValueError):
                alive = False
            checks.append(
                make_check(
                    "hostile",
                    alive and len(hostile_errors) >= 5 and oversize_handled,
                    f"{len(hostile_errors)} of 5 bad messages got an error reply ({', '.join(sorted(set(hostile_errors)))}); an oversized message was refused: {oversize_handled}; server still healthy: {alive}",
                )
            )
        finally:
            for _, ws in self.phones:
                await ws.close()
            for t in drains:
                t.cancel()
            await asyncio.sleep(0.5)
            if self.screen:
                await self.screen.close()
            if self._screen_task:
                self._screen_task.cancel()
        # --- cleanup: the server forgets the phones
        await asyncio.sleep(1.5)
        try:
            end_state = await health(self.base)
            leaked = (end_state.get("phones") or 0) - (baseline.get("phones") or 0)
            checks.append(make_check("cleanup", end_state.get("ok") is True and leaked <= 0, f"healthz ok; {leaked:+d} phones compared with before the run"))
        except (urllib.error.URLError, OSError, ValueError) as err:
            checks.append(make_check("cleanup", False, f"healthz did not answer after the run: {err}"))
        return self._report(started, t_start, checks, metrics)

    def _report(self, started, t_start, checks, metrics) -> dict:
        return {
            "version": REPORT_VERSION,
            "target": self.base,
            "startedAt": started.isoformat(timespec="seconds"),
            "durationS": round(time.perf_counter() - t_start, 1),
            "phones": self.opts["phones"],
            "verdict": verdict_of(checks),
            "checks": checks,
            "metrics": metrics,
        }


async def haunt(target: str, **opts) -> dict:
    """Runs one haunting against ``target`` and returns the report."""
    return await Probe(target, **opts).run()


def render_text(report: dict) -> str:
    lines = [f"Poltergeist report for {report['target']}: {report['verdict'].upper()} ({report['phones']} phones, {report['durationS']} s)"]
    for c in report["checks"]:
        mark = "ok  " if c["ok"] else ("WARN" if c.get("severity") == "warn" else "FAIL")
        lines.append(f"  [{mark}] {c['name']}: {c['detail']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    import argparse

    p = argparse.ArgumentParser(description="Haunt a PossessionKit server with simulated phones.")
    p.add_argument("--url", required=True, help="address of the server, e.g. https://example.cloudfront.net")
    p.add_argument("--phones", type=int, default=DEFAULTS["phones"])
    p.add_argument("--seconds", type=int, default=DEFAULTS["seconds"])
    p.add_argument("--json", action="store_true", help="print the report as JSON")
    p.add_argument("--save", metavar="DIR", help="also save the report in this folder")
    args = p.parse_args(argv)
    report = asyncio.run(haunt(args.url, phones=args.phones, seconds=args.seconds))
    if args.save:
        os.makedirs(args.save, exist_ok=True)
        name = report["startedAt"].replace(":", "-") + ".json"
        with open(os.path.join(args.save, name), "w") as f:
            json.dump(report, f, indent=2)
    print(json.dumps(report, indent=2) if args.json else render_text(report))
    return 0 if report["verdict"] != "fail" else 1


if __name__ == "__main__":
    sys.exit(main())
