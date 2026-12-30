"""Randomized algorithms for the flexible job shop: rollout with LP pruning,
assignment-LP rounding and random delays (Shmoys-Stein-Wein style).

The module reuses the instance model, the list-scheduling decoder and the
feasibility checker of the package.

Rollout
-------
The construction state is the one of a non-delay schedule generation scheme:
the next unscheduled operation of every unfinished job is "ready", and an
action schedules one ready operation (j, k) on an eligible machine m at
start = max(job ready time, machine availability), where the machine
availability is the end of the last operation already placed on it (no
insertion into gaps). A randomized base policy finishes a partial state: at
every step it samples a ready operation with probability proportional to
MWKR ** (1 / temperature) and a machine with probability proportional to
exp(-(finish - earliest finish) / machine_temperature).

Rollout evaluates candidate actions by completing the resulting state K
times with the base policy and keeps the action whose best sampled
completion is smallest. The best full schedule seen at any time (the
incumbent) is kept, so the returned schedule is never worse than the first
base-policy schedule.

Pruning uses a lower bound on the makespan of any completion of a partial
state: the assignment/load LP on the unscheduled operations, with each
machine constrained by a_m + load_m <= T and each job by ready_j + length_j
<= T, where a_m is the end of the initial busy prefix of machine m (the
earliest time at which the machine is idle). Candidate actions whose bound
is >= the incumbent makespan cannot improve it and are dropped.

Random delays
-------------
Given machine assignments, each job receives a random integer delay, the
jobs are run "in parallel" (operations back to back from the delay, machine
conflicts ignored), and the conflicts are resolved by flattening: time is
partitioned into blocks of length p_max, the operations that start in a
block are executed block by block, and inside a block they are scheduled in
order of their parallel start with the list decoder (which respects job
precedences). The flattened schedule is then left-shifted by decoding the
same machine assignments in the order of the flattened start times with
list_schedule (insertion into gaps allowed).
"""

from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass, field

import highspy
import numpy as np

from .checker import check_schedule
from .decoder import MachineTimeline, list_schedule
from .instance import Instance
from .schedule import Schedule, ScheduledOperation

INF = highspy.kHighsInf


# ======================================================================
# Partial states (non-delay schedule generation)
# ======================================================================


class PartialState:
    """A partial non-delay schedule."""

    __slots__ = ("inst", "next_op", "job_ready", "mach_avail", "placed", "machine_ops")

    def __init__(self, inst: Instance):
        self.inst = inst
        self.next_op = [0] * inst.n_jobs
        self.job_ready = [0] * inst.n_jobs
        self.mach_avail = [0] * inst.n_machines
        self.placed: list[ScheduledOperation] = []
        self.machine_ops: list[list[ScheduledOperation]] = [[] for _ in range(inst.n_machines)]

    def copy(self) -> "PartialState":
        s = PartialState.__new__(PartialState)
        s.inst = self.inst
        s.next_op = list(self.next_op)
        s.job_ready = list(self.job_ready)
        s.mach_avail = list(self.mach_avail)
        s.placed = list(self.placed)
        s.machine_ops = [list(x) for x in self.machine_ops]
        return s

    @property
    def done(self) -> bool:
        return len(self.placed) == self.inst.n_ops

    def ready_jobs(self) -> list[int]:
        return [j for j in range(self.inst.n_jobs) if self.next_op[j] < len(self.inst.jobs[j])]

    def start_end(self, j: int, m: int) -> tuple[int, int]:
        k = self.next_op[j]
        p = self.inst.jobs[j][k].machines[m]
        s = self.job_ready[j] if self.job_ready[j] > self.mach_avail[m] else self.mach_avail[m]
        return s, s + p

    def apply(self, j: int, m: int) -> None:
        k = self.next_op[j]
        s, e = self.start_end(j, m)
        o = ScheduledOperation(j, k, m, s, e)
        self.placed.append(o)
        self.machine_ops[m].append(o)
        self.mach_avail[m] = e
        self.job_ready[j] = e
        self.next_op[j] += 1

    def schedule(self, method: str = "") -> Schedule:
        return Schedule(list(self.placed), method=method)

    @property
    def makespan(self) -> int:
        return max(self.mach_avail, default=0)


