"""Read the shared Codex usage windows via the authenticated CLI's stdio RPC."""

import contextlib
import json
import os
import selectors
import signal
import subprocess
import time

from .clients import binary
from .store import ROOT

_COMMAND = None  # Optional command override for offline protocol tests.
_TIMEOUT = 15
_ERROR = "Codex subscription limits are unavailable"
_ENV = (
    "HOME",
    "PATH",
    "LANG",
    "TMPDIR",
    "USER",
    "LOGNAME",
    "SHELL",
    "SECURITYSESSIONID",
    "__CF_USER_TEXT_ENCODING",
    "XDG_CONFIG_HOME",
    "CODEX_HOME",
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "NO_PROXY",
    "http_proxy",
    "https_proxy",
    "no_proxy",
)


def _window_key(minutes):
    if type(minutes) is not int or not 0 < minutes <= 525600:
        return None
    if minutes % 1440 == 0:
        return f"{minutes // 1440}d"
    if minutes % 60 == 0:
        return f"{minutes // 60}h"
    return f"{minutes}m"


def _summary(result):
    # Use the ordinary shared bucket. Never expose plan, credits, identifiers,
    # model-specific allowances or other unrelated fields from the response.
    by_id = result.get("rateLimitsByLimitId")
    bucket = by_id.get("codex") if isinstance(by_id, dict) else None
    if bucket is None:
        bucket = result.get("rateLimits")
    if not isinstance(bucket, dict) or bucket.get("limitId") not in (None, "codex"):
        raise RuntimeError(_ERROR)
    rows = {}
    for slot in ("primary", "secondary"):
        item = bucket.get(slot)
        if not isinstance(item, dict):
            continue
        key = _window_key(item.get("windowDurationMins"))
        used = item.get("usedPercent")
        reset = item.get("resetsAt")
        if not key or type(used) not in (int, float) or not 0 <= used <= 100:
            continue
        if type(reset) is not int or not 0 < reset <= 253402300799:
            reset = None
        rows.setdefault(key, {"key": key, "used_percent": used, "reset_at": reset})
    if not rows:
        raise RuntimeError(_ERROR)
    return {"source": "Codex App Server", "windows": list(rows.values())}


def _exchange(proc):
    deadline = time.monotonic() + _TIMEOUT
    buffered = bytearray()

    def send(message):
        proc.stdin.write((json.dumps(message) + "\n").encode())
        proc.stdin.flush()

    def receive(request_id):
        while time.monotonic() < deadline:
            if b"\n" not in buffered:
                if not selector.select(max(0, deadline - time.monotonic())):
                    break
                chunk = os.read(proc.stdout.fileno(), 16384)
                if not chunk or len(buffered) + len(chunk) > 1024 * 1024:
                    break
                buffered.extend(chunk)
                continue
            line, _, tail = buffered.partition(b"\n")
            buffered[:] = tail
            obj = json.loads(line)
            if not isinstance(obj, dict) or obj.get("id") != request_id or "method" in obj:
                continue
            if "error" in obj or not isinstance(obj.get("result"), dict):
                break
            return obj["result"]
        raise RuntimeError(_ERROR)

    with selectors.DefaultSelector() as selector:
        selector.register(proc.stdout, selectors.EVENT_READ)
        send(
            {
                "method": "initialize",
                "id": 1,
                "params": {"clientInfo": {"name": "dualbody_usage", "version": "1.0.0"}},
            }
        )
        receive(1)
        send({"method": "initialized"})
        send(
            {
                "method": "account/rateLimits/read",
                "id": 2,
                "params": {"excludeResetCreditDetails": True},
            }
        )
        return _summary(receive(2))


def read_codex_limits():
    """No model requests. A single short-lived child exits after one quota read."""
    try:
        env = {k: os.environ[k] for k in _ENV if k in os.environ}
        proc = subprocess.Popen(
            _COMMAND or (binary("codex"), "app-server", "--listen", "stdio://"),
            cwd=ROOT,
            env=env,
            start_new_session=True,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            bufsize=0,
        )
        try:
            return _exchange(proc)
        finally:
            with contextlib.suppress(OSError):
                proc.stdin.close()
            proc.stdout.close()
            try:
                proc.wait(timeout=0.6)
            except subprocess.TimeoutExpired:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(proc.pid, signal.SIGKILL)
                proc.wait(timeout=1)
    except (OSError, ValueError, TypeError, RecursionError, subprocess.SubprocessError):
        raise RuntimeError(_ERROR) from None
