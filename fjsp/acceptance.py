"""Order acceptance and scheduling on a flexible job shop with a fixed horizon.

Jobs are independent. Job j has a gain g_j and a cost c_j, with net gain
w_j = g_j - c_j, which may be negative. A solution accepts a subset of jobs and
schedules the accepted jobs feasibly so that every accepted job finishes by the
horizon H. Rejected jobs contribute 0. The objective is the total net gain of
the accepted jobs.

As an option, each operation can carry a machine-dependent processing cost
rate_m * p[o, m]; the cost of a job is then c_j plus the processing costs of
its operations on the machines chosen for it, so the net gain of a job depends
on its assignment.

The module reuses the instance model, the list decoder, the checker and the
randomized pieces (dependent rounding, random delays, flattening, left shift)
of the package.
"""

from __future__ import annotations

import json
import math
import random
import time
from dataclasses import dataclass, field
from pathlib import Path

import highspy
import numpy as np

from .bounds import heads_tails
from .checker import check_schedule
from .decoder import MachineTimeline
from .instance import Instance
from .randomized import (
    BasePolicy,
    dependent_rounding,
    flatten,
    left_shift,
    parallel_schedule,
)
from .schedule import Schedule, ScheduledOperation

INF = highspy.kHighsInf
EPS = 1e-7


# ======================================================================
# Data
# ======================================================================


@dataclass
class AcceptanceData:
    gains: list[float]
    costs: list[float]
    rates: list[float] | None = None  # optional machine rates
    seed: int | None = None
    description: str = ""

    @property
    def net(self) -> list[float]:
        return [g - c for g, c in zip(self.gains, self.costs)]

    def to_dict(self) -> dict:
        return {"gains": self.gains, "costs": self.costs, "rates": self.rates,
                "seed": self.seed, "description": self.description}

    @staticmethod
    def from_dict(d: dict) -> "AcceptanceData":
        return AcceptanceData(list(d["gains"]), list(d["costs"]), d.get("rates"),
                              d.get("seed"), d.get("description", ""))


def generate_acceptance_data(inst: Instance, seed: int = 1, gain_range=(0.8, 1.6),
                             cost_range=(0.6, 1.2), scale: float = 1.0) -> AcceptanceData:
    """Synthetic gains and costs, proportional to the minimum work of each job.

    g_j = scale * W_j * U(gain_range), c_j = scale * W_j * U(cost_range), with
    W_j the total minimum processing time of job j, rounded to 2 decimals.
    """
    rng = random.Random(seed)
    gains, costs = [], []
    for j in range(inst.n_jobs):
        W = inst.total_min_work(j)
        gains.append(round(scale * W * rng.uniform(*gain_range), 2))
        costs.append(round(scale * W * rng.uniform(*cost_range), 2))
    desc = (f"g_j = {scale} * W_j * U{tuple(gain_range)}, c_j = {scale} * W_j * U{tuple(cost_range)}, "
            f"W_j = total minimum processing time of job j, seed {seed}")
    return AcceptanceData(gains, costs, None, seed, desc)


def save_acceptance_data(data: AcceptanceData, path: str | Path) -> None:
    Path(path).write_text(json.dumps(data.to_dict(), indent=1))


def load_acceptance_data(path: str | Path) -> AcceptanceData:
    return AcceptanceData.from_dict(json.loads(Path(path).read_text()))


# ======================================================================
# Solutions and checking
# ======================================================================


@dataclass
class AcceptanceSolution:
    accepted: list[int]
    schedule: Schedule
    profit: float
    method: str = ""
    info: dict = field(default_factory=dict)


def job_assignment(inst: Instance, sched: Schedule) -> dict:
    return {(o.job, o.index): o.machine for o in sched.operations}


def job_net(inst: Instance, data: AcceptanceData, j: int, assign: dict | None) -> float:
    """Net gain of job j; with machine rates, depends on the assignment."""
    w = data.gains[j] - data.costs[j]
    if data.rates is not None:
        if assign is None:
            raise ValueError("assignment needed when machine rates are used")
        for k, op in enumerate(inst.jobs[j]):
            m = assign[(j, k)]
            w -= data.rates[m] * op.machines[m]
    return w


def profit_of(inst: Instance, data: AcceptanceData, accepted, sched: Schedule) -> float:
    assign = job_assignment(inst, sched)
    return float(sum(job_net(inst, data, j, assign) for j in accepted))


