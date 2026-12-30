import json
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from dualbody import claude_limits as limits

NOW = datetime(2030, 12, 30, 4, 0, tzinfo=timezone.utc)
MESSAGE = (
    "You are currently using your subscription to power your Claude Code usage\n\n"
    "Current session: 35% used · 2h 23m of 5h · resets Dec 30 at 6:40am (Europe/London)\n"
    "Current week (all models): 0% used · day 2 of 7 · resets Jan 4, 2031 at 8am (Europe/London)\n"
    "Current week (Fable): 0% used · resets Jan 4, 2031 at 8am (Europe/London)\n"
    "Unknown: 91% used · example private marker\n"
)


def receipt(message=MESSAGE, **overrides):
    return dict(
        {
            "type": "result",
            "local_command": "usage",
            "is_error": False,
            "modelUsage": {},
            "total_cost_usd": 0,
            "session_id": "example private marker",
            "result": message,
        },
        **overrides,
    )


class ClaudeLimitTests(unittest.TestCase):
    def setUp(self):
        cli = patch.object(limits.clients, "binary", return_value="claude")
        cli.start()
        self.addCleanup(cli.stop)

    def test_parse_subscription_windows_and_filter(self):
        result = limits._summary(receipt(), NOW)
        self.assertEqual(
            result,
            {
                "source": "Claude Code /usage",
                "windows": [
                    {"key": "5h", "used_percent": 35, "reset_at": 1924843200},
                    {"key": "7d", "used_percent": 0, "reset_at": 1925280000},
                    {"key": "7d_fable", "used_percent": 0, "reset_at": 1925280000},
                ],
            },
        )

    def test_partial_resets_and_dates(self):
        short = (
            "Current session: 99.5% used · resets Dec 30 at 12:45pm (UTC)\n"
            "Current week (Opus): 34% used · resets Jan 4 at 8am (Europe/London)\n"
            "Current week (Sonnet): 100% used · resets private marker\n"
            "Current week: 101% used · resets Dec 31 at 5am (Europe/London)\n"
        )
        windows = limits._summary(receipt(short), NOW)["windows"]
        self.assertEqual([v["key"] for v in windows], ["5h", "7d_opus", "7d_sonnet"])
        self.assertEqual(windows[0]["used_percent"], 99.5)
        self.assertEqual(datetime.fromtimestamp(windows[0]["reset_at"], timezone.utc).hour, 12)
        self.assertEqual(windows[1]["reset_at"], 1925280000)
        self.assertIsNone(windows[2]["reset_at"])
        self.assertIsNone(limits._reset("Dec 32 at 6:40am (UTC)", NOW))
        self.assertIsNone(limits._reset("Dec 30 at 6:40am (Imaginary/Location)", NOW))

    def test_empty_or_unsafe_data_never_becomes_quota(self):
        for obj in [
            receipt("No details"),
            receipt("Current session: 902% used"),
            receipt("You are currently using your subscription"),
            receipt(local_command=None),
            receipt(total_cost_usd=0.01),
            receipt(is_error=True),
            receipt(modelUsage={"some model": {}}),
            receipt(result=None),
            [],
        ]:
            with self.subTest(obj=obj):
                with self.assertRaises(RuntimeError):
                    limits._summary(obj, NOW)

    def test_uses_only_builtin_command(self):
        with (
            patch.object(limits.clients, "claude_status", return_value=True),
            patch.object(
                limits.clients, "call", return_value=(0, json.dumps(receipt()), "")
            ) as call,
        ):
            result = limits.read_claude_limits()
            argv = call.call_args.args[0]
            self.assertEqual(argv[-2:], ["-p", "/usage"])
            self.assertIn("--safe-mode", argv)
            self.assertIn("--restricted", argv)
            self.assertIn("--no-session-persistence", argv)
            self.assertNotIn("private marker", json.dumps(result))

    def test_no_account_details_in_failure(self):
        with (
            patch.object(limits.clients, "claude_status", return_value=False),
            patch.object(limits.clients, "call") as call,
        ):
            with self.assertRaisesRegex(RuntimeError, "^" + limits._ERROR + "$"):
                limits.read_claude_limits()
            call.assert_not_called()
        for failure in (RuntimeError("private marker"), (0, "private marker", "")):
            with (
                patch.object(limits.clients, "claude_status", return_value=True),
                patch.object(limits.clients, "call", side_effect=[failure]),
            ):
                with self.assertRaisesRegex(RuntimeError, "^" + limits._ERROR + "$"):
                    limits.read_claude_limits()
