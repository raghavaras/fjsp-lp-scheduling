"""FJSP solved with Google OR-Tools CP-SAT.

Standard CP model:
  * one optional interval per (operation, eligible machine), with the
    processing time of that machine;
  * exactly one alternative selected per operation (presence literals sum to 1);
  * NoOverlap on the intervals of each machine;
  * precedence between consecutive operations of a job (on their end/start);
  * makespan = max end, minimised.

Two variants:
  cpsat            plain CP-SAT;
  cpsat_warm       same model, with AddHint on the start, end, presence and
                   machine choice taken from a schedule produced by the LP
                   heuristics (LP rounding or relax-and-fix).
"""

from __future__ import annotations

import time

from ortools.sat.python import cp_model

from .instance import Instance
from .schedule import Schedule, ScheduledOperation


def solve_cpsat(
    inst: Instance,
    time_limit: float = 60.0,
    workers: int = 8,
    hint: Schedule | None = None,
    horizon: int | None = None,
    seed: int = 0,
    method: str | None = None,
    record_trace: bool = False,
) -> dict:
    """Solve the FJSP with CP-SAT. Returns a dict with schedule, status,
    makespan, bound (BestObjectiveBound) and runtime."""
    if inst.setup_times is not None:
        raise NotImplementedError("sequence-dependent setup times are not supported in v1")
    t0 = time.perf_counter()
    model = cp_model.CpModel()
    if horizon is None:
        horizon = inst.trivial_horizon
    if hint is not None:
        horizon = max(horizon, hint.makespan)

    starts, ends, presence = {}, {}, {}
    machine_intervals: dict[int, list] = {m: [] for m in range(inst.n_machines)}
    op_end = {}
    for j, k, op in inst.operations():
        s = model.new_int_var(0, horizon, f"s_{j}_{k}")
        e = model.new_int_var(0, horizon, f"e_{j}_{k}")
        starts[(j, k)], ends[(j, k)] = s, e
        op_end[(j, k)] = e
        lits = []
        for m, p in sorted(op.machines.items()):
            lit = model.new_bool_var(f"x_{j}_{k}_{m}")
            iv = model.new_optional_interval_var(s, p, e, lit, f"iv_{j}_{k}_{m}")
            presence[(j, k, m)] = lit
            machine_intervals[m].append(iv)
            lits.append(lit)
        model.add_exactly_one(lits)
    for j, ops in enumerate(inst.jobs):
        for k in range(1, len(ops)):
            model.add(starts[(j, k)] >= ends[(j, k - 1)])
    for m in range(inst.n_machines):
        if machine_intervals[m]:
            model.add_no_overlap(machine_intervals[m])
    makespan = model.new_int_var(0, horizon, "makespan")
    model.add_max_equality(makespan, [op_end[(j, len(ops) - 1)] for j, ops in enumerate(inst.jobs)])
    if hint is not None:
        model.add(makespan <= hint.makespan)
    model.minimize(makespan)

    hinted = False
    if hint is not None:
        by = hint.by_key()
        for j, k, op in inst.operations():
            o = by[(j, k)]
            model.add_hint(starts[(j, k)], o.start)
            model.add_hint(ends[(j, k)], o.end)
            for m in op.machines:
                model.add_hint(presence[(j, k, m)], 1 if m == o.machine else 0)
        model.add_hint(makespan, hint.makespan)
        hinted = True

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = float(time_limit)
    solver.parameters.num_workers = int(workers)
    solver.parameters.random_seed = int(seed)
    trace = []
    if record_trace:
        class TraceCallback(cp_model.CpSolverSolutionCallback):
            def on_solution_callback(self):
                obj = float(self.objective_value)
                if not trace or obj < trace[-1]["makespan"]:
                    trace.append({
                        "time": time.perf_counter() - t0,
                        "solver_time": float(self.wall_time),
                        "makespan": obj,
                        "bound": float(self.best_objective_bound),
                    })
        status = solver.solve(model, TraceCallback())
    else:
        status = solver.solve(model)
    runtime = time.perf_counter() - t0
    status_name = solver.status_name(status)
    sched = None
    obj = None
    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        out = []
        for j, k, op in inst.operations():
            m = next(m for m in op.machines if solver.value(presence[(j, k, m)]))
            s = solver.value(starts[(j, k)])
            out.append(ScheduledOperation(j, k, m, s, s + op.machines[m]))
        name = method or ("cpsat_warm" if hinted else "cpsat")
        sched = Schedule(out, method=name)
        obj = float(solver.objective_value)
    bound = float(solver.best_objective_bound) if status != cp_model.MODEL_INVALID else None
    return {
        "schedule": sched,
        "status": status_name,
        "makespan": obj,
        "bound": bound,
        "runtime": runtime,
        "hinted": hinted,
        "trace": trace,
    }
