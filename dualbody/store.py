import datetime as dt
import json
import os
import re
import secrets
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"


def utc_now():
    return (
        dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    )


def atomic(path, obj):
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".saving-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=2)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def load_json(path, fallback=None):
    if not path.exists() or path.is_symlink():
        return fallback
    return json.loads(path.read_text(encoding="utf-8"))


def monitor_view(info):
    view = {k: info[k] for k in ("id", "title", "mode", "started", "finished", "status", "saved")}
    view["events"] = []
    view["models"] = {}
    # Only expose a shared task ID if details are enabled and it also occurs
    # in the already visible answer. Never copy the memory text or scope.
    used = {
        tid
        for read in info.get("memory", {}).get("read", {}).values()
        for tid in read.get("ids", [])
        if re.fullmatch(r"D-[0-9A-F]{6}", tid)
    }
    for e in info["events"]:
        out = {k: e[k] for k in ("actor", "label", "started", "finished", "status", "verdict")}
        actor = e["actor"]
        model = e.get("model", "")
        if (
            (actor == "codex" and model.startswith("gpt-"))
            or (actor == "claude" and model.startswith("claude-"))
        ) and re.fullmatch(r"[a-z0-9.-]{1,64}", model):
            view["models"][actor] = model
        if info["share_details"]:
            out["text"] = e["text"]
            out["model"] = e.get("model", "")
            if e["actor"] in ("codex", "claude"):
                out["references"] = sorted(tid for tid in used if tid in e["text"])
        else:
            out["text"] = "This response is stored in the local report." if e["text"] else ""
        view["events"].append(out)
    return view


class Record:
    """All raw answers remain in the private report. Serve only selected fields."""

    def __init__(self, home, title, mode, visible=False):
        self.home = home
        self.lock = threading.RLock()
        self.id = "D-" + secrets.token_hex(3).upper()
        folder = home / "runs" / self.id
        folder.mkdir(mode=0o700, parents=True, exist_ok=False)
        self.path = folder / "results.json"
        self.info = dict(
            id=self.id,
            title=title,
            mode=mode,
            started=utc_now(),
            finished=None,
            status="running",
            saved=0,
            events=[],
            share_details=visible,
        )
        self.flush()

    def flush(self):
        with self.lock:
            atomic(self.path, self.info)
            atomic(self.home / "monitor" / (self.id + ".json"), monitor_view(self.info))

    def start(self, actor, label):
        with self.lock:
            e = dict(
                actor=actor,
                label=label,
                started=utc_now(),
                finished=None,
                status="running",
                text="",
                verdict="",
            )
            self.info["events"].append(e)
            self.flush()
            print(f"[{actor}] {label}", flush=True)
            return e

    def end(self, e, text, verdict="", model="", status=None):
        with self.lock:
            e.update(
                text=text,
                model=model,
                verdict=verdict,
                finished=utc_now(),
                status=status or ("revise" if verdict == "REVISE" else "done"),
            )
            self.flush()

    def finish(self, status, **fields):
        with self.lock:
            self.info.update(status=status, finished=utc_now(), **fields)
            if status == "error":
                for e in self.info["events"]:
                    if e["status"] == "running":
                        e.update(
                            status="error", finished=utc_now(), text="This step did not finish."
                        )
            self.flush()