def check_acceptance(inst: Instance, sched: Schedule, accepted, H: float) -> list[str]:
    """Violations of an acceptance solution (empty list if valid).

    Every operation of every accepted job must be scheduled, no operation of a
    rejected job may be scheduled, precedences and machine capacity must hold
    (checked by fjsp.checker.check_schedule on the accepted jobs), and every
    operation must finish by H.
    """
    errors: list[str] = []
    acc = set(accepted)
    if len(acc) != len(list(accepted)):
        errors.append("accepted list has duplicates")
    present: dict[int, set] = {}
    for o in sched.operations:
        if o.job not in acc:
            errors.append(f"operation of rejected job {o.job} is scheduled")
        present.setdefault(o.job, set()).add(o.index)
        if o.end > H + EPS:
            errors.append(f"operation {(o.job, o.index)} ends at {o.end} > H = {H}")
    for j in acc:
        if not (0 <= j < inst.n_jobs):
            errors.append(f"unknown job {j}")
            continue
        if present.get(j, set()) != set(range(len(inst.jobs[j]))):
            errors.append(f"accepted job {j} is not fully scheduled")
    # reuse the package checker on the accepted jobs, renumbered
    keep = sorted(j for j in acc if 0 <= j < inst.n_jobs)
    remap = {j: i for i, j in enumerate(keep)}
    sub = Instance(inst.name + "_accepted", inst.n_machines, [inst.jobs[j] for j in keep])
    ops = [ScheduledOperation(remap[o.job], o.index, o.machine, o.start, o.end)
           for o in sched.operations if o.job in remap]
    for e in check_schedule(sub, Schedule(ops)):
        errors.append(e)
    return errors


def make_solution(inst, data, accepted, sched, method="") -> AcceptanceSolution:
    accepted = sorted(accepted)
    return AcceptanceSolution(accepted, sched, profit_of(inst, data, accepted, sched), method)


def density(inst: Instance, data: AcceptanceData, j: int) -> float:
    """Net gain per unit of minimum work (machine rates ignored)."""
    return (data.gains[j] - data.costs[j]) / max(1, inst.total_min_work(j))


# ======================================================================
# Scheduling a fixed subset: list scheduling that skips jobs that cannot finish by H
# ======================================================================


