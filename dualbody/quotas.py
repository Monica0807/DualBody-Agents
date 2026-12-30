"""Demand-driven, shared read-only quota samples. Never persist CLI replies."""

import re
import threading
import time

from .claude_limits import read_claude_limits
from .codex_limits import read_codex_limits
from .store import utc_now


class Quotas:
    def __init__(self, readers=None, clock=time.time):
        self.readers = readers or {"codex": read_codex_limits, "claude": read_claude_limits}
        self.lock = threading.Lock()
        self.clock = clock
        self.running = set()
        self.last = {}
        self.values = {k: dict(status="loading", checked_at=None, windows=[]) for k in self.readers}

    def read(self, provider):
        try:
            result = self.readers[provider]()
            windows = []
            for window in result["windows"]:
                k, used, reset = window["key"], window["used_percent"], window.get("reset_at")
                if (
                    not re.fullmatch(r"[0-9]+[dhm](?:_[a-z_]+)?", k)
                    or type(used) not in (int, float)
                    or not 0 <= used <= 100
                    or (
                        reset is not None
                        and (type(reset) is not int or not 0 < reset <= 253402300799)
                    )
                ):
                    raise ValueError()
                windows.append(dict(key=k, used_percent=used, reset_at=reset))
            if not windows:
                raise ValueError()
            item = dict(status="ok", source=result["source"], windows=windows, checked_at=utc_now())
        except Exception:
            # Error text can contain private identifiers. Only convey availability.
            item = None
        with self.lock:
            if item is None:
                prev = self.values[provider]
                item = dict(prev, status="stale" if prev["windows"] else "unavailable")
            self.values[provider] = item
            self.running.discard(provider)

    def request(self, manual=False):
        """Check every five minutes while viewed. Rate limit manual and reset retries."""
        now = self.clock()
        with self.lock:
            started = False
            for key in self.readers:
                if key in self.running:
                    continue
                sample = self.values[key]
                expired = any(r.get("reset_at") and r["reset_at"] <= now for r in sample["windows"])
                if expired:
                    self.values[key] = dict(sample, status="stale")
                delay = 30 if manual else 60 if expired else 300
                if key in self.last and 0 <= now - self.last[key] < delay:
                    continue
                self.last[key] = now
                self.running.add(key)
                threading.Thread(target=self.read, args=(key,), daemon=True).start()
                started = True
            return started

    def snapshot(self):
        self.request()
        with self.lock:
            return dict(self.values)
