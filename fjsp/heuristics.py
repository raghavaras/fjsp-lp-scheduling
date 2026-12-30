"""Heuristics built on the LP relaxation of the time-indexed model.

lp_rounding
    Solve the LP relaxation. For every operation compute
      * its fractional machine assignment  sum_t x[o, m, t];
      * its mean start time (an LP "alpha-point"-style priority).
    Candidate schedules are built with the list-scheduling decoder using
    several priority rules derived from the LP (mean start, mean completion,
    alpha-points for alpha in {0.3, 0.5, 0.9}) and several machine choices
    (earliest finish, or the machine with the largest fractional assignment),
    plus a few randomised-rounding samples of the machine assignment.
    The best feasible candidate is returned.

relax_and_fix
    Rolling-horizon relax-and-fix. The horizon is split into time windows.
    Windows are processed from the start of the horizon to the end: the start
    variables that fall in the current window are made integer, later windows
    stay relaxed, earlier windows are fixed to the values found. This mirrors
    model-predictive control: decide the near future, keep the far future
    relaxed, roll forward.

lp_lns
    LP-guided large neighbourhood search. Starting from the best schedule
    found so far, a subset of operations is freed (chosen around operations
    whose LP start time is fractional or far from the schedule, plus a random
    neighbourhood), the rest are fixed, and the resulting smaller MILP is
    re-optimised with the time-indexed model. Accepted if it improves.
"""

from __future__ import annotations

import math
import random
import time

import highspy
import numpy as np

from .checker import check_schedule
from .decoder import best_dispatch, dispatch, list_schedule
from .instance import Instance
from .models import TimeIndexedModel, solve_time_indexed
from .schedule import Schedule, ScheduledOperation


def objective_value(inst: Instance, s: Schedule, objective: str) -> float:
    return float(s.makespan) if objective == "makespan" else float(s.weighted_tardiness(inst))


def _better(inst, a: Schedule | None, b: Schedule | None, objective: str) -> Schedule | None:
    if a is None:
        return b
    if b is None:
        return a
    ka = (objective_value(inst, a, objective), a.makespan)
    kb = (objective_value(inst, b, objective), b.makespan)
    return a if ka <= kb else b


def compute_horizon(inst: Instance, objective: str = "makespan") -> tuple[int, Schedule]:
    """Horizon = makespan of the best dispatch-rule schedule (valid upper bound)."""
    s = best_dispatch(inst, objective="makespan")
    return int(s.makespan), s


# ----------------------------------------------------------------------
# LP relaxation
# ----------------------------------------------------------------------

def solve_lp(inst: Instance, horizon: int, objective: str = "makespan", time_limit: float | None = 120.0):
    t0 = time.perf_counter()
    model = TimeIndexedModel(inst, horizon, objective)
    res = solve_time_indexed(inst, horizon, objective, relax=True, time_limit=time_limit, model=model)
    res.runtime = time.perf_counter() - t0
    return model, res


def _alpha_point(starts: np.ndarray, probs: np.ndarray, alpha: float) -> float:
    order = np.argsort(starts, kind="stable")
    cum = 0.0
    for i in order:
        cum += probs[i]
        if cum >= alpha - 1e-9:
            return float(starts[i])
    return float(starts[order[-1]])


def lp_rounding(
    inst: Instance,
    model: TimeIndexedModel,
    x: np.ndarray,
    objective: str = "makespan",
    n_random: int = 20,
    seed: int = 0,
) -> tuple[Schedule, dict]:
    stats = model.lp_statistics(x)
    rng = random.Random(seed)
    priorities = {
        "mean_start": lambda j, k: (stats[(j, k)]["mean_start"],),
        "mean_completion": lambda j, k: (stats[(j, k)]["mean_completion"],),
    }
    for a in (0.3, 0.5, 0.9):
        priorities[f"alpha_{a}"] = (lambda a: lambda j, k: (_alpha_point(stats[(j, k)]["starts"], stats[(j, k)]["probs"], a),))(a)

    best_assign = {jk: max(st["assign"], key=lambda m: (st["assign"][m], -m)) for jk, st in stats.items()}

    candidates: list[tuple[str, Schedule]] = []
    for pname, pr in priorities.items():
        for mrule in ("earliest_finish", "preferred"):
            for respect in (False, True):
                s = list_schedule(
                    inst, pr, machine_pref=best_assign, machine_rule=mrule, respect_order=respect
                )
                candidates.append((f"{pname}|{mrule}|{'noinsert' if respect else 'insert'}", s))

    # randomised rounding of machine assignments, LP mean-start priority
    ops = list(stats)
    for r in range(n_random):
        pref = {}
        for jk in ops:
            assign = stats[jk]["assign"]
            ms = sorted(assign)
            w = [max(assign[m], 0.0) for m in ms]
            if sum(w) <= 0:
                pref[jk] = ms[0]
            else:
                pref[jk] = rng.choices(ms, weights=w, k=1)[0]
        pname = "mean_start" if r % 2 == 0 else "mean_completion"
        for mrule in ("preferred", "earliest_finish"):
            s = list_schedule(inst, priorities[pname], machine_pref=pref, machine_rule=mrule)
            candidates.append((f"random{r}|{pname}|{mrule}", s))

    best = None
    best_name = None
    n_feas = 0
    for name, s in candidates:
        if check_schedule(inst, s):
            continue
        n_feas += 1
        if best is None or (objective_value(inst, s, objective), s.makespan) < (
            objective_value(inst, best, objective),
            best.makespan,
        ):
            best, best_name = s, name
    if best is None:
        raise RuntimeError("LP rounding produced no feasible schedule")
    best.method = "lp_rounding"
    return best, {"candidates": len(candidates), "feasible_candidates": n_feas, "best_candidate": best_name}


