"""Read subscription windows through Claude Code's built-in /usage command."""

import json
import re
import subprocess
import tempfile
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import clients

_ERROR = "Claude subscription limits are unavailable"
_WINDOWS = {
    "current session": "5h",
    "current week (all models)": "7d",
    "current week": "7d",
    "current week (fable)": "7d_fable",
    "current week (opus)": "7d_opus",
    "current week (sonnet)": "7d_sonnet",
    "current week (cowork)": "7d_cowork",
}
_ROW = re.compile(
    r"(Current (?:session|week(?: \([a-z ]+\))?)):\s*"
    r"([0-9]{1,3}(?:\.[0-9]{1,2})?)% used",
    re.I,
)
_DATE = re.compile(
    r"([A-Z][a-z]{2}) (\d{1,2})(?:, (\d{4}))? at (\d{1,2})(?::(\d{2}))?\s*([ap]m) "
    r"\(([A-Za-z0-9_+\-]+(?:/[A-Za-z0-9_+\-]+){0,2})\)"
)
_MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def _reset(label, now):
    # Only convert explicit, timezone-qualified dates. Never pass raw CLI text
    # through to the dashboard if Claude changes its output format.
    match = _DATE.fullmatch(label or "")
    if match is None:
        return None
    month, day, year, hour, minute, meridiem, zone = match.groups()
    if not 1 <= int(hour) <= 12:
        return None
    try:
        tz = ZoneInfo(zone)
        local = now.astimezone(tz)
        m = _MONTHS.index(month) + 1
        y = int(year) if year else local.year + int(local.month == 12 and m == 1)
        h = int(hour) % 12 + (12 if meridiem == "pm" else 0)
        value = datetime(y, m, int(day), h, int(minute or 0), tzinfo=tz)
        return int(value.timestamp())
    except (ValueError, ZoneInfoNotFoundError, OverflowError, OSError):
        return None


def _summary(obj, now):
    # Fail closed if the CLI did not handle this as a local slash command.
    if (
        not isinstance(obj, dict)
        or obj.get("local_command") != "usage"
        or obj.get("is_error") is not False
        or obj.get("modelUsage")
        or obj.get("total_cost_usd") != 0
        or not isinstance(obj.get("result"), str)
    ):
        raise RuntimeError(_ERROR)
    windows = {}
    for line in obj["result"].splitlines():
        # Some releases add an elapsed-window segment before the reset time.
        parts = [part.strip() for part in line.split("·")]
        match = _ROW.fullmatch(parts[0])
        if match is None:
            continue
        key = _WINDOWS.get(match[1].lower())
        used = float(match[2])
        if not key or not 0 <= used <= 100:
            continue
        reset = next((p[7:] for p in parts[1:] if p.startswith("resets ")), None)
        windows.setdefault(key, {"key": key, "used_percent": used, "reset_at": _reset(reset, now)})
    if not windows:
        raise RuntimeError(_ERROR)
    return {"windows": list(windows.values()), "source": "Claude Code /usage"}


def read_claude_limits():
    """Ask the official CLI for its own quota, in an empty, tool-free workspace."""
    try:
        with tempfile.TemporaryDirectory(prefix="dualbody-quota-") as tmp:
            if not clients.claude_status(tmp):
                raise RuntimeError(_ERROR)
            _, raw, _ = clients.call(
                [
                    clients.binary("claude"),
                    "--restricted",
                    "--safe-mode",
                    "--strict-mcp-config",
                    "--tools",
                    "",
                    "--no-session-persistence",
                    "--output-format",
                    "json",
                    "-p",
                    "/usage",
                ],
                tmp,
                "Claude",
                timeout=15,
            )
            return _summary(json.loads(raw), datetime.now(timezone.utc))
    except (
        RuntimeError,
        OSError,
        ValueError,
        TypeError,
        AttributeError,
        RecursionError,
        subprocess.SubprocessError,
    ):
        raise RuntimeError(_ERROR) from None
