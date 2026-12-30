#!/usr/bin/env python3
"""Run all methods on Brandimarte Mk01-Mk10 and write results/.

Usage:
    python run_benchmarks.py                 # heuristics, bounds and MILP
    python run_benchmarks.py --cpsat         # add the CP-SAT rows to results.csv
    python run_benchmarks.py --instances 1 2 # subset

Every schedule is validated with fjsp.checker.check_schedule; an infeasible
schedule is recorded with feasible=False and is never counted as a result.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
import time
from pathlib import Path

import numpy as np

from fjsp.bounds import lb_headtail, lb_load, trivial_lower_bound
from fjsp.checker import check_schedule
from fjsp.decoder import DISPATCH_RULES, best_dispatch, dispatch
from fjsp.heuristics import lp_lns, lp_rounding, relax_and_fix
from fjsp.instance import load_brandimarte
from fjsp.models import TimeIndexedModel, solve_disjunctive, solve_time_indexed

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "results"
FIELDS = [
    "instance", "method", "makespan", "lp_bound", "gap_to_lp_bound", "runtime", "feasible",
    "weighted_tardiness", "status", "bound", "notes",
]

# Best-known upper bounds (makespan) from SchedulingLab/fjsp-instances, instances.json:
# https://github.com/SchedulingLab/fjsp-instances/blob/main/instances.json
# "optimum" when the optimum is known, otherwise bounds.upper.
BEST_KNOWN_UB = {
    "Mk01": 40, "Mk02": 26, "Mk03": 204, "Mk04": 60, "Mk05": 172,
    "Mk06": 58, "Mk07": 139, "Mk08": 523, "Mk09": 307, "Mk10": 197,
}


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def fmt(v, nd=2):
    if v is None or v == "":
        return ""
    if isinstance(v, float):
        if math.isnan(v):
            return ""
        return f"{v:.{nd}f}"
    return str(v)


class Rows:
    def __init__(self):
        self.rows: list[dict] = []

    def add(self, inst, method, schedule=None, lp_bound=None, runtime=None, status="", bound=None,
            notes="", makespan=None):
        feasible = ""
        wt = ""
        if schedule is not None:
            errs = check_schedule(inst, schedule)
            feasible = not errs
            makespan = schedule.makespan
            wt = schedule.weighted_tardiness(inst)
            if errs:
                notes = (notes + " " if notes else "") + "CHECKER: " + "; ".join(errs[:3])
                log(f"  !! infeasible schedule from {method} on {inst.name}: {errs[:3]}")
        gap = ""
        if makespan is not None and lp_bound:
            gap = (makespan - lp_bound) / lp_bound
        self.rows.append({
            "instance": inst.name, "method": method, "makespan": makespan if makespan is not None else "",
            "lp_bound": lp_bound if lp_bound is not None else "", "gap_to_lp_bound": gap,
            "runtime": runtime if runtime is not None else "", "feasible": feasible,
            "weighted_tardiness": wt, "status": status, "bound": bound if bound is not None else "",
            "notes": notes,
        })
        log(f"  {inst.name} {method}: makespan={makespan} bound={fmt(bound)} status={status} "
            f"t={fmt(runtime, 1)}s feasible={feasible} {notes}")

    def write(self, path: Path):
        with path.open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS)
            w.writeheader()
            for r in self.rows:
                w.writerow({k: fmt(r[k], 4 if k == "gap_to_lp_bound" else 3) for k in FIELDS})


def solve_lp_ipm(inst, horizon, time_limit):
    t0 = time.perf_counter()
    model = TimeIndexedModel(inst, horizon, "makespan")
    h = model.highs(True, time_limit)
    h.run()
    status = h.modelStatusToString(h.getModelStatus())
    x = np.array(h.getSolution().col_value) if len(h.getSolution().col_value) else None
    bound = float(h.getObjectiveValue()) if status == "Optimal" else None
    return model, status, bound, x, time.perf_counter() - t0


def simplex_solution(model, time_limit):
    h = model.highs(True, time_limit)
    h.setOptionValue("solver", "simplex")
    t0 = time.perf_counter()
    h.run()
    status = h.modelStatusToString(h.getModelStatus())
    if status != "Optimal":
        return None, time.perf_counter() - t0
    return np.array(h.getSolution().col_value), time.perf_counter() - t0


def better(inst, a, b):
    if a is None:
        return b
    if b is None:
        return a
    return a if (a.makespan, a.weighted_tardiness(inst)) <= (b.makespan, b.weighted_tardiness(inst)) else b


def run_instance(k, rows: Rows, args, schedules: dict):
    inst = load_brandimarte(k)
    log(f"=== {inst.summary()}")
    sched_by_method = {}

    # 1. dispatch rules
    t0 = time.perf_counter()
    per_rule = {r: dispatch(inst, r) for r in DISPATCH_RULES}
    bd = best_dispatch(inst)
    t_disp = time.perf_counter() - t0
    best_rule = min(per_rule, key=lambda r: per_rule[r].makespan)
    rows.add(inst, "dispatch_best", bd, runtime=t_disp, status="ok",
             notes=f"best rule {best_rule}; " + ", ".join(f"{r}={s.makespan}" for r, s in per_rule.items()))
    H = int(bd.makespan)

    # 2. time-indexed LP relaxation (IPM, no crossover) + LP rounding
    model, status, lp_bound, x, t_lp = solve_lp_ipm(inst, H, args.lp_time)
    rows.add(inst, "lp_time_indexed", lp_bound=lp_bound, runtime=t_lp, status=status, bound=lp_bound,
             notes=f"horizon {H}, {model.size()['cols']} cols, IPM no crossover")
    rounded = None
    if lp_bound is not None and x is not None:
        t0 = time.perf_counter()
        rounded, info = lp_rounding(inst, model, x, n_random=args.random_roundings)
        note = f"IPM solution; best candidate {info['best_candidate']}"
        if model.n_cols <= args.simplex_max_cols:
            xs, t_sx = simplex_solution(model, args.simplex_time)
            if xs is not None:
                r2, info2 = lp_rounding(inst, model, xs, n_random=args.random_roundings)
                note += f"; simplex solution rounding {r2.makespan} ({t_sx:.1f}s)"
                if r2.makespan < rounded.makespan:
                    rounded = r2
                    note += "; kept simplex rounding"
            else:
                note += f"; simplex not optimal within {args.simplex_time:.0f}s"
        rounded.method = "lp_rounding"
        rows.add(inst, "lp_rounding", rounded, lp_bound=lp_bound, runtime=time.perf_counter() - t0,
                 status="ok", notes=note)
    else:
        rows.add(inst, "lp_rounding", lp_bound=lp_bound, runtime=0.0, status="no LP solution",
                 notes="LP not solved to optimality")

    best_heur = better(inst, bd, rounded)

    # 3. relax-and-fix with fallback
    rf, rf_info = relax_and_fix(inst, H, n_windows=4, time_limit=args.rf_time, model=model, fallback=best_heur)
    rf_note = f"status {rf_info['status']}; fallback used: {rf_info['fallback_used']}"
    rows.add(inst, "relax_and_fix", rf, lp_bound=lp_bound, runtime=rf_info["runtime"], status=rf_info["status"],
             notes=rf_note)
    best_heur = better(inst, best_heur, rf)

    # 4. LP-guided LNS (optional)
    if args.lns_time > 0:
        start = best_heur
        Hs = max(H, start.makespan)
        s, info = lp_lns(inst, start, Hs, time_limit=args.lns_time, lp_x=x if lp_bound is not None else None,
                         model=model if Hs == H else None)
        rows.add(inst, "lp_lns", s, lp_bound=lp_bound, runtime=info["runtime"], status="ok",
                 notes=f"start {start.method} ({start.makespan}); {info['iterations']} iterations, "
                       f"{info['improvements']} improvements")
        best_heur = better(inst, best_heur, s)

    # 5. time-indexed MILP warm-started from the best heuristic
    Hm = int(best_heur.makespan)
    milp_model = model if Hm == H else TimeIndexedModel(inst, Hm, "makespan")
    res = solve_time_indexed(inst, Hm, time_limit=args.milp_time, mip_start=best_heur, model=milp_model)
    sched = res.schedule
    note = f"warm start {best_heur.method} ({best_heur.makespan}); horizon {Hm}; dual bound {fmt(res.bound)}"
    if sched is None or check_schedule(inst, sched) or sched.makespan > best_heur.makespan:
        note += "; solver returned no better schedule, kept warm start"
        sched = best_heur
    rows.add(inst, "milp_time_indexed", sched, lp_bound=lp_bound, runtime=res.runtime, status=res.status,
             bound=res.bound, notes=note)
    best_overall = better(inst, best_heur, sched)

    # 6. disjunctive big-M LP bound
    t0 = time.perf_counter()
    dl = solve_disjunctive(inst, H, relax=True, time_limit=args.lp_time)
    rows.add(inst, "lp_disjunctive", lp_bound=lp_bound, runtime=time.perf_counter() - t0, status=dl.status,
             bound=dl.bound, notes=f"big-M {H}")

    # 7. head/tail assignment bound and plain load bound
    ub = int(best_overall.makespan)
    b, info = lb_headtail(inst, ub)
    rows.add(inst, "lb_headtail", lp_bound=lp_bound, runtime=info["runtime"], status="ok", bound=b,
             notes=f"{info['lp_solves']} assignment LPs; search range [{info['trivial_lb']}, {ub}]")
    b2, info2 = lb_load(inst, ub)
    rows.add(inst, "lb_load", lp_bound=lp_bound, runtime=info2["runtime"], status="ok", bound=b2,
             notes="plain assignment/load LP without head/tail filtering")

    # tardiness: dispatch rules and LP rounding for the tardiness objective
    t0 = time.perf_counter()
    bd_t = best_dispatch(inst, objective="tardiness")
    rows.add(inst, "dispatch_best_tardiness", bd_t, runtime=time.perf_counter() - t0, status="ok",
             notes=f"rule {bd_t.method}; objective weighted tardiness")
    if args.tardiness_lp:
        t0 = time.perf_counter()
        mt = TimeIndexedModel(inst, H, "tardiness")
        h = mt.highs(True, args.lp_time)
        h.run()
        st = h.modelStatusToString(h.getModelStatus())
        if st == "Optimal":
            xt = np.array(h.getSolution().col_value)
            rt, _ = lp_rounding(inst, mt, xt, objective="tardiness", n_random=args.random_roundings)
            rows.add(inst, "lp_rounding_tardiness", rt, runtime=time.perf_counter() - t0, status=st,
                     bound=float(h.getObjectiveValue()),
                     notes=f"tardiness LP bound {h.getObjectiveValue():.2f}; objective weighted tardiness")
        else:
            rows.add(inst, "lp_rounding_tardiness", runtime=time.perf_counter() - t0, status=st,
                     notes="tardiness LP not solved")

    # fill the time-indexed LP bound and the gap for every row of this instance
    if lp_bound:
        for r in rows.rows:
            if r["instance"] == inst.name and r["method"] != "lp_rounding_tardiness":
                r["lp_bound"] = lp_bound
                if r["makespan"] != "" and r["makespan"] is not None:
                    r["gap_to_lp_bound"] = (float(r["makespan"]) - lp_bound) / lp_bound

    schedules[inst.name] = {
        "dispatch_best": bd, "lp_rounding": rounded, "milp_time_indexed": sched,
        "best_lp_heuristic": better(inst, rounded, rf),
    }
    return inst


def run_cpsat(k, rows: Rows, args, hint_sched):
    from fjsp.cpsat import solve_cpsat

    inst = load_brandimarte(k)
    H = int(best_dispatch(inst).makespan)
    lp_bound = None
    for r in rows.rows:
        if r["instance"] == inst.name and r["method"] == "lp_time_indexed" and r["bound"] != "":
            lp_bound = float(r["bound"])
    c = solve_cpsat(inst, time_limit=args.cpsat_time, workers=args.workers, horizon=H)
    rows.add(inst, "cpsat", c["schedule"], lp_bound=lp_bound, runtime=c["runtime"], status=c["status"],
             bound=c["bound"], notes=f"{args.workers} workers, limit {args.cpsat_time:.0f}s")
    if hint_sched is None:
        rows.add(inst, "cpsat_warm", runtime=0.0, status="no hint", notes="no LP-heuristic schedule available")
        return
    w = solve_cpsat(inst, time_limit=args.cpsat_time, workers=args.workers, horizon=H, hint=hint_sched)
    rows.add(inst, "cpsat_warm", w["schedule"], lp_bound=lp_bound, runtime=w["runtime"], status=w["status"],
             bound=w["bound"], notes=f"hint from {hint_sched.method} ({hint_sched.makespan}); {args.workers} workers")


def load_rows(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open() as f:
        out = []
        for r in csv.DictReader(f):
            for key in ("makespan", "lp_bound", "gap_to_lp_bound", "runtime", "weighted_tardiness", "bound"):
                r[key] = float(r[key]) if r[key] not in ("", None) else ""
            if r["feasible"] in ("True", "False"):
                r["feasible"] = r["feasible"] == "True"
            out.append(r)
        return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--instances", type=int, nargs="*", default=list(range(1, 11)))
    ap.add_argument("--lp-time", type=float, default=150.0)
    ap.add_argument("--rf-time", type=float, default=40.0)
    ap.add_argument("--milp-time", type=float, default=60.0)
    ap.add_argument("--lns-time", type=float, default=15.0)
    ap.add_argument("--simplex-time", type=float, default=20.0)
    ap.add_argument("--simplex-max-cols", type=int, default=45000)
    ap.add_argument("--random-roundings", type=int, default=100)
    ap.add_argument("--tardiness-lp", action="store_true", default=True)
    ap.add_argument("--cpsat", action="store_true", help="only run CP-SAT and append its rows")
    ap.add_argument("--cpsat-time", type=float, default=60.0)
    ap.add_argument("--workers", type=int, default=8)
    args = ap.parse_args()
    RESULTS.mkdir(exist_ok=True)
    csv_path = RESULTS / "results.csv"
    rows = Rows()
    schedules: dict = {}
    t_all = time.perf_counter()

    if args.cpsat:
        rows.rows = [r for r in load_rows(csv_path) if r["method"] not in ("cpsat", "cpsat_warm")]
        hints = json.loads((RESULTS / "lp_heuristic_schedules.json").read_text())
        from fjsp.schedule import Schedule, ScheduledOperation
        for k in args.instances:
            name = f"Mk{k:02d}"
            hint = None
            if name in hints and hints[name] is not None:
                hint = Schedule([ScheduledOperation(*o) for o in hints[name]["ops"]], method=hints[name]["method"])
            run_cpsat(k, rows, args, hint)
            rows.write(csv_path)
    else:
        hints = {}
        for k in args.instances:
            run_instance(k, rows, args, schedules)
            rows.write(csv_path)
        for name, d in schedules.items():
            s = d["best_lp_heuristic"]
            hints[name] = None if s is None else {
                "method": s.method, "makespan": s.makespan,
                "ops": [[o.job, o.index, o.machine, o.start, o.end] for o in s.operations],
            }
            for m in ("dispatch_best", "lp_rounding", "milp_time_indexed"):
                sm = d[m]
                if sm is not None:
                    hints.setdefault("_gantt", {}).setdefault(name, {})[m] = {
                        "method": sm.method, "makespan": sm.makespan,
                        "ops": [[o.job, o.index, o.machine, o.start, o.end] for o in sm.operations]}
        (RESULTS / "lp_heuristic_schedules.json").write_text(json.dumps(hints))
    rows.write(csv_path)
    log(f"done in {time.perf_counter() - t_all:.1f}s; wrote {csv_path}")


if __name__ == "__main__":
    sys.exit(main())
