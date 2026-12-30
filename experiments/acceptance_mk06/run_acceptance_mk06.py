#!/usr/bin/env python
"""Order acceptance and scheduling with a fixed horizon on Brandimarte Mk06.

Run from the repository root:
    PYTHONPATH=. .venv/bin/python experiments/acceptance_mk06/run_acceptance_mk06.py
"""

from __future__ import annotations

import csv
import json
import math
import random
import statistics
import sys
import time
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from fjsp.acceptance import (  # noqa: E402
    acceptance_lp,
    check_acceptance,
    generate_acceptance_data,
    greedy,
    load_acceptance_data,
    randomized_rounding,
    random_sampling_acceptance,
    rollout_acceptance,
    save_acceptance_data,
    solve_acceptance_cpsat,
    trivial_upper_bound,
)
from fjsp.instance import load_brandimarte  # noqa: E402

OUT = Path(__file__).resolve().parent / "results"
DATA = ROOT / "data" / "acceptance" / "mk06_acceptance.json"
HORIZONS = [29, 44, 58]
BUDGETS = [0.5, 1.0, 2.0, 5.0]
SEEDS = [0, 1, 2]
ALPHAS = [1.0, 0.8, 0.6]
HINT_SHARE = 0.2
RR_SEEDS = 300

METHODS = {
    "greedy": "Greedy by density",
    "randomized_rounding": "Randomized rounding + delays",
    "rollout": "Rollout with rejection",
    "random_sampling": "Random sampling with rejection",
    "cpsat_1": "CP-SAT, 1 worker",
    "cpsat_8": "CP-SAT, 8 workers",
    "cpsat_hint_1": "CP-SAT + hint, 1 worker",
    "cpsat_hint_8": "CP-SAT + hint, 8 workers",
}


def checked(inst, data, sol, H):
    errs = check_acceptance(inst, sol.schedule, sol.accepted, H)
    if errs:
        raise RuntimeError(f"invalid acceptance solution: {errs}")
    return sol


def stats(inst, data, sol):
    pos = [j for j in range(inst.n_jobs) if data.gains[j] - data.costs[j] > 0]
    acc = set(sol.accepted)
    return {
        "profit": round(sol.profit, 4),
        "n_accepted": len(sol.accepted),
        "accepted": " ".join(map(str, sol.accepted)),
        "positive_rejected": sum(1 for j in pos if j not in acc),
        "negative_accepted": sum(1 for j in sol.accepted if data.gains[j] - data.costs[j] < 0),
    }


def timed_rr(inst, data, H, lp, budget, seed, on_improvement=None):
    rng = random.Random(seed)
    deadline = time.perf_counter() + budget
    best = None
    n = 0
    while time.perf_counter() < deadline:
        a = ALPHAS[n % len(ALPHAS)]
        s = randomized_rounding(inst, data, H, lp, rng, a)
        n += 1
        if best is None or s.profit > best.profit + 1e-9:
            best = s
            if on_improvement:
                on_improvement(best)
    return best, n


