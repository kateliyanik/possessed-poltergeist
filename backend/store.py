"""Where Poltergeist keeps its settings and reports (plain JSON files, nothing else).

Folder: $POLTERGEIST_DATA, or ~/.poltergeist. The Kiro Crew agent reads ``latest.json``
there, so the path is part of the contract (see skills/haunting-playbook/SKILL.md).
"""
from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime
from pathlib import Path
from haunt import base_urls

MAX_REPORTS = 60
DEFAULT_CONFIG = {"target": "", "phones": 50, "seconds": 8, "schedule": {"enabled": True, "hour": 2}}


def data_dir() -> Path:
    d = Path(os.environ.get("POLTERGEIST_DATA") or Path.home() / ".poltergeist")
    (d / "reports").mkdir(parents=True, exist_ok=True)
    return d


def _write_json(path: Path, obj) -> None:
    """Write atomically, so a reader never sees half a file."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(obj, f, indent=2)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return default


def clean_config(raw: dict, base: dict | None = None) -> tuple[dict | None, str]:
    """Validates settings from the dashboard. Returns (config, '') or (None, reason)."""
    cfg = json.loads(json.dumps(base or DEFAULT_CONFIG))
    if not isinstance(raw, dict):
        return None, "settings must be an object"
    if "target" in raw:
        t = raw["target"]
        if not isinstance(t, str) or len(t) > 300:
            return None, "target must be text of at most 300 characters"
        t = t.strip()
        if t:
            try:
                base_urls(t)
            except ValueError:
                return None, "target must be an http or https address: a host name with an optional port, no login"
        cfg["target"] = t
    for key, lo, hi in (("phones", 2, 200), ("seconds", 2, 60)):
        if key in raw:
            v = raw[key]
            if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
                return None, f"{key} must be a whole number from {lo} to {hi}"
            cfg[key] = v
    if "schedule" in raw:
        s = raw["schedule"]
        if not isinstance(s, dict):
            return None, "schedule must be an object"
        if "enabled" in s:
            if not isinstance(s["enabled"], bool):
                return None, "schedule.enabled must be true or false"
            cfg["schedule"]["enabled"] = s["enabled"]
        if "hour" in s:
            h = s["hour"]
            if isinstance(h, bool) or not isinstance(h, int) or not 0 <= h <= 23:
                return None, "schedule.hour must be a whole number from 0 to 23"
            cfg["schedule"]["hour"] = h
    return cfg, ""


def schedule_due(now: datetime, cfg: dict, latest: dict | None) -> bool:
    """Should the daily haunting run now? True from the configured hour onwards, once a day.

    "From the hour onwards" matters on a laptop: if it was off at 02:00, the haunting runs
    the first time the app is up after that, instead of waiting a whole day. ``now`` must be
    timezone-aware local time. A run on this local date, however it was started, counts.
    """
    sched = cfg["schedule"]
    if not sched["enabled"] or not cfg["target"] or now.hour < sched["hour"]:
        return False
    if latest:
        try:
            if datetime.fromisoformat(str(latest.get("startedAt"))).astimezone(now.tzinfo).date() == now.date():
                return False
        except (ValueError, TypeError):
            pass
    return True


class Store:
    def __init__(self, root: Path | None = None):
        self.root = root or data_dir()
        (self.root / "reports").mkdir(parents=True, exist_ok=True)

    def config(self) -> dict:
        cfg, _ = clean_config(_read_json(self.root / "config.json", {}) or {})
        return cfg or json.loads(json.dumps(DEFAULT_CONFIG))

    def save_config(self, cfg: dict) -> None:
        _write_json(self.root / "config.json", cfg)

    def latest(self) -> dict | None:
        return _read_json(self.root / "latest.json")

    def reports(self, limit: int = 30) -> list[dict]:
        files = sorted((self.root / "reports").glob("*.json"), reverse=True)[: max(1, min(limit, MAX_REPORTS))]
        out = []
        for f in files:
            r = _read_json(f)
            if isinstance(r, dict):
                out.append(r)
        return out

    def add_report(self, report: dict) -> None:
        stamp = str(report.get("startedAt", "unknown")).replace(":", "-")
        stamp = "".join(c for c in stamp if c.isalnum() or c in "-+_.")
        _write_json(self.root / "reports" / f"{stamp}.json", report)
        _write_json(self.root / "latest.json", report)
        for old in sorted((self.root / "reports").glob("*.json"), reverse=True)[MAX_REPORTS:]:
            try:
                old.unlink()
            except OSError:
                pass
