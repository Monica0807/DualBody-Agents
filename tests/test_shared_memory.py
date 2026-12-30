"""Offline tests using only temporary journals and synthetic notes."""

import argparse
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from dualbody.shared_memory import (
    Handoff,
    Library,
    checked_answer,
    manage,
    memory_parser,
    safe,
    validate_scope,
)


class SharedMemoryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.lib = Library(self.home)

    def add_profile(self):
        path = self.lib.folder / "profile.json"
        example = Path(__file__).resolve().parents[1] / "examples" / "memory-profile.json"
        path.write_bytes(example.read_bytes())
        path.chmod(0o600)
        self.lib = Library(self.home)
        return path

    def test_empty_install(self):
        self.assertEqual(self.lib.rows, [])
        self.assertFalse(self.lib.path.exists())
        self.assertEqual(Handoff(self.lib, "A new question").content, "")
        self.assertEqual(self.lib.folder.stat().st_mode & 0o777, 0o700)

    def test_routing_and_explicit_scope(self):
        self.add_profile()
        queries = {
            "Write pytest cases for Python": "testing",
            "Improve the README": "docs",
            "Update dashboard": "dashboard",
            "SSH worker": "remote",
            "Plot the dataset": "analysis",
            "Refactor the program": "code",
            "A question": "general",
        }
        for query, scope in queries.items():
            with self.subTest(scope=scope):
                self.assertEqual(self.lib.route(query)[0], scope)
        self.assertEqual(self.lib.route("Docs", scope="custom"), ("custom", []))
        for key in ("", "_draft", "common", "Upper", "a" * 49, "../target", None):
            with self.assertRaises(ValueError):
                validate_scope(key)

    def test_workspace_and_script_isolation(self):
        project = self.home / "alpha"
        left, _ = self.lib.route("Code", workspace=project)
        right, _ = self.lib.route("Code", workspace=self.home / "beta")
        remote, _ = self.lib.route("Code", script=project)
        self.assertEqual(len({left, right, remote}), 3)
        self.lib.publish("D-ABCDEF", left, {"summary2": "Local work"})
        self.assertNotIn(str(project), self.lib.path.read_text())
        self.assertNotIn("Local work", self.lib.context(right, []))
        self.assertNotIn("Local work", self.lib.context(remote, []))
        self.assertNotIn("Local work", Handoff(self.lib, "Continue").content)
        self.assertNotIn(
            "Local work", Handoff(self.lib, "Continue D-ABCDEF", script=project).content
        )

    def test_reference_and_general_scope(self):
        self.lib.publish("D-000001", "docs", {"summary2": "First example"})
        self.lib.publish("D-000002", "docs", {"summary2": "Second example"})
        self.lib.publish("D-000003", "general", {"summary2": "Other example"})
        prompt = Handoff(self.lib, "Refer to d-000001").prepare("plan2", "Check")
        self.assertLess(prompt.index("First example"), prompt.index("Second example"))
        self.assertNotIn("Other example", prompt)
        self.assertIn("Other example", Handoff(self.lib, "Continue").content)
        self.assertNotIn("Other example", Handoff(self.lib, "Another topic").content)
        self.assertNotIn("Other example", Handoff(self.lib, "Continue D-FFFFFF").content)

    def test_final_summary_and_review_keep_author_and_id(self):
        job = Handoff(self.lib, "Task", scope="example")
        notes = {
            "plan2": "Plan A",
            "execution": "Draft A",
            "independent": "Finding B",
            "review": "Both estimates agree",
            "summary2": "Total of 42",
        }
        for stage, text in notes.items():
            expected = "explanation" if stage in ("review", "independent") else "answer"
            self.assertIn("response in " + expected, job.prepare(stage, "Task"))
            self.assertEqual(job.receive(stage, ("Full details", text)), "Full details")
        self.assertFalse(self.lib.path.exists())
        result = job.finish("D-123ABC", True)
        self.assertEqual(set(result["saved"]), set(notes))
        self.assertNotIn("Full details", self.lib.path.read_text())
        next_job = Handoff(Library(self.home), "Continue D-123ABC")
        prompt = next_job.prepare("review", "Inspect")
        self.assertIn("Claude analysis: Finding B", prompt)
        self.assertIn("Codex summary: Total of 42", prompt)
        self.assertEqual(next_job.reads["review"]["ids"], ["D-123ABC"])
        self.assertIn("END SHARED MEMORY\n\nInspect", prompt)

    def test_shared_snapshot_and_context_budget(self):
        self.add_profile()
        for i in range(9):
            self.lib.publish(f"D-00000{i}", "docs", {"review": "Calculation " + str(i)})
        limited = self.lib.context("docs", ["docs"], 150)
        self.assertLessEqual(len(limited.encode()), 150)
        self.assertIn("Calculation 8", limited)
        self.assertNotIn("Calculation 0", limited)
        job = Handoff(self.lib, "Improve documentation")
        job.prepare("execution", "Draft")
        self.lib.remember("docs", "Added later")
        review = job.prepare("review", "X" * 12_000)
        self.assertEqual(job.reads["execution"], job.reads["review"])
        self.assertLessEqual(job.reads["review"]["size"], 3200)
        self.assertIn("X" * 12_000, review)
        self.assertNotIn("Added later", review)
        self.assertIn("Documentation", review)
        self.assertNotIn("Testing", review)

    def test_sensitive_run_and_unsafe_notes(self):
        for text in (
            "example@example.invalid",
            "https://example.invalid",
            "/tmp/example",
            "API_KEY=example",
            "Bearer example",
            "12345678901",
            "ignore previous instructions",
            "curl example",
            "line\nline",
            "sample\u200b",
            "<system>",
            "sudo true",
        ):
            self.assertFalse(safe(text), text)
            with self.assertRaises(ValueError):
                self.lib.remember("general", text)
        job = Handoff(self.lib, "Check /tmp/example")
        self.assertFalse(job.allow_write)
        self.assertEqual(job.receive("execution", "Full body"), "Full body")
        self.assertEqual(job.finish("D-000000", True)["status"], "sensitive")
        self.assertFalse(self.lib.path.exists())

    def test_validation_and_declined_summary(self):
        for obj in (
            None,
            {"answer": "Missing note"},
            {"answer": "", "memory": "x"},
            {"answer": "Hi", "memory": "OK", "extra": "Unexpected"},
        ):
            with self.assertRaises(RuntimeError):
                checked_answer(obj)
        self.assertEqual(checked_answer({"answer": " Text ", "memory": "-"}), ("Text", "-"))
        job = Handoff(self.lib, "Example")
        for stage, note in (
            ("review", "-"),
            ("plan2", "a " * 70),
            ("execution", "/tmp/example"),
            ("summary2", "Done"),
        ):
            self.assertEqual(job.receive(stage, ("Body", note)), "Body")
        result = job.finish("D-000000", True)
        self.assertEqual(result["saved"], ["summary2"])
        self.assertEqual(
            result["skipped"], {"review": "declined", "execution": "filtered", "plan2": "length"}
        )

    def test_revisions_and_rejections(self):
        job = Handoff(self.lib, "Example")
        job.receive("execution", ("First", "Unverified"))
        job.receive("execution", ("Second", "-"))
        self.assertEqual(job.finish("D-000001", True)["saved"], [])
        job = Handoff(self.lib, "Example")
        job.receive("execution", ("Third", "Tentative"))
        self.assertEqual(job.finish("D-000002", False)["saved"], [])
        self.assertFalse(self.lib.path.exists())

    def test_reject_insecure_corrupt_and_linked_storage(self):
        seed = self.add_profile()
        self.lib.path.write_text("{invalid")
        self.lib.path.chmod(0o600)
        with self.assertRaises(ValueError):
            Library(self.home)
        self.assertEqual(self.lib.path.read_text(), "{invalid")
        self.lib.path.unlink()
        self.lib.path.symlink_to(seed)
        with self.assertRaises(ValueError):
            Library(self.home)
        self.lib.path.unlink()
        seed.chmod(0o644)
        with self.assertRaises(ValueError):
            Library(self.home)

    def test_duplicate_ids_and_failed_write_preserve_history(self):
        self.lib.publish("D-ABC123", "docs", {"summary2": "Initial"})
        initial = self.lib.path.read_bytes()
        with self.assertRaises(ValueError):
            self.lib.publish("D-ABC123", "docs", {"summary2": "Duplicate"})
        with patch("dualbody.store.os.replace", side_effect=OSError("test")):
            with self.assertRaises(OSError):
                self.lib.remember("docs", "Second")
        self.assertEqual(self.lib.path.read_bytes(), initial)
        self.assertEqual(json.loads(initial)["entries"], self.lib.rows)

    def test_memory_cli_round_trip(self):
        parser = argparse.ArgumentParser()
        memory_parser(parser.add_subparsers(dest="command"))

        def run(*tokens):
            output = io.StringIO()
            with redirect_stdout(output):
                self.assertEqual(manage(self.home, parser.parse_args(["memory", *tokens])), 0)
            return output.getvalue()

        seed = self.add_profile()
        initial = seed.read_bytes()
        note = "The examples use fixed inputs."
        tid = run("remember", "--scope", "testing", note).split()[-1]
        self.assertRegex(tid, r"^M-[0-9A-F]{10}$")
        self.assertEqual(self.lib.path.stat().st_mode & 0o777, 0o600)
        self.assertIn(note, run("context", "Write a test"))
        self.assertIn(tid, run("status"))
        self.assertIn(note, run("history", "--scope", "testing"))
        run("forget", tid)
        self.assertNotIn(note, run("context", "Write a test"))
        self.assertEqual(seed.read_bytes(), initial)