def machine_prefix_end(ops: list[ScheduledOperation]) -> int:
    """End of the initial busy prefix of a machine: the earliest time at which
    the machine is idle (0 if it is idle at time 0)."""
    t = 0
    for o in sorted(ops, key=lambda o: o.start):
        if o.start > t:
            break
        t = max(t, o.end)
    return t


# ======================================================================
# Randomized base policy
# ======================================================================


@dataclass
class BasePolicy:
    temperature: float = 0.3  # relative to the mean MWKR of the ready operations
    machine_temperature: float = 1.0  # in time units of the finish-time gap

    def pick_operation(self, st: PartialState, ready: list[int], mwkr, rng: random.Random) -> int:
        if len(ready) == 1:
            return ready[0]
        w = [mwkr[j][st.next_op[j]] for j in ready]
        mean = sum(w) / len(w)
        tau = max(1e-9, self.temperature) * max(mean, 1e-9)
        mx = max(w)
        weights = [math.exp((x - mx) / tau) for x in w]
        r = rng.random() * sum(weights)
        acc = 0.0
        for j, wt in zip(ready, weights):
            acc += wt
            if r <= acc:
                return j
        return ready[-1]

    def pick_machine(self, st: PartialState, j: int, rng: random.Random) -> int:
        ms = sorted(st.inst.jobs[j][st.next_op[j]].machines)
        if len(ms) == 1:
            return ms[0]
        ends = [st.start_end(j, m)[1] for m in ms]
        best = min(ends)
        tau = max(1e-9, self.machine_temperature)
        weights = [math.exp(-(e - best) / tau) for e in ends]
        r = rng.random() * sum(weights)
        acc = 0.0
        for m, wt in zip(ms, weights):
            acc += wt
            if r <= acc:
                return m
        return ms[-1]

    def complete(self, st: PartialState, mwkr, rng: random.Random) -> PartialState:
        """Finish a copy of st with the randomized policy (st is not modified)."""
        s = st.copy()
        while not s.done:
            ready = s.ready_jobs()
            j = self.pick_operation(s, ready, mwkr, rng)
            m = self.pick_machine(s, j, rng)
            s.apply(j, m)
        return s


def work_remaining(inst: Instance) -> list[list[int]]:
    out = []
    for ops in inst.jobs:
        mins = [op.min_processing_time for op in ops]
        out.append([sum(mins[k:]) for k in range(len(ops))])
    return out


# ======================================================================
# Ready-time-adjusted load LP for partial states
# ======================================================================


