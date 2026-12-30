"""Feasibility checker and objective evaluation.

Every schedule produced by any method is passed through :func:`check_schedule`.
"""

from __future__ import annotations

from .instance import Instance
from .schedule import Schedule


class InfeasibleSchedule(Exception):
    pass


def check_schedule(inst: Instance, sched: Schedule, raise_on_error: bool = False) -> list[str]:
    """Return a list of violations (empty if the schedule is feasible)."""
    errors: list[str] = []
    seen: dict[tuple[int, int], object] = {}
    for o in sched.operations:
        key = (o.job, o.index)
        if not (0 <= o.job < inst.n_jobs and 0 <= o.index < len(inst.jobs[o.job])):
            errors.append(f"unknown operation {key}")
            continue
        if key in seen:
            errors.append(f"operation {key} scheduled more than once")
        seen[key] = o
        op = inst.op(o.job, o.index)
        if o.machine not in op.machines:
            errors.append(f"operation {key} assigned to ineligible machine {o.machine}")
            continue
        if o.start < 0:
            errors.append(f"operation {key} starts before time 0")
        if o.end - o.start != op.machines[o.machine]:
            errors.append(
                f"operation {key} on machine {o.machine} has duration {o.end - o.start}, "
                f"expected {op.machines[o.machine]}"
            )
    for j, ops in enumerate(inst.jobs):
        for k in range(len(ops)):
            if (j, k) not in seen:
                errors.append(f"operation {(j, k)} is not scheduled")

    # job precedences
    for j, ops in enumerate(inst.jobs):
        for k in range(1, len(ops)):
            a, b = seen.get((j, k - 1)), seen.get((j, k))
            if a is not None and b is not None and b.start < a.end:
                errors.append(f"precedence violated in job {j}: op {k} starts before op {k - 1} ends")

    # machine capacity (+ sequence-dependent setups if the instance defines them)
    for m in range(inst.n_machines):
        seq = sched.on_machine(m)
        for a, b in zip(seq, seq[1:]):
            setup = 0
            if inst.setup_times is not None:
                setup = inst.setup_times.get(m, {}).get(
                    (inst.op_ids[(a.job, a.index)], inst.op_ids[(b.job, b.index)]), 0
                )
            if b.start < a.end + setup:
                errors.append(
                    f"overlap on machine {m}: {(a.job, a.index)} ends {a.end}, "
                    f"{(b.job, b.index)} starts {b.start} (setup {setup})"
                )
    if errors and raise_on_error:
        raise InfeasibleSchedule("; ".join(errors))
    return errors


def evaluate(inst: Instance, sched: Schedule) -> dict:
    """Check feasibility and return makespan and total weighted tardiness."""
    errors = check_schedule(inst, sched)
    return {
        "feasible": not errors,
        "errors": errors,
        "makespan": sched.makespan,
        "weighted_tardiness": sched.weighted_tardiness(inst),
    }
