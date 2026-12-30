#!/usr/bin/env python
"""Equal wall-clock comparison of randomized methods and CP-SAT on Mk06.

Run from the repository root, with no other heavy job on the machine:
    PYTHONPATH=. .venv/bin/python experiments/randomized_mk06/run_anytime_mk06.py
Use --report-only to regenerate the summary and plot from the saved runs.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
import sys
import time
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from fjsp.anytime import timed_randomized, value_at  # noqa: E402
from fjsp.checker import check_schedule  # noqa: E402
from fjsp.cpsat import solve_cpsat  # noqa: E402
from fjsp.decoder import best_dispatch  # noqa: E402
from fjsp.instance import load_brandimarte  # noqa: E402

OUT = Path(__file__).resolve().parent / "results"
LB = 48
BUDGETS = [0.5, 1.0, 2.0, 5.0]
SEEDS = [0, 1, 2]
HINT_SHARE = 0.2
METHODS = {
    "rollout": "Rollout with restarts",
    "random_sampling": "Random sampling",
    "random_delays": "Random delays",
    "cpsat_1": "CP-SAT, 1 worker",
    "cpsat_8": "CP-SAT, 8 workers",
    "cpsat_hint_1": "CP-SAT + hint, 1 worker",
    "cpsat_hint_8": "CP-SAT + hint, 8 workers",
}


def timed_cpsat(inst, time_limit, workers, seed, hinted=False):
    t0 = time.perf_counter()
    hint = None
    trace = []
    hint_time = 0.0
    if hinted:
        h = timed_randomized(inst, "random_sampling", HINT_SHARE * time_limit, seed=seed)
        hint = h["schedule"]
        hint_time = time.perf_counter() - t0
        trace.extend(dict(e, source="hint") for e in h["trace"])
    horizon = int(best_dispatch(inst, objective="makespan").makespan)
    # Model construction is part of the budget. The solver limit is the time
    # left now; callback times are measured from the start of the whole run.
    offset = time.perf_counter() - t0
    remaining = max(0.001, time_limit - offset)
    r = solve_cpsat(inst, time_limit=remaining, workers=workers, hint=hint,
                    horizon=horizon, seed=seed, record_trace=True)
    elapsed = time.perf_counter() - t0
    # CP-SAT sometimes delivers a solution when it shuts down, a few
    # milliseconds after the limit. Keep every returned solution and record
    # its actual time; the overrun is visible in runtime.
    for e in r["trace"]:
        t = offset + e["time"]
        cur = trace[-1]["makespan"] if trace else math.inf
        if e["makespan"] < cur:
            trace.append({"time": t, "makespan": e["makespan"], "bound": e["bound"], "source": "cpsat"})
    cp_sched = r["schedule"]
    if cp_sched is not None:
        check_schedule(inst, cp_sched, raise_on_error=True)
    final = trace[-1]["makespan"] if trace else None
    return {
        "makespan": final,
        "solver_makespan": r["makespan"],
        "bound": r["bound"],
        "status": r["status"],
        "trace": trace,
        "runtime": elapsed,
        "hint_makespan": None if hint is None else hint.makespan,
        "hint_time": hint_time,
    }


def run():
    inst = load_brandimarte(6)
    runs = []

    def save(method, budget, seed, r):
        d = {k: v for k, v in r.items() if k != "schedule"}
        d.update(method=method, budget=budget, seed=seed)
        d["ratio_lb"] = None if d["makespan"] is None else d["makespan"] / LB
        d["makespan_by_strict_deadline"] = value_at(d["trace"], budget)
        runs.append(d)
        (OUT / "anytime_runs.json").write_text(json.dumps(runs, indent=1))
        with open(OUT / "anytime_runs.csv", "w", newline="") as f:
            fields = ["method", "budget", "seed", "makespan", "ratio_lb", "bound", "status",
                      "runtime", "first_solution_time", "makespan_by_strict_deadline", "hint_makespan", "hint_time", "iterations", "restarts"]
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            for x in runs:
                row = {k: x.get(k, "") for k in fields}
                row["first_solution_time"] = x["trace"][0]["time"] if x["trace"] else ""
                w.writerow(row)
        print(f"{method:16s} {budget:5.1f}s seed {seed}: makespan={d['makespan']} "
              f"bound={d.get('bound')} runtime={d['runtime']:.3f}", flush=True)

    for budget in BUDGETS:
        for seed in SEEDS:
            for method in METHODS:
                if method.startswith("cpsat"):
                    r = timed_cpsat(inst, budget, int(method[-1]), seed, hinted="hint" in method)
                else:
                    r = timed_randomized(inst, method, budget, seed=seed)
                save(method, budget, seed, r)
    save("cpsat_8_long", 60.0, 0, timed_cpsat(inst, 60.0, 8, 0))
    return runs


def agg(rs, budget):
    vals = [r["makespan"] for r in rs if r["makespan"] is not None]
    if not vals:
        return None
    return {
        "best": int(min(vals)),
        "worst": int(max(vals)),
        "solved": len(vals),
        "n": len(rs),
    }


def first_hit(trace, target=59):
    for e in trace:
        if e["makespan"] <= target:
            return e["time"]
    return None


def fmt_s(x):
    return "-" if x is None else f"{x:.3f}"


def report(runs):
    lines = ["# Mk06: equal wall-clock comparison", "",
             "Each cell: best / median makespan over 3 seeds. The number in parentheses is the best makespan divided by LB = 48. "
             "A dash means no feasible schedule was found in any seed. "
             "[k/3] means that only k of the 3 seeds found a schedule.", ""]
    head = "| Method | " + " | ".join(f"{b:g} s" for b in BUDGETS) + " |"
    lines += [head, "|---" * (len(BUDGETS) + 1) + "|"]
    table = list(lines[4:])
    for m, name in METHODS.items():
        cells = []
        for b in BUDGETS:
            rs = [r for r in runs if r["method"] == m and r["budget"] == b]
            a = agg(rs, b)
            if a is None:
                cells.append("-")
                continue
            med = statistics.median([math.inf if r["makespan"] is None else r["makespan"] for r in rs])
            med_s = "-" if math.isinf(med) else f"{med:g}"
            c = f"{a['best']} / {med_s} ({a['best'] / LB:.2f})"
            if a["solved"] < a["n"]:
                c += f" [{a['solved']}/{a['n']}]"
            cells.append(c)
        line = f"| {name} | " + " | ".join(cells) + " |"
        lines.append(line)
        table.append(line)

    lines += ["", "## CP-SAT bounds and first solutions", "",
              "| Method | Budget (s) | Seed | Makespan | CP-SAT bound | First solution (s) | Runtime (s) | Hint |",
              "|---|---|---|---|---|---|---|---|"]
    for r in runs:
        if r["method"].startswith("cpsat"):
            fs = r["trace"][0]["time"] if r["trace"] else None
            mk = "-" if r["makespan"] is None else f"{r['makespan']:g}"
            hint = "-" if r.get("hint_makespan") is None else f"{r['hint_makespan']:g} in {r['hint_time']:.3f} s"
            lines.append(f"| {METHODS.get(r['method'], 'CP-SAT, 8 workers, long run')} | {r['budget']:g} | {r['seed']} | "
                         f"{mk} | {r['bound']:g} | {fmt_s(fs)} | {r['runtime']:.3f} | {hint} |")

    lines += ["", "## Long run: CP-SAT, 8 workers, 60 s, seed 0", "",
              "| Time (s) | Makespan | Makespan / 48 | CP-SAT bound at this solution |",
              "|---|---|---|---|"]
    long = next((r for r in runs if r["method"] == "cpsat_8_long"), None)
    if long:
        for e in long["trace"]:
            lines.append(f"| {e['time']:.3f} | {e['makespan']:g} | {e['makespan'] / LB:.2f} | {e.get('bound', 0):g} |")
        hit = first_hit(long["trace"])
        lines += ["", f"First makespan <= 59: {fmt_s(hit)} s. Final CP-SAT bound: {long['bound']:g}."]

    for extra in [r for r in runs if r["method"] == "cpsat_8_long"][1:]:
        lines += ["", f"## Additional long run: CP-SAT, 8 workers, 60 s, seed {extra['seed']}", "",
                  "| Time (s) | Makespan | Makespan / 48 | CP-SAT bound at this solution |",
                  "|---|---|---|---|"]
        for e in extra["trace"]:
            lines.append(f"| {e['time']:.3f} | {e['makespan']:g} | {e['makespan'] / LB:.2f} | {e.get('bound', 0):g} |")
        lines += ["", f"First makespan <= 59: {fmt_s(first_hit(extra['trace']))} s. Final CP-SAT bound: {extra['bound']:g}."]

    lines += ["", "## First solution, 5 s runs", "",
              "| Method | Median time of first solution, 5 s runs (s) |", "|---|---|"]
    for m, name in METHODS.items():
        ts = [r["trace"][0]["time"] if r["trace"] else math.inf
              for r in runs if r["method"] == m and r["budget"] == 5.0]
        med = statistics.median(ts)
        lines.append(f"| {name} | {'-' if math.isinf(med) else f'{med:.4f}'} |")
    (OUT / "anytime_summary.md").write_text("\n".join(lines) + "\n")

    fig, ax = plt.subplots(figsize=(10, 5.8))
    colors = plt.cm.tab10.colors
    for i, (m, name) in enumerate(METHODS.items()):
        rs = [r for r in runs if r["method"] == m and r["budget"] == 5.0]
        times = sorted({e["time"] for r in rs for e in r["trace"] if e["time"] > 0})
        xs, ys = [], []
        for t in times:
            med = statistics.median([math.inf if value_at(r["trace"], t) is None else value_at(r["trace"], t) for r in rs])
            if not math.isinf(med):
                xs.append(t)
                ys.append(med)
        if xs:
            xs.append(max(5.0, xs[-1]))
            ys.append(ys[-1])
            ax.step(xs, ys, where="post", color=colors[i], label=name,
                    ls="-" if not m.startswith("cpsat") else "--", lw=1.8)
    longs = [r for r in runs if r["method"] == "cpsat_8_long"]
    if longs:
        long = next((r for r in longs if first_hit(r["trace"]) is not None), longs[0])
    if long:
        xs = [e["time"] for e in long["trace"]] + [long["runtime"]]
        ys = [e["makespan"] for e in long["trace"]]
        if ys:
            ys.append(ys[-1])
            ax.step(xs, ys, where="post", color="black", alpha=0.75, lw=1.2,
                    label=f"CP-SAT, 8 workers, 60 s run (seed {long['seed']})")
    ax.axhline(58, color="gray", ls=":", lw=1, label="Best known 58")
    if not any(r["trace"] for r in runs if r["method"] == "cpsat_1"):
        ax.plot([], [], ls="none", label="CP-SAT, 1 worker: no solution within 5 s")
    ax.set_xscale("log")
    ax.set_xlabel("Wall-clock time (s, log scale)")
    ax.set_ylabel("Best makespan so far")
    ax.set_title("Mk06: anytime comparison (5 s runs: median over 3 seeds)")
    ax.grid(True, which="major", alpha=0.25)
    ax.set_ylim(56, 100)
    ax.legend(fontsize=8, ncol=2)
    fig.tight_layout()
    fig.savefig(OUT / "anytime_comparison.png", dpi=140)
    plt.close(fig)

    with open(OUT / "anytime_traces.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["method", "budget", "seed", "time", "makespan", "ratio_lb", "bound", "source"])
        for r in runs:
            for e in r["trace"]:
                w.writerow([r["method"], r["budget"], r["seed"], round(e["time"], 6), e["makespan"],
                            round(e["makespan"] / LB, 4), e.get("bound", ""), e.get("source", "randomized")])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--report-only", action="store_true")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    runs = json.loads((OUT / "anytime_runs.json").read_text()) if args.report_only else run()
    report(runs)


if __name__ == "__main__":
    main()