def timed_method(inst, data, H, lp, method, budget, seed):
    """Run one method for the given wall-clock budget. Returns dict."""
    t0 = time.perf_counter()
    trace = []

    def record(sol):
        trace.append({"time": time.perf_counter() - t0, "profit": sol.profit})

    info = {}
    if method == "greedy":
        sol = greedy(inst, data, H)
        record(sol)
    elif method == "randomized_rounding":
        sol, n = timed_rr(inst, data, H, lp, budget, seed, record)
        info["trials"] = n
    elif method == "rollout":
        sol, info = rollout_acceptance(inst, data, H, random.Random(seed), t0 + budget, lp, on_improvement=record)
    elif method == "random_sampling":
        sol, n = random_sampling_acceptance(inst, data, H, random.Random(seed), t0 + budget, lp, on_improvement=record)
        info["trials"] = n
    elif method.startswith("cpsat"):
        hint = None
        if "hint" in method:
            hint, _ = random_sampling_acceptance(inst, data, H, random.Random(seed), t0 + HINT_SHARE * budget, lp,
                                                 on_improvement=record)
        offset = time.perf_counter() - t0
        remaining = max(0.001, budget - offset)
        r = solve_acceptance_cpsat(inst, data, H, remaining, int(method[-1]), seed, hint, record_trace=True)
        for e in r["trace"]:
            p = e["profit"]
            if not trace or p > trace[-1]["profit"] + 1e-9:
                trace.append({"time": offset + e["time"], "profit": p, "bound": e["bound"]})
        sol = r["solution"]
        if hint is not None and (sol is None or hint.profit > sol.profit + 1e-9):
            sol = hint
        if sol is None:
            from fjsp.acceptance import AcceptanceSolution
            from fjsp.schedule import Schedule
            sol = AcceptanceSolution([], Schedule([]), 0.0, "cpsat")
        info = {"status": r["status"], "bound": r["bound"],
                "hint_profit": None if hint is None else hint.profit}
    else:
        raise ValueError(method)
    checked(inst, data, sol, H)
    return {"solution": sol, "trace": trace, "runtime": time.perf_counter() - t0, **info}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    inst = load_brandimarte(6)
    if not DATA.exists():
        save_acceptance_data(generate_acceptance_data(inst, seed=1), DATA)
    data = load_acceptance_data(DATA)
    print(data.description)
    print("net", [round(w, 2) for w in data.net])

    summary = {"data": data.to_dict(), "horizons": {}}
    dist_rows = []
    time_rows = []
    traces = []

    for H in HORIZONS:
        lp = acceptance_lp(inst, data, H)
        lp_noht = acceptance_lp(inst, data, H, heads_tails_filter=False)
        hs = {"lp_ub": lp["objective"], "lp_ub_without_heads_tails": lp_noht["objective"],
              "lp_y": lp["y"], "lp_runtime": lp["runtime"], "trivial_ub": trivial_upper_bound(data)}
        # distribution of randomized rounding, 300 seeds per alpha
        hs["rr_distribution"] = {}
        for a in ALPHAS:
            rng = random.Random(100 + int(a * 10))
            sols = [checked(inst, data, randomized_rounding(inst, data, H, lp, rng, a), H) for _ in range(RR_SEEDS)]
            ps = sorted(s.profit for s in sols)
            hs["rr_distribution"][str(a)] = {"min": ps[0], "median": statistics.median(ps),
                                             "mean": statistics.mean(ps), "max": ps[-1]}
            for i, s in enumerate(sols):
                dist_rows.append({"H": H, "alpha": a, "seed": i, **stats(inst, data, s)})
        g = checked(inst, data, greedy(inst, data, H), H)
        hs["greedy"] = stats(inst, data, g)

        hs["timed"] = {}
        for budget in BUDGETS:
            for seed in SEEDS:
                for m in METHODS:
                    r = timed_method(inst, data, H, lp, m, budget, seed)
                    sol = r["solution"]
                    row = {"H": H, "method": m, "budget": budget, "seed": seed, **stats(inst, data, sol),
                           "runtime": round(r["runtime"], 4), "status": r.get("status", ""),
                           "cpsat_bound": r.get("bound", ""), "trials": r.get("trials", ""),
                           "hint_profit": r.get("hint_profit", "")}
                    time_rows.append(row)
                    for e in r["trace"]:
                        traces.append({"H": H, "method": m, "budget": budget, "seed": seed,
                                       "time": round(e["time"], 6), "profit": e["profit"]})
                    print(f"H={H} {m:20s} {budget}s seed {seed}: profit {sol.profit:.2f} accepted {sol.accepted}", flush=True)
        for workers in (1, 8):
            r = solve_acceptance_cpsat(inst, data, H, 60.0, workers, 0, None, record_trace=True)
            sol = r["solution"]
            if sol is not None:
                checked(inst, data, sol, H)
            hs[f"cpsat60_w{workers}"] = {"status": r["status"], "profit": r["profit"], "bound": r["bound"],
                                         "runtime": r["runtime"],
                                         **(stats(inst, data, sol) if sol is not None else {}),
                                         "trace": r["trace"]}
            for e in r["trace"]:
                traces.append({"H": H, "method": f"cpsat60_w{workers}", "budget": 60.0, "seed": 0,
                               "time": round(e["time"], 6), "profit": e["profit"]})
            print(f"H={H} cpsat 60s {workers} workers: {r['status']} profit {r['profit']} bound {r['bound']}", flush=True)
        summary["horizons"][str(H)] = hs

    def write_csv(path, rows):
        if not rows:
            return
        with open(path, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)

    write_csv(OUT / "rr_distribution.csv", dist_rows)
    write_csv(OUT / "timed_runs.csv", time_rows)
    write_csv(OUT / "traces.csv", traces)
    (OUT / "summary.json").write_text(json.dumps(summary, indent=1, default=str))
    write_report(inst, data, summary, time_rows, traces)


def best_median(rows):
    vals = [r["profit"] for r in rows]
    return max(vals), statistics.median(vals)