class RemainingLoadLP:
    """Assignment/load LP on the operations not yet scheduled.

    Variables x[o, m] for every unscheduled operation o and eligible machine m,
    sum_m x[o, m] = 1; rows a_m + sum_o p[o, m] x[o, m] <= T for each machine
    and ready_j + sum_{o in j} sum_m p[o, m] x[o, m] <= T for each job.
    Operations already scheduled are removed by setting the upper bound of
    their columns to 0 and correcting their assignment row to 0 = 0.
    Machine and job offsets only change row bounds, so one model is reused.
    """

    def __init__(self, inst: Instance):
        self.inst = inst
        self.ops = [(j, k) for j, k, _ in inst.operations()]
        self.op_index = {jk: i for i, jk in enumerate(self.ops)}
        cols = []
        self.op_cols: list[list[int]] = []
        for oi, (j, k) in enumerate(self.ops):
            start = len(cols)
            for m, p in sorted(inst.op(j, k).machines.items()):
                cols.append((oi, m, p))
            self.op_cols.append(list(range(start, len(cols))))
        self.cols = cols
        n = len(cols) + 1  # + T
        self.t_col = len(cols)

        rows = []  # (idx, val, lb, ub)

        def add(idx, val, lo, hi):
            rows.append((list(idx), list(val), lo, hi))

        for oc in self.op_cols:
            add(oc, [1.0] * len(oc), 1.0, 1.0)
        self.machine_rows = []
        for m in range(inst.n_machines):
            sel = [c for c, (_, mm, _) in enumerate(cols) if mm == m]
            add(sel + [self.t_col], [cols[c][2] for c in sel] + [-1.0], -INF, 0.0)
            self.machine_rows.append(len(rows) - 1)
        self.job_rows = []
        for j, job in enumerate(inst.jobs):
            sel, val = [], []
            for k in range(len(job)):
                for c in self.op_cols[self.op_index[(j, k)]]:
                    sel.append(c)
                    val.append(cols[c][2])
            add(sel + [self.t_col], val + [-1.0], -INF, 0.0)
            self.job_rows.append(len(rows) - 1)

        starts, idx, val = [0], [], []
        for r_idx, r_val, _, _ in rows:
            idx.extend(r_idx)
            val.extend(r_val)
            starts.append(len(idx))
        lp = highspy.HighsLp()
        lp.num_col_ = n
        lp.num_row_ = len(rows)
        cost = np.zeros(n)
        cost[self.t_col] = 1.0
        lp.col_cost_ = cost
        lp.col_lower_ = np.zeros(n)
        lp.col_upper_ = np.array([1.0] * len(cols) + [INF])
        lp.row_lower_ = np.array([r[2] for r in rows])
        lp.row_upper_ = np.array([r[3] for r in rows])
        lp.a_matrix_.format_ = highspy.MatrixFormat.kRowwise
        lp.a_matrix_.start_ = np.asarray(starts, dtype=np.int32)
        lp.a_matrix_.index_ = np.asarray(idx, dtype=np.int32)
        lp.a_matrix_.value_ = np.asarray(val, dtype=float)
        h = highspy.Highs()
        h.silent()
        h.passModel(lp)
        self.h = h
        self.scheduled = [False] * len(self.ops)
        self.n_solves = 0
        self.solve_time = 0.0

    def _set_scheduled(self, oi: int, flag: bool) -> None:
        if self.scheduled[oi] == flag:
            return
        self.scheduled[oi] = flag
        for c in self.op_cols[oi]:
            self.h.changeColBounds(c, 0.0, 0.0 if flag else 1.0)
        v = 0.0 if flag else 1.0
        self.h.changeRowBounds(oi, v, v)

    def bound(self, scheduled: set, machine_avail: list[float], job_ready: list[float],
              fixed_end: float = 0.0) -> float:
        """Lower bound on the makespan of any completion.

        scheduled: operations (j, k) already placed; machine_avail[m]: a_m;
        job_ready[j]: completion time of the scheduled prefix of job j;
        fixed_end: latest end of an already placed operation.
        """
        t0 = time.perf_counter()
        want = {self.op_index[jk] for jk in scheduled}
        for oi in range(len(self.ops)):
            self._set_scheduled(oi, oi in want)
        for m, r in enumerate(self.machine_rows):
            self.h.changeRowBounds(r, -INF, -float(machine_avail[m]))
        for j, r in enumerate(self.job_rows):
            self.h.changeRowBounds(r, -INF, -float(job_ready[j]))
        self.h.run()
        status = self.h.modelStatusToString(self.h.getModelStatus())
        self.n_solves += 1
        self.solve_time += time.perf_counter() - t0
        if status != "Optimal":
            raise RuntimeError(f"remaining load LP ended with status {status}")
        return max(float(self.h.getObjectiveValue()), float(fixed_end))

    def bound_state(self, st: PartialState) -> float:
        """Bound for a non-delay state. Every later operation on machine m starts
        at or after st.mach_avail[m] (the end of the last operation placed on m),
        so a_m = mach_avail[m] is a valid machine offset here; it is at least the
        end of the initial busy prefix."""
        scheduled = {(o.job, o.index) for o in st.placed}
        a = list(st.mach_avail)
        fixed_end = max((o.end for o in st.placed), default=0)
        return self.bound(scheduled, a, st.job_ready, fixed_end)

    def trivial_bound_state(self, st: PartialState) -> float:
        """Cheap valid bound without an LP: the smallest T such that the machine
        capacity after the offsets, sum_m max(0, T - a_m), covers the remaining
        minimum work, together with max_j ready_j + minimum remaining length of
        job j and the current makespan."""
        inst = self.inst
        a = list(st.mach_avail)
        total = 0
        job_b = 0.0
        for j in range(inst.n_jobs):
            rem = sum(op.min_processing_time for op in inst.jobs[j][st.next_op[j]:])
            total += rem
            job_b = max(job_b, st.job_ready[j] + rem)
        lo, hi = 0.0, float(max(a) + total)
        while hi - lo > 1e-9:
            mid = (lo + hi) / 2
            if sum(max(0.0, mid - am) for am in a) >= total - 1e-12:
                hi = mid
            else:
                lo = mid
        return max(hi, job_b, st.makespan)


