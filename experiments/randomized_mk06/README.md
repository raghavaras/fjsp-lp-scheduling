# Randomized approximation on Mk06

This experiment studies approximate schedules for one instance, Brandimarte Mk06 (10 jobs, 10 machines, 150 operations, 3.27 eligible machines per operation on average), with two ideas from randomized algorithms:

* **Part A**: rollout of a randomized dispatching policy, with pruning by a lower bound;
* **Part B**: the random-delay method of Shmoys, Stein and Wein, preceded by a rounding of the assignment/load LP, which is needed because Mk06 is flexible.

Reference values for Mk06, from the benchmark in the main README: best-known makespan 58 (SchedulingLab/fjsp-instances), lower bound lb_headtail = lb_load = 48, CP-SAT 59 in 60 s (CP-SAT bound 50), LP heuristics 68, best dispatch rule 73. The ratio used below is makespan / LB with LB = 48.

Reproduce with:

~~~
PYTHONPATH=. .venv/bin/python experiments/randomized_mk06/run_randomized_mk06.py
.venv/bin/python -m pytest -q tests
~~~

The run takes about 2.5 minutes. Outputs are in `results/`: `runs.csv` (one row per run), `summary.md` (all tables), `meta.json`, and three plots. Every schedule produced here passed `fjsp.checker.check_schedule`.

Code: `fjsp/randomized.py` (states, base policy, pruning LP, rollout, assignment LP, rounding, delays, flattening) and `run_randomized_mk06.py`.

## Part A: rollout with LP pruning

**Construction.** Schedules are built as non-delay schedules: at each step the ready operations are the next unscheduled operation of each unfinished job, and an action places one ready operation (j, k) on an eligible machine m at start = max(job ready time, end of the last operation on m).

**Base policy.** A randomized MWKR rule. A ready operation is sampled with probability proportional to MWKR^(1/temperature), where the temperature is relative to the mean MWKR of the ready operations (0.05 here). The machine is sampled with probability proportional to exp(-(finish - earliest finish) / 0.3).

**Rollout.** From the root, at each state actually reached, the candidate actions are the top 4 ready operations by MWKR, each on its 2 machines with the earliest finish time (at most 8 candidates). Each candidate is evaluated by completing the resulting state 3 times with the base policy, and the candidate with the best sampled completion is chosen. The best complete schedule seen at any time is kept as the incumbent, so the returned schedule is never worse than the first base-policy schedule. This holds whatever the base policy is, because the incumbent only changes when a better schedule is found. The test `test_rollout_never_worse_than_first_schedule` checks it, and it held in all 40 rollout runs (0 violations).

**Pruning.** For a partial state, the lower bound is the assignment/load LP on the unscheduled operations: minimise T such that a_m + load_m <= T for every machine and ready_j + remaining length_j <= T for every job. In a non-delay state every later operation on machine m starts at or after the end of the last operation placed on m, so a_m is that end time. A candidate whose resulting state has bound >= incumbent makespan cannot lead to an improvement and is dropped. The LP is built once with highspy and re-solved by changing column and row bounds (about 0.13 ms per solve on Mk06). The head/tail filtering is not added. A cheap LP-free bound is also implemented (`trivial_bound_state`) but was not needed. The test `test_pruning_bound_below_optimal_completion` checks on tiny instances that the bound never exceeds the best non-delay completion, found by enumeration, and `test_pruning_bound_at_root_below_optimum` compares it with the MILP optimum.

**Budget** = number of base-policy completions, the first one included. Budgets 250, 1000, 4000 and 16000, 5 seeds each. Baseline: the best of the same number of independent runs of the base policy (random sampling).

| Method | Budget | Result min / median / max over seeds | Best | Left-shifted best | Pruned / candidates |
|---|---|---|---|---|---|
| rollout + pruning | 250 | 69 / 70 / 70 | 69 | 68 | 0 / 415 |
| rollout + pruning | 1000 | 69 / 70 / 70 | 69 | 68 | 0 / 1665 |
| rollout + pruning | 4000 | 69 / 70 / 70 | 69 | 68 | 499 / 4568 (10.9%) |
| rollout + pruning | 16000 | 69 / 70 / 70 | 69 | 68 | 499 / 4568 (10.9%) |
| rollout, no pruning | 250 | 69 / 70 / 70 | 69 | 68 | - |
| rollout, no pruning | 16000 | 69 / 70 / 70 | 69 | 68 | - |
| random sampling | 250 | 70 / 70 / 72 | 70 | 68 | - |
| random sampling | 1000 | 69 / 70 / 70 | 69 | 68 | - |
| random sampling | 4000 | 68 / 69 / 69 | 68 | 67 | - |
| random sampling | 16000 | 68 / 68 / 69 | 68 | 67 | - |

