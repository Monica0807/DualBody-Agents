"""Deterministic image-QC batch simulation. No files, network, clock or host data.
All jobs arrive at t=0. Non-preemptive, strict queue head, no backfilling.
The time intervals are half-open. Memory remains allocated throughout each job.
"""
import json

SLOTS = 3
# Job -> (runtime in minutes, peak reservation in GiB).
JOBS = {"A": (12, 3), "B": (8, 7), "C": (13, 2), "D": (7, 2),
        "E": (3, 7), "F": (11, 2), "G": (10, 6)}


def simulate(order, limit):
    assert sorted(order) == sorted(JOBS)
    assert all(minutes > 0 and 0 < ram <= limit for minutes, ram in JOBS.values())
    pending = list(order)
    running = {}
    intervals = {}
    now = peak = blocked = 0
    while pending or running:
        used = sum(JOBS[j][1] for j in running)
        while pending and len(running) < SLOTS:
            j = pending[0]
            duration, ram = JOBS[j]
            if used + ram > limit:
                break
            pending.pop(0)
            used += ram
            intervals[j] = [now, now + duration]
            running[j] = now + duration
        assert running and len(running) <= SLOTS and used <= limit
        peak = max(peak, used)
        end = min(running.values())
        if pending and len(running) < SLOTS:
            # Count wall-clock minutes, not the sum of idle slot-minutes.
            assert used + JOBS[pending[0]][1] > limit
            blocked += end - now
        running = {j: t for j, t in running.items() if t > end}
        now = end
    return dict(finish=now, peak=peak, ram_head_block_min=blocked, slots=intervals)


def study():
    fifo = list(JOBS)
    lpt = sorted(fifo, key=lambda j: -JOBS[j][0])
    a = simulate(fifo, 12)
    b = simulate(lpt, 12)
    more = simulate(lpt, 15)
    return dict(synthetic=True, max_parallel=SLOTS, job_min_GiB=JOBS,
                fifo12=a, lpt12=b, lpt_vs_fifo_pct=round(100 * (b["finish"] - a["finish"]) / a["finish"], 2),
                lpt15=dict(finish=more["finish"], peak=more["peak"],
                           ram_head_block_min=more["ram_head_block_min"]))


if __name__ == "__main__":
    print(json.dumps(study(), separators=(",", ":")))
