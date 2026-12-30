import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

plt.rcParams.update({
    "font.family": "sans-serif",
    "font.sans-serif": ["Helvetica", "Arial", "DejaVu Sans"],
    "font.size": 8.5,
    "axes.labelsize": 8.5,
    "xtick.labelsize": 8,
    "ytick.labelsize": 8,
    "axes.linewidth": 0.7,
    "axes.edgecolor": "#444444",
    "xtick.color": "#444444",
    "ytick.color": "#444444",
    "xtick.major.width": 0.7,
    "ytick.major.width": 0.7,
    "xtick.minor.width": 0.4,
    "ytick.minor.width": 0.4,
})

LB = 48.0
BKS = 58.0

tr = pd.read_csv("/workspace/gh/fjsp-lp-scheduling/experiments/randomized_mk06/results/anytime_traces.csv")

def best_curve(df_m, t_end=5.0):
    ds = df_m.sort_values("time")
    ts, ys = [], []
    best = np.inf
    for t, y in zip(ds["time"].values, ds["makespan"].values):
        if y < best:
            best = y
            ts.append(t)
            ys.append(best)
    if ts:
        ts.append(t_end)
        ys.append(best)
    return np.array(ts), np.array(ys)

fig, ax = plt.subplots(figsize=(6.4, 2.7))

NAVY = "#1B3A5C"
TEAL = "#2A7B76"
TERRA = "#C05A2B"
SLATE = "#7A8694"
CHAR = "#222222"

# 1. Random delays (1 core)
tx, ty = best_curve(tr[(tr["method"] == "random_delays") & (tr["budget"] == 5.0)], 5.0)
ax.step(tx, ty, where="post", color=SLATE, linestyle=":", linewidth=1.6)
ax.text(5.5, 74.0, "Random delays (1 core)", color=SLATE, fontsize=7.8, va="center", ha="left")

# 2. Rollout with restarts (1 core)
tx, ty = best_curve(tr[(tr["method"] == "rollout") & (tr["budget"] == 5.0)], 5.0)
ax.step(tx, ty, where="post", color=TEAL, linestyle="--", linewidth=1.5)
ax.annotate("Rollout + LP pruning (1 core)", xy=(0.02, 70.0), xytext=(0.0022, 65.4),
            color=TEAL, fontsize=7.8, va="center", ha="left",
            arrowprops=dict(arrowstyle="-", color=TEAL, lw=0.7, shrinkA=2, shrinkB=2))

# 3. Sampling + CP-SAT (1 core) — drawn slightly thicker underneath for shared 0-1s phase
tx, ty = best_curve(tr[(tr["method"] == "cpsat_hint_1") & (tr["budget"] == 5.0)], 5.0)
ax.step(tx, ty, where="post", color=TERRA, linestyle="-", linewidth=2.1, alpha=0.9)
ax.annotate("Sampling + CP-SAT (1 core)", xy=(2.0, 63.0), xytext=(0.08, 61.5),
            color=TERRA, fontsize=7.8, fontweight="bold", va="center", ha="left",
            arrowprops=dict(arrowstyle="-", color=TERRA, lw=0.7, shrinkA=2, shrinkB=2))

# 4. Random sampling (1 core) — drawn crisply on top
tx, ty = best_curve(tr[(tr["method"] == "random_sampling") & (tr["budget"] == 5.0)], 5.0)
ax.step(tx, ty, where="post", color=NAVY, linestyle="-", linewidth=1.5)
ax.text(5.5, 68.3, "Random sampling (1 core)", color=NAVY, fontsize=7.8, fontweight="bold", va="center", ha="left")

# 5. CP-SAT (8 cores) — 5 s best + 60 s seed 1 continuation
tx, ty = best_curve(tr[(tr["method"] == "cpsat_8") & (tr["budget"] == 5.0)], 5.0)
ax.step(tx, ty, where="post", color=CHAR, linestyle="-", linewidth=1.5)
dlong = tr[(tr["method"] == "cpsat_8_long") & (tr["seed"] == 1)].sort_values("time")
lt = np.append(dlong["time"].values, 60.0)
ly = np.append(dlong["makespan"].values, dlong["makespan"].values[-1])
lt_ext = np.concatenate([[5.0], lt[lt > 5.0]])
ly_ext = np.concatenate([[62.0], np.minimum(62.0, ly[lt > 5.0])])
ax.step(lt_ext, ly_ext, where="post", color=CHAR, linestyle="--", linewidth=1.2)
ax.plot([19.391], [59.0], marker="o", markersize=4.2, color=CHAR)
ax.annotate("CP-SAT (8 cores): 59 at 19.4 s", xy=(19.391, 59.0), xytext=(8.0, 63.8),
            color=CHAR, fontsize=7.8, va="center", ha="left",
            arrowprops=dict(arrowstyle="-", color=CHAR, lw=0.7, shrinkA=2, shrinkB=3))

# Quiet note for 1-core plain CP-SAT
ax.text(0.0014, 52.8, "CP-SAT (1 core): no feasible solution within 5 s",
        color="#666666", fontsize=7.5, style="italic", va="center", ha="left")

# Reference lines
ax.axhline(BKS, color="#8C96A0", linestyle="--", linewidth=0.8, zorder=0)
ax.text(0.0014, BKS - 0.6, "Best known = 58", color="#5C6670", fontsize=7.5, va="top", ha="left")

ax.axhline(LB, color=NAVY, linestyle=":", linewidth=0.9, alpha=0.7, zorder=0)
ax.text(0.0014, LB + 0.6, "LP lower bound = 48", color=NAVY, fontsize=7.5, va="bottom", ha="left")

ax.set_xscale("log")
ax.set_xlim(0.001, 145)
ax.set_ylim(45.5, 83)
ax.set_xticks([0.001, 0.01, 0.1, 1, 10, 60])
ax.set_xticklabels(["1 ms", "10 ms", "0.1 s", "1 s", "10 s", "60 s"])
ax.set_xlabel("Wall-clock time (log scale)", color="#333333", labelpad=4)
ax.set_ylabel("Best makespan (3 seeds)", color="#333333", labelpad=4)
ax.spines["top"].set_visible(False)
ax.spines["right"].set_visible(False)
ax.grid(False)

fig.tight_layout(pad=0.35)
fig.savefig("/workspace/fjsp_writeup/fig_anytime_color.pdf")
fig.savefig("/workspace/fjsp_writeup/fig_anytime_color.png", dpi=200)
plt.close(fig)
print("Polished fig_anytime_color.")