The first base-policy schedule of each seed has makespan 75 to 82. "Left-shifted" re-decodes the returned schedule with `list_schedule`, keeping its machine assignments and using its start order as priority, which allows insertion into gaps.

![Rollout vs budget](results/rollout_vs_budget.png)

Observations:

* Rollout improves its first schedule (75-82) to 69-70, but it stops improving after a budget of about 250: one rollout pass over the 150 decisions uses about 2200-2700 completions, and once the pass is finished the remaining budget is unused. Restarting rollouts with the remaining budget would be the natural fix.
* Pruning removes about 11% of the candidate evaluations, and only once the incumbent is down to 69-70. It never changes the makespan found, because a pruned candidate could not beat the incumbent anyway; without pruning the same rollout evaluates 5940 candidates instead of 4568 at the large budgets. The bound is loose: at the root the LP gives 47.4, far below the schedules of 69-70, so a candidate is pruned only when the partial schedule is already long.
* Plain random sampling of the same base policy catches up with rollout at budget 1000 and overtakes it at 4000 and 16000 (median 68, best left-shifted 67). On this instance the rollout's action selection does not beat simply keeping the best of many random schedules.

## Part B: LP -> rounding -> random delays

**Background.** Leighton, Maggs and Rao introduced random delays for packet routing: delaying packets by random amounts spreads congestion over time. Shmoys, Stein and Wein (SIAM J. Comput. 23, 1994) used the idea for shop scheduling: give each job a random start delay, schedule the jobs as if machines never conflicted, then resolve the conflicts. For the classical job shop this gives a schedule whose makespan is within a polylogarithmic factor of max(Pi_max, P_max) with high probability, where Pi_max is the largest machine load and P_max the longest job; max(Pi_max, P_max) is a lower bound on the optimum. The polylogarithmic factor is a worst-case guarantee and is large for practical sizes, so the experiment looks at the empirical distribution.

**Flexible jobs.** In the FJSP the machine of each operation is not fixed, so the pipeline is: solve the assignment/load LP, round it to an assignment, then apply random delays. The rounding must control both the machine loads Pi and the job lengths P, because the delay analysis is relative to max(Pi, P). Two standard facts motivate the variants, stated here informally: with independent randomized rounding, each load and each job length is a sum of independent bounded terms, so Chernoff-type bounds give an overshoot of order O(log n / log log n) over T with high probability; Lenstra-Shmoys-Tardos rounding of a vertex of the unrelated-machines assignment LP gives integral loads at most T + p_max on the machines, but it does not constrain job lengths. Nothing here is a new theoretical claim.

**LP.** The assignment/load LP minimises T subject to sum_m x[o,m] = 1, machine loads <= T and job lengths <= T, solved with simplex so the solution is a vertex. Its continuous optimum is T = 47.407, and lb_headtail gives T* = 48. Both points are used, with x[o,m] = 0 whenever p[o,m] > T.

**Rounding variants.**

* `independent`: each operation picks machine m with probability x[o,m], from the LP with job-length limits.
* `dependent`: dependent rounding in the style of Gandhi, Khuller, Parthasarathy and Srinivasan on the same LP. While fractional edges remain, a maximal path or a cycle of the bipartite support is split into its two alternating matchings, and one matching is increased and the other decreased, with probabilities that preserve expectations, until an edge becomes integral. Every operation keeps sum_m x = 1. It applies to any fractional solution, vertex or not.
* `lst_load_only`: Lenstra-Shmoys-Tardos style rounding of a vertex of the LP without the job-length limits: a matching that covers all fractional operations in the support assigns them. This LP is the one for which the pseudoforest argument applies.
* `lst_job_limited_fallback`: the same matching attempted on the vertex of the LP with job-length limits. On Mk06 no such matching exists: at T* = 48 the vertex has 12 fractional operations but they share only 8 machines, and at T = 47.407 it has 13. The job-length rows break the pseudoforest structure. The code then falls back to dependent rounding, so this variant is a randomized dependent rounding and is reported for completeness.

