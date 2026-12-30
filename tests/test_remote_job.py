"""Offline tests. No real credentials, SSH session or remote files required."""

import contextlib
import io
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import remote_job


class RemoteJobTests(unittest.TestCase):
    def setUp(self):
        self.config = dict(
            host="example@host.invalid",
            expected_hostname="example",
            identity_file=str(Path(__file__).resolve()),
        )

    def test_ssh_arguments(self):
        cmd = remote_job.ssh_command(self.config)
        self.assertIn("-oStrictHostKeyChecking=yes", cmd)
        self.assertIn("-oForwardAgent=no", cmd)
        self.assertIn("-oBatchMode=yes", cmd)
        for bad in ("-bad", "test@host x", "user;cmd", "test@host\n"):
            with self.assertRaises(ValueError):
                remote_job.ssh_command({**self.config, "host": bad})

    def test_reject_unapproved_or_out_of_range_job(self):
        with patch.object(subprocess, "run") as ssh, contextlib.redirect_stderr(io.StringIO()):
            for args in [["script.py"], ["--approved", "--timeout", "301", "script.py"]]:
                with patch.object(sys, "argv", ["remote_job", "run", *args]):
                    with self.assertRaises(SystemExit):
                        remote_job.main()
            ssh.assert_not_called()

    def test_check_verifies_result_without_printing_ssh_details(self):
        check = dict(host="example", python="3.8.10", sum=55, sum_squares=385)
        with (
            patch.object(Path, "read_text", return_value=json.dumps(self.config)),
            patch.object(subprocess, "run") as ssh,
            patch.object(sys, "argv", ["remote_job", "check"]),
            contextlib.redirect_stdout(io.StringIO()) as output,
            contextlib.redirect_stderr(io.StringIO()),
        ):
            for extra in [dict(host="other"), dict(sum=0), dict(pii="sensitive"), {}]:
                ssh.return_value = subprocess.CompletedProcess(
                    [], 0, json.dumps({**check, **extra})
                )
                self.assertEqual(remote_job.main(), int(bool(extra)))
            self.assertEqual(json.loads(output.getvalue()), {"ok": True, **check})

    def test_only_send_approved_source_over_stdin(self):
        source = b'print("test body")'
        with (
            patch.object(Path, "read_text", return_value=json.dumps(self.config)),
            patch.object(Path, "open", return_value=io.BytesIO(source)),
            patch.object(subprocess, "run") as ssh,
            patch.object(sys, "argv", ["remote_job", "run", "--approved", __file__]),
            patch.object(sys, "stdout"),
            patch.object(sys, "stderr"),
        ):
            ssh.return_value = subprocess.CompletedProcess([], 0, b"", b"")
            self.assertEqual(remote_job.main(), 0)
            self.assertNotIn(source.decode(), " ".join(ssh.call_args.args[0]))
            self.assertEqual(json.loads(ssh.call_args.kwargs["input"])["source"], source.decode())
