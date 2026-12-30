"""A reproducible local calculation with explicitly simulated review stages."""

import json
from datetime import datetime, timedelta, timezone

from examples.queue_study import study


def demo_task():
    result = study()
    fifo = result["fifo12"]["finish"]
    longest = result["lpt12"]["finish"]
    high = result["lpt15"]["finish"]
    blocked = result["lpt12"]["ram_head_block_min"]
    percent = result["lpt_vs_fifo_pct"]
    # Fixed timestamps make each offline replay identical. They are illustrative.
    start = datetime(2025, 1, 1, 12, tzinfo=timezone.utc)

    def stamp(seconds):
        return (start + timedelta(seconds=seconds)).isoformat().replace("+00:00", "Z")

    events = []

    def add(actor, label, begin, end, body, verdict=""):
        events.append(
            dict(
                actor=actor,
                label=label,
                started=stamp(begin),
                finished=stamp(end),
                text=body,
                verdict=verdict,
                status="done",
            )
        )

    add(
        "codex",
        "Plan the comparison",
        0,
        3,
        "Compare seven batches with three worker slots. Start with 12 GiB of memory. "
        "Measure the finish time and count minutes when a queued job has to wait for memory.",
    )
    add("remote", "Local scheduling simulation", 3, 4, json.dumps(result, separators=(",", ":")))
    add(
        "codex",
        "Independent analysis",
        4,
        9,
        f"At 12 GiB, FIFO finishes in {fifo} minutes. Longest first takes {longest} minutes. "
        f"The increase is ({longest} − {fifo}) / {fifo} = {percent:g}%.",
    )
    add(
        "claude",
        "Independent analysis",
        4,
        12,
        "The scheduler cannot skip the first waiting job. B waits for memory from minute 12 to 21, "
        f"then E waits from minute 21 to 29. That adds up to {blocked} minutes with an idle slot.",
    )
    add(
        "codex",
        "Compare independent answers",
        12,
        16,
        f"The {blocked} blocked minutes and {longest - fifo} extra minutes measure different things. "
        f"At 15 GiB, longest first finishes in {high} minutes.",
    )
    add(
        "claude",
        "Check the arithmetic",
        16,
        20,
        "Recomputed the percentages and the blocking intervals. The conclusion applies to this "
        "queue and its strict ordering rule. Real machine performance was not measured.",
        "PASS",
    )
    add(
        "codex",
        "Summarize the decision",
        20,
        23,
        f"**Use FIFO at 12 GiB.** It saves {longest - fifo} minutes on this workload. "
        f"With 15 GiB, longest first finishes in {high} minutes.\n\n"
        "| Policy | Limit | Finish | Blocked |\n| --- | --- | --- | --- |\n"
        f"| FIFO | 12 GiB | {fifo} min | 0 min |\n"
        f"| Longest first | 12 GiB | {longest} min | {blocked} min |\n"
        f"| Longest first | 15 GiB | {high} min | 0 min |\n\n"
        "All seven batches were simulated locally. The agent responses are scripted.",
    )
    return dict(
        id="D-000001",
        demo=True,
        mode="parallel",
        title="Should the longest batch run first?",
        started=stamp(0),
        finished=stamp(23),
        saved=0,
        status="done",
        models={},
        events=events,
    )
