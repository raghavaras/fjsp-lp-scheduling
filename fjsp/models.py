"""MILP formulations of the FJSP solved with HiGHS.

Two formulations are provided.

Time-indexed formulation (strong LP relaxation)
    x[o, m, t] = 1 if operation o starts at time t on machine m.
    * every operation starts exactly once;
    * precedence: completion of (j, k) <= start of (j, k+1);
    * machine capacity: at most one operation occupies a machine at any time;
    * makespan Cmax >= completion of every operation.
    The horizon T is an upper bound on the makespan (a heuristic schedule), so
    the model is never larger than needed.

Disjunctive (big-M) formulation (weak LP relaxation, for comparison)
    s[o] start time, y[o, m] assignment, z[o, o', m] ordering binaries for
    every pair of operations that may share a machine.

Both support two objectives: makespan, or total weighted tardiness
sum_j w_j * max(0, C_j - d_j).
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field

import highspy
import numpy as np

from .instance import Instance
from .schedule import Schedule, ScheduledOperation

INF = highspy.kHighsInf


def _require_no_setups(inst: Instance) -> None:
    if inst.setup_times is not None:
        raise NotImplementedError("sequence-dependent setup times are not supported by the solvers in v1")


class _Rows:
    """Sparse row-wise constraint collector."""

    def __init__(self) -> None:
        self.idx: list[np.ndarray] = []
        self.val: list[np.ndarray] = []
        self.lb: list[float] = []
        self.ub: list[float] = []

    def add(self, cols, vals, lb: float, ub: float) -> None:
        self.idx.append(np.asarray(cols, dtype=np.int32))
        self.val.append(np.asarray(vals, dtype=float))
        self.lb.append(lb)
        self.ub.append(ub)

    def build(self, n_cols: int):
        lens = np.array([len(a) for a in self.idx], dtype=np.int64)
        start = np.zeros(len(lens) + 1, dtype=np.int64)
        np.cumsum(lens, out=start[1:])
        index = np.concatenate(self.idx) if self.idx else np.zeros(0, dtype=np.int32)
        value = np.concatenate(self.val) if self.val else np.zeros(0)
        return start, index, value, np.array(self.lb), np.array(self.ub)


def _new_highs(time_limit: float | None, threads: int | None = None) -> highspy.Highs:
    h = highspy.Highs()
    h.silent()
    if time_limit is not None:
        h.setOptionValue("time_limit", float(time_limit))
    if threads is not None:
        h.setOptionValue("threads", int(threads))
    return h


@dataclass
class SolveResult:
    status: str
    objective: float | None  # best feasible objective found (integer solution) or LP value
    bound: float | None  # dual bound (LP value for relaxations)
    runtime: float
    schedule: Schedule | None = None
    gap: float | None = None
    extra: dict = field(default_factory=dict)


class TimeIndexedModel:
    """Time-indexed MILP / LP relaxation of the FJSP."""

    def __init__(self, inst: Instance, horizon: int, objective: str = "makespan"):
        _require_no_setups(inst)
        if objective not in ("makespan", "tardiness"):
            raise ValueError(objective)
        self.inst = inst
        self.T = int(horizon)
        self.objective = objective
        self._build()

    # ------------------------------------------------------------------
    def _build(self) -> None:
        inst, T = self.inst, self.T
        ops = [(j, k) for j, k, _ in inst.operations()]
        self.ops = ops
        self.op_pos = {jk: i for i, jk in enumerate(ops)}

        col_op: list[int] = []
        col_m: list[int] = []
        col_t: list[int] = []
        self.op_cols: list[np.ndarray] = []  # columns of each operation
        self.op_mach_cols: dict[tuple[int, int], np.ndarray] = {}
        # by machine: list of (col, start, end)
        mach_cols: list[list[tuple[int, int, int]]] = [[] for _ in range(inst.n_machines)]
        for oi, (j, k) in enumerate(ops):
            op = inst.op(j, k)
            start_len = len(col_op)
            for m, p in sorted(op.machines.items()):
                mstart = len(col_op)
                for t in range(0, T - p + 1):
                    col_op.append(oi)
                    col_m.append(m)
                    col_t.append(t)
                    mach_cols[m].append((len(col_op) - 1, t, t + p))
                self.op_mach_cols[(oi, m)] = np.arange(mstart, len(col_op))
            self.op_cols.append(np.arange(start_len, len(col_op)))
        self.n_x = len(col_op)
        self.col_op = np.array(col_op)
        self.col_m = np.array(col_m)
        self.col_t = np.array(col_t)
        self.col_p = np.array([inst.op(*ops[o]).machines[m] for o, m in zip(col_op, col_m)])

        rows = _Rows()
        # each operation starts exactly once
        for oi in range(len(ops)):
            cols = self.op_cols[oi]
            if len(cols) == 0:
                raise ValueError(f"horizon {T} too short for operation {ops[oi]}")
            rows.add(cols, np.ones(len(cols)), 1.0, 1.0)
        # precedences: start(j,k+1) - completion(j,k) >= 0
        for j, job in enumerate(inst.jobs):
            for k in range(1, len(job)):
                a = self.op_pos[(j, k - 1)]
                b = self.op_pos[(j, k)]
                ca, cb = self.op_cols[a], self.op_cols[b]
                cols = np.concatenate([cb, ca])
                vals = np.concatenate([self.col_t[cb].astype(float), -(self.col_t[ca] + self.col_p[ca]).astype(float)])
                rows.add(cols, vals, 0.0, INF)
        # machine capacity
        for m in range(inst.n_machines):
            lst = mach_cols[m]
            if not lst:
                continue
            cols = np.array([c for c, _, _ in lst])
            st = np.array([s for _, s, _ in lst])
            en = np.array([e for _, _, e in lst])
            for tau in range(T):
                mask = (st <= tau) & (tau < en)
                if mask.any():
                    rows.add(cols[mask], np.ones(int(mask.sum())), -INF, 1.0)

        n_cols = self.n_x
        cost = np.zeros(0)
        self.cmax_col = None
        self.tard_cols: list[int] = []
        if self.objective == "makespan":
            self.cmax_col = n_cols
            n_cols += 1
            for oi, (j, k) in enumerate(ops):
                if k == len(inst.jobs[j]) - 1:
                    cols = self.op_cols[oi]
                    vals = -(self.col_t[cols] + self.col_p[cols]).astype(float)
                    rows.add(np.concatenate([[self.cmax_col], cols]), np.concatenate([[1.0], vals]), 0.0, INF)
        else:
            for j, job in enumerate(inst.jobs):
                self.tard_cols.append(n_cols)
                n_cols += 1
                oi = self.op_pos[(j, len(job) - 1)]
                cols = self.op_cols[oi]
                # T_j - completion_j >= -d_j
                vals = -(self.col_t[cols] + self.col_p[cols]).astype(float)
                rows.add(
                    np.concatenate([[self.tard_cols[-1]], cols]),
                    np.concatenate([[1.0], vals]),
                    -float(inst.due_dates[j]),
                    INF,
                )
        self.n_cols = n_cols
        self.col_cost = np.zeros(n_cols)
        if self.objective == "makespan":
            self.col_cost[self.cmax_col] = 1.0
        else:
            for j, c in enumerate(self.tard_cols):
                self.col_cost[c] = float(inst.weights[j])

        start, index, value, lb, ub = rows.build(n_cols)
        lp = highspy.HighsLp()
        lp.num_col_ = n_cols
        lp.num_row_ = len(lb)
        lp.col_cost_ = self.col_cost
        lp.col_lower_ = np.zeros(n_cols)
        col_upper = np.ones(n_cols)
        if self.cmax_col is not None:
            col_upper[self.cmax_col] = INF
        for c in self.tard_cols:
            col_upper[c] = INF
        lp.col_upper_ = col_upper
        lp.row_lower_ = lb
        lp.row_upper_ = ub
        lp.a_matrix_.format_ = highspy.MatrixFormat.kRowwise
        lp.a_matrix_.start_ = start.astype(np.int32)
        lp.a_matrix_.index_ = index.astype(np.int32)
        lp.a_matrix_.value_ = value
        lp.integrality_ = [highspy.HighsVarType.kInteger] * self.n_x + [highspy.HighsVarType.kContinuous] * (
            n_cols - self.n_x
        )
        self.lp = lp
        self.n_rows = len(lb)

    # ------------------------------------------------------------------
    def highs(self, relax: bool, time_limit: float | None) -> highspy.Highs:
        h = _new_highs(time_limit)
        h.passModel(self.lp)
        if relax:
            idx = np.arange(self.n_x, dtype=np.int32)
            h.changeColsIntegrality(self.n_x, idx, np.zeros(self.n_x, dtype=np.uint8))
            # interior point is much faster than simplex on these LPs; crossover
            # gives a basic solution, which rounding does not strictly need
            h.setOptionValue("solver", "ipm")
            h.setOptionValue("run_crossover", "off")
        return h

    def size(self) -> dict:
        return {"cols": self.n_cols, "rows": self.n_rows, "horizon": self.T}

    def extract_schedule(self, x: np.ndarray, method: str = "") -> Schedule | None:
        """Read an integral solution into a Schedule (None if not integral)."""
        out = []
        for oi, (j, k) in enumerate(self.ops):
            cols = self.op_cols[oi]
            vals = x[cols]
            c = cols[int(np.argmax(vals))]
            if vals.max() < 0.5:
                return None
            t = int(self.col_t[c])
            m = int(self.col_m[c])
            out.append(ScheduledOperation(j, k, m, t, t + int(self.col_p[c])))
        return Schedule(out, method=method)

    def lp_statistics(self, x: np.ndarray) -> dict:
        """Per operation: machine assignment masses, mean start, completion distribution."""
        stats = {}
        for oi, (j, k) in enumerate(self.ops):
            cols = self.op_cols[oi]
            v = np.clip(x[cols], 0.0, None)
            tot = v.sum()
            if tot <= 0:
                v = np.ones_like(v) / len(v)
            else:
                v = v / tot
            assign: dict[int, float] = {}
            for c, val in zip(cols, v):
                assign[int(self.col_m[c])] = assign.get(int(self.col_m[c]), 0.0) + float(val)
            starts = self.col_t[cols].astype(float)
            comps = starts + self.col_p[cols]
            stats[(j, k)] = {
                "assign": assign,
                "mean_start": float((v * starts).sum()),
                "mean_completion": float((v * comps).sum()),
                "starts": starts,
                "probs": v,
            }
        return stats


def solve_time_indexed(
    inst: Instance,
    horizon: int,
    objective: str = "makespan",
    relax: bool = False,
    time_limit: float | None = 60.0,
    mip_start: Schedule | None = None,
    model: TimeIndexedModel | None = None,
) -> SolveResult:
    t0 = time.perf_counter()
    model = model or TimeIndexedModel(inst, horizon, objective)
    h = model.highs(relax, time_limit)
    if mip_start is not None and not relax:
        sol = np.zeros(model.n_cols)
        by = mip_start.by_key()
        ok = True
        for oi, (j, k) in enumerate(model.ops):
            o = by[(j, k)]
            cols = model.op_mach_cols.get((oi, o.machine))
            if cols is None or len(cols) == 0:
                ok = False
                break
            ts = model.col_t[cols]
            hit = np.where(ts == o.start)[0]
            if len(hit) == 0:
                ok = False
                break
            sol[cols[hit[0]]] = 1.0
        if ok:
            if model.cmax_col is not None:
                sol[model.cmax_col] = mip_start.makespan
            for j, c in enumerate(model.tard_cols):
                comp = mip_start.completion_times(inst.n_jobs)[j]
                sol[c] = max(0.0, comp - inst.due_dates[j])
            try:
                hs = highspy.HighsSolution()
                hs.col_value = sol.tolist()
                h.setSolution(hs)
            except Exception:
                pass
    h.run()
    status = h.modelStatusToString(h.getModelStatus())
    info = h.getInfo()
    runtime = time.perf_counter() - t0
    x = np.array(h.getSolution().col_value) if len(h.getSolution().col_value) else None
    res = SolveResult(status=status, objective=None, bound=None, runtime=runtime)
    res.extra["model"] = model
    res.extra["x"] = x
    if relax:
        if x is not None and status == "Optimal":
            res.objective = float(h.getObjectiveValue())
            res.bound = float(h.getObjectiveValue())
        elif x is not None:
            # time limit: dual bound of the LP is still a valid lower bound only if optimal;
            # fall back to the dual objective if available
            res.bound = None
        return res
    if x is not None and info.primal_solution_status == highspy.kSolutionStatusFeasible:
        sched = model.extract_schedule(x)
        res.schedule = sched
        res.objective = float(h.getObjectiveValue())
    db = float(info.mip_dual_bound)
    res.bound = db if math.isfinite(db) else None
    res.gap = float(info.mip_gap) if math.isfinite(info.mip_gap) else None
    return res


# ----------------------------------------------------------------------
# Disjunctive big-M formulation
# ----------------------------------------------------------------------

def solve_disjunctive(
    inst: Instance,
    big_m: int,
    objective: str = "makespan",
    relax: bool = False,
    time_limit: float | None = 60.0,
) -> SolveResult:
    """Disjunctive MILP. big_m must be an upper bound on the makespan."""
    _require_no_setups(inst)
    t0 = time.perf_counter()
    ops = [(j, k) for j, k, _ in inst.operations()]
    pos = {jk: i for i, jk in enumerate(ops)}
    n = len(ops)
    # columns: s[0..n), then y[o, m], then z, then Cmax or T_j
    col = n
    y_col: dict[tuple[int, int], int] = {}
    for oi, (j, k) in enumerate(ops):
        for m in sorted(inst.op(j, k).machines):
            y_col[(oi, m)] = col
            col += 1
    n_bin_end_y = col
    pairs = []
    for a in range(n):
        for b in range(a + 1, n):
            ja, jb = ops[a][0], ops[b][0]
            if ja == jb:
                continue  # ordered by precedence
            shared = set(inst.op(*ops[a]).machines) & set(inst.op(*ops[b]).machines)
            for m in sorted(shared):
                pairs.append((a, b, m, col))
                col += 1
    n_int = col  # integer columns: y and z (s continuous)
    cmax_col = None
    tard_cols = []
    if objective == "makespan":
        cmax_col = col
        col += 1
    else:
        for _ in inst.jobs:
            tard_cols.append(col)
            col += 1
    n_cols = col
    M = float(big_m)

    rows = _Rows()
    for oi, (j, k) in enumerate(ops):
        ys = [y_col[(oi, m)] for m in sorted(inst.op(j, k).machines)]
        rows.add(ys, np.ones(len(ys)), 1.0, 1.0)
    # precedence s_b >= s_a + p_a
    for j, job in enumerate(inst.jobs):
        for k in range(1, len(job)):
            a, b = pos[(j, k - 1)], pos[(j, k)]
            cols = [b, a]
            vals = [1.0, -1.0]
            # s_b - s_a - sum p_am y_am >= 0
            for m, p in inst.op(j, k - 1).machines.items():
                cols.append(y_col[(a, m)])
                vals.append(-float(p))
            rows.add(cols, vals, 0.0, INF)
    # disjunctions
    for a, b, m, z in pairs:
        pa = inst.op(*ops[a]).machines[m]
        pb = inst.op(*ops[b]).machines[m]
        # a before b: s_b >= s_a + p_a - M(1-z) - M(1-y_am) - M(1-y_bm)
        # s_b - s_a + M z + M y_am + M y_bm >= p_a + 2M - M ... simplify:
        # s_b - s_a + M*z + M*y_am + M*y_bm >= p_a + 2M
        # s_b - s_a >= p_a - M(1-z) - M(1-y_am) - M(1-y_bm)
        rows.add([b, a, z, y_col[(a, m)], y_col[(b, m)]], [1.0, -1.0, -M, -M, -M], pa - 3 * M, INF)
        # b before a: s_a >= s_b + p_b - M z - M(1-y_am) - M(1-y_bm)
        # s_a - s_b - M z + M y_am + M y_bm >= p_b + M
        # s_a - s_b >= p_b - M z - M(1-y_am) - M(1-y_bm)
        rows.add([a, b, z, y_col[(a, m)], y_col[(b, m)]], [1.0, -1.0, M, -M, -M], pb - 2 * M, INF)
    if objective == "makespan":
        for oi, (j, k) in enumerate(ops):
            cols = [cmax_col, oi]
            vals = [1.0, -1.0]
            for m, p in inst.op(j, k).machines.items():
                cols.append(y_col[(oi, m)])
                vals.append(-float(p))
            rows.add(cols, vals, 0.0, INF)
    else:
        for j, job in enumerate(inst.jobs):
            oi = pos[(j, len(job) - 1)]
            cols = [tard_cols[j], oi]
            vals = [1.0, -1.0]
            for m, p in inst.op(j, len(job) - 1).machines.items():
                cols.append(y_col[(oi, m)])
                vals.append(-float(p))
            rows.add(cols, vals, -float(inst.due_dates[j]), INF)

    cost = np.zeros(n_cols)
    lb_c = np.zeros(n_cols)
    ub_c = np.full(n_cols, M)
    ub_c[n:n_int] = 1.0
    if cmax_col is not None:
        cost[cmax_col] = 1.0
        ub_c[cmax_col] = INF
    for j, c in enumerate(tard_cols):
        cost[c] = float(inst.weights[j])
        ub_c[c] = INF
    integ = [highspy.HighsVarType.kContinuous] * n_cols
    for c in range(n, n_int):
        integ[c] = highspy.HighsVarType.kInteger

    start, index, value, rlb, rub = rows.build(n_cols)
    lp = highspy.HighsLp()
    lp.num_col_ = n_cols
    lp.num_row_ = len(rlb)
    lp.col_cost_ = cost
    lp.col_lower_ = lb_c
    lp.col_upper_ = ub_c
    lp.row_lower_ = rlb
    lp.row_upper_ = rub
    lp.a_matrix_.format_ = highspy.MatrixFormat.kRowwise
    lp.a_matrix_.start_ = start.astype(np.int32)
    lp.a_matrix_.index_ = index.astype(np.int32)
    lp.a_matrix_.value_ = value
    lp.integrality_ = integ
    h = _new_highs(time_limit)
    h.passModel(lp)
    if relax:
        idx = np.arange(n, n_int, dtype=np.int32)
        h.changeColsIntegrality(len(idx), idx, np.zeros(len(idx), dtype=np.uint8))
    h.run()
    status = h.modelStatusToString(h.getModelStatus())
    info = h.getInfo()
    runtime = time.perf_counter() - t0
    xv = h.getSolution().col_value
    x = np.array(xv) if len(xv) else None
    res = SolveResult(status=status, objective=None, bound=None, runtime=runtime)
    res.extra["size"] = {"cols": n_cols, "rows": len(rlb)}
    if relax:
        if status == "Optimal":
            res.objective = float(h.getObjectiveValue())
            res.bound = float(h.getObjectiveValue())
        return res
    if x is not None and info.primal_solution_status == highspy.kSolutionStatusFeasible:
        out = []
        for oi, (j, k) in enumerate(ops):
            best_m = max(inst.op(j, k).machines, key=lambda m: x[y_col[(oi, m)]])
            s = int(round(x[oi]))
            out.append(ScheduledOperation(j, k, best_m, s, s + inst.op(j, k).machines[best_m]))
        res.schedule = Schedule(out, method="milp_disjunctive")
        res.objective = float(h.getObjectiveValue())
    db = float(info.mip_dual_bound)
    res.bound = db if math.isfinite(db) else None
    res.gap = float(info.mip_gap) if math.isfinite(info.mip_gap) else None
    return res
