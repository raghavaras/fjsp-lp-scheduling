"""Schedule construction: machine timelines, list scheduling and dispatch rules.

The decoder turns operation priorities (and optionally preferred machine
assignments) into a feasible schedule. It is a serial schedule generation
scheme: the ready operations are the next unscheduled operation of each job;
the ready operation with the best priority is selected and inserted at the
earliest feasible position on one of its eligible machines (gaps left by
earlier insertions can be used, so the schedules are active schedules).
"""

from __future__ import annotations

import bisect
from typing import Callable

from .instance import Instance
from .schedule import Schedule, ScheduledOperation

EPS = 1e-9


class MachineTimeline:
    """Busy intervals of one machine, kept sorted and disjoint."""

    def __init__(self) -> None:
        self.intervals: list[tuple[int, int]] = []

    def earliest_slot(self, release: int, p: int) -> int:
        """Earliest start >= release at which an interval of length p fits."""
        t = release
        i = bisect.bisect_right(self.intervals, (t, float("inf"))) - 1
        if i < 0:
            i = 0
        while i < len(self.intervals):
            s, e = self.intervals[i]
            if e <= t:
                i += 1
                continue
            if t + p <= s:
                return t
            t = max(t, e)
            i += 1
        return t

    def insert(self, start: int, end: int) -> None:
        bisect.insort(self.intervals, (start, end))

    @property
    def end(self) -> int:
        return max((e for _, e in self.intervals), default=0)


def list_schedule(
    inst: Instance,
    priority: Callable[[int, int], tuple] | None = None,
    machine_pref: dict[tuple[int, int], int] | None = None,
    machine_rule: str = "earliest_finish",
    respect_order: bool = False,
    fixed: list[ScheduledOperation] | None = None,
    method: str = "",
) -> Schedule:
    """Build a feasible schedule.

    priority(j, k) returns a sort key; the ready operation with the smallest key
    is scheduled next. Default: job order then operation order.

    machine_rule:
      - "earliest_finish": choose the eligible machine where the operation can
        finish earliest (ties: earliest start, then lowest index).
      - "preferred": use machine_pref[(j, k)] if given, otherwise earliest finish.

    respect_order: if True, an operation may not start before the end of the
    last operation already placed on its machine (non-insertion / permutation
    decoding). Used to follow an LP order on a machine more faithfully.

    fixed: operations already placed (e.g. frozen part of a schedule). Their
    jobs continue from the fixed prefix.
    """
    timelines = [MachineTimeline() for _ in range(inst.n_machines)]
    placed: list[ScheduledOperation] = []
    next_op = [0] * inst.n_jobs
    job_ready = [0] * inst.n_jobs
    fixed_keys = set()
    if fixed:
        for o in fixed:
            timelines[o.machine].insert(o.start, o.end)
            placed.append(o)
            fixed_keys.add((o.job, o.index))
        for j, ops in enumerate(inst.jobs):
            k = 0
            while k < len(ops) and (j, k) in fixed_keys:
                job_ready[j] = max(job_ready[j], placed_end(fixed, j, k))
                k += 1
            next_op[j] = k

    if priority is None:
        priority = lambda j, k: (j, k)

    remaining = inst.n_ops - len(fixed_keys)
    while remaining > 0:
        ready = [j for j in range(inst.n_jobs) if next_op[j] < len(inst.jobs[j])]
        j = min(ready, key=lambda jj: (priority(jj, next_op[jj]), jj, next_op[jj]))
        k = next_op[j]
        op = inst.jobs[j][k]
        best = None
        candidates = list(op.machines)
        if machine_rule == "preferred" and machine_pref is not None and (j, k) in machine_pref:
            pm = machine_pref[(j, k)]
            if pm in op.machines:
                candidates = [pm]
        for m in candidates:
            p = op.machines[m]
            if respect_order:
                s = max(job_ready[j], timelines[m].end)
            else:
                s = timelines[m].earliest_slot(job_ready[j], p)
            cand = (s + p, s, m)
            if best is None or cand < best:
                best = cand
        end, start, m = best
        timelines[m].insert(start, end)
        placed.append(ScheduledOperation(j, k, m, start, end))
        job_ready[j] = end
        next_op[j] += 1
        remaining -= 1
    return Schedule(placed, method=method)


def placed_end(fixed: list[ScheduledOperation], j: int, k: int) -> int:
    for o in fixed:
        if o.job == j and o.index == k:
            return o.end
    raise KeyError((j, k))


# --------------------------------------------------------------------------
# Dispatch-rule priorities
# --------------------------------------------------------------------------

def priority_spt(inst: Instance):
    """Shortest processing time: smallest minimum processing time first."""
    return lambda j, k: (inst.jobs[j][k].min_processing_time,)


def priority_lpt(inst: Instance):
    """Longest processing time first."""
    return lambda j, k: (-inst.jobs[j][k].min_processing_time,)


def priority_mwkr(inst: Instance):
    """Most work remaining: largest sum of minimum processing times of the
    operation and its successors in the job."""
    rem = {}
    for j, ops in enumerate(inst.jobs):
        acc = 0
        for k in reversed(range(len(ops))):
            acc += ops[k].min_processing_time
            rem[(j, k)] = acc
    return lambda j, k: (-rem[(j, k)],)


def priority_fifo(inst: Instance):
    return lambda j, k: (j, k)


def priority_edd(inst: Instance):
    """Earliest due date first (ties: most work remaining)."""
    mwkr = priority_mwkr(inst)
    return lambda j, k: (inst.due_dates[j],) + tuple(mwkr(j, k))


DISPATCH_RULES = {
    "spt": priority_spt,
    "lpt": priority_lpt,
    "mwkr": priority_mwkr,
    "fifo": priority_fifo,
    "edd": priority_edd,
}


def dispatch(inst: Instance, rule: str) -> Schedule:
    if rule not in DISPATCH_RULES:
        raise ValueError(f"unknown dispatch rule {rule}")
    return list_schedule(inst, DISPATCH_RULES[rule](inst), method=rule)


def best_dispatch(inst: Instance, rules=("spt", "lpt", "mwkr", "fifo", "edd"), objective: str = "makespan"):
    """Run several dispatch rules and keep the best schedule for the objective."""
    best = None
    for r in rules:
        s = dispatch(inst, r)
        val = s.makespan if objective == "makespan" else s.weighted_tardiness(inst)
        if best is None or val < best[0]:
            best = (val, s)
    return best[1]