def schedule_subset(
    inst: Instance,
    jobs,
    H: float,
    rng: random.Random | None = None,
    policy: BasePolicy | None = None,
    priority: dict | None = None,
    machine_pref: dict | None = None,
    insert: bool = True,
    drop_order: dict | None = None,
    data: AcceptanceData | None = None,
) -> tuple[Schedule, list[int]]:
    """Schedule the given jobs, dropping any job that would finish after H.

    Serial list scheduling over the next unscheduled operation of each job.
    priority: optional dict (j, k) -> key, smaller first (used for the order of
    a left shift). Otherwise the next operation is chosen by the randomized
    MWKR rule of BasePolicy when rng is given, else by MWKR.
    machine_pref: optional dict (j, k) -> machine.
    When no unfinished job can place its next operation before H, the
    unfinished job with the lowest net-gain density is dropped and its already
    scheduled operations are removed. drop_order maps a job to the key used
    for this choice (smaller dropped first); default is the job index.
    Returns (schedule, list of scheduled jobs).
    """
    jobs = sorted(set(jobs))
    policy = policy or BasePolicy(temperature=0.05, machine_temperature=0.3)
    mwkr = []
    for ops in inst.jobs:
        mins = [op.min_processing_time for op in ops]
        mwkr.append([sum(mins[k:]) for k in range(len(ops))])
    active = set(jobs)

    def drop(j):
        active.discard(j)
        for o in placed[j]:
            timelines[o.machine].intervals.remove((o.start, o.end))
        placed[j] = []
    if drop_order is not None:
        drop_key = lambda j: drop_order[j]
    elif data is not None:
        drop_key = lambda j: density(inst, data, j)
    else:
        drop_key = lambda j: j
    timelines = [MachineTimeline() for _ in range(inst.n_machines)]
    placed: dict[int, list[ScheduledOperation]] = {j: [] for j in jobs}
    next_op = {j: 0 for j in jobs}
    ready = {j: 0 for j in jobs}

    def options(j):
        k = next_op[j]
        op = inst.jobs[j][k]
        out = []
        machines = [machine_pref[(j, k)]] if machine_pref is not None and (j, k) in machine_pref else sorted(op.machines)
        for m in machines:
            p = op.machines[m]
            if insert:
                s = timelines[m].earliest_slot(ready[j], p)
            else:
                s = max(ready[j], timelines[m].end)
            if s + p <= H + EPS:
                out.append((s + p, s, m))
        return out

    while True:
        ready_jobs = [j for j in sorted(active) if next_op[j] < len(inst.jobs[j])]
        if not ready_jobs:
            break
        # A job whose ready time plus its minimum remaining work exceeds H
        # cannot finish by H, whatever the machines do: drop it.
        doomed = [j for j in ready_jobs if ready[j] + mwkr[j][next_op[j]] > H + EPS]
        if doomed:
            j = min(doomed, key=lambda jj: (drop_key(jj), jj))
            drop(j)
            continue
        feasible = [j for j in ready_jobs if options(j)]
        if not feasible:
            # No ready job can place its next operation before H: drop the
            # unfinished job with the lowest net-gain density and free its machines.
            unfinished = [j for j in sorted(active) if next_op[j] < len(inst.jobs[j])]
            j = min(unfinished, key=lambda jj: (drop_key(jj), jj))
            drop(j)
            continue
        if priority is not None:
            j = min(feasible, key=lambda jj: (priority[(jj, next_op[jj])], jj))
        elif rng is not None:
            j = policy.pick_operation_jobs(inst, feasible, next_op, mwkr, rng)
        else:
            j = max(feasible, key=lambda jj: (mwkr[jj][next_op[jj]], -jj))
        opts = options(j)
        if machine_pref is None and rng is not None:
            m = policy.pick_machine_opts(opts, rng)
            e, s, m = next(o for o in opts if o[2] == m)
        else:
            e, s, m = min(opts)
        k = next_op[j]
        timelines[m].insert(s, e)
        placed[j].append(ScheduledOperation(j, k, m, s, e))
        ready[j] = e
        next_op[j] += 1
    ops = [o for j in sorted(active) for o in placed[j]]
    return Schedule(ops, method="subset"), sorted(active)


def _pick_operation_jobs(self, inst, feasible, next_op, mwkr, rng):
    if len(feasible) == 1:
        return feasible[0]
    w = [mwkr[j][next_op[j]] for j in feasible]
    mean = sum(w) / len(w)
    tau = max(1e-9, self.temperature) * max(mean, 1e-9)
    mx = max(w)
    weights = [math.exp((x - mx) / tau) for x in w]
    r = rng.random() * sum(weights)
    acc = 0.0
    for j, wt in zip(feasible, weights):
        acc += wt
        if r <= acc:
            return j
    return feasible[-1]


def _pick_machine_opts(self, opts, rng):
    if len(opts) == 1:
        return opts[0][2]
    best = min(o[0] for o in opts)
    tau = max(1e-9, self.machine_temperature)
    weights = [math.exp(-(o[0] - best) / tau) for o in opts]
    r = rng.random() * sum(weights)
    acc = 0.0
    for o, wt in zip(opts, weights):
        acc += wt
        if r <= acc:
            return o[2]
    return opts[-1][2]


BasePolicy.pick_operation_jobs = _pick_operation_jobs
BasePolicy.pick_machine_opts = _pick_machine_opts


# ======================================================================
# Upper bounds
# ======================================================================


