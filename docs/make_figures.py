import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

# 1960s Tukey-style B&W defaults
plt.rcParams.update({
    "font.family": "serif",
    "font.serif": ["Computer Modern Roman", "CMU Serif", "DejaVu Serif", "Times"],
    "mathtext.fontset": "cm",
    "font.size": 8,
    "axes.labelsize": 8,
    "xtick.labelsize": 7.5,
    "ytick.labelsize": 7.5,
    "legend.fontsize": 6.8,
    "axes.linewidth": 0.6,
    "xtick.major.width": 0.6,
    "ytick.major.width": 0.6,
    "xtick.minor.width": 0.4,
    "ytick.minor.width": 0.4,
    "xtick.direction": "out",
    "ytick.direction": "out",
})

LB = 48.0
BKS = 58.0

# ------------------------------------------------------------------
# Figure 1: Tukey boxplot of left-shifted makespan / LB at T* = 48
# ------------------------------------------------------------------
runs = pd.read_csv("/workspace/gh/fjsp-lp-scheduling/experiments/randomized_mk06/results/runs.csv")
sub = runs[(runs["part"] == "B") & (runs["lp_point"] == "Tstar_48")].copy()
sub["ratio"] = sub["shifted_makespan"] / LB

variants = [
    ("lst_load_only", "LST\n(load-only)"),
    ("dependent", "Dependent"),
    ("independent", "Independent"),
]
c_vals = [0.5, 1.0, 2.0]

fig, ax = plt.subplots(figsize=(3.35, 2.05))

positions = []
data = []
box_styles = []  # shade by c: white, light grey, medium grey
group_centers = []
pos = 0.0
for vi, (vkey, vlabel) in enumerate(variants):
    gpos = []
    for ci, c in enumerate(c_vals):
        vals = sub[(sub["variant"] == vkey) & (sub["delay_scale"] == c)]["ratio"].dropna().values
        positions.append(pos)
        data.append(vals)
        box_styles.append(ci)
        gpos.append(pos)
        pos += 0.85
    group_centers.append(np.mean(gpos))
    pos += 0.7

bp = ax.boxplot(
    data,
    positions=positions,
    widths=0.58,
    patch_artist=True,
    whis=1.5,
    showfliers=True,
    flierprops=dict(marker="o", markersize=2.0, markerfacecolor="none", markeredgecolor="0.35", markeredgewidth=0.5),
    medianprops=dict(color="black", linewidth=1.1),
    whiskerprops=dict(color="black", linewidth=0.6),
    capprops=dict(color="black", linewidth=0.6),
    boxprops=dict(edgecolor="black", linewidth=0.6),
)

fills = ["white", "0.82", "0.58"]
for patch, ci in zip(bp["boxes"], box_styles):
    patch.set_facecolor(fills[ci])

ax.axhline(BKS / LB, color="0.45", linestyle=":", linewidth=0.7)
ax.text(positions[-1] + 0.45, BKS / LB + 0.02, "BKS/48 = 1.21", fontsize=6.5, color="0.3", ha="right", va="bottom")

ax.set_xticks(group_centers)
ax.set_xticklabels([lbl for _, lbl in variants])
ax.set_ylabel("Left-shifted makespan / 48")
ax.set_ylim(1.15, 2.85)
ax.set_xlim(positions[0] - 0.6, positions[-1] + 0.6)
ax.spines["top"].set_visible(False)
ax.spines["right"].set_visible(False)

# Custom legend for c
from matplotlib.patches import Patch
handles = [
    Patch(facecolor=fills[0], edgecolor="black", linewidth=0.6, label=r"$c = 0.5$"),
    Patch(facecolor=fills[1], edgecolor="black", linewidth=0.6, label=r"$c = 1.0$"),
    Patch(facecolor=fills[2], edgecolor="black", linewidth=0.6, label=r"$c = 2.0$"),
]
ax.legend(handles=handles, frameon=False, loc="upper left", ncol=3, handlelength=1.0, columnspacing=0.8, borderaxespad=0.2)

fig.tight_layout(pad=0.35)
fig.savefig("/workspace/fjsp_writeup/fig_delays.pdf")
fig.savefig("/workspace/fjsp_writeup/fig_delays.png", dpi=200)
plt.close(fig)

# ------------------------------------------------------------------
# Figure 2: Anytime makespan vs wall-clock time (log x) on Mk06
# ------------------------------------------------------------------
tr = pd.read_csv("/workspace/gh/fjsp-lp-scheduling/experiments/randomized_mk06/results/anytime_traces.csv")