# ======================================================================
# Rollout with pruning
# ======================================================================


@dataclass
class RolloutResult:
    schedule: Schedule
    first_makespan: int
    incumbent_makespan: int
    base_policy_calls: int
    candidates: int = 0
    pruned: int = 0
    lp_solves: int = 0
    lp_time: float = 0.0
    decisions: int = 0
    runtime: float = 0.0
    trace: list = field(default_factory=list)  # (calls, incumbent makespan)


def candidate_actions(st: PartialState, mwkr, top_ops: int, machines_per_op: int) -> list[tuple[int, int]]:
    """Top-k ready operations by MWKR, each with its machines_per_op machines of
    earliest finish time (ties: earliest start, then machine index)."""
    ready = st.ready_jobs()
    ready.sort(key=lambda j: (-mwkr[j][st.next_op[j]], j))
    out = []
    for j in ready[:top_ops]:
        ms = sorted(st.inst.jobs[j][st.next_op[j]].machines,
                    key=lambda m: (st.start_end(j, m)[1], st.start_end(j, m)[0], m))
        for m in ms[:machines_per_op]:
            out.append((j, m))
    return out


def rollout(
    inst: Instance,
    budget: int,
    seed: int = 0,
    samples: int = 3,
    top_ops: int = 4,
    machines_per_op: int = 2,
    prune: bool = True,
    policy: BasePolicy | None = None,
    lp: RemainingLoadLP | None = None,
    deadline: float | None = None,
    initial: Schedule | None = None,
    on_improvement=None,
) -> RolloutResult:
    """Rollout of a randomized MWKR base policy with LP pruning.

    budget: number of base-policy completions (the initial one included).
    deadline: optional time.perf_counter() at which to stop.
    initial: optional incumbent carried over from a previous restart.
    on_improvement: optional callback(schedule) for every new incumbent.
    """
    t0 = time.perf_counter()
    rng = random.Random(seed)
    policy = policy or BasePolicy()
    mwkr = work_remaining(inst)
    lp = lp if lp is not None else (RemainingLoadLP(inst) if prune else None)

    root = PartialState(inst)
    first = policy.complete(root, mwkr, rng)
    calls = 1
    incumbent = first.schedule("rollout")
    res = RolloutResult(incumbent, incumbent.makespan, incumbent.makespan, calls)
    if initial is not None and initial.makespan <= incumbent.makespan:
        incumbent = initial
    elif on_improvement is not None:
        on_improvement(incumbent)
    res.trace.append((calls, incumbent.makespan))

    def expired() -> bool:
        return calls >= budget or (deadline is not None and time.perf_counter() >= deadline)

    def consider(s: Schedule) -> None:
        nonlocal incumbent
        if s.makespan < incumbent.makespan:
            incumbent = s
            if on_improvement is not None:
                on_improvement(s)

    st = root
    while not st.done and not expired():
        res.decisions += 1
        cands = candidate_actions(st, mwkr, top_ops, machines_per_op)
        best_action, best_score = None, None
        for (j, m) in cands:
            if expired():
                break
            res.candidates += 1
            nxt = st.copy()
            nxt.apply(j, m)
            if nxt.done:
                s = nxt.schedule("rollout")
                consider(s)
                score = s.makespan
            else:
                if prune:
                    lb = lp.bound_state(nxt)
                    if lb >= incumbent.makespan - 1e-6:
                        res.pruned += 1
                        continue
                score = math.inf
                for _ in range(samples):
                    if expired():
                        break
                    comp = policy.complete(nxt, mwkr, rng)
                    calls += 1
                    s = comp.schedule("rollout")
                    consider(s)
                    score = min(score, s.makespan)
                    res.trace.append((calls, incumbent.makespan))
            if best_score is None or score < best_score:
                best_action, best_score = (j, m), score
        if best_action is None:
            # every candidate pruned (none can beat the incumbent) or budget exhausted
            break
        st.apply(*best_action)
    if st.done:
        consider(st.schedule("rollout"))

    res.schedule = Schedule(list(incumbent.operations), method="rollout")
    res.incumbent_makespan = res.schedule.makespan
    res.base_policy_calls = calls
    if lp is not None:
        res.lp_solves = lp.n_solves
        res.lp_time = lp.solve_time
    res.runtime = time.perf_counter() - t0
    res.trace.append((calls, res.incumbent_makespan))
    return res