def acceptance_lp(inst: Instance, data: AcceptanceData, H: float, heads_tails_filter: bool = True) -> dict:
    """Acceptance LP.

    y_j in [0, 1]; sum_m x[o, m] = y_j for each operation o of job j;
    machine loads sum p x <= H; job length sum p x <= H y_j;
    x[o, m] = 0 if head_o + p[o, m] + tail_o > H.
    Objective: maximise sum_j w_j y_j (minus machine processing costs if rates are given).
    """
    t0 = time.perf_counter()
    ht = heads_tails(inst)
    ops = [(j, k) for j, k, _ in inst.operations()]
    cols = []  # (j, k, m, p)
    op_cols: dict = {}
    for (j, k) in ops:
        op_cols[(j, k)] = []
        for m, p in sorted(inst.op(j, k).machines.items()):
            op_cols[(j, k)].append(len(cols))
            cols.append((j, k, m, p))
    ny = inst.n_jobs
    n = len(cols) + ny
    ycol = lambda j: len(cols) + j

    rows = []
    for (j, k) in ops:
        rows.append((op_cols[(j, k)] + [ycol(j)], [1.0] * len(op_cols[(j, k)]) + [-1.0], 0.0, 0.0))
    for m in range(inst.n_machines):
        sel = [c for c, (_, _, mm, _) in enumerate(cols) if mm == m]
        rows.append((sel, [cols[c][3] for c in sel], -INF, float(H)))
    for j, job in enumerate(inst.jobs):
        sel, val = [], []
        for k in range(len(job)):
            for c in op_cols[(j, k)]:
                sel.append(c)
                val.append(cols[c][3])
        rows.append((sel + [ycol(j)], val + [-float(H)], -INF, 0.0))

    starts, idx, val = [0], [], []
    for r_idx, r_val, _, _ in rows:
        idx.extend(r_idx)
        val.extend(r_val)
        starts.append(len(idx))
    lp = highspy.HighsLp()
    lp.num_col_ = n
    lp.num_row_ = len(rows)
    cost = np.zeros(n)
    for j in range(ny):
        cost[ycol(j)] = data.gains[j] - data.costs[j]
    ub = []
    for c, (j, k, m, p) in enumerate(cols):
        r, q = ht[(j, k)]
        ub.append(0.0 if heads_tails_filter and r + p + q > H else 1.0)
        if data.rates is not None:
            cost[c] = -data.rates[m] * p
    lp.col_cost_ = cost
    lp.col_lower_ = np.zeros(n)
    lp.col_upper_ = np.array(ub + [1.0] * ny)
    lp.row_lower_ = np.array([r[2] for r in rows])
    lp.row_upper_ = np.array([r[3] for r in rows])
    lp.a_matrix_.format_ = highspy.MatrixFormat.kRowwise
    lp.a_matrix_.start_ = np.asarray(starts, dtype=np.int32)
    lp.a_matrix_.index_ = np.asarray(idx, dtype=np.int32)
    lp.a_matrix_.value_ = np.asarray(val, dtype=float)
    lp.sense_ = highspy.ObjSense.kMaximize
    h = highspy.Highs()
    h.silent()
    h.setOptionValue("solver", "simplex")
    h.passModel(lp)
    h.run()
    status = h.modelStatusToString(h.getModelStatus())
    if status != "Optimal":
        raise RuntimeError(f"acceptance LP ended with status {status}")
    sol = np.array(h.getSolution().col_value)
    y = [float(sol[ycol(j)]) for j in range(ny)]
    x = {}
    for c, (j, k, m, p) in enumerate(cols):
        if sol[c] > 1e-9:
            x.setdefault((j, k), {})[m] = float(sol[c])
    return {"status": status, "objective": float(h.getObjectiveValue()), "y": y, "x": x,
            "runtime": time.perf_counter() - t0}


def trivial_upper_bound(data: AcceptanceData) -> float:
    return float(sum(max(0.0, w) for w in data.net))


# ======================================================================
# Greedy baseline
# ======================================================================


def greedy(inst: Instance, data: AcceptanceData, H: float) -> AcceptanceSolution:
    """Consider jobs by decreasing net-gain density; add a job if the MWKR list
    schedule of the accepted jobs (dropping jobs that cannot finish by H) keeps
    it and the profit increases."""
    order = sorted(range(inst.n_jobs), key=lambda j: (-density(inst, data, j), j))
    accepted: list[int] = []
    best = make_solution(inst, data, [], Schedule([]), "greedy")
    for j in order:
        if data.rates is None and data.gains[j] - data.costs[j] <= 0:
            continue
        cand = accepted + [j]
        sched, kept = schedule_subset(inst, cand, H, data=data)
        if j not in kept:
            continue
        sol = make_solution(inst, data, kept, sched, "greedy")
        if sol.profit > best.profit + EPS:
            accepted = list(kept)
            best = sol
    return best