def median_curve(df_m, t_end=5.0, seeds=(0, 1, 2)):
    # Build step function per seed, then take median at every event time where >=2 seeds have a solution
    per_seed = {}
    times = set()
    for s in seeds:
        ds = df_m[df_m["seed"] == s].sort_values("time")
        per_seed[s] = list(zip(ds["time"].values, ds["makespan"].values))
        for t, _ in per_seed[s]:
            times.add(t)
    times.add(t_end)
    ts = sorted(times)
    out_t, out_y = [], []
    for t in ts:
        vals = []
        for s in seeds:
            cur = np.inf
            for st, sy in per_seed[s]:
                if st <= t + 1e-12:
                    cur = min(cur, sy)
            vals.append(cur)
        vals.sort()
        if np.isfinite(vals[1]):  # median of 3 is finite when >=2 seeds solved
            out_t.append(t)
            out_y.append(vals[1])
    return np.array(out_t), np.array(out_y)

fig, ax = plt.subplots(figsize=(3.55, 2.25))

specs = [
    ("random_delays",   "Random delays (1c)",     dict(color="0.55", linestyle=":",  linewidth=1.0, marker="",  markevery=1)),
    ("rollout",         "Rollout+restarts (1c)",  dict(color="0.35", linestyle="-.", linewidth=0.9, marker="",  markevery=1)),
    ("random_sampling", "Random sampling (1c)",   dict(color="black", linestyle="--", linewidth=0.9, marker="",  markevery=1)),
    ("cpsat_hint_1",    "CP-SAT + hint (1c)",     dict(color="0.45", linestyle="-",  linewidth=0.9, marker="o", markersize=2.3, markerfacecolor="white", markeredgewidth=0.6)),
    ("cpsat_8",         "CP-SAT (8c)",            dict(color="black", linestyle="-",  linewidth=1.0, marker="s", markersize=2.3, markerfacecolor="black")),
    ("cpsat_hint_8",    "CP-SAT + hint (8c)",     dict(color="black", linestyle="-",  linewidth=1.3, marker="^", markersize=2.6, markerfacecolor="white", markeredgewidth=0.7)),
]

for mkey, label, style in specs:
    dm = tr[(tr["method"] == mkey) & (tr["budget"] == 5.0)]
    tx, ty = median_curve(dm, t_end=5.0)
    if len(tx) > 0:
        # Plot step function; place sparse markers only at improvement jumps (excluding final t_end)
        st_no_m = {k: v for k, v in style.items() if k not in ("marker", "markersize", "markerfacecolor", "markeredgewidth", "markevery")}
        ax.step(tx, ty, where="post", label=label, **st_no_m)
        if style.get("marker"):
            # Mark every 2nd or distinct jump point so it's readable
            jump_idx = [0] + [i for i in range(1, len(ty)) if ty[i] < ty[i-1]]
            ax.plot(tx[jump_idx], ty[jump_idx], linestyle="none",
                    marker=style["marker"], markersize=style.get("markersize", 2.5),
                    color=style["color"],
                    markerfacecolor=style.get("markerfacecolor", style["color"]),
                    markeredgewidth=style.get("markeredgewidth", 0.6))

# 60 s CP-SAT 8-worker seed 1 trace (reaches 59 at 19.39 s)
dlong = tr[(tr["method"] == "cpsat_8_long") & (tr["seed"] == 1)].sort_values("time")
lt = np.append(dlong["time"].values, 60.0)
ly = np.append(dlong["makespan"].values, dlong["makespan"].values[-1])
# Plot only from t >= 5.0 s as thin continuation, or full curve as thin grey
ax.step(lt[lt >= 4.4], ly[lt >= 4.4], where="post", color="0.25", linestyle=":", linewidth=0.9, label="CP-SAT 8c, 60 s (seed 1)")
ax.plot([19.391], [59], marker="x", markersize=3.8, color="black", markeredgewidth=0.9)
ax.annotate("59 (19.4 s)", xy=(19.391, 59), xytext=(12.0, 62.5),
            fontsize=6.5, color="black",
            arrowprops=dict(arrowstyle="-", color="0.4", lw=0.5))

# Reference lines
ax.axhline(BKS, color="0.4", linestyle="--", linewidth=0.6)
ax.text(0.0014, BKS - 0.6, "BKS = 58", fontsize=6.5, color="0.3", va="top", ha="left")
ax.axhline(LB, color="0.55", linestyle=":", linewidth=0.7)
ax.text(0.0014, LB + 0.6, "LB = 48", fontsize=6.5, color="0.35", va="bottom", ha="left")

ax.set_xscale("log")
ax.set_xlim(0.001, 65)
ax.set_ylim(46, 86)
ax.set_xlabel("Wall-clock time (s, log scale)")
ax.set_ylabel("Makespan (median of 3 seeds)")
ax.spines["top"].set_visible(False)
ax.spines["right"].set_visible(False)

ax.legend(frameon=False, loc="upper right", handlelength=1.6, labelspacing=0.25, borderaxespad=0.2)

fig.tight_layout(pad=0.35)
fig.savefig("/workspace/fjsp_writeup/fig_anytime.pdf")
fig.savefig("/workspace/fjsp_writeup/fig_anytime.png", dpi=200)
plt.close(fig)
print("Figures generated successfully.")