**Delays and flattening.** Each job gets an independent integer delay uniform in [0, floor(c Pi)], with c in {0.5, 1, 2} and Pi the largest machine load of the assignment. The jobs run in parallel from their delays, back to back, ignoring machines; the congestion is the maximum number of operations overlapping on one machine. Flattening partitions the parallel time axis into blocks of length p_max (p_max = 9 on Mk06). Operations belong to the block of their parallel start, and blocks are executed one after another. Inside a block the operations are scheduled in order of parallel start with the list decoder on their assigned machine, with job ready times carried over, so precedences hold even when two operations of a job fall in one block. The left-shifted schedule re-decodes the flattened order with `list_schedule` (insertion allowed), with the same machine assignments.

300 seeds per rounding variant, LP point and delay scale.

### Rounding quality (300 seeds; LST is deterministic)

| LP point | Rounding | Pi min / median / max | Pi/T median | P min / median / max | P/T median |
|---|---|---|---|---|---|
| T* = 48 | independent | 49 / 55 / 72 | 1.146 | 47 / 53 / 54 | 1.104 |
| T* = 48 | dependent | 49 / 50 / 55 | 1.042 | 49 / 53 / 54 | 1.104 |
| T* = 48 | lst_load_only | 51 / 51 / 51 | 1.062 | 50 / 50 / 50 | 1.042 |
| T* = 48 | lst_job_limited_fallback | 49 / 50 / 55 | 1.042 | 49 / 53 / 54 | 1.104 |
| 47.407 | independent | 48 / 55 / 62 | 1.160 | 47 / 50 / 51 | 1.055 |
| 47.407 | dependent | 48 / 50 / 55 | 1.055 | 48 / 50 / 51 | 1.055 |
| 47.407 | lst_load_only | 52 / 52 / 52 | 1.097 | 53 / 53 / 53 | 1.118 |
| 47.407 | lst_job_limited_fallback | 48 / 50 / 55 | 1.055 | 47 / 50 / 54 | 1.055 |

Dependent rounding controls the loads better than independent rounding (median Pi 50 vs 55 at T* = 48), and the job lengths are similar. LST on the load-only LP gives Pi = 51 <= 48 + 9, as the T + p_max guarantee says, but its job length is not controlled by that guarantee (P = 50 here).

![Rounding](results/rounding_load_joblength.png)

### Schedules after delays, flattening and left shift (300 seeds)

| LP point | Rounding | c | Flattened min / median / max | Left-shifted min / median / mean / max | Left-shifted / LB median |
|---|---|---|---|---|---|
| T* = 48 | independent | 0.5 | 109 / 139 / 180 | 79 / 94 / 94.6 / 115 | 1.96 |
| T* = 48 | independent | 1.0 | 129 / 161 / 195 | 85 / 101 / 101.2 / 120 | 2.10 |
| T* = 48 | independent | 2.0 | 156 / 202 / 274 | 87 / 104 / 104.9 / 129 | 2.17 |
| T* = 48 | dependent | 0.5 | 106 / 138 / 169 | 82 / 93 / 93.4 / 113 | 1.94 |
| T* = 48 | dependent | 1.0 | 127 / 158 / 188 | 84 / 100 / 100.1 / 118 | 2.08 |
| T* = 48 | dependent | 2.0 | 162 / 198 / 233 | 86 / 104 / 104.0 / 132 | 2.17 |
| T* = 48 | lst_load_only | 0.5 | 110 / 132 / 163 | 76 / 87 / 86.9 / 105 | 1.81 |
| T* = 48 | lst_load_only | 1.0 | 123 / 155 / 189 | 79 / 95 / 94.9 / 114 | 1.98 |
| T* = 48 | lst_load_only | 2.0 | 155 / 195 / 239 | 82 / 100 / 99.5 / 120 | 2.08 |
| T* = 48 | lst_job_limited_fallback | 0.5 | 116 / 138 / 171 | 80 / 93 / 93.6 / 117 | 1.94 |
| 47.407 | independent | 0.5 | 112 / 138 / 176 | 83 / 93 / 94.1 / 112 | 1.94 |
| 47.407 | dependent | 0.5 | 112 / 137 / 168 | 81 / 94 / 93.7 / 109 | 1.96 |
| 47.407 | lst_load_only | 0.5 | 116 / 137 / 171 | 81 / 91 / 91.7 / 104 | 1.90 |
| 47.407 | lst_job_limited_fallback | 0.5 | 113 / 136 / 167 | 80 / 92 / 93.4 / 109 | 1.93 |