def random_sampling(inst: Instance, budget: int, seed: int = 0, policy: BasePolicy | None = None):
    """Baseline: best of `budget` independent runs of the randomized base policy."""
    rng = random.Random(seed)
    policy = policy or BasePolicy()
    mwkr = work_remaining(inst)
    root = PartialState(inst)
    best = None
    first = None
    for i in range(budget):
        s = policy.complete(root, mwkr, rng).schedule("random_sampling")
        if first is None:
            first = s.makespan
        if best is None or s.makespan < best.makespan:
            best = s
    return best, first


# ======================================================================
# Assignment / load LP: optimal T and fractional assignment
# ======================================================================


def assignment_lp(inst: Instance, T: float | None = None, forbid_long: bool = True,
                 job_length_limits: bool = True) -> dict:
    """Solve the assignment/load LP.

    min T  s.t. sum_m x[o, m] = 1, load_m <= T, job length_j <= T, 0 <= x <= 1,
    and, if forbid_long, x[o, m] = 0 whenever p[o, m] > T (valid for integral
    schedules; used by Lenstra-Shmoys-Tardos rounding). With
    job_length_limits=False the job-length rows are dropped, which gives the
    unrelated-machines assignment LP of Lenstra, Shmoys and Tardos. If T is given, the LP is
    solved as a feasibility problem at that T (objective 0).

    Solved with simplex, so the returned x is a vertex. Returns dict with
    T (optimal or given), x: {(j, k): {m: value}}, status.
    """
    ops = [(j, k) for j, k, _ in inst.operations()]
    cols = []
    op_cols = []
    for oi, (j, k) in enumerate(ops):
        start = len(cols)
        for m, p in sorted(inst.op(j, k).machines.items()):
            cols.append((oi, m, p))
        op_cols.append(list(range(start, len(cols))))
    n = len(cols) + (0 if T is not None else 1)
    t_col = None if T is not None else len(cols)
    rows = []
    for oc in op_cols:
        rows.append((list(oc), [1.0] * len(oc), 1.0, 1.0))
    for m in range(inst.n_machines):
        sel = [c for c, (_, mm, _) in enumerate(cols) if mm == m]
        if T is None:
            rows.append((sel + [t_col], [cols[c][2] for c in sel] + [-1.0], -INF, 0.0))
        else:
            rows.append((sel, [cols[c][2] for c in sel], -INF, float(T)))
    for j, job in enumerate(inst.jobs):
        sel, val = [], []
        for k in range(len(job)):
            for c in op_cols[ops.index((j, k))]:
                sel.append(c)
                val.append(cols[c][2])
        if not job_length_limits:
            rows.append((sel, val, -INF, INF))  # row kept (same structure), not binding
        elif T is None:
            rows.append((sel + [t_col], val + [-1.0], -INF, 0.0))
        else:
            rows.append((sel, val, -INF, float(T)))
    starts, idx, val = [0], [], []
    for r_idx, r_val, _, _ in rows:
        idx.extend(r_idx)
        val.extend(r_val)
        starts.append(len(idx))
    lp = highspy.HighsLp()
    lp.num_col_ = n
    lp.num_row_ = len(rows)
    cost = np.zeros(n)
    if t_col is not None:
        cost[t_col] = 1.0
    lp.col_cost_ = cost
    ub = []
    for (oi, m, p) in cols:
        if forbid_long and T is not None and p > T + 1e-9:
            ub.append(0.0)
        else:
            ub.append(1.0)
    if t_col is not None:
        ub.append(INF)
    lp.col_lower_ = np.zeros(n)
    lp.col_upper_ = np.array(ub)
    lp.row_lower_ = np.array([r[2] for r in rows])
    lp.row_upper_ = np.array([r[3] for r in rows])
    lp.a_matrix_.format_ = highspy.MatrixFormat.kRowwise
    lp.a_matrix_.start_ = np.asarray(starts, dtype=np.int32)
    lp.a_matrix_.index_ = np.asarray(idx, dtype=np.int32)
    lp.a_matrix_.value_ = np.asarray(val, dtype=float)
    h = highspy.Highs()
    h.silent()
    h.setOptionValue("solver", "simplex")
    h.passModel(lp)
    h.run()
    status = h.modelStatusToString(h.getModelStatus())
    if status != "Optimal":
        return {"status": status, "T": T, "x": None}
    sol = np.array(h.getSolution().col_value)
    x: dict = {jk: {} for jk in ops}
    for c, (oi, m, p) in enumerate(cols):
        if sol[c] > 1e-9:
            x[ops[oi]][m] = float(sol[c])
    Tval = float(T) if T is not None else float(sol[t_col])
    return {"status": status, "T": Tval, "x": x}


