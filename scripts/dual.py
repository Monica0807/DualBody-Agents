#!/usr/bin/env python3
"""Command-line entry point for DualBody."""

import argparse
import fcntl
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import ProxyHandler, build_opener

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dualbody.clients import CLAUDE_MODELS, DEFAULT_CLAUDE, EXAMPLE
from dualbody.dashboard import serve
from dualbody.demo import demo_task
from dualbody.runner import EXAMPLE_TASK, EXAMPLE_TITLE, MODES, Job, counts, status
from dualbody.shared_memory import Library, manage, memory_parser, validate_scope
from dualbody.store import DATA, ROOT, atomic

LIVE_PORT = 8786
DEMO_PORT = 8787


def port(value):
    n = int(value)
    if not 1024 <= n <= 65535:
        raise argparse.ArgumentTypeError("Choose a port between 1024 and 65535.")
    return n


def alive(url):
    try:
        with build_opener(ProxyHandler({})).open(url + "/api/state", timeout=1) as r:
            info = json.load(r)
            return info.get("app") == "DualBody" and info.get("demo") is False
    except (OSError, ValueError, AttributeError):
        return False


def dashboard(args):
    url = f"http://127.0.0.1:{args.port}"
    if not alive(url):
        cmd = [
            sys.executable,
            "-I",
            "-B",
            str(Path(__file__).resolve()),
            "serve",
            "--port",
            str(args.port),
        ]
        if args.no_quotas:
            cmd.append("--no-quotas")
        with (DATA / "server.log").open("ab") as log:
            child = subprocess.Popen(
                cmd,
                cwd=ROOT,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=log,
                start_new_session=True,
            )
        for _ in range(50):
            time.sleep(0.1)
            if child.poll() is not None:
                raise RuntimeError(f"Could not start the dashboard. Check port {args.port}.")
            if alive(url):
                atomic(DATA / "server.json", {"pid": child.pid, "port": args.port})
                break
        else:
            child.terminate()
            raise RuntimeError("Dashboard did not become ready.")
    print(url + "/", flush=True)


def parser():
    p = argparse.ArgumentParser(description="DualBody · Codex and Claude Code")
    sub = p.add_subparsers(dest="command", required=True)
    demo = sub.add_parser("demo", help="Run an offline example with scripted responses")
    demo.add_argument("--port", type=port, default=DEMO_PORT)
    demo.add_argument("--json", action="store_true", help="Print the offline trace and exit")
    for cmd, label in [
        ("serve", "Run the live dashboard in the foreground"),
        ("dashboard", "Start or find a background dashboard"),
    ]:
        s = sub.add_parser(cmd, help=label)
        s.add_argument("--port", type=port, default=LIVE_PORT)
        s.add_argument(
            "--no-quotas", action="store_true", help="Disable account queries on server start"
        )
    sub.add_parser("status", help="Check CLI sign-ins and the optional SSH worker")
    memory_parser(sub)
    for name in ("run", "example"):
        s = sub.add_parser(
            name, help="Run a task" if name == "run" else "Run the live scheduling example over SSH"
        )
        s.add_argument("--mode", choices=MODES, default="duo")
        s.add_argument(
            "--claude-model",
            choices=CLAUDE_MODELS,
            default=DEFAULT_CLAUDE,
            help="Claude model for this run (default: opus)",
        )
        s.add_argument(
            "--retries",
            type=int,
            choices=range(4),
            default=1,
            help="Maximum revisions after review",
        )
        if name == "example":
            s.set_defaults(
                task=EXAMPLE_TASK,
                title=EXAMPLE_TITLE,
                show_details=True,
                example=True,
                remote_script=EXAMPLE,
                share_output=True,
                workspace=None,
                write=False,
                no_memory=False,
                memory_scope="queue-demo",
            )
        else:
            s.set_defaults(example=False)
            s.add_argument("task", help="Task text or - for standard input")
            s.add_argument(
                "--workspace", type=Path, help="Local directory accessible to the Codex worker"
            )
            s.add_argument(
                "--write", action="store_true", help="Let Codex edit the specified workspace"
            )
            s.add_argument(
                "--remote-script", type=Path, help="Trusted Python or R file to run on the SSH host"
            )
            s.add_argument(
                "--share-output",
                action="store_true",
                help="Share up to 4 KiB of remote stdout with the models",
            )
            s.add_argument("--title", help="Non-sensitive dashboard title")
            s.add_argument(
                "--show-details",
                action="store_true",
                help="Show stage responses on the desktop dashboard",
            )
            g = s.add_mutually_exclusive_group()
            g.add_argument("--memory-scope", type=validate_scope)
            g.add_argument(
                "--no-memory", action="store_true", help="Skip shared memory reads and writes"
            )
    return p


def main():
    os.umask(0o077)
    args = parser().parse_args()
    if args.command == "demo":
        if args.json:
            print(json.dumps(demo_task(), indent=2))
        else:
            serve(port=args.port, demo=True)
        return 0
    if DATA.is_symlink():
        raise RuntimeError("Refusing to use a symlink as the data directory.")
    DATA.mkdir(mode=0o700, exist_ok=True)
    if args.command == "serve":
        serve(port=args.port, no_quotas=args.no_quotas)
        return 0
    if args.command == "dashboard":
        dashboard(args)
        return 0
    if args.command == "memory" and args.action not in ("remember", "forget"):
        return manage(DATA, args)
    with (DATA / "team.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("Another task is running. Check the dashboard.") from None
        if args.command == "memory":
            result = manage(DATA, args)
            counts(Library(DATA))
            return result
        with tempfile.TemporaryDirectory(prefix="dualbody-") as directory:
            tmp = Path(directory)
            if args.command == "status":
                checks = status(DATA, tmp)
                for k, v in checks.items():
                    print(k, "ready" if v else "unavailable")
                counts(Library(DATA))
                return int(not all(checks.values()))
            if args.task == "-":
                args.task = sys.stdin.read(16385)
            if not args.no_memory:
                counts(Library(DATA))
            job = Job(args, tmp)
            code, answer = job.run()
            print(
                "Finished" if not code else "Needs review",
                job.rec.id,
                "· shared notes:",
                job.rec.info["saved"],
            )
            print(answer)
            return code


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
    except (ValueError, RuntimeError, KeyError, OSError) as e:
        print("Error:", str(e)[:180], file=sys.stderr)
        sys.exit(1)
