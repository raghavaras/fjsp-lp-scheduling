#!/usr/bin/env python3
"""Draw Gantt charts from the schedules saved by run_benchmarks.py.

    python make_gantt.py            # Mk01: MILP optimum vs LP rounding, plus dispatch
    python make_gantt.py --instances 1 2
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from fjsp.checker import check_schedule  # noqa: E402
from fjsp.instance import load_brandimarte  # noqa: E402
from fjsp.schedule import Schedule, ScheduledOperation  # noqa: E402

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "results"

TITLES = {
    "milp_time_indexed": "Time-indexed MILP",
    "lp_rounding": "LP rounding",
    "dispatch_best": "Best dispatch rule",
}


def draw(ax, inst, data, title):
    sched = Schedule([ScheduledOperation(*o) for o in data["ops"]], method=data["method"])
    errs = check_schedule(inst, sched)
    if errs:
        raise RuntimeError(f"{inst.name} {title}: schedule fails the checker: {errs[:3]}")
    cmap = plt.get_cmap("tab20")
    for o in sched.operations:
        ax.barh(o.machine, o.duration, left=o.start, height=0.8, color=cmap(o.job % 20),
                edgecolor="black", linewidth=0.4)
        if o.duration >= 2:
            ax.text(o.start + o.duration / 2, o.machine, f"{o.job + 1}", ha="center", va="center", fontsize=6)
    ax.set_yticks(range(inst.n_machines))
    ax.set_yticklabels([f"M{m + 1}" for m in range(inst.n_machines)])
    ax.invert_yaxis()
    ax.axvline(sched.makespan, color="red", linestyle="--", linewidth=0.8)
    ax.set_xlim(0, None)
    ax.set_title(f"{title}: makespan {sched.makespan}")
    ax.set_xlabel("time")
    ax.grid(axis="x", alpha=0.3)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--instances", type=int, nargs="*", default=[1])
    args = ap.parse_args()
    saved = json.loads((RESULTS / "lp_heuristic_schedules.json").read_text())["_gantt"]
    for k in args.instances:
        name = f"Mk{k:02d}"
        inst = load_brandimarte(k)
        methods = [m for m in ("milp_time_indexed", "lp_rounding", "dispatch_best") if saved[name].get(m)]
        fig, axes = plt.subplots(len(methods), 1, figsize=(11, 2.6 * len(methods)), sharex=True)
        if len(methods) == 1:
            axes = [axes]
        for ax, m in zip(axes, methods):
            draw(ax, inst, saved[name][m], TITLES[m])
        fig.suptitle(f"{name}: schedules by machine (colour and label = job)")
        fig.tight_layout()
        out = RESULTS / f"gantt_{name.lower()}.png"
        fig.savefig(out, dpi=130)
        plt.close(fig)
        print(f"wrote {out}")


if __name__ == "__main__":
    main()
