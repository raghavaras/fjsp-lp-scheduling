# Fast randomized scheduling with LP certificates

**Raghav Aras, Ph.D.** · [github.com/raghavaras](https://github.com/raghavaras) · raghav.aras@gmail.com

Flexible job shop scheduling (FJSP), the core problem behind production planning in machining shops: each job is a sequence of operations, and each operation can run on one of several machines with a machine-dependent time.

**Main contribution: fast randomized algorithms that come with a certificate.** Exact solvers produce strong schedules given seconds and several cores, but can stall on hard instances or a single core. The randomized methods here return a feasible schedule in milliseconds, and every run is paired with a cheap linear-programming (LP) lower bound, so its quality is certified: the makespan divided by the LP bound is a proven worst-case ratio for that run.

📄 **Start here:** [one-page executive summary](docs/fjsp_summary.pdf) · [two-page technical write-up](docs/fjsp_writeup.pdf)

## Highlights

* **Randomized methods** ([experiments/randomized_mk06](experiments/randomized_mk06/README.md)): rollout of a randomized dispatching rule with LP-based pruning, random sampling, and the pipeline *load LP → rounding → random delays* (Shmoys–Stein–Wein; Leighton–Maggs–Rao) → left shift.
* **Speed:** on Brandimarte Mk06, random sampling reaches makespan 68 within 0.5 s on one core (at most 1.42× the LP bound of 48), while single-core CP-SAT finds no schedule in 5 s. Seeding CP-SAT with a randomized schedule gives a schedule immediately and keeps improving.
* **Order acceptance with costs** ([experiments/acceptance_mk06](experiments/acceptance_mk06/README.md)): each job has a gain and a cost, and only jobs that finish within a fixed horizon are accepted. An acceptance LP bounds the profit, and the randomized methods gain a *reject* action.
* **LP lower bounds** on Mk01–Mk10: an assignment LP with heads and tails, solved in about 20 ms, closes the gap to the best-known makespan on 5 of 10 instances.
* **Reference:** OR-Tools CP-SAT matches the best-known makespan on 8 of 10 instances within 60 s on 8 cores.

**Tools:** Python, HiGHS (`highspy`), OR-Tools CP-SAT, NumPy, matplotlib, pytest, with an independent feasibility checker run on every schedule. Coding assisted by Grok.

---

## LP-relaxation heuristics and bounds (details)

Flexible job-shop scheduling (FJSP) for small machining shops: each job is a sequence of operations, and each operation can run on one of several eligible machines with a machine-dependent processing time. The main objective is the makespan; total weighted tardiness is also supported.

The idea studied here: **use the LP relaxation of a time-indexed MILP as a heuristic**. The LP solution gives, for every operation, a fractional machine assignment and a distribution of start times. These are rounded into a feasible schedule by list scheduling, and the LP value is a lower bound used to judge the schedules.

## Why the time-indexed LP relaxation is the core

* Variables x[o, m, t] = 1 if operation o starts at time t on machine m. Machine capacity is written per time period, which gives a much stronger relaxation than the disjunctive big-M model (for example Mk01: 28.60 vs 22.00; Mk08: 321.64 vs 162.00).
* The fractional solution carries timing information (mean start, alpha-points) that a big-M relaxation does not, and that information drives the rounding heuristics.
* The same model is reused for relax-and-fix (windows of start times made integer progressively, as in a rolling horizon) and for LP-guided large neighbourhood search.
* Its weakness as a bound: the relaxation lets an operation be split over several start times, so the machine load can exceed the LP makespan. The cheap assignment bound lb_headtail is therefore stronger on these instances (see below).

The LP is solved with HiGHS interior point without crossover, which solves the large instances (Mk03, Mk08-Mk10, 88k-194k columns) in 8-60 s, where simplex did not finish within the limits tried. The rounding only uses the fractional masses, so it works with the non-vertex interior-point solution. Because the LP optimum is not unique, the rounded schedule depends on which optimal solution is returned: on Mk02, the interior-point solution rounds to 33 and the simplex solution to 29. For models with at most 45,000 columns the code also rounds the simplex solution when it is found within 20 s and keeps the better schedule.

## Methods

| Method | Description |
|---|---|
| dispatch_best | Best of five list-scheduling dispatch rules (SPT, LPT, MWKR, FIFO, EDD), with insertion in machine gaps. |
| lp_time_indexed | LP relaxation of the time-indexed model, horizon = best dispatch makespan. |
| lp_rounding | Rounding of the LP solution: list scheduling with LP-derived priorities (mean start, mean completion, alpha-points 0.3/0.5/0.9), machine choice by earliest finish or largest LP assignment, insertion or no insertion, plus randomised rounding of machine assignments. |
| relax_and_fix | Rolling-horizon relax-and-fix with 4 time windows and a time limit per window. If a window yields no integral incumbent, the best dispatch or LP-rounding schedule is returned instead. |
| lp_lns | LP-guided large neighbourhood search: free a neighbourhood of operations chosen around those that disagree most with the LP start times, fix the rest, re-optimise the smaller MILP. |
| milp_time_indexed | Time-indexed MILP, warm-started from the best heuristic schedule, 60 s limit. |
| lp_disjunctive | LP relaxation of the disjunctive big-M model, for comparison. |
| lb_headtail | Assignment LP with heads and tails (fjsp/bounds.py): for a trial makespan T, forbid machine k for operation o when head + p[o,k] + tail > T, then test whether an assignment exists with every machine load and every job length <= T; binary search on T. |
| lb_load | Same assignment bound without the head/tail filtering. |
| cpsat, cpsat_warm | OR-Tools CP-SAT model with optional intervals, NoOverlap per machine and precedences; the warm variant adds hints from the best LP-rounding or relax-and-fix schedule. 60 s, 8 workers. |

Every schedule produced by every method is checked by fjsp/checker.py (all operations scheduled once, eligible machines, correct durations, job precedences, no machine overlap).

## Results

Full tables: [results/summary.md](results/summary.md) and [results/results.csv](results/results.csv). Main run: 1,368 s (about 23 min); CP-SAT run: 287 s. All 130 rows with a schedule passed the checker.

Makespan (gap to the time-indexed LP bound in brackets):

| Instance | Best-known UB | TI LP bound | Best dispatch | LP rounding | Relax-and-fix | LP-guided LNS | TI MILP (60 s) | CP-SAT (60 s) | CP-SAT + hint (60 s) |
|---|---|---|---|---|---|---|---|---|---|
| Mk01 | 40 | 28.60 | 44 (53.8%) | 44 (53.8%) | 42 (46.8%) | 42 (46.8%) | **40** (39.9%) | **40** | **40** |
| Mk02 | 26 | 20.33 | 32 (57.4%) | 29 (42.6%) | 32 (57.4%) | 29 (42.6%) | 29 (42.6%) | **26** | **26** |
| Mk03 | 204 | 134.50 | 204 (51.7%) | 215 (59.9%) | 204 (51.7%) | 204 (51.7%) | 204 (51.7%) | **204** | **204** |
| Mk04 | 60 | 45.63 | 74 (62.2%) | 74 (62.2%) | 74 (62.2%) | 69 (51.2%) | 69 (51.2%) | **60** | **60** |
| Mk05 | 172 | 108.98 | 186 (70.7%) | 183 (67.9%) | 183 (67.9%) | 183 (67.9%) | 183 (67.9%) | **172** | **172** |
| Mk06 | 58 | 43.15 | 73 (69.2%) | 68 (57.6%) | 68 (57.6%) | 68 (57.6%) | 68 (57.6%) | 59 | 59 |
| Mk07 | 139 | 87.14 | 157 (80.2%) | 152 (74.4%) | 152 (74.4%) | 152 (74.4%) | 152 (74.4%) | **139** | **139** |
| Mk08 | 523 | 321.64 | 533 (65.7%) | 525 (63.2%) | 525 (63.2%) | 525 (63.2%) | 525 (63.2%) | **523** | **523** |
| Mk09 | 307 | 226.07 | 331 (46.4%) | 335 (48.2%) | 331 (46.4%) | 331 (46.4%) | 331 (46.4%) | **307** | **307** |
| Mk10 | 197 | 142.30 | 233 (63.7%) | 239 (68.0%) | 233 (63.7%) | 233 (63.7%) | 233 (63.7%) | no solution found | 214 (50.4%) |

Best-known upper bounds are taken from [SchedulingLab/fjsp-instances, instances.json](https://github.com/SchedulingLab/fjsp-instances/blob/main/instances.json) (see [data/README.md](data/README.md)). Bold marks a value equal to the best-known upper bound.

What the run shows:

* **LP rounding vs dispatch.** LP rounding is better on Mk02 (29 vs 32), Mk05 (183 vs 186), Mk06 (68 vs 73), Mk07 (152 vs 157) and Mk08 (525 vs 533); equal on Mk01 and Mk04; worse on Mk03 (215 vs 204), Mk09 (335 vs 331) and Mk10 (239 vs 233). The LP helps on several instances, but plain rounding is not reliably better than the best dispatch rule.
* **Relax-and-fix** found its own schedule only on Mk01 (42) and Mk02 (32). On Mk03-Mk10 the first windows reached their time limit without an integral incumbent, so it returned the fallback schedule.
* **LP-guided LNS** improved Mk04 from 74 to 69 and otherwise kept its start.
* **Time-indexed MILP** proved the optimum 40 on Mk01 in about 20 s. On Mk02-Mk10 it reached the 60 s limit without improving the warm start. Its dual bound reported by HiGHS at the time limit is weak on the large instances (for example 17 on Mk03), so the table uses the LP bound.
* **CP-SAT** is far stronger: it proved optimality on 8 instances within 60 s. On Mk06 it reached 59 (best-known UB 58) with bound 50. On Mk10 the plain model found no solution in 60 s (status UNKNOWN), while the warm-started model, hinted with the relax-and-fix schedule of 233, reached 214. This is the clearest benefit of the LP heuristic here: it gives CP-SAT a starting point on the hardest instance.

### Lower bounds vs best-known upper bounds

Gap = (BKS - LB) / BKS.

| Instance | BKS | Disjunctive LP | gap | Time-indexed LP | gap | lb_headtail | gap | CP-SAT bound |
|---|---|---|---|---|---|---|---|---|
| Mk01 | 40 | 22.00 | 45.0% | 28.60 | 28.5% | 36 | 10.0% | 40 |
| Mk02 | 26 | 18.00 | 30.8% | 20.33 | 21.8% | 26 | 0.0% | 26 |
| Mk03 | 204 | 63.00 | 69.1% | 134.50 | 34.1% | 204 | 0.0% | 204 |
| Mk04 | 60 | 35.00 | 41.7% | 45.63 | 24.0% | 60 | 0.0% | 60 |
| Mk05 | 172 | 59.00 | 65.7% | 108.98 | 36.6% | 172 | 0.0% | 172 |
| Mk06 | 58 | 33.00 | 43.1% | 43.15 | 25.6% | 48 | 17.2% | 50 |
| Mk07 | 139 | 44.00 | 68.3% | 87.14 | 37.3% | 138 | 0.7% | 139 |
| Mk08 | 523 | 162.00 | 69.0% | 321.64 | 38.5% | 523 | 0.0% | 523 |
| Mk09 | 307 | 130.00 | 57.7% | 226.07 | 26.4% | 299 | 2.6% | 307 |
| Mk10 | 197 | 113.00 | 42.6% | 142.30 | 27.8% | 186 | 5.6% | 183 |

lb_headtail takes at most 0.02 s per instance. It equals the plain load bound lb_load on all ten instances: the head/tail filtering removes assignments (for example on Mk06) but did not raise the bound here. It is much stronger than both LP relaxations and reaches the best-known upper bound on Mk02, Mk03, Mk04, Mk05 and Mk08.

The LP-relaxation gaps stay large: the time-indexed LP is 21.8% to 38.5% below the best-known upper bound, and lb_headtail is still 17.2% below on Mk06 and 10.0% on Mk01. Next steps for the bounds: machine-based cuts that use heads and tails (for example energetic or subset-of-operations reasoning on each machine), and cuts added to the time-indexed formulation.

### Weighted tardiness

Due dates are generated (Brandimarte instances have none): d_j = ceil(1.5 x minimum work content of job j), weight 1. Weighted tardiness of the schedules:

| Instance | Dispatch chosen for tardiness | LP rounding for tardiness | Tardiness LP bound |
|---|---|---|---|
| Mk01 | 93 | 96 | 21.06 |
| Mk02 | 52 | 30 | 0.00 |
| Mk03 | 1089 | 1003 | 609.00 |
| Mk04 | 336 | 197 | 51.94 |
| Mk05 | 971 | 789 | 493.76 |
| Mk06 | 152 | 143 | 0.00 |
| Mk07 | 1108 | 904 | 549.46 |
| Mk08 | 3478 | 3077 | 1687.50 |
| Mk09 | 2245 | 1790 | 475.70 |
| Mk10 | 1425 | 1323 | 17.94 |

LP rounding for tardiness beats the best dispatch rule on 9 of 10 instances (not Mk01).

### Gantt charts

![Mk01 Gantt](results/gantt_mk01.png)

![Mk04 Gantt](results/gantt_mk04.png)

## Randomized approximation on Mk06

A separate experiment on one instance, [experiments/randomized_mk06/](experiments/randomized_mk06/README.md): rollout of a randomized MWKR policy with pruning by a ready-time-adjusted load LP, and the pipeline assignment/load LP, rounding, random delays (Shmoys-Stein-Wein style), flattening and left shift. On Mk06, rollout reaches 69-70 and plain random sampling of the same policy reaches 68; the best random-delay schedule is 76 after left shift. It also includes an [equal wall-clock comparison with CP-SAT](experiments/randomized_mk06/README.md#equal-wall-clock-comparison).

## Order acceptance with a fixed horizon on Mk06

See [experiments/acceptance_mk06/](experiments/acceptance_mk06/README.md): accepting a subset of jobs that can be scheduled by a fixed horizon, with an acceptance LP bound, greedy, randomized rounding, rollout and CP-SAT.

## Installation and use

~~~
python -m venv .venv
.venv/bin/pip install -r requirements.txt

.venv/bin/python run_benchmarks.py          # heuristics, bounds, MILP on Mk01-Mk10
.venv/bin/python run_benchmarks.py --cpsat  # add CP-SAT rows (uses the saved LP-heuristic schedules as hints)
.venv/bin/python make_summary.py            # results/summary.md
.venv/bin/python make_gantt.py --instances 1 4
.venv/bin/python -m pytest -q tests
~~~

Useful options: --instances 1 2, --milp-time, --rf-time, --lns-time 0 (skip LNS), --cpsat-time, --workers.

## Layout

~~~
fjsp/instance.py    parser for .fjs files, Brandimarte loader, random instance generator, due dates
fjsp/schedule.py    schedule representation, makespan and weighted tardiness
fjsp/checker.py     feasibility checker
fjsp/decoder.py     list scheduling and dispatch rules
fjsp/models.py      time-indexed and disjunctive MILP / LP models (HiGHS)
fjsp/heuristics.py  LP rounding, relax-and-fix, LP-guided LNS
fjsp/bounds.py      lb_headtail and lb_load
fjsp/cpsat.py       CP-SAT models
data/brandimarte/   Mk01-Mk10
results/            results.csv, summary.md, logs, Gantt charts
tests/              pytest tests
experiments/randomized_mk06/  randomized approximation experiment on Mk06
experiments/acceptance_mk06/  order acceptance with a fixed horizon on Mk06
fjsp/randomized.py  rollout, sampling, rounding, random delays
fjsp/acceptance.py  order acceptance model, LP bound and methods
docs/               executive summary and technical write-up (PDF + LaTeX)
~~~

## Limitations

* No sequence-dependent setup times: the field exists in the instance and the checker validates setups, but the solvers refuse instances with setups.
* Relax-and-fix rarely finishes its windows within 40 s on Mk03-Mk10, so it mostly returns the fallback schedule.
* The time-indexed MILP does not improve the warm start within 60 s except on Mk01.
* LP rounding depends on the optimal LP solution returned by the solver, and is worse than the best dispatch rule on 3 instances.
* Due dates are generated, not part of the benchmark.

## Next steps

* Sequence-dependent setup times, important for machining shops (tool changes).
* Rolling-horizon re-planning after a machine breakdown or a rush order, reusing the relax-and-fix windows and the LP rounding, in the spirit of MPC.
* Stronger lower bounds: machine-based cuts using heads and tails, or cuts for the time-indexed formulation.
* Better use of the LP inside CP-SAT, for example hints built from several rounded schedules, and longer runs on Mk06 and Mk10.

## Write-ups

- [Executive summary (1 page)](docs/fjsp_summary.pdf): fast randomized scheduling with LP certificates.
- [Technical write-up (2 pages)](docs/fjsp_writeup.pdf): bounds, heuristics, CP-SAT and the randomized experiments in detail.