# ======================================================================
# Rounding
# ======================================================================


def independent_rounding(inst: Instance, x: dict, rng: random.Random) -> dict:
    """Each operation chooses machine m with probability x[o, m]."""
    assign = {}
    for jk, dist in x.items():
        ms = sorted(dist)
        r = rng.random()
        acc = 0.0
        chosen = ms[-1]
        for m in ms:
            acc += dist[m]
            if r <= acc:
                chosen = m
                break
        assign[jk] = chosen
    return assign


def _bipartite_matching_cover(frac_ops: list, adj: dict) -> dict | None:
    """Maximum matching (augmenting paths); returns op -> machine."""
    match_m: dict = {}

    def augment(o, seen):
        for m in adj[o]:
            if m in seen:
                continue
            seen.add(m)
            if m not in match_m or augment(match_m[m], seen):
                match_m[m] = o
                return True
        return False

    for o in frac_ops:
        augment(o, set())
    op_to_m = {o: m for m, o in match_m.items()}
    if len(op_to_m) != len(frac_ops):
        return None
    return op_to_m


def _fractional_components(x: dict):
    """Connected components of the bipartite support graph of the fractional
    variables. Nodes: ("o", (j, k)) and ("m", m). Returns list of edge lists."""
    adj: dict = {}
    for jk, dist in x.items():
        for m, v in dist.items():
            if 1e-7 < v < 1 - 1e-7:
                a, b = ("o", jk), ("m", m)
                adj.setdefault(a, []).append(b)
                adj.setdefault(b, []).append(a)
    seen = set()
    comps = []
    for start in adj:
        if start in seen:
            continue
        stack, nodes = [start], []
        seen.add(start)
        while stack:
            u = stack.pop()
            nodes.append(u)
            for v in adj[u]:
                if v not in seen:
                    seen.add(v)
                    stack.append(v)
        edges = [(u, v) for u in nodes for v in adj[u] if u[0] == "o"]
        comps.append((nodes, edges, adj))
    return comps


