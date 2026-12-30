"""Test client discovery and model receipts without installed CLIs."""

import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from dualbody import clients
from scripts.dual import parser


class Models(unittest.TestCase):
    def check(self, selected, returned, verdict="PASS"):
        obj = {
            "modelUsage": {returned: {"outputTokens": 7}},
            "structured_output": {"explanation": "ok", "verdict": verdict},
        }
        with (
            patch.object(clients, "binary", return_value=Path("claude")),
            patch.object(clients, "call", return_value=(0, json.dumps(obj), "")) as call,
        ):
            result = clients.claude("test", ".", model=selected)
            cmd = call.call_args.args[0]
            self.assertEqual(cmd[cmd.index("--model") + 1], returned)
            self.assertEqual(result[-1], returned)

    def test_default_opus(self):
        selected = parser().parse_args(["run", "text"]).claude_model
        self.assertEqual(selected, "opus")
        self.check(selected, clients.CLAUDE_MODELS["opus"])

    def test_explicit_fable(self):
        selected = parser().parse_args(["run", "--claude-model", "fable", "text"]).claude_model
        self.assertEqual(selected, "fable")
        self.check(selected, clients.CLAUDE_MODELS["fable"])
        self.assertEqual(parser().parse_args(["run", "text"]).claude_model, "opus")

    def test_custom_model_is_verified(self):
        with patch.dict(clients.CLAUDE_MODELS, {"opus": "claude-custom-example"}):
            self.check("opus", "claude-custom-example")

    def test_no_silent_substitution(self):
        for model in ("fable", "opus"):
            with self.assertRaises(RuntimeError):
                self.check(model, "claude-wrong-model")
        with (
            patch.object(clients, "binary", return_value=Path("codex")),
            patch.object(clients, "call", return_value=(0, "text", "model: wrong-model")),
        ):
            with self.assertRaises(RuntimeError):
                clients.codex("test", ".")

    def test_invalid_verdict_blocks_review(self):
        with self.assertRaises(RuntimeError):
            self.check("opus", clients.CLAUDE_MODELS["opus"], "UNKNOWN")

    def test_subscription_check_survives_plan_changes(self):
        obj = {"loggedIn": True, "authMethod": "claude.ai", "subscriptionType": "pro"}
        with (
            patch.object(clients, "binary", return_value=Path("claude")),
            patch.object(clients, "call", return_value=(0, json.dumps(obj), "")),
        ):
            self.assertTrue(clients.claude_status("."))

    def test_binary_overrides_and_missing_client(self):
        with patch.dict(os.environ, {"DUALBODY_CODEX_BIN": sys.executable}):
            self.assertEqual(clients.binary("codex"), Path(sys.executable).absolute())
        with (
            patch.dict(os.environ, {"PATH": ""}, clear=True),
            patch.object(clients.shutil, "which", return_value=None),
        ):
            with self.assertRaisesRegex(RuntimeError, "DUALBODY_CLAUDE_BIN"):
                clients.binary("claude")

    def test_call_excludes_unrelated_credentials(self):
        with (
            patch.dict(os.environ, {"ANTHROPIC_API_KEY": "test-value", "SSH_AUTH_SOCK": "sock"}),
            patch.object(clients.subprocess, "Popen") as proc,
        ):
            proc.return_value.communicate.return_value = ("", "")
            proc.return_value.returncode = 0
            clients.call(["claude"], ".", "Claude")
            env = proc.call_args.kwargs["env"]
            self.assertNotIn("ANTHROPIC_API_KEY", env)
            self.assertNotIn("SSH_AUTH_SOCK", env)
