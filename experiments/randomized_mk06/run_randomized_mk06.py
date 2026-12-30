#!/usr/bin/env python
"""Randomized approximation experiment on Brandimarte Mk06.

Part A: rollout of a randomized MWKR dispatch policy, with and without pruning
by the ready-time-adjusted load LP, plus plain random sampling of the base
policy as a baseline.
Part B: assignment/load LP -> rounding (independent, dependent, LST-style) ->
random delays -> flattening -> left shift.

Usage (from the repository root):
    PYTHONPATH=. .venv/bin/python experiments/randomized_mk06/run_randomized_mk06.py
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
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from fjsp.bounds import lb_headtail  # noqa: E402
from fjsp.checker import check_schedule  # noqa: E402
from fjsp.decoder import best_dispatch, list_schedule  # noqa: E402
from fjsp.instance import load_brandimarte  # noqa: E402
from fjsp.randomized import (  # noqa: E402
    BasePolicy,
    RemainingLoadLP,
    assignment_lp,
    assignment_stats,
    dependent_rounding,
    independent_rounding,
    lst_rounding,
    random_delay_trial,
    random_sampling,
    rollout,
    valid_assignment,
)

OUT = Path(__file__).resolve().parent / "results"
LB_KNOWN = 48  # lb_headtail on Mk06 (results/results.csv)
BEST_KNOWN = 58  # SchedulingLab/fjsp-instances, see main README
CPSAT = 59
LP_HEUR = 68

BUDGETS = [250, 1000, 4000, 16000]
SEEDS_A = [0, 1, 2, 3, 4]
POLICY = BasePolicy(temperature=0.05, machine_temperature=0.3)
ROLLOUT_KW = dict(samples=3, top_ops=4, machines_per_op=2)
SEEDS_B = 300
DELAY_SCALES = [0.5, 1.0, 2.0]


def left_shift_schedule(inst, s):
    pref = {(o.job, o.index): o.machine for o in s.operations}
    order = {(o.job, o.index): (o.start, o.end) for o in s.operations}
    return list_schedule(inst, lambda j, k: order[(j, k)], machine_pref=pref, machine_rule="preferred")


def part_a(inst, rows):
    lp = RemainingLoadLP(inst)
    summary = []
    for method in ["rollout_prune", "rollout_noprune", "random_sampling"]:
        for budget in BUDGETS:
            for seed in SEEDS_A:
                t0 = time.perf_counter()
                if method == "random_sampling":
                    best, first = random_sampling(inst, budget, seed=seed, policy=POLICY)
                    rec = dict(first=first, calls=budget, candidates=0, pruned=0, decisions=0)
                else:
                    r = rollout(inst, budget, seed=seed, prune=(method == "rollout_prune"),
                                policy=POLICY, lp=lp if method == "rollout_prune" else None, **ROLLOUT_KW)
                    best = r.schedule
                    rec = dict(first=r.first_makespan, calls=r.base_policy_calls, candidates=r.candidates,
                               pruned=r.pruned, decisions=r.decisions)
                rt = time.perf_counter() - t0
                assert not check_schedule(inst, best), (method, budget, seed)
                ls = left_shift_schedule(inst, best)
                assert not check_schedule(inst, ls)
                assert best.makespan <= rec["first"] or method == "random_sampling"
                rows.append({
                    "part": "A", "method": method, "variant": "", "lp_point": "", "delay_scale": "",
                    "seed": seed, "budget": budget, "first_makespan": rec["first"],
                    "makespan": best.makespan, "left_shifted_makespan": ls.makespan,
                    "base_policy_calls": rec["calls"], "candidates": rec["candidates"],
                    "pruned": rec["pruned"], "decisions": rec["decisions"],
                    "runtime": round(rt, 4), "feasible": True,
                })
            print(f"A {method} budget {budget} done", flush=True)
    return summary


def part_b(inst, rows):
    lb, _ = lb_headtail(inst, best_dispatch(inst).makespan)
    assert lb == LB_KNOWN, lb
    opt = assignment_lp(inst)
    T_opt = opt["T"]
    points = [("Tstar_48", float(lb)), ("Topt", float(T_opt))]
    meta = {"lb_headtail": lb, "T_opt_continuous": T_opt, "points": {}}
    for pname, T in points:
        sol = assignment_lp(inst, T, forbid_long=True, job_length_limits=True)
        assert sol["status"] == "Optimal", (pname, sol["status"])
        x = sol["x"]
        sol_nj = assignment_lp(inst, T, forbid_long=True, job_length_limits=False)
        x_nj = sol_nj["x"]
        frac = lambda xx: sum(1 for d in xx.values() for v in d.values() if 1e-6 < v < 1 - 1e-6)
        lst_a, lst_info = lst_rounding(inst, x_nj, random.Random(0))
        lst_full_a, lst_full_info = lst_rounding(inst, x, random.Random(0))
        meta["points"][pname] = {
            "T": T,
            "fractional_values_job_limited_lp": frac(x),
            "fractional_values_load_only_lp": frac(x_nj),
            "lst_load_only": lst_info,
            "lst_job_limited": lst_full_info,
        }
        variants = {
            "independent": lambda rng: independent_rounding(inst, x, rng),
            "dependent": lambda rng: dependent_rounding(inst, x, rng)[0],
            "lst_load_only": lambda rng: lst_a,
            "lst_job_limited_fallback": lambda rng: lst_rounding(inst, x, rng)[0],
        }
        for vname, rnd in variants.items():
            for c in DELAY_SCALES:
                for seed in range(SEEDS_B):
                    rng = random.Random(seed * 1000003 + (0 if pname == "Tstar_48" else 500000) + 10000 * ["independent", "dependent", "lst_load_only", "lst_job_limited_fallback"].index(vname))
                    t0 = time.perf_counter()
                    assign = rnd(rng)
                    assert valid_assignment(inst, assign)
                    # delays use their own stream so that the assignment of a seed is
                    # the same across delay scales
                    drng = random.Random((seed * 7919 + int(c * 100)) & 0xFFFFFFFF)
                    tr = random_delay_trial(inst, assign, c, drng)
                    rt = time.perf_counter() - t0
                    assert tr["flat_feasible"] and tr["shifted_feasible"], (pname, vname, c, seed)
                    rows.append({
                        "part": "B", "method": "lp_rounding_random_delays", "variant": vname,
                        "lp_point": pname, "delay_scale": c, "seed": seed, "budget": "",
                        "Pi": tr["Pi"], "P": tr["P"], "p_max": tr["p_max"],
                        "congestion": tr["congestion"], "parallel_makespan": tr["parallel_makespan"],
                        "flat_makespan": tr["flat_makespan"], "shifted_makespan": tr["shifted_makespan"],
                        "makespan": tr["shifted_makespan"], "runtime": round(rt, 5), "feasible": True,
                    })
                print(f"B {pname} {vname} c={c} done", flush=True)
    return meta


def q(vals):
    vals = sorted(vals)
    return {
        "min": vals[0], "median": statistics.median(vals), "mean": statistics.mean(vals),
        "max": vals[-1], "p10": float(np.percentile(vals, 10)), "p90": float(np.percentile(vals, 90)),
    }


def fmt(d, nd=0):
    if nd == 0:
        return f"{d['min']:.0f} / {d['median']:.0f} / {d['mean']:.1f} / {d['max']:.0f}"
    return f"{d['min']:.{nd}f} / {d['median']:.{nd}f} / {d['mean']:.{nd}f} / {d['max']:.{nd}f}"


def analyse(rows, meta):
    A = [r for r in rows if r["part"] == "A"]
    B = [r for r in rows if r["part"] == "B"]
    lines = []
    lines.append("# Randomized approximation on Mk06: results\n")
    lines.append(f"Lower bound LB = lb_headtail = {LB_KNOWN}; best known makespan {BEST_KNOWN}; "
                 f"CP-SAT {CPSAT} (60 s); best LP heuristic {LP_HEUR}. "
                 f"Continuous optimum of the assignment/load LP: {meta['T_opt_continuous']:.4f}.\n")
    lines.append("Every schedule in these results passed fjsp.checker.check_schedule.\n")

    # ---------------- Part A
    lines.append("## Part A: rollout with LP pruning\n")
    lines.append(f"Base policy: randomized MWKR (temperature {POLICY.temperature}, machine temperature "
                 f"{POLICY.machine_temperature}). Rollout: top {ROLLOUT_KW['top_ops']} ready operations by MWKR, "
                 f"{ROLLOUT_KW['machines_per_op']} earliest-finishing machines each, {ROLLOUT_KW['samples']} "
                 f"sampled completions per candidate. {len(SEEDS_A)} seeds per budget.\n")
    lines.append("| Method | Budget | First schedule (min/median/max) | Result makespan min / median / mean / max | Best | Left-shifted result min / median / max | Candidates evaluated | Pruned | Pruned share | Mean runtime (s) |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|")
    a_tab = {}
    for method in ["rollout_prune", "rollout_noprune", "random_sampling"]:
        for budget in BUDGETS:
            rs = [r for r in A if r["method"] == method and r["budget"] == budget]
            ms = q([r["makespan"] for r in rs])
            fs = [r["first_makespan"] for r in rs]
            lsm = sorted(r["left_shifted_makespan"] for r in rs)
            cand = sum(r["candidates"] for r in rs)
            pr = sum(r["pruned"] for r in rs)
            share = f"{100 * pr / cand:.1f}%" if cand else "-"
            rt = statistics.mean(r["runtime"] for r in rs)
            a_tab[(method, budget)] = dict(ms=ms, pruned=pr, cand=cand, per_seed=[(r["seed"], r["first_makespan"], r["makespan"], r["left_shifted_makespan"], r["pruned"], r["candidates"]) for r in rs])
            lines.append(f"| {method} | {budget} | {min(fs)} / {statistics.median(fs):.0f} / {max(fs)} | {fmt(ms)} | {ms['min']:.0f} | "
                         f"{lsm[0]} / {statistics.median(lsm):.0f} / {lsm[-1]} | {cand} | {pr} | {share} | {rt:.2f} |")
    lines.append("")
    lines.append("Per seed (seed: first schedule -> rollout result, left-shifted; pruned/candidates):\n")
    for method in ["rollout_prune", "rollout_noprune"]:
        for budget in BUDGETS:
            ps = a_tab[(method, budget)]["per_seed"]
            lines.append(f"* {method}, budget {budget}: " + "; ".join(
                f"s{s}: {f} -> {m}, {l} ({p}/{c})" for s, f, m, l, p, c in ps))
    lines.append("")
    viol = [r for r in A if r["method"] != "random_sampling" and r["makespan"] > r["first_makespan"]]
    lines.append(f"Rollout results worse than their first base-policy schedule: {len(viol)}.\n")

    # plot ii
    fig, ax = plt.subplots(figsize=(7, 4.5))
    for method, marker in [("rollout_prune", "o"), ("rollout_noprune", "s"), ("random_sampling", "^")]:
        med = [a_tab[(method, b)]["ms"]["median"] for b in BUDGETS]
        lo = [a_tab[(method, b)]["ms"]["min"] for b in BUDGETS]
        hi = [a_tab[(method, b)]["ms"]["max"] for b in BUDGETS]
        ax.plot(BUDGETS, med, marker=marker, label=f"{method} (median)")
        ax.fill_between(BUDGETS, lo, hi, alpha=0.15)
    ax.axhline(BEST_KNOWN, color="k", ls="--", lw=1, label=f"best known {BEST_KNOWN}")
    ax.axhline(CPSAT, color="tab:red", ls=":", lw=1.2, label=f"CP-SAT {CPSAT}")
    ax.axhline(LP_HEUR, color="tab:green", ls="-.", lw=1.2, label=f"LP heuristics {LP_HEUR}")
    ax.set_xscale("log")
    ax.set_xlabel("budget (base-policy completions)")
    ax.set_ylabel("makespan")
    ax.set_title("Mk06: rollout makespan vs budget (band: min-max over 5 seeds)")
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(OUT / "rollout_vs_budget.png", dpi=130)
    plt.close(fig)

    # ---------------- Part B
    lines.append("## Part B: LP -> rounding -> random delays\n")
    for pname, pm in meta["points"].items():
        lines.append(f"* LP point {pname} (T = {pm['T']:.4f}): fractional values in the vertex of the LP with job-length limits: "
                     f"{pm['fractional_values_job_limited_lp']}; in the vertex of the load-only LP: {pm['fractional_values_load_only_lp']}. "
                     f"LST matching on the load-only LP: {pm['lst_load_only']}; on the job-limited LP: {pm['lst_job_limited']}.")
    lines.append("")
    lines.append("### Rounding: machine load Pi and job length P relative to T\n")
    lines.append("| LP point | Rounding | Pi min / median / mean / max | Pi/T min / median / mean / max | P min / median / mean / max | P/T min / median / mean / max | max(Pi, P)/T median |")
    lines.append("|---|---|---|---|---|---|---|")
    rnd_stats = {}
    for pname, T in [("Tstar_48", 48.0), ("Topt", meta["T_opt_continuous"])]:
        for v in ["independent", "dependent", "lst_load_only", "lst_job_limited_fallback"]:
            rs = [r for r in B if r["lp_point"] == pname and r["variant"] == v and r["delay_scale"] == DELAY_SCALES[0]]
            Pi = q([r["Pi"] for r in rs]); P = q([r["P"] for r in rs])
            Pir = q([r["Pi"] / T for r in rs]); Pr = q([r["P"] / T for r in rs])
            mx = statistics.median(max(r["Pi"], r["P"]) / T for r in rs)
            rnd_stats[(pname, v)] = dict(Pi=Pi, P=P, Pir=Pir, Pr=Pr, mx=mx, T=T)
            lines.append(f"| {pname} | {v} | {fmt(Pi)} | {fmt(Pir, 3)} | {fmt(P)} | {fmt(Pr, 3)} | {mx:.3f} |")
    lines.append("")
    lines.append("### Delays, flattening and left shift\n")
    lines.append("| LP point | Rounding | c | Congestion median (max) | Flattened min / median / mean / max | Flattened / LB median | Left-shifted min / median / mean / max | Left-shifted / LB min / median / mean / max | Left-shifted best / LB |")
    lines.append("|---|---|---|---|---|---|---|---|---|")
    b_tab = {}
    for pname in ["Tstar_48", "Topt"]:
        for v in ["independent", "dependent", "lst_load_only", "lst_job_limited_fallback"]:
            for c in DELAY_SCALES:
                rs = [r for r in B if r["lp_point"] == pname and r["variant"] == v and r["delay_scale"] == c]
                fl = q([r["flat_makespan"] for r in rs]); sh = q([r["shifted_makespan"] for r in rs])
                shr = q([r["shifted_makespan"] / LB_KNOWN for r in rs])
                cg = sorted(r["congestion"] for r in rs)
                b_tab[(pname, v, c)] = dict(fl=fl, sh=sh, shr=shr)
                lines.append(f"| {pname} | {v} | {c} | {statistics.median(cg):.0f} ({cg[-1]}) | {fmt(fl)} | {fl['median'] / LB_KNOWN:.2f} | "
                             f"{fmt(sh)} | {fmt(shr, 2)} | {sh['min'] / LB_KNOWN:.2f} |")
    lines.append("")
    best_b = min(B, key=lambda r: r["shifted_makespan"])
    lines.append(f"Best left-shifted schedule in Part B: makespan {best_b['shifted_makespan']} "
                 f"({best_b['lp_point']}, {best_b['variant']}, c = {best_b['delay_scale']}, seed {best_b['seed']}). "
                 f"Best flattened schedule: {min(r['flat_makespan'] for r in B)}.\n")

    # plot i: histograms for Tstar_48
    variants = ["independent", "dependent", "lst_load_only", "lst_job_limited_fallback"]
    fig, axes = plt.subplots(len(variants), len(DELAY_SCALES), figsize=(13, 12), sharex=True)
    for i, v in enumerate(variants):
        for jj, c in enumerate(DELAY_SCALES):
            ax = axes[i][jj]
            rs = [r for r in B if r["lp_point"] == "Tstar_48" and r["variant"] == v and r["delay_scale"] == c]
            fl = [r["flat_makespan"] / LB_KNOWN for r in rs]
            sh = [r["shifted_makespan"] / LB_KNOWN for r in rs]
            bins = np.linspace(1.0, max(fl + sh) * 1.02, 30)
            ax.hist(fl, bins=bins, alpha=0.55, label="flattened", color="tab:orange")
            ax.hist(sh, bins=bins, alpha=0.55, label="left-shifted", color="tab:blue")
            for val, col, lab in [(BEST_KNOWN, "k", "best known 58"), (CPSAT, "tab:red", "CP-SAT 59"), (LP_HEUR, "tab:green", "LP heur. 68")]:
                ax.axvline(val / LB_KNOWN, color=col, ls="--", lw=1, label=lab)
            ax.set_title(f"{v}, c = {c}", fontsize=9)
            if i == len(variants) - 1:
                ax.set_xlabel("makespan / LB (LB = 48)")
            if jj == 0:
                ax.set_ylabel("seeds")
            if i == 0 and jj == 0:
                ax.legend(fontsize=7)
    fig.suptitle(f"Mk06: random delays after LP rounding at T* = 48 ({SEEDS_B} seeds)")
    fig.tight_layout()
    fig.savefig(OUT / "delays_ratio_hist_Tstar.png", dpi=130)
    plt.close(fig)

    # plot iii
    fig, axes = plt.subplots(2, 2, figsize=(11, 7), sharey="row")
    for col, (pname, T) in enumerate([("Tstar_48", 48.0), ("Topt", meta["T_opt_continuous"])]):
        for row, key in enumerate(["Pi", "P"]):
            ax = axes[row][col]
            data = []
            for v in variants:
                rs = [r for r in B if r["lp_point"] == pname and r["variant"] == v and r["delay_scale"] == DELAY_SCALES[0]]
                data.append([r[key] / T for r in rs])
            ax.boxplot(data, tick_labels=variants, showmeans=True)
            ax.axhline(1.0, color="k", ls="--", lw=1)
            ax.set_title(f"{key} / T, LP point {pname} (T = {T:.3f})", fontsize=10)
            ax.tick_params(axis="x", labelsize=8)
    fig.tight_layout()
    fig.savefig(OUT / "rounding_load_joblength.png", dpi=130)
    plt.close(fig)
    return "\n".join(lines), a_tab, b_tab, rnd_stats


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    inst = load_brandimarte(6)
    print(inst.summary(), flush=True)
    rows = []
    t0 = time.perf_counter()
    part_a(inst, rows)
    print(f"part A {time.perf_counter() - t0:.1f}s", flush=True)
    meta = part_b(inst, rows)
    print(f"part A+B {time.perf_counter() - t0:.1f}s", flush=True)
    fields = ["part", "method", "variant", "lp_point", "delay_scale", "seed", "budget", "first_makespan",
              "makespan", "left_shifted_makespan", "base_policy_calls", "candidates", "pruned", "decisions",
              "Pi", "P", "p_max", "congestion", "parallel_makespan", "flat_makespan", "shifted_makespan",
              "runtime", "feasible"]
    with open(OUT / "runs.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in fields})
    text, *_ = analyse(rows, meta)
    (OUT / "summary.md").write_text(text)
    (OUT / "meta.json").write_text(json.dumps(meta, indent=1, default=str))
    print(text)


if __name__ == "__main__":
    main()