def dependent_rounding(inst: Instance, x: dict, rng: random.Random) -> tuple[dict, dict]:
    """Dependent rounding of a fractional assignment (Gandhi, Khuller,
    Parthasarathy and Srinivasan style), valid for any fractional x, vertex or not.

    While a fractional edge remains: take a maximal path (or a cycle) in the
    bipartite support graph of the fractional edges and split it into its two
    alternating matchings M1, M2. Increase M1 by alpha and decrease M2 by alpha,
    or the opposite, with probabilities chosen so that every edge keeps its
    expectation; alpha is the largest step that keeps all values in [0, 1], so at
    least one edge becomes integral. Every operation keeps sum_m x[o, m] = 1, so
    the result is an assignment. An operation is rounded to a different machine
    only along the path, and a machine load changes by less than the largest
    processing time of its fractional operations when the machine is the end of
    a path (internal machines of the path keep their load).
    """
    y = {jk: dict(d) for jk, d in x.items()}
    steps = 0
    while True:
        adj: dict = {}
        for jk, dist in y.items():
            for m, v in dist.items():
                if 1e-7 < v < 1 - 1e-7:
                    a, b = ("o", jk), ("m", m)
                    adj.setdefault(a, []).append(b)
                    adj.setdefault(b, []).append(a)
        if not adj:
            break
        # find a cycle with iterative DFS, else a maximal path
        cycle = None
        parent: dict = {}
        for root in adj:
            if root in parent or cycle is not None:
                continue
            parent[root] = None
            stack = [(root, iter(adj[root]))]
            while stack and cycle is None:
                u, it = stack[-1]
                advanced = False
                for v in it:
                    if v == parent[u]:
                        continue
                    if v not in parent:
                        parent[v] = u
                        stack.append((v, iter(adj[v])))
                        advanced = True
                        break
                    # back edge u -> v: cycle v ... u, v
                    path = [u]
                    w = u
                    while w != v:
                        w = parent[w]
                        path.append(w)
                    if len(path) % 2 == 0:
                        cycle = list(zip(path, path[1:])) + [(v, u)]
                        break
                if not advanced and cycle is None:
                    stack.pop()
        if cycle is not None:
            edges = cycle
        else:
            # maximal path: start from a leaf if possible
            leaves = [u for u in adj if len(adj[u]) == 1]
            s0 = leaves[0] if leaves else start
            path_nodes = [s0]
            prev = None
            cur = s0
            while True:
                nxt = [v for v in adj[cur] if v != prev]
                if not nxt:
                    break
                prev, cur = cur, nxt[0]
                path_nodes.append(cur)
            # extend backwards if s0 was not a leaf end (s0 has one neighbour along path)
            edges = list(zip(path_nodes, path_nodes[1:]))
        # normalise edges to (op, machine)
        norm = [(a[1], b[1]) if a[0] == "o" else (b[1], a[1]) for a, b in edges]
        M1 = norm[0::2]
        M2 = norm[1::2]
        val = lambda e: y[e[0]][e[1]]
        if not M2:
            # single fractional edge on an operation: make it integral
            (jk, m) = M1[0]
            y[jk] = {m: 1.0}
            steps += 1
            continue
        alpha = min([1 - val(e) for e in M1] + [val(e) for e in M2])
        beta = min([val(e) for e in M1] + [1 - val(e) for e in M2])
        if rng.random() < beta / (alpha + beta):
            for e in M1:
                y[e[0]][e[1]] += alpha
            for e in M2:
                y[e[0]][e[1]] -= alpha
        else:
            for e in M1:
                y[e[0]][e[1]] -= beta
            for e in M2:
                y[e[0]][e[1]] += beta
        steps += 1
        if steps > 100000:
            raise RuntimeError("dependent rounding did not terminate")
    assign = {}
    for jk, d in y.items():
        assign[jk] = max(d, key=lambda m: (d[m], -m))
    return assign, {"steps": steps}


def lst_rounding(inst: Instance, x: dict, rng: random.Random | None = None) -> tuple[dict, dict]:
    """Lenstra-Shmoys-Tardos style rounding of a vertex of the assignment LP.

    Integral assignments are kept. In the bipartite graph of fractional edges
    (operations - machines), a matching that covers every fractional operation
    is computed, and each fractional operation is assigned to its matched
    machine. For a vertex of the unrelated-machines assignment polytope (machine
    load limits only) the support of the fractional variables is a pseudoforest
    and such a matching exists, which gives loads <= T + p_max. If no such
    matching exists (for example a vertex of the LP that also limits job
    lengths), dependent rounding is used instead and the fallback is reported.
    Returns (assignment, info).
    """
    assign = {}
    frac_ops = []
    adj = {}
    for jk, dist in x.items():
        integral = [m for m, v in dist.items() if v > 1 - 1e-6]
        if integral:
            assign[jk] = integral[0]
            continue
        frac_ops.append(jk)
        adj[jk] = sorted(m for m, v in dist.items() if v > 1e-9)
    matching = _bipartite_matching_cover(frac_ops, adj) if frac_ops else {}
    info = {"fractional_ops": len(frac_ops), "matching_found": matching is not None, "fallback": None}
    if matching is not None:
        for jk in frac_ops:
            assign[jk] = matching[jk]
        return assign, info
    dep, dinfo = dependent_rounding(inst, x, rng or random.Random(0))
    info["fallback"] = "dependent_rounding"
    info.update(dinfo)
    return dep, info


def assignment_stats(inst: Instance, assign: dict) -> dict:
    """Max machine load Pi, max job length P, and p_max of an assignment."""
    load = [0] * inst.n_machines
    plen = [0] * inst.n_jobs
    pmax = 0
    for (j, k), m in assign.items():
        p = inst.jobs[j][k].machines[m]
        load[m] += p
        plen[j] += p
        pmax = max(pmax, p)
    return {"Pi": max(load), "P": max(plen), "p_max": pmax, "loads": load, "job_lengths": plen}


