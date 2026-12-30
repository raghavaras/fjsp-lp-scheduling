"""Lower bounds on the makespan of an FJSP.

lb_headtail
    A cheap assignment-based bound tightened with heads and tails.

    For a trial makespan T:
      1. head r_o = sum of the minimum processing times of the job
         predecessors of operation o; tail q_o = the same sum over its job
         successors;
      2. machine k is forbidden for o (x[o, k] = 0) whenever
         r_o + p[o, k] + q_o > T, because o could neither start before r_o
         nor finish its successors within T after p[o, k];
      3. solve the assignment LP  sum_k x[o, k] = 1, 0 <= x <= 1, and declare
         T feasible for the relaxation when every machine load
         sum_o p[o, k] x[o, k] <= T and every job length
         sum_{o in job} sum_k p[o, k] x[o, k] <= T.

    Every feasible schedule with makespan <= T satisfies these conditions, so
    an infeasible T proves that no schedule with makespan T exists. The
    smallest integer T (between a trivial lower bound and the makespan of the
    best known schedule) that passes the test is therefore a valid lower
    bound. Without step 2 the test is the plain assignment/load LP, so the
    result is at least as strong as that plain load bound.
"""

from __future__ import annotations

import math
import time

import highspy
import numpy as np

from .instance import Instance

INF = highspy.kHighsInf


def heads_tails(inst: Instance) -> dict[tuple[int, int], tuple[int, int]]:
    """Head (sum of min processing times of job predecessors) and tail
    (same for job successors) of every operation."""
    out: dict[tuple[int, int], tuple[int, int]] = {}
    for j, ops in enumerate(inst.jobs):
        mins = [op.min_processing_time for op in ops]
        for k in range(len(ops)):
            out[(j, k)] = (sum(mins[:k]), sum(mins[k + 1 :]))
    return out


def trivial_lower_bound(inst: Instance) -> int:
    """max(longest job with fastest machines, ceil(total min work / machines), longest operation)."""
    job_lb = max(inst.total_min_work(j) for j in range(inst.n_jobs))
    total = sum(op.min_processing_time for _, _, op in inst.operations())
    load_lb = math.ceil(total / inst.n_machines)
    op_lb = max(op.min_processing_time for _, _, op in inst.operations())
    return int(max(job_lb, load_lb, op_lb))


class _AssignmentLP:
    """Assignment LP built once; the trial T only changes bounds."""

    def __init__(self, inst: Instance):
        self.inst = inst
        self.ht = heads_tails(inst)
        ops = [(j, k) for j, k, _ in inst.operations()]
        self.ops = ops
        cols: list[tuple[int, int, int]] = []  # (op index, machine, p)
        self.op_cols: list[list[int]] = []
        for oi, (j, k) in enumerate(ops):
            start = len(cols)
            for m, p in sorted(inst.op(j, k).machines.items()):
                cols.append((oi, m, p))
            self.op_cols.append(list(range(start, len(cols))))
        self.cols = cols
        n = len(cols)

        rows_idx, rows_val, lb, ub = [], [], [], []

        def add(idx, val, lo, hi):
            rows_idx.append(np.asarray(idx, dtype=np.int32))
            rows_val.append(np.asarray(val, dtype=float))
            lb.append(lo)
            ub.append(hi)

        for oc in self.op_cols:
            add(oc, np.ones(len(oc)), 1.0, 1.0)
        for m in range(inst.n_machines):
            sel = [c for c, (_, mm, _) in enumerate(cols) if mm == m]
            if sel:
                add(sel, [cols[c][2] for c in sel], -INF, 0.0)  # ub set to T later
        self.machine_rows = list(range(len(ops), len(lb)))
        for j, job in enumerate(inst.jobs):
            sel, val = [], []
            for k in range(len(job)):
                oi = ops.index((j, k))
                for c in self.op_cols[oi]:
                    sel.append(c)
                    val.append(cols[c][2])
            add(sel, val, -INF, 0.0)
        self.job_rows = list(range(len(ops) + len(self.machine_rows), len(lb)))

        lens = np.array([len(a) for a in rows_idx], dtype=np.int64)
        start = np.zeros(len(lens) + 1, dtype=np.int64)
        np.cumsum(lens, out=start[1:])
        lp = highspy.HighsLp()
        lp.num_col_ = n
        lp.num_row_ = len(lb)
        lp.col_cost_ = np.zeros(n)
        lp.col_lower_ = np.zeros(n)
        lp.col_upper_ = np.ones(n)
        lp.row_lower_ = np.array(lb)
        lp.row_upper_ = np.array(ub)
        lp.a_matrix_.format_ = highspy.MatrixFormat.kRowwise
        lp.a_matrix_.start_ = start.astype(np.int32)
        lp.a_matrix_.index_ = np.concatenate(rows_idx)
        lp.a_matrix_.value_ = np.concatenate(rows_val)
        self.h = highspy.Highs()
        self.h.silent()
        self.h.passModel(lp)
        self.n = n

    def feasible(self, T: int, use_heads_tails: bool = True) -> bool:
        h = self.h
        for c, (oi, m, p) in enumerate(self.cols):
            allowed = True
            if use_heads_tails:
                r, q = self.ht[self.ops[oi]]
                allowed = r + p + q <= T
            h.changeColBounds(c, 0.0, 1.0 if allowed else 0.0)
        for r in self.machine_rows + self.job_rows:
            h.changeRowBounds(r, -INF, float(T))
        h.run()
        status = h.modelStatusToString(h.getModelStatus())
        if status == "Optimal":
            return True
        if status == "Infeasible":
            return False
        raise RuntimeError(f"assignment LP ended with status {status}")


def lb_headtail(
    inst: Instance,
    upper_bound: int,
    use_heads_tails: bool = True,
) -> tuple[int, dict]:
    """Smallest integer T in [trivial LB, upper_bound] that passes the
    head/tail assignment test. ``upper_bound`` must be the makespan of a
    feasible schedule. Returns (bound, info)."""
    t0 = time.perf_counter()
    lp = _AssignmentLP(inst)
    lo = trivial_lower_bound(inst)
    hi = int(upper_bound)
    n_solved = 0
    if hi < lo:
        raise ValueError("upper bound below trivial lower bound")
    if not lp.feasible(hi, use_heads_tails):
        raise RuntimeError("the upper bound failed the relaxation test")
    n_solved += 1
    while lo < hi:
        mid = (lo + hi) // 2
        n_solved += 1
        if lp.feasible(mid, use_heads_tails):
            hi = mid
        else:
            lo = mid + 1
    return hi, {
        "runtime": time.perf_counter() - t0,
        "lp_solves": n_solved,
        "trivial_lb": trivial_lower_bound(inst),
        "use_heads_tails": use_heads_tails,
    }


def lb_load(inst: Instance, upper_bound: int) -> tuple[int, dict]:
    """Plain assignment/load bound (no head/tail filtering), for comparison."""
    return lb_headtail(inst, upper_bound, use_heads_tails=False)
