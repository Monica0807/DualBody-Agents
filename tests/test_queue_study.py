"""Minute-by-minute audit independent of the event-driven simulation."""

import unittest

from examples.queue_study import JOBS, SLOTS, simulate, study


class QueueStudyTests(unittest.TestCase):
    def test_resource_bounds_and_strict_order(self):
        fifo = list(JOBS)
        lpt = sorted(fifo, key=lambda j: -JOBS[j][0])
        for order, limit, expected in [
            (fifo, 12, (25, 12, 0)),
            (lpt, 12, (32, 11, 17)),
            (lpt, 15, (23, 15, 0)),
        ]:
            result = simulate(order, limit)
            slots = result["slots"]
            self.assertEqual(sorted(slots, key=lambda j: slots[j][0]), order)
            for j, (a, b) in slots.items():
                self.assertEqual(b - a, JOBS[j][0])
            end = max(b for a, b in slots.values())
            peak = blocked = 0
            for t in range(end):
                active = [j for j, (a, b) in slots.items() if a <= t < b]
                memory = sum(JOBS[j][1] for j in active)
                peak = max(memory, peak)
                self.assertLessEqual(memory, limit)
                self.assertLessEqual(len(active), SLOTS)
                waiting = [j for j in order if slots[j][0] > t]
                if waiting and len(active) < SLOTS:
                    self.assertGreater(memory + JOBS[waiting[0]][1], limit)
                    blocked += 1
            self.assertEqual((end, peak, blocked), expected)
            self.assertEqual(
                (result["finish"], result["peak"], result["ram_head_block_min"]), expected
            )

    def test_summary(self):
        self.assertEqual(study()["lpt_vs_fifo_pct"], 28.0)
        self.assertEqual(study()["lpt15"]["finish"], 23)
