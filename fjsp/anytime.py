"""Wall-clock-limited runs of the randomized scheduling methods."""

from __future__ import annotations

import random
import time

from .bounds import lb_headtail
from .checker import check_schedule
from .decoder import best_dispatch, list_schedule
from .instance import Instance
from .randomized import (
    BasePolicy,
    PartialState,
    RemainingLoadLP,
    assignment_lp,
    dependent_rounding,
    independent_rounding,
    lst_rounding,
    random_delay_trial,
    rollout,
    work_remaining,
)
from .schedule import Schedule


def left_shift_incumbent(inst: Instance, s: Schedule) -> Schedule:
    pref = {(o.job, o.index): o.machine for o in s.operations}
    order = {(o.job, o.index): (o.start, o.end) for o in s.operations}
    return list_schedule(inst, lambda j, k: order[(j, k)], machine_pref=pref,
                         machine_rule="preferred", method=s.method)


def value_at(trace: list[dict], t: float):
    """Best recorded makespan at or before time t, or None."""
    best = None
    for e in trace:
        if e["time"] <= t and (best is None or e["makespan"] < best):
            best = e["makespan"]
    return best


def timed_randomized(inst: Instance, method: str, time_limit: float, seed: int = 0,
                     policy: BasePolicy | None = None) -> dict:
    """Run one randomized method until the wall-clock limit.

    The clock includes preprocessing. Only schedules completed by the deadline
    are kept. Rollout restarts from the root after every pass and keeps the
    incumbent across restarts. Each new incumbent of rollout and random
    sampling is also left-shifted, inside the same time limit.
    """
    if method not in ("rollout", "random_sampling", "random_delays"):
        raise ValueError(f"unknown method {method}")
    t0 = time.perf_counter()
    deadline = t0 + time_limit
    rng = random.Random(seed)
    policy = policy or BasePolicy(temperature=0.05, machine_temperature=0.3)
    best: Schedule | None = None
    trace: list[dict] = []
    iterations = 0
    restarts = 0

    def offer(s: Schedule, shift: bool = False) -> None:
        nonlocal best
        now = time.perf_counter()
        if now > deadline:
            return
        improved = best is None or s.makespan < best.makespan
        if shift and improved:
            ls = left_shift_incumbent(inst, s)
            shifted_at = time.perf_counter()
            if ls.makespan < s.makespan and shifted_at <= deadline:
                check_schedule(inst, ls, raise_on_error=True)
                best = ls
                trace.append({"time": shifted_at - t0, "makespan": ls.makespan})
                return
        if improved:
            check_schedule(inst, s, raise_on_error=True)
            now = time.perf_counter()
            if now <= deadline:
                best = s
                trace.append({"time": now - t0, "makespan": s.makespan})

    if method == "rollout":
        lp = RemainingLoadLP(inst)
        while time.perf_counter() < deadline:
            r = rollout(inst, budget=10**9, seed=rng.randrange(2**31), samples=3,
                        top_ops=4, machines_per_op=2, prune=True, policy=policy, lp=lp,
                        deadline=deadline, initial=best,
                        on_improvement=lambda s: offer(s, shift=True))
            restarts += 1
            iterations += r.base_policy_calls
    elif method == "random_sampling":
        mwkr = work_remaining(inst)
        root = PartialState(inst)
        while time.perf_counter() < deadline:
            s = policy.complete(root, mwkr, rng).schedule("random_sampling")
            iterations += 1
            offer(s, shift=True)
    else:
        H = int(best_dispatch(inst).makespan)
        lb, _ = lb_headtail(inst, H)
        x = assignment_lp(inst, float(lb))["x"]
        x_load = assignment_lp(inst, float(lb), job_length_limits=False)["x"]
        lst, _ = lst_rounding(inst, x_load)
        while time.perf_counter() < deadline:
            v = iterations % 3
            if v == 0:
                a = lst
            elif v == 1:
                a = dependent_rounding(inst, x, rng)[0]
            else:
                a = independent_rounding(inst, x, rng)
            tr = random_delay_trial(inst, a, 0.5, rng)
            iterations += 1
            if not (tr["flat_feasible"] and tr["shifted_feasible"]):
                raise RuntimeError("infeasible random-delay schedule")
            f, sh = tr["flat_schedule"], tr["shifted_schedule"]
            offer(sh if sh.makespan <= f.makespan else f)

    return {
        "schedule": best,
        "makespan": None if best is None else best.makespan,
        "trace": trace,
        "runtime": time.perf_counter() - t0,
        "iterations": iterations,
        "restarts": restarts,
    }
