"""The morning report as a Kiro Crew script cron: plain Python, no model call, no tool approvals.

An unattended agent job cannot ask anyone to approve its tool calls, so the first version (an
agent reading the files with a shell command) failed every morning. This reads the reports
directly and sends one notification. For a fuller explanation, ask the `poltergeist` agent in a chat.

    def run(ctx)   entry point for the cron (`backend/morning.py:run`)
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from haunt import compare_reports  # noqa: E402

# The most likely place to look for each check that fails (from skills/haunting-playbook).
HINTS = {
    "health": "the server or its proxy is down",
    "join link": "the proxy is not passing Host or X-Forwarded-Proto (baseUrl in kit/server/index.js)",
    "joins": "room limit, connection limits, or a proxy dropping WebSocket upgrades",
    "relay: delivery": "dropped connections or a proxy timeout",
    "relay: latency": "distance or load; compare with the night before",
    "flood: rate limit": "the per-connection rate limit (takeToken, LIMITS.ratePerSecond)",
    "flood: others unaffected": "blocking work in the server's message handler",
    "reconnect": "the connection epoch (conn.epoch, onPhoneHello, registry.addPhone)",
    "hostile": "parseClientMessage, the size limit or the binary check",
    "cleanup": "phones not removed on close (registry.removePhone)",
}
VERDICT = {"pass": "All quiet", "warn": "Restless", "fail": "Haunted"}


def data_dir() -> Path:
    return Path(os.environ.get("POLTERGEIST_DATA") or Path.home() / ".poltergeist")


def load(root: Path) -> tuple[dict | None, dict | None]:
    """The newest report and the one before it."""
    files = sorted((root / "reports").glob("*.json"), reverse=True)
    reports = []
    for f in files[:2]:
        try:
            reports.append(json.loads(f.read_text()))
        except (OSError, ValueError):
            continue
    return (reports[0] if reports else None), (reports[1] if len(reports) > 1 else None)


def summary(latest: dict | None, previous: dict | None, now: datetime | None = None) -> str:
    """The notification text. Pure, so it can be tested."""
    if not latest:
        return "Poltergeist: no haunting has run yet. Open the Poltergeist page, enter your server's address and press Haunt now."
    now = now or datetime.now(timezone.utc)
    lines = []
    when = latest.get("startedAt", "?")
    try:
        age_h = (now - datetime.fromisoformat(when)).total_seconds() / 3600
    except (TypeError, ValueError):
        age_h = None
    relay = latest.get("metrics", {}).get("relay", {})
    lines.append(
        f"Poltergeist: {VERDICT.get(latest.get('verdict'), latest.get('verdict'))} on {latest.get('target', '?')}, "
        f"{latest.get('phones', '?')} phones, relay p95 {relay.get('p95', '?')} ms, {relay.get('lossPct', '?')}% lost."
    )
    if age_h is not None and age_h > 30:
        lines.append(f"Warning: the newest haunting is {round(age_h)} hours old. Was the computer off at the haunting hour?")
    bad = [c for c in latest.get("checks", []) if not c.get("ok")]
    for c in bad:
        hint = HINTS.get(c.get("name"), "")
        lines.append(f"- {c.get('name')}: {c.get('detail')}" + (f" Likely: {hint}." if hint else ""))
    for n in compare_reports(previous, latest):
        lines.append(f"- {n}")
    if not bad and len(lines) == 1:
        lines.append("Nothing got worse since the previous run.")
    return "\n".join(lines)


def run(ctx) -> None:
    latest, previous = load(data_dir())
    ctx.notify(summary(latest, previous))


if __name__ == "__main__":
    print(summary(*load(data_dir())))
