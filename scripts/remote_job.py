#!/usr/bin/env python3
"""Run a synthetic SSH check or one explicitly approved, trusted script.

Only the source text is sent. The private scratch directory is for cleanup,
not a sandbox. A submitted script has the remote user's file permissions.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

MAX_SOURCE = 256 * 1024
ROOT = Path(__file__).resolve().parents[1]

# Constant SSH command. Neither the job text nor a caller-selected filename
# becomes part of the shell command line on either machine.
REMOTE = r"""
import json, os, platform, selectors, signal, socket, subprocess, sys, tempfile, time

job = json.load(sys.stdin)
host = socket.gethostname().split(".")[0].lower()
if host != job["expected_hostname"]:
    sys.exit("Unexpected remote host.")
if job["mode"] == "check":
    numbers = range(1, 11)
    print(json.dumps(dict(host=host, python=platform.python_version(),
                          sum=sum(numbers), sum_squares=sum(x*x for x in numbers))))
    sys.exit(0)

def execute(directory):
    is_r = job["language"] == "R"
    name = "job.R" if is_r else "job.py"
    command = ["Rscript", "--vanilla", name] if is_r else [sys.executable, "-I", "-B", name]
    with open(os.path.join(directory, name), "xb") as script:
        script.write(job["source"].encode("utf-8"))
    env = dict(PATH=os.environ.get("PATH", os.defpath), HOME=directory, TMPDIR=directory,
               LANG="C.UTF-8", OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1")
    proc = subprocess.Popen(command, cwd=directory, env=env, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
    try:
        deadline = time.monotonic() + job["timeout"]
        remaining = 65536
        with selectors.DefaultSelector() as selector:
            selector.register(proc.stdout, selectors.EVENT_READ, sys.stdout.buffer)
            selector.register(proc.stderr, selectors.EVENT_READ, sys.stderr.buffer)
            while selector.get_map():
                left = deadline - time.monotonic()
                if left <= 0:
                    raise subprocess.TimeoutExpired("job", job["timeout"])
                for key, _ in selector.select(left):
                    chunk = os.read(key.fd, min(8192, remaining + 1))
                    if not chunk:
                        selector.unregister(key.fd)
                    elif len(chunk) > remaining:
                        print("Output exceeded 64 KiB.", file=sys.stderr)
                        return 125
                    else:
                        remaining -= len(chunk)
                        key.data.write(chunk)
        return proc.wait(timeout=max(0, deadline - time.monotonic()))
    except subprocess.TimeoutExpired:
        print("Job timed out.", file=sys.stderr)
        return 124
    finally:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.wait()

os.umask(0o077)
with tempfile.TemporaryDirectory(prefix="dualbody-") as directory:
    sys.exit(execute(directory))
"""


def ssh_command(config: dict) -> list[str]:
    address = config.get("host", "")
    if not re.fullmatch(r"(?:[\w.][\w.-]*@)?[\w][\w.-]*", address, flags=re.ASCII):
        raise ValueError("Invalid host")
    key = Path(config["identity_file"]).expanduser()
    if not key.is_absolute() or not key.is_file():
        raise ValueError("Missing SSH identity")
    options = [
        "BatchMode=yes",
        "StrictHostKeyChecking=yes",
        "IdentitiesOnly=yes",
        "ForwardAgent=no",
        "ClearAllForwardings=yes",
        "ConnectTimeout=10",
        "ControlMaster=no",
        "ControlPath=none",
    ]
    if sys.platform == "darwin":
        options.extend(["IgnoreUnknown=UseKeychain", "UseKeychain=yes"])
    return [
        "ssh",
        "-T",
        "-x",
        *["-o" + opt for opt in options],
        "-i",
        str(key),
        address,
        "python3 -I -B -c " + shlex.quote(REMOTE),
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    modes.add_parser("check", help="Compute sums of 1..10 on the verified host")
    run = modes.add_parser("run", help="Use only when the user explicitly approved this script")
    run.add_argument("script", type=Path)
    run.add_argument(
        "--approved",
        action="store_true",
        required=True,
        help="Confirm the user authorized this exact file to run remotely",
    )
    run.add_argument("--timeout", type=int, default=60, help="Seconds, 1 to 300")
    args = parser.parse_args()
    timeout = getattr(args, "timeout", 10)
    if not 1 <= timeout <= 300:
        parser.error("Timeout must be 1 to 300 seconds.")
    directory = Path(os.environ.get("DUALBODY_HOME") or ROOT / "data").expanduser()
    try:
        config = json.loads((directory / "remote.json").read_text(encoding="utf-8"))
        host = config["expected_hostname"].lower()
        if not re.fullmatch(r"[a-z][a-z0-9-]{0,62}", host):
            raise ValueError("Invalid expected hostname")
        command = ssh_command(config)
    except (KeyError, TypeError, AttributeError, ValueError, OSError):
        parser.error("Check the host, expected_hostname and identity_file in remote.json.")

    job = {"mode": args.mode, "expected_hostname": host, "timeout": timeout}
    if args.mode == "run":
        path = args.script
        language = {".py": "python", ".r": "R"}.get(path.suffix.lower())
        if not language or path.is_symlink() or not path.is_file():
            parser.error("Choose one regular .py or .R file.")
        try:
            with path.open("rb") as handle:
                source = handle.read(MAX_SOURCE + 1)
            if len(source) > MAX_SOURCE or not source or b"\0" in source:
                parser.error("Choose a nonempty script up to 256 KiB.")
            job.update(language=language, source=source.decode("utf-8"))
        except (OSError, UnicodeError):
            parser.error("Cannot read the selected script as UTF-8.")
    env = {k: os.environ[k] for k in ("HOME", "PATH", "USER", "SSH_AUTH_SOCK") if k in os.environ}
    try:
        result = subprocess.run(
            command,
            input=json.dumps(job).encode(),
            env=env,
            timeout=timeout + 22,
            capture_output=True,
        )
    except (OSError, subprocess.TimeoutExpired):
        print("SSH unavailable or timed out.", file=sys.stderr)
        return 1
    if result.returncode == 255:
        print("SSH failed. Check network, authentication and host key.", file=sys.stderr)
        return 255
    if args.mode == "run":
        sys.stdout.buffer.write(result.stdout)
        sys.stderr.buffer.write(result.stderr)
        return result.returncode
    try:
        response = json.loads(result.stdout)
        version = response["python"]
        expected = dict(host=host, python=version, sum=55, sum_squares=385)
        if result.returncode or response != expected or not re.fullmatch(r"\d+\.\d+\.\d+", version):
            raise ValueError("Unexpected result")
    except (ValueError, TypeError, KeyError):
        print("Remote hostname, interpreter or calculation check failed.", file=sys.stderr)
        return 1
    print(json.dumps({"ok": True, **expected}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