def valid_assignment(inst: Instance, assign: dict) -> bool:
    for j, k, op in inst.operations():
        m = assign.get((j, k))
        if m is None or m not in op.machines:
            return False
    return len(assign) == inst.n_ops


# ======================================================================
# Random delays, congestion, flattening
# ======================================================================


def parallel_schedule(inst: Instance, assign: dict, delays: list[int]) -> dict:
    """Infinitely parallel schedule: job j starts at delays[j], its operations
    run back to back, machine conflicts ignored. Returns {(j, k): (start, end)}."""
    out = {}
    for j, ops in enumerate(inst.jobs):
        t = delays[j]
        for k, op in enumerate(ops):
            p = op.machines[assign[(j, k)]]
            out[(j, k)] = (t, t + p)
            t += p
    return out


def congestion(inst: Instance, assign: dict, par: dict) -> int:
    """Maximum number of operations of one machine whose parallel execution
    intervals overlap at a common time."""
    best = 0
    for m in range(inst.n_machines):
        events = []
        for jk, mm in assign.items():
            if mm == m:
                s, e = par[jk]
                events.append((s, 1))
                events.append((e, -1))
        events.sort(key=lambda ev: (ev[0], ev[1]))  # ends before starts at equal time
        cur = 0
        for _, d in events:
            cur += d
            best = max(best, cur)
    return best


def flatten(inst: Instance, assign: dict, par: dict, p_max: int) -> tuple[Schedule, dict]:
    """Resolve machine conflicts by blocks of length p_max.

    Operation o belongs to block floor(start_par(o) / p_max). Blocks are
    executed one after another. Inside a block the operations are scheduled
    with the list decoder (insertion into gaps, earliest feasible slot on the
    assigned machine) in order of parallel start, with job ready times carried
    over from earlier blocks, so job precedences are respected even when two
    operations of one job fall in the same block.
    """
    blocks: dict[int, list] = {}
    for jk, (s, e) in par.items():
        blocks.setdefault(s // p_max, []).append(jk)
    timelines = [MachineTimeline() for _ in range(inst.n_machines)]
    job_ready = [0] * inst.n_jobs
    placed: list[ScheduledOperation] = []
    offset = 0
    expansions = []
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
        expansions.append(block_end - offset)
        offset = block_end
    sched = Schedule(placed, method="random_delays_flattened")
    return sched, {"blocks": len(blocks), "max_block_length": max(expansions, default=0)}


def left_shift(inst: Instance, assign: dict, flat: Schedule) -> Schedule:
    """Re-decode the flattened order: list_schedule with the flattened start
    times as priorities and the same machine assignments (insertion allowed)."""
    order = {(o.job, o.index): (o.start, o.end) for o in flat.operations}
    pref = dict(assign)
    s = list_schedule(inst, lambda j, k: order[(j, k)], machine_pref=pref,
                      machine_rule="preferred", method="random_delays_left_shifted")
    return s


def random_delay_trial(inst: Instance, assign: dict, c: float, rng: random.Random) -> dict:
    """One random-delay trial for a fixed assignment."""
    t0 = time.perf_counter()
    st = assignment_stats(inst, assign)
    Pi = st["Pi"]
    hi = int(math.floor(c * Pi))
    delays = [rng.randint(0, hi) for _ in range(inst.n_jobs)]
    par = parallel_schedule(inst, assign, delays)
    cong = congestion(inst, assign, par)
    flat, finfo = flatten(inst, assign, par, st["p_max"])
    ls = left_shift(inst, assign, flat)
    err_flat = check_schedule(inst, flat)
    err_ls = check_schedule(inst, ls)
    return {
        "Pi": Pi,
        "P": st["P"],
        "p_max": st["p_max"],
        "delay_max": hi,
        "congestion": cong,
        "parallel_makespan": max(e for _, e in par.values()),
        "flat_makespan": flat.makespan,
        "shifted_makespan": ls.makespan,
        "flat_feasible": not err_flat,
        "shifted_feasible": not err_ls,
        "runtime": time.perf_counter() - t0,
        "flat_schedule": flat,
        "shifted_schedule": ls,
    }