# ----------------------------------------------------------------------
# Relax-and-fix
# ----------------------------------------------------------------------

def relax_and_fix(
    inst: Instance,
    horizon: int,
    objective: str = "makespan",
    n_windows: int = 4,
    time_limit: float = 60.0,
    model: TimeIndexedModel | None = None,
    fallback: Schedule | None = None,
    window_time_limit: float | None = None,
) -> tuple[Schedule, dict]:
    """Rolling-horizon relax-and-fix on the time-indexed model.

    Robustness:
      * every window gets its own time limit (by default the remaining time
        split evenly over the remaining windows, unused time carries over);
      * if a window stops at its time limit, its incumbent is kept when it is
        integral and feasible, otherwise the procedure stops;
      * the schedule extracted at the end is checked; if anything fails, the
        best fallback schedule (e.g. the best of dispatch and LP rounding) is
        returned instead, so the method always returns a feasible schedule.
    """
    t0 = time.perf_counter()
    if fallback is None:
        fallback = best_dispatch(inst, objective="makespan" if objective == "makespan" else "tardiness")
    model = model or TimeIndexedModel(inst, horizon, objective)
    h = model.highs(relax=True, time_limit=None)
    # window subproblems are MIPs: let HiGHS choose the LP algorithm
    h.setOptionValue("solver", "choose")
    T = model.T
    edges = [int(round(i * T / n_windows)) for i in range(n_windows + 1)]
    log: list[dict] = []
    info: dict = {"windows": log, "fallback_used": False, "fallback_method": fallback.method}

    def finish(sched: Schedule | None, status: str) -> tuple[Schedule, dict]:
        if sched is not None and not check_schedule(inst, sched):
            info["status"] = status
            info["runtime"] = time.perf_counter() - t0
            return sched, info
        fb = Schedule(list(fallback.operations), method="relax_and_fix", info={"fallback": fallback.method})
        info["status"] = status
        info["fallback_used"] = True
        info["runtime"] = time.perf_counter() - t0
        return fb, info

    sol = None
    for w in range(n_windows):
        remaining = time_limit - (time.perf_counter() - t0)
        if remaining <= 0.2:
            log.append({"window": w, "status": "time limit before window"})
            return finish(None, "time_limit")
        share = remaining / (n_windows - w)
        wl = min(remaining, window_time_limit if window_time_limit is not None else share)
        lo, hi = edges[w], edges[w + 1]
        cols = np.where((model.col_t >= lo) & (model.col_t < hi))[0].astype(np.int32)
        if len(cols):
            h.changeColsIntegrality(len(cols), cols, np.ones(len(cols), dtype=np.uint8))
        h.setOptionValue("time_limit", float(max(wl, 0.1)))
        h.run()
        status = h.modelStatusToString(h.getModelStatus())
        pstat = h.getInfo().primal_solution_status
        has_sol = len(h.getSolution().col_value) > 0 and pstat == highspy.kSolutionStatusFeasible
        sol = np.array(h.getSolution().col_value) if has_sol else None
        integral = sol is not None and (len(cols) == 0 or np.all(np.abs(sol[cols] - np.round(sol[cols])) < 1e-5))
        log.append({"window": w, "range": [lo, hi], "status": status, "integer_vars": int(len(cols)),
                    "limit": round(wl, 2), "incumbent": bool(integral)})
        if sol is None or not integral or status not in ("Optimal", "Time limit reached"):
            return finish(None, f"window {w}: {status}, no integral incumbent")
        if w < n_windows - 1:
            # fix the current-window variables and relax them again
            vals = np.round(sol[cols])
            if len(cols):
                h.changeColsBounds(len(cols), cols, vals, vals)
                h.changeColsIntegrality(len(cols), cols, np.zeros(len(cols), dtype=np.uint8))
    sched = model.extract_schedule(np.round(sol), method="relax_and_fix")
    return finish(sched, log[-1]["status"] if log else "")