def write_report(inst, data, summary, time_rows, traces):
    lines = ["# Order acceptance on Mk06: results", ""]
    lines.append(f"Data: {data.description}.")
    lines.append("")
    lines.append("| Job | " + " | ".join(str(j) for j in range(inst.n_jobs)) + " |")
    lines.append("|---" * (inst.n_jobs + 1) + "|")
    lines.append("| Gain g_j | " + " | ".join(f"{g:.2f}" for g in data.gains) + " |")
    lines.append("| Cost c_j | " + " | ".join(f"{c:.2f}" for c in data.costs) + " |")
    lines.append("| Net w_j | " + " | ".join(f"{w:.2f}" for w in data.net) + " |")
    lines.append("")
    for H in HORIZONS:
        hs = summary["horizons"][str(H)]
        ub = hs["lp_ub"]
        lines.append(f"## H = {H}")
        lines.append("")
        lines.append(f"Acceptance LP upper bound: {ub:.2f} (without heads/tails filtering: {hs['lp_ub_without_heads_tails']:.2f}); "
                     f"trivial bound sum max(w_j, 0): {hs['trivial_ub']:.2f}. LP values y_j: "
                     + ", ".join(f"{y:.3f}" for y in hs["lp_y"]) + ".")
        lines.append("")
        lines.append("| Method | 0.5 s | 1 s | 2 s | 5 s |")
        lines.append("|---|---|---|---|---|")
        for m, name in METHODS.items():
            cells = []
            for b in BUDGETS:
                rs = [r for r in time_rows if r["H"] == H and r["method"] == m and r["budget"] == b]
                bst, med = best_median(rs)
                if ub > 1e-9:
                    cells.append(f"{bst:.2f} / {med:.2f} ({bst / ub:.3f})")
                else:
                    cells.append(f"{bst:.2f} / {med:.2f}")
            lines.append(f"| {name} | " + " | ".join(cells) + " |")
        lines.append("")
        lines.append("Cells: best / median profit over 3 seeds; in parentheses best profit / LP upper bound.")
        lines.append("")
        lines.append("| Method (5 s, best seed) | Profit | LP UB - profit | Profit / LP UB | Accepted jobs | Net-positive jobs rejected |")
        lines.append("|---|---|---|---|---|---|")
        for m, name in METHODS.items():
            rs = [r for r in time_rows if r["H"] == H and r["method"] == m and r["budget"] == 5.0]
            r = max(rs, key=lambda r: r["profit"])
            ratio = f"{r['profit'] / ub:.3f}" if ub > 1e-9 else "-"
            lines.append(f"| {name} | {r['profit']:.2f} | {ub - r['profit']:.2f} | {ratio} | {r['n_accepted']} ({r['accepted']}) | {r['positive_rejected']} |")
        for w in (1, 8):
            c = hs[f"cpsat60_w{w}"]
            ratio = f"{c['profit'] / ub:.3f}" if ub > 1e-9 and c["profit"] is not None else "-"
            pr = "-" if c["profit"] is None else f"{c['profit']:.2f}"
            gap = "-" if c["profit"] is None else f"{ub - c['profit']:.2f}"
            lines.append(f"| CP-SAT 60 s, {w} workers ({c['status']}, bound {c['bound']:.2f}) | {pr} | {gap} | {ratio} | "
                         f"{c.get('n_accepted', '-')} ({c.get('accepted', '')}) | {c.get('positive_rejected', '-')} |")
        lines.append("")
        lines.append("Randomized rounding, 300 seeds per alpha:")
        lines.append("")
        lines.append("| alpha | min | median | mean | max |")
        lines.append("|---|---|---|---|---|")
        for a, dd in hs["rr_distribution"].items():
            lines.append(f"| {a} | {dd['min']:.2f} | {dd['median']:.2f} | {dd['mean']:.2f} | {dd['max']:.2f} |")
        lines.append("")

    (OUT / "summary.md").write_text("\n".join(lines) + "\n")

    # plot: profit vs time, one panel per H, 5 s runs, median over seeds
    fig, axes = plt.subplots(1, len(HORIZONS), figsize=(16, 5), sharey=False)
    colors = plt.cm.tab10.colors
    for ax, H in zip(axes, HORIZONS):
        ub = summary["horizons"][str(H)]["lp_ub"]
        for i, (m, name) in enumerate(METHODS.items()):
            per_seed = []
            for seed in SEEDS:
                tr = sorted([t for t in traces if t["H"] == H and t["method"] == m and t["budget"] == 5.0 and t["seed"] == seed],
                            key=lambda t: t["time"])
                per_seed.append(tr)
            times = sorted({t["time"] for tr in per_seed for t in tr if t["time"] > 0})
            xs, ys = [], []
            for t in times:
                vals = []
                for tr in per_seed:
                    v = [e["profit"] for e in tr if e["time"] <= t]
                    vals.append(max(v) if v else -math.inf)
                med = statistics.median(vals)
                if not math.isinf(med):
                    xs.append(t)
                    ys.append(med)
            if xs:
                xs.append(max(5.0, xs[-1]))
                ys.append(ys[-1])
                ax.step(xs, ys, where="post", color=colors[i], label=name,
                        ls="--" if m.startswith("cpsat") else "-", lw=1.7)
        for w, col in ((8, "black"),):
            c = summary["horizons"][str(H)][f"cpsat60_w{w}"]
            if c["profit"] is not None:
                ax.axhline(c["profit"], color=col, ls=":", lw=1.2, label=f"CP-SAT 60 s, 8 workers: {c['profit']:.2f}")
        if ub > 0:
            ax.axhline(ub, color="gray", ls="-.", lw=1, label=f"LP upper bound {ub:.2f}")
        ax.set_xscale("log")
        ax.set_xlabel("Wall-clock time (s, log scale)")
        ax.set_title(f"H = {H}")
        ax.grid(True, which="major", alpha=0.25)
    axes[0].set_ylabel("Best profit so far (median over 3 seeds)")
    axes[-1].legend(fontsize=7, loc="lower right")
    fig.suptitle("Mk06 order acceptance with a fixed horizon")
    fig.tight_layout()
    fig.savefig(OUT / "acceptance_anytime.png", dpi=130)
    plt.close(fig)


if __name__ == "__main__":
    main()