The other rows for T = 47.407 are in `results/summary.md`; they are close to the T* = 48 rows. The median congestion is 4 (maximum 5 to 7).

![Delay ratios](results/delays_ratio_hist_Tstar.png)

Observations:

* The best schedule from the random-delay pipeline is 76 after left shift (T* = 48, lst_load_only, c = 0.5), ratio 1.58. No seed of any variant reached the LP-heuristic value 68, CP-SAT 59 or the best known 58. The best flattened schedule before left shift is 106.
* Left shift removes a large part of the idle time inserted by flattening: medians drop from about 132-202 to about 87-104.
* Smaller delay ranges are better here: c = 0.5 beats c = 1 and c = 2 for every variant, because larger delays lengthen the parallel schedule more than they reduce congestion (median congestion 4 at c = 0.5 and 1, 3 at c = 2).
* The rounding matters less than the left shift. The best variant is lst_load_only, although its loads are not the smallest; its job length is 50 and its load 51.

## Equal wall-clock comparison

Reproduce from the repository root, with no other heavy job running:

~~~
PYTHONPATH=. .venv/bin/python experiments/randomized_mk06/run_anytime_mk06.py
~~~

Each method was run separately for 0.5, 1, 2 and 5 seconds, with seeds 0, 1 and 2, sequentially on the same 8-CPU machine. The clock includes preprocessing: the dispatch heuristic that sets the CP-SAT horizon (73, as in the original benchmark), model building, and the assignment LPs for random delays. Imports are excluded.

* **Rollout with restarts**: the same pruned rollout as in Part A. After each pass it restarts from the root with a new random seed and keeps the best schedule across passes. In 5 s it completed or entered 3 passes.
* **Random sampling**: independent runs of the same randomized MWKR policy; keeps the best schedule.
* Rollout and random sampling left-shift each new incumbent with `list_schedule`, within the time limit.
* **Random delays**: cycles through LST, dependent and independent rounding, with delay scale c = 0.5, and keeps the best flattened or left-shifted schedule.
* **CP-SAT**: plain, and with a hint, using 1 or 8 workers. The hinted variant spends the first 20% of the total budget on random sampling and gives the best schedule from that phase to CP-SAT as a hint; CP-SAT gets the remaining time. The combined result keeps the hint if CP-SAT does not improve it.

Each cell below is best / median makespan over the 3 seeds. The number in parentheses is best makespan / 48. Since 48 is a valid lower bound, this ratio certifies C_max / OPT <= C_max / 48 for every returned schedule. A median treats a run without a solution as worse than any solution; [k/3] means that only k seeds found a schedule.

| Method | 0.5 s | 1 s | 2 s | 5 s |
|---|---|---|---|---|
| Rollout with restarts | 70 / 70 (1.46) | 70 / 70 (1.46) | 70 / 70 (1.46) | 68 / 69 (1.42) |
| Random sampling | 68 / 69 (1.42) | 68 / 69 (1.42) | 68 / 69 (1.42) | 68 / 69 (1.42) |
| Random delays | 77 / 77 (1.60) | 76 / 76 (1.58) | 74 / 76 (1.54) | 74 / 76 (1.54) |
| CP-SAT, 1 worker | - | - | - | - |
| CP-SAT, 8 workers | 72 / 73 (1.50) [2/3] | 65 / 69 (1.35) | 65 / 65 (1.35) | 62 / 63 (1.29) |
| CP-SAT + hint, 1 worker | 70 / 71 (1.46) | 67 / 69 (1.40) | 64 / 65 (1.33) | 62 / 62 (1.29) |
| CP-SAT + hint, 8 workers | 64 / 66 (1.33) | 64 / 64 (1.33) | 63 / 64 (1.31) | 62 / 62 (1.29) |

![Equal-time comparison](results/anytime_comparison.png)

The plot uses the 5 s runs (median over 3 seeds) and one 60 s CP-SAT run. A median curve starts when at least two of the three seeds have a solution. CP-SAT with one worker found no solution in any of its short runs, so it has no curve.

