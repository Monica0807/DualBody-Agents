"""Exercise scheduling and review transitions using local, deterministic doubles."""

import json
import os
import tempfile
import threading
import unittest
from contextlib import ExitStack, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from dualbody import clients, runner
from dualbody.dashboard import state
from dualbody.shared_memory import Library
from dualbody.store import monitor_view
from scripts.dual import parser


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.tmp = Path(stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        self.home = self.tmp / "data"
        self.home.mkdir()
        self.requests = []
        self.verdicts = ["PASS"]
        self.sync = None
        stack.enter_context(redirect_stdout(StringIO()))
        self.probe = stack.enter_context(patch.object(clients, "login", return_value=True))
        stack.enter_context(patch.object(clients, "codex", self.worker))
        stack.enter_context(patch.object(clients, "claude", self.reviewer))

    def worker(self, prompt, cwd, collect, write):
        self.requests.append(("codex", prompt))
        if self.sync and "Plan for reference" in prompt:
            self.sync.wait(timeout=3)
        answer = "PRIVATE body by Codex"
        return (answer, "Draft verified") if collect else answer, "", clients.CODEX

    def reviewer(self, prompt, cwd, collect, review, model):
        self.requests.append(("review" if review else "independent", prompt))
        if self.sync and not review:
            self.sync.wait(timeout=3)
        ans = "PRIVATE reviewer analysis"
        status = self.verdicts.pop(0) if review else ""
        if status == "REVISE":
            ans = "Please revisit the draft"
        note = "Reviewer " + (status or "analysis")
        return (ans, note) if collect else ans, status, clients.CLAUDE_MODELS[model]

    def new_job(self, *args):
        opts = parser().parse_args(["run", "Compare the numbers", *args])
        return runner.Job(opts, self.tmp, self.home)

    def test_status_only_probes_configured_remote(self):
        checks = runner.status(self.home, self.tmp)
        self.assertEqual(set(checks), {"codex", "claude"})
        self.assertFalse(any(c.args[0] == "remote" for c in self.probe.call_args_list))
        (self.home / "remote.json").write_text("{}")
        self.assertTrue(runner.status(self.home, self.tmp)["remote"])

    def test_missing_remote_config_stops_before_any_calls(self):
        script = self.tmp / "example.py"
        script.write_text("print(1)")
        job = self.new_job("--remote-script", str(script), "--share-output")
        with self.assertRaisesRegex(RuntimeError, "remote.json"):
            job.run()
        self.probe.assert_not_called()
        self.assertFalse(self.requests)

    def test_fable_used_in_both_parallel_steps(self):
        job = self.new_job("--mode", "parallel", "--claude-model", "fable")
        self.assertEqual(job.run()[0], 0)
        models = [e["model"] for e in job.rec.info["events"] if e["actor"] == "claude"]
        self.assertEqual(models, [clients.CLAUDE_MODELS["fable"]] * 2)

    def test_parallel_concurrent_and_blind(self):
        self.sync = threading.Barrier(2)
        job = self.new_job("--mode", "parallel")
        self.assertEqual(job.run()[0], 0)
        report = job.rec.info
        self.assertEqual(report["saved"], 5)
        self.assertEqual(len(report["events"]), 6)
        self.assertNotIn(
            "PRIVATE body by Codex", next(p for k, p in self.requests if k == "independent")
        )
        self.assertIn("PRIVATE body by Codex", next(p for k, p in self.requests if k == "review"))
        self.assertNotIn("PRIVATE", json.dumps(state(self.home)))
        self.assertNotIn("PRIVATE", Library(self.home).path.read_text())
        self.assertNotIn("Reviewer PASS", json.dumps(state(self.home)))

    def test_revision_and_shared_followup(self):
        self.verdicts = ["REVISE", "PASS"]
        job = self.new_job("--memory-scope", "demo")
        self.assertEqual(job.run()[0], 0)
        self.assertEqual(job.rec.info["saved"], 4)
        self.assertTrue(
            any("Please revisit the draft" in p for k, p in self.requests if k == "codex")
        )
        self.assertNotIn("Reviewer REVISE", Library(self.home).path.read_text())
        self.requests.clear()
        self.verdicts = ["PASS"]
        self.new_job("--memory-scope", "demo").run()
        self.assertTrue(
            all("Draft verified" in p and "Reviewer PASS" in p for _, p in self.requests)
        )

    def test_debate_and_unresolved_review(self):
        self.verdicts = ["REVISE", "REVISE"]
        job = self.new_job("--mode", "debate")
        self.assertEqual(job.run()[0], 2)
        self.assertEqual(job.rec.info["status"], "review")
        self.assertEqual(len(Library(self.home).rows), 0)
        self.assertIn(
            "PRIVATE body by Codex", next(p for k, p in self.requests if k == "independent")
        )

    def test_no_memory_and_solo(self):
        self.new_job("--mode", "solo").run()
        self.assertEqual([k for k, _ in self.requests], ["codex"])
        self.assertFalse((self.home / "memory" / "journal.json").exists())
        self.new_job("--no-memory").run()
        self.assertFalse((self.home / "memory" / "journal.json").exists())

    def test_stopped_run_leaves_no_handoff(self):
        job = self.new_job()
        with patch.object(clients, "claude", side_effect=RuntimeError("no response")):
            with self.assertRaises(RuntimeError):
                job.run()
        self.assertEqual(job.rec.info["status"], "error")
        self.assertFalse(any(e["status"] == "running" for e in job.rec.info["events"]))
        self.assertEqual(len(Library(self.home).rows), 0)

    def test_unapproved_and_invalid_workspace(self):
        for args in (
            ["--workspace", str(Path.home())],
            ["--workspace", str(clients.ROOT / "data")],
            ["--write"],
            ["--remote-script", "file.py"],
            ["--share-output"],
            ["--workspace", str(self.tmp), "--mode", "parallel"],
        ):
            with self.assertRaises(ValueError):
                self.new_job(*args)

    def test_custom_login_location_is_off_limits(self):
        private = self.tmp / "login"
        private.mkdir()
        with patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(private)}):
            with self.assertRaises(ValueError):
                self.new_job("--workspace", str(private))

    def test_workspace_access_only_for_codex_execution(self):
        workspace = self.tmp / "project"
        workspace.mkdir()
        with patch.object(clients, "codex", side_effect=self.worker) as worker:
            self.new_job("--workspace", str(workspace), "--write").run()
            self.assertEqual(
                [(c.args[1], c.args[3]) for c in worker.call_args_list],
                [(self.tmp, False), (workspace, True), (self.tmp, False)],
            )

    def test_only_whitelisted_examples_may_execute(self):
        script = self.tmp / "invalid-example.py"
        script.write_text("print(1)")
        with patch.object(clients, "call") as proc:
            with self.assertRaises(RuntimeError):
                clients.remote(script, self.tmp, True)
            proc.assert_not_called()

    def test_example_requires_matching_simulation(self):
        from examples.queue_study import study

        output = json.dumps(study())
        with patch.object(clients, "call", return_value=(0, output, "")):
            self.assertEqual(clients.remote(clients.EXAMPLE, self.tmp, True), output)
        with patch.object(clients, "call", return_value=(0, "{}", "")):
            with self.assertRaisesRegex(RuntimeError, "differs"):
                clients.remote(clients.EXAMPLE, self.tmp, True)

    def test_only_approved_details_appear_on_dashboard(self):
        job = self.new_job("--show-details")
        self.assertEqual(job.run()[0], 0)
        self.assertIn("PRIVATE", json.dumps(state(self.home)))
        self.assertNotIn("Draft verified", json.dumps(state(self.home)))

    def test_only_visible_citations_exposed(self):
        job = self.new_job("--show-details")
        job.run()
        report = job.rec.info
        report["memory"]["read"]["review"]["ids"] = ["D-123456", "D-111111", "M-1234567890"]
        report["events"][-1]["text"] = "According to D-123456"
        view = monitor_view(report)
        self.assertEqual(view["events"][-1]["references"], ["D-123456"])
        self.assertEqual(view["events"][-1]["model"], clients.CODEX)
        self.assertNotIn("D-111111", json.dumps(view))
        report["share_details"] = False
        hidden = json.dumps(monitor_view(report))
        self.assertNotIn("D-123456", hidden)
        self.assertNotIn("references", hidden)
