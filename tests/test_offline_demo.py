"""The demonstration has no reason to read accounts or user task records."""

import http.client
import json
import subprocess
import sys
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from dualbody.dashboard import Handler, WebServer
from dualbody.demo import demo_task

ROOT = Path(__file__).resolve().parents[1]


class OfflineDemoTests(unittest.TestCase):
    def test_demo_trace(self):
        result = subprocess.run(
            [sys.executable, "-I", "-B", str(ROOT / "scripts/dual.py"), "demo", "--json"],
            check=True,
            capture_output=True,
            text=True,
            env={"PATH": ""},
            timeout=10,
        )
        self.assertEqual(json.loads(result.stdout), demo_task())
        events = demo_task()["events"]
        self.assertEqual(events[2]["started"], events[3]["started"])
        self.assertTrue(demo_task()["demo"])
        self.assertEqual(json.loads(events[1]["text"])["lpt12"]["finish"], 32)

    def test_demo_only_serves_scripted_data(self):
        with WebServer(("127.0.0.1", 0), Handler) as srv:
            srv.demo = True
            threading.Thread(target=srv.serve_forever, args=(0.02,), daemon=True).start()

            def call(method, path):
                conn = http.client.HTTPConnection("127.0.0.1", srv.server_port, timeout=3)
                conn.request(method, path)
                response = conn.getresponse()
                result = (response.status, response.read())
                conn.close()
                return result

            try:
                with patch(
                    "dualbody.dashboard.state", side_effect=AssertionError("live state read")
                ):
                    code, payload = call("GET", "/api/state")
                    self.assertEqual(code, 200)
                    data = json.loads(payload)
                    self.assertEqual(data["tasks"], [demo_task()])
                    self.assertFalse(data["can_pair"] or data["can_refresh"] or data["quotas"])
                    for path in ("/phone", "/data/remote.json", "/data/memory/profile.json"):
                        self.assertEqual(call("GET", path)[0], 404)
                    for path in ("/api/refresh", "/api/phone"):
                        self.assertEqual(call("POST", path)[0], 403)
                    self.assertEqual(call("GET", "/")[0], 200)
            finally:
                srv.shutdown()
