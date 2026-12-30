import sys
import unittest
from unittest.mock import patch

from dualbody import codex_limits as limits


class CodexLimitsTests(unittest.TestCase):
    def test_shared_bucket_preferred_and_no_identifiers(self):
        response = dict(
            accountId="private-account",
            rateLimits={"primary": {"usedPercent": 80, "windowDurationMins": 300}},
            rateLimitsByLimitId={
                "codex": {
                    "primary": {
                        "usedPercent": 3,
                        "windowDurationMins": 10080,
                        "resetsAt": 1893456000,
                    },
                    "secondary": {"usedPercent": 3, "windowDurationMins": 10080},
                },
                "model": {"primary": {"usedPercent": 10, "windowDurationMins": 300}},
            },
        )
        self.assertEqual(
            limits._summary(response),
            {
                "source": "Codex App Server",
                "windows": [{"key": "7d", "used_percent": 3, "reset_at": 1893456000}],
            },
        )

    def test_multiple_windows_and_unavailable_reset(self):
        result = limits._summary(
            {
                "rateLimits": {
                    "primary": {"usedPercent": 0, "windowDurationMins": 300},
                    "secondary": {
                        "usedPercent": 100,
                        "windowDurationMins": 10080,
                        "resetsAt": "unknown",
                    },
                }
            }
        )
        self.assertEqual(
            result["windows"],
            [
                {"key": "5h", "used_percent": 0, "reset_at": None},
                {"key": "7d", "used_percent": 100, "reset_at": None},
            ],
        )

    def test_bad_readings_are_never_interpreted_as_full(self):
        bad = [
            None,
            {},
            {"limitId": "unrelated", "primary": {"usedPercent": 0, "windowDurationMins": 300}},
        ]
        bad.extend(
            {"primary": {"usedPercent": used, "windowDurationMins": duration}}
            for used, duration in [
                (True, 300),
                ("0", 300),
                (-1, 300),
                (101, 300),
                (float("nan"), 300),
                (1, None),
                (0, 0),
            ]
        )
        for item in bad:
            with self.subTest(item=item), self.assertRaises(RuntimeError):
                limits._summary({"rateLimits": item})

    def test_stdio_handshake_only(self):
        script = """
import json
assert json.loads(input())['method']=='initialize'
print('{}')
print('{"id":1,"result":{}}',flush=True)
assert json.loads(input())['method']=='initialized'
req=json.loads(input())
assert req['method']=='account/rateLimits/read'
assert req['params']['excludeResetCreditDetails'] is True
print(json.dumps({'id':req['id'],'result':{'rateLimits':{'primary':{'windowDurationMins':300,'usedPercent':42}}}}),flush=True)
"""
        with patch.object(limits, "_COMMAND", (sys.executable, "-I", "-c", script)):
            result = limits.read_codex_limits()
        self.assertEqual(result["windows"], [{"key": "5h", "used_percent": 42, "reset_at": None}])

    def test_timeout_even_on_partial_line_or_server_error(self):
        for script in (
            "import time;print('partial',end='',flush=True);time.sleep(10)",
            """print('{"id":1,"error":{"message":"private"}}')""",
        ):
            with (
                patch.object(limits, "_TIMEOUT", 0.3),
                patch.object(limits, "_COMMAND", (sys.executable, "-I", "-c", script)),
                self.assertRaises(RuntimeError) as err,
            ):
                limits.read_codex_limits()
            self.assertNotIn("private", str(err.exception))