def flatten_subset(inst: Instance, assign: dict, par: dict, p_max: int) -> tuple[Schedule, dict]:
    """Block flattening of fjsp.randomized.flatten restricted to the operations in par."""
    blocks: dict[int, list] = {}
    for jk, (s, e) in par.items():
        blocks.setdefault(s // p_max, []).append(jk)
    timelines = [MachineTimeline() for _ in range(inst.n_machines)]
    job_ready = [0] * inst.n_jobs
    placed: list[ScheduledOperation] = []
    offset = 0
    for b in sorted(blocks):
        ops = sorted(blocks[b], key=lambda jk: (par[jk][0], jk))
        block_end = offset
        for (j, k) in ops:
            m = assign[(j, k)]
            p = inst.jobs[j][k].machines[m]
            s = timelines[m].earliest_slot(max(job_ready[j], offset), p)
            timelines[m].insert(s, s + p)
            placed.append(ScheduledOperation(j, k, m, s, s + p))
            job_ready[j] = s + p
            block_end = max(block_end, s + p)
        offset = block_end
    return Schedule(placed, method="random_delays_flattened"), {"blocks": len(blocks)}


def left_shift_subset(inst: Instance, assign: dict, flat: Schedule, jobs) -> Schedule:
    """Left shift of the flattened order on the accepted jobs only (no horizon limit)."""
    order = {(o.job, o.index): (o.start, o.end) for o in flat.operations}
    big = inst.trivial_horizon * 10
    s, kept = schedule_subset(inst, jobs, big, priority=order, machine_pref=assign)
    s.method = "random_delays_left_shifted"
    return s



# ======================================================================
# Randomized rounding of the acceptance LP
# ======================================================================


def randomized_rounding(inst: Instance, data: AcceptanceData, H: float, lp: dict, rng: random.Random,
                        alpha: float = 1.0, delay_scale: float = 0.5) -> AcceptanceSolution:
    """Accept j with probability min(1, alpha * y_j); assign machines by dependent
    rounding of the conditional assignment x[o, .] / y_j; random delays, flatten,
    left shift; repair by dropping accepted jobs, lowest density first, until the
    schedule finishes by H and no accepted job has negative net gain."""
    y = lp["y"]
    accepted = [j for j in range(inst.n_jobs) if rng.random() < min(1.0, alpha * y[j])]
    if not accepted:
        return make_solution(inst, data, [], Schedule([]), "randomized_rounding")
    cond = {}
    for j in accepted:
        for k in range(len(inst.jobs[j])):
            d = lp["x"].get((j, k), {})
            tot = sum(d.values())
            if tot <= 0:
                ms = inst.jobs[j][k].machines
                cond[(j, k)] = {m: 1.0 / len(ms) for m in ms}
            else:
                cond[(j, k)] = {m: v / tot for m, v in d.items()}
    assign, _ = dependent_rounding(inst, cond, rng)
    # restrict instance to accepted jobs for delays? delays per job independent; use full index
    stats_p = [inst.jobs[j][k].machines[assign[(j, k)]] for j in accepted for k in range(len(inst.jobs[j]))]
    p_max = max(stats_p)
    loads = [0] * inst.n_machines
    for (j, k), m in assign.items():
        loads[m] += inst.jobs[j][k].machines[m]
    Pi = max(loads) if loads else 0
    hi = int(math.floor(delay_scale * Pi))
    delays = [rng.randint(0, hi) if j in accepted else 0 for j in range(inst.n_jobs)]
    full_assign = dict(assign)
    # parallel schedule only needs accepted ops
    par = {}
    for j in accepted:
        t = delays[j]
        for k, op in enumerate(inst.jobs[j]):
            p = op.machines[assign[(j, k)]]
            par[(j, k)] = (t, t + p)
            t += p
    flat, _ = flatten_subset(inst, full_assign, par, p_max)
    ls = left_shift_subset(inst, full_assign, flat, accepted)
    sched = ls if ls.makespan <= flat.makespan else flat

    current = list(accepted)
    cur_sched = sched
    while True:
        by_job_end = {}
        for o in cur_sched.operations:
            by_job_end[o.job] = max(by_job_end.get(o.job, 0), o.end)
        late = max(by_job_end.values(), default=0) > H + EPS
        assign_cur = job_assignment(inst, cur_sched)
        neg = [j for j in current if job_net(inst, data, j, assign_cur) < 0]
        if not late and not neg:
            break
        if not current:
            break
        if neg and not late:
            drop = min(neg, key=lambda j: (density(inst, data, j), j))
        else:
            drop = min(current, key=lambda j: (density(inst, data, j), j))
        current.remove(drop)
        # re-decode remaining jobs in the left-shift order, keeping assignments
        order = {(o.job, o.index): (o.start, o.end) for o in ls.operations}
        pref = {jk: m for jk, m in assign.items() if jk[0] in current}
        # Repair candidates: keep the rounded assignment and the left-shift
        # order; keep the order but choose machines freely; list scheduling by
        # MWKR. Keep the candidate with the largest profit.
        cands = []
        for kw in (dict(priority=order, machine_pref=pref), dict(priority=order), dict()):
            sc, kept = schedule_subset(inst, current, H, data=data, **kw)
            cands.append(make_solution(inst, data, kept, sc, "randomized_rounding"))
        bestc = max(cands, key=lambda c: c.profit)
        cur_sched, current = bestc.schedule, list(bestc.accepted)
        if not current:
            cur_sched = Schedule([])
            break
    sol = make_solution(inst, data, current, cur_sched, "randomized_rounding")
    sol.info = {"alpha": alpha, "sampled": len(accepted)}
    return sol


# ======================================================================
# Rollout / random sampling with rejection
# ======================================================================


def random_acceptance_policy(inst: Instance, data: AcceptanceData, H: float, rng: random.Random,
                             accept_prob: list[float] | None = None) -> AcceptanceSolution:
    """Base policy: accept each job independently (probability from accept_prob,
    default 0.5 for net-positive jobs and 0 for net-negative jobs), then schedule
    the accepted jobs with randomized MWKR list scheduling, dropping jobs that
    cannot finish by H."""
    if accept_prob is None:
        accept_prob = [0.5 if data.gains[j] - data.costs[j] > 0 else 0.0 for j in range(inst.n_jobs)]
    chosen = [j for j in range(inst.n_jobs) if rng.random() < accept_prob[j]]
    sched, kept = schedule_subset(inst, chosen, H, rng=rng, data=data)
    return make_solution(inst, data, kept, sched, "random_acceptance")


def random_sampling_acceptance(inst: Instance, data: AcceptanceData, H: float, rng: random.Random,
                               deadline: float, lp: dict | None = None, on_improvement=None) -> tuple[AcceptanceSolution, int]:
    best = make_solution(inst, data, [], Schedule([]), "random_sampling")
    probs = None
    if lp is not None:
        probs = [min(1.0, y) for y in lp["y"]]
    n = 0
    while time.perf_counter() < deadline:
        # alternate between LP-guided acceptance probabilities and uniform ones
        p = probs if (lp is not None and n % 2 == 0) else None
        s = random_acceptance_policy(inst, data, H, rng, p)
        n += 1
        if s.profit > best.profit + EPS:
            best = s
            if on_improvement:
                on_improvement(best)
    return best, n


def rollout_acceptance(inst: Instance, data: AcceptanceData, H: float, rng: random.Random,
                       deadline: float, lp: dict | None = None, samples: int = 3,
                       on_improvement=None) -> tuple[AcceptanceSolution, dict]:
    """Rollout over job decisions in decreasing density order.

    At each job the actions are accept or reject. Each action is evaluated by
    completing the remaining jobs 'samples' times with the randomized base
    policy (remaining jobs accepted with their LP probability, or 0.5 if
    positive), and the action with the best sampled completion is chosen.
    The best solution seen is kept, and the rollout restarts until the deadline.
    """
    order = sorted(range(inst.n_jobs), key=lambda j: (-density(inst, data, j), j))
    probs = [min(1.0, y) for y in lp["y"]] if lp is not None else None
    best = make_solution(inst, data, [], Schedule([]), "rollout")
    calls = 0
    restarts = 0

    def complete(decided: dict) -> AcceptanceSolution:
        chosen = [j for j, a in decided.items() if a]
        for j in order:
            if j not in decided:
                p = probs[j] if probs is not None else (0.5 if data.gains[j] - data.costs[j] > 0 else 0.0)
                if rng.random() < p:
                    chosen.append(j)
        sched, kept = schedule_subset(inst, chosen, H, rng=rng, data=data)
        return make_solution(inst, data, kept, sched, "rollout")

    def consider(s):
        nonlocal best
        if s.profit > best.profit + EPS:
            best = s
            if on_improvement:
                on_improvement(s)

    while time.perf_counter() < deadline:
        restarts += 1
        decided: dict = {}
        for j in order:
            if time.perf_counter() >= deadline:
                break
            scores = {}
            for action in (True, False):
                sc = -math.inf
                for _ in range(samples):
                    if time.perf_counter() >= deadline:
                        break
                    d = dict(decided)
                    d[j] = action
                    s = complete(d)
                    calls += 1
                    consider(s)
                    sc = max(sc, s.profit)
                scores[action] = sc
            decided[j] = scores[True] >= scores[False] and scores[True] > -math.inf
    info = {"base_policy_calls": calls, "restarts": restarts}
    return best, info


# ======================================================================
# CP-SAT
# ======================================================================


def solve_acceptance_cpsat(inst: Instance, data: AcceptanceData, H: float, time_limit: float = 10.0,
                           workers: int = 8, seed: int = 0, hint: AcceptanceSolution | None = None,
                           record_trace: bool = False) -> dict:
    from ortools.sat.python import cp_model

    t0 = time.perf_counter()
    model = cp_model.CpModel()
    horizon = int(H)
    starts, ends, presence, job_lit = {}, {}, {}, {}
    machine_intervals = {m: [] for m in range(inst.n_machines)}
    for j in range(inst.n_jobs):
        job_lit[j] = model.new_bool_var(f"acc_{j}")
    for j, k, op in inst.operations():
        s = model.new_int_var(0, horizon, f"s_{j}_{k}")
        e = model.new_int_var(0, horizon, f"e_{j}_{k}")
        starts[(j, k)], ends[(j, k)] = s, e
        lits = []
        for m, p in sorted(op.machines.items()):
            lit = model.new_bool_var(f"x_{j}_{k}_{m}")
            iv = model.new_optional_interval_var(s, p, e, lit, f"iv_{j}_{k}_{m}")
            presence[(j, k, m)] = lit
            machine_intervals[m].append(iv)
            lits.append(lit)
        model.add(sum(lits) == job_lit[j])
    for j, ops in enumerate(inst.jobs):
        for k in range(1, len(ops)):
            model.add(starts[(j, k)] >= ends[(j, k - 1)])
    for m in range(inst.n_machines):
        if machine_intervals[m]:
            model.add_no_overlap(machine_intervals[m])

    SCALE = 100  # gains and costs have 2 decimals
    terms = []
    for j in range(inst.n_jobs):
        terms.append(int(round((data.gains[j] - data.costs[j]) * SCALE)) * job_lit[j])
        if data.rates is not None:
            for k, op in enumerate(inst.jobs[j]):
                for m in op.machines:
                    terms.append(-int(round(data.rates[m] * op.machines[m] * SCALE)) * presence[(j, k, m)])
    model.maximize(sum(terms))

    if hint is not None:
        by = hint.schedule.by_key()
        acc = set(hint.accepted)
        for j in range(inst.n_jobs):
            model.add_hint(job_lit[j], 1 if j in acc else 0)
        for j, k, op in inst.operations():
            if j in acc and (j, k) in by:
                o = by[(j, k)]
                model.add_hint(starts[(j, k)], o.start)
                model.add_hint(ends[(j, k)], o.end)
                for m in op.machines:
                    model.add_hint(presence[(j, k, m)], 1 if m == o.machine else 0)

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = float(time_limit)
    solver.parameters.num_workers = int(workers)
    solver.parameters.random_seed = int(seed)
    trace = []
    if record_trace:
        class CB(cp_model.CpSolverSolutionCallback):
            def on_solution_callback(self):
                obj = float(self.objective_value) / SCALE
                if not trace or obj > trace[-1]["profit"] + 1e-9:
                    trace.append({"time": time.perf_counter() - t0, "profit": obj,
                                  "bound": float(self.best_objective_bound) / SCALE})
        status = solver.solve(model, CB())
    else:
        status = solver.solve(model)
    runtime = time.perf_counter() - t0
    sol = None
    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        accepted = [j for j in range(inst.n_jobs) if solver.value(job_lit[j])]
        ops = []
        for j in accepted:
            for k, op in enumerate(inst.jobs[j]):
                m = next(m for m in op.machines if solver.value(presence[(j, k, m)]))
                s = solver.value(starts[(j, k)])
                ops.append(ScheduledOperation(j, k, m, s, s + op.machines[m]))
        sol = make_solution(inst, data, accepted, Schedule(ops, method="cpsat"), "cpsat")
    return {
        "solution": sol,
        "status": solver.status_name(status),
        "profit": None if sol is None else sol.profit,
        "bound": float(solver.best_objective_bound) / SCALE,
        "runtime": runtime,
        "trace": trace,
    }