# ----------------------------------------------------------------------
# LP-guided LNS
# ----------------------------------------------------------------------

def lp_lns(
    inst: Instance,
    start: Schedule,
    horizon: int,
    objective: str = "makespan",
    time_limit: float = 30.0,
    destroy_fraction: float = 0.3,
    sub_time_limit: float = 5.0,
    lp_x: np.ndarray | None = None,
    model: TimeIndexedModel | None = None,
    seed: int = 0,
) -> tuple[Schedule, dict]:
    """Fix-and-optimise large neighbourhood search on the time-indexed model.

    The horizon is the makespan of the starting schedule when minimising the
    makespan cannot exceed it... (the model horizon is max(horizon, start makespan)).
    """
    t0 = time.perf_counter()
    rng = random.Random(seed)
    H = max(horizon, start.makespan)
    model = model if (model is not None and model.T == H and model.objective == objective) else TimeIndexedModel(inst, H, objective)
    h = model.highs(relax=False, time_limit=sub_time_limit)
    current = start
    # the LP solution can come from a model with a different horizon; only use it if it matches
    if lp_x is not None and len(lp_x) < model.n_cols:
        lp_x = None
    stats = model.lp_statistics(lp_x) if lp_x is not None else None
    ops = model.ops
    n_iter = 0
    n_improved = 0
    log = []

    def col_of(o: ScheduledOperation) -> int | None:
        oi = model.op_pos[(o.job, o.index)]
        cols = model.op_mach_cols.get((oi, o.machine))
        if cols is None:
            return None
        hit = np.where(model.col_t[cols] == o.start)[0]
        return int(cols[hit[0]]) if len(hit) else None

    while True:
        remaining = time_limit - (time.perf_counter() - t0)
        if remaining <= 0.2:
            break
        n_iter += 1
        by = current.by_key()
        # score operations by disagreement with the LP mean start
        if stats is not None:
            score = {jk: abs(by[jk].start - stats[jk]["mean_start"]) for jk in ops}
        else:
            score = {jk: rng.random() for jk in ops}
        n_free = max(2, int(round(destroy_fraction * len(ops))))
        ranked = sorted(ops, key=lambda jk: -score[jk])
        pool = ranked[: max(n_free, len(ops) // 2)]
        seed_op = rng.choice(pool)
        # neighbourhood: operations close in time to the seed on any machine, plus successors in the job
        s0 = by[seed_op]
        near = sorted(ops, key=lambda jk: abs(by[jk].start - s0.start))
        free = set(near[:n_free])
        free.add(seed_op)
        for jk in list(free):  # free the rest of the job with some probability to allow resequencing
            j, k = jk
            if rng.random() < 0.5 and k + 1 < len(inst.jobs[j]):
                free.add((j, k + 1))
        # fix all other operations to their current start/machine
        fix_cols = []
        ok = True
        for jk in ops:
            if jk in free:
                continue
            c = col_of(by[jk])
            if c is None:
                ok = False
                break
            fix_cols.append(c)
        if not ok:
            break
        fix_cols = np.array(fix_cols, dtype=np.int32)
        ones = np.ones(len(fix_cols))
        h.changeColsBounds(len(fix_cols), fix_cols, ones, ones)
        h.setOptionValue("time_limit", float(min(sub_time_limit, remaining)))
        h.run()
        status = h.modelStatusToString(h.getModelStatus())
        sol = np.array(h.getSolution().col_value) if len(h.getSolution().col_value) else None
        improved = False
        if sol is not None and status in ("Optimal", "Time limit reached"):
            cand = model.extract_schedule(sol, method="lp_lns")
            if cand is not None and not check_schedule(inst, cand):
                if (objective_value(inst, cand, objective), cand.makespan) < (
                    objective_value(inst, current, objective),
                    current.makespan,
                ):
                    current = cand
                    improved = True
                    n_improved += 1
        # unfix
        h.changeColsBounds(len(fix_cols), fix_cols, np.zeros(len(fix_cols)), ones)
        log.append({"iter": n_iter, "freed": len(free), "status": status, "improved": improved,
                    "value": objective_value(inst, current, objective)})
        if status not in ("Optimal", "Time limit reached"):
            break
    current = Schedule(list(current.operations), method="lp_lns")
    return current, {"runtime": time.perf_counter() - t0, "iterations": n_iter, "improvements": n_improved, "log": log}