Additional observations:

* In the 5 s runs, random sampling found its first schedule in about 0.002 s, rollout in about 0.003 s and random delays in about 0.024 s. CP-SAT with 8 workers first reported a solution between 0.369 s and 1.049 s.
* CP-SAT's own lower bound was 33 for every run with one worker, and between 33 and 47 with 8 workers in the short runs. In all short runs it stayed below the load bound of 48.
* The randomized methods are faster at producing a feasible schedule with a moderate certified ratio. From 1 s onward, CP-SAT with 8 workers finds better schedules, and the randomized hint gives CP-SAT a feasible schedule immediately.
* CP-SAT can report a final solution when it stops, slightly after the time limit. The table uses the solution CP-SAT returned. The largest overrun over all runs was 0.032 s. `anytime_runs.csv` also records `makespan_by_strict_deadline`, which excludes these late CP-SAT solutions. For the saved short runs, such a late solution is timestamped at the return of the solver in `anytime_traces.csv` (`source = cpsat_final_return`).

### When CP-SAT first found 59

The original benchmark did not record intermediate times, so new 60 s runs of plain CP-SAT with 8 workers were recorded.

| Seed | First time a makespan of 59 or better was found | Final makespan | Final bound |
|---|---|---|---|
| 0 | not found within 60 s | 60 | 50 |
| 1 | 19.39 s | 59 | 50 |

### A priori guarantee of random delays

The ratio to 48 is an a-posteriori certificate: it is computed from the schedule actually returned. The Shmoys-Stein-Wein guarantee is a priori and asymptotic, a polylogarithmic factor with unspecified constants. It therefore does not give a single numerical makespan. The following values only show the scale of simple logarithmic factors for N = 150 operations, with the constant set to 1; they are not the exact bound of the paper.

| Factor (base-2 logarithms) | Value | Factor x 48 |
|---|---|---|
| log N / log log N | 2.53 | 122 |
| log N | 7.23 | 347 |
| (log N)^2 | 52.26 | 2,508 |
| (log N)^3 | 377.75 | 18,132 |

For a concrete probabilistic statement on this instance, take the fixed LST assignment at T* = 48 (Pi = 51, P = 50, p_max = 9). With delays uniform in [0, 25] (c = 0.5), the exact distribution of the number of overlapping jobs at each machine and each integer time can be computed by convolving the independent job indicators. A union bound over machines and times gives probability at most 0.0138 that the congestion is 6 or more, and at most 0.00057 that it is 7 or more. With c = 1, these probabilities are at most 0.0063 and 0.00023. In every trial, congestion is at most 10 because Mk06 has only 10 jobs. This bounds congestion, not the length of the flattened schedule by itself.

Deterministically, executing every operation of the LST assignment one after another takes 462 time units, 9.625 x 48. The observed random-delay schedules are much shorter: 74 at best in this comparison (ratio 1.54), and medians of 76 to 77. The a-posteriori ratio is the useful guarantee on Mk06.

Files: `results/anytime_runs.csv`, `results/anytime_traces.csv` (first solution and every improvement), `results/anytime_runs.json`, `results/anytime_summary.md` (CP-SAT bounds and full 60 s traces).

## Limitations

* One instance only, and Mk06 is the instance where the lower bound is weakest (17% below the best known), so ratios to LB = 48 overstate the distance to the optimum.
* Rollout uses non-delay construction and a restricted candidate set (top 4 operations x 2 machines). Part A makes a single pass; the equal wall-clock comparison uses restarts.
* The pruning bound ignores heads and tails and the order of operations on a machine, so it prunes little.
* The flattening used here schedules each block with list scheduling; it is a practical version of the block construction, and its length is not claimed to satisfy the expansion bound of the original analysis in every case.
* The LST matching is not possible on the vertex of the LP with job-length limits on Mk06; controlling loads and job lengths together with a deterministic rounding remains open in this experiment.
* Monte Carlo tree search was not implemented.
* Runtimes are from one machine and are indicative only.

## Next steps

* Monte Carlo tree search, and rollout guided by the LP assignment.
* Stronger pruning bounds for partial states, for example with heads and tails relative to the ready times.
* A rounding that controls machine loads and job lengths together, for example iterative rounding on the LP with both families of constraints.
* Delay ranges tuned per instance, and the pipeline followed by a short local search.
