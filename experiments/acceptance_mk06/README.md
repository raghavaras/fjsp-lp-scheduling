# Order acceptance and scheduling with a fixed horizon on Mk06

## Model

Jobs are independent. Job j has a gain g_j and a cost c_j, with net gain w_j = g_j - c_j, which can be negative. A solution accepts a subset of the jobs and schedules the accepted jobs as a flexible job shop so that every accepted job finishes by a fixed horizon H. Rejected jobs contribute 0. The objective is the total net gain of the accepted jobs.

`fjsp/acceptance.py` also supports optional machine-dependent processing costs rate_m * p[o, m], which are included in the cost of the job for the machine chosen. The main runs do not use them.

## Data

Brandimarte instances have no costs, so gains and costs are synthetic, seeded and stored in `data/acceptance/mk06_acceptance.json`:

* g_j = W_j * U(0.8, 1.6) and c_j = W_j * U(0.6, 1.2), where W_j is the total minimum processing time of job j, seed 1, rounded to 2 decimals.
* On Mk06 every job has W_j = 33. Jobs 0 and 8 are net-negative (w = -6.63 and -6.08), that is 20% of the jobs. The 8 net-positive jobs have net gains from 4.07 to 29.79.

Horizons: H in {29, 44, 58}, that is 0.5, 0.75 and 1.0 times the best-known makespan 58 of Mk06.

## Methods

1. **Upper bound.** The acceptance LP: y_j in [0, 1], sum_m x[o, m] = y_j for each operation, machine loads <= H, job length <= H * y_j, and x[o, m] = 0 when head + p[o, m] + tail > H. It maximises sum_j w_j y_j. The trivial bound sum_j max(w_j, 0) is also reported.
2. **Greedy.** Jobs are considered by decreasing net-gain density w_j / W_j. A job is added if the MWKR list schedule of the accepted jobs, which drops jobs that cannot finish by H, keeps it and the profit increases.
3. **Randomized rounding.** Job j is accepted with probability min(1, alpha * y_j), with alpha in {1.0, 0.8, 0.6}. The machines of accepted jobs are chosen by dependent rounding of the conditional assignment x[o, .] / y_j. Then random delays (scale 0.5), block flattening and left shift are applied. If the result exceeds H, accepted jobs are dropped one at a time, lowest density first, and the remaining jobs are rescheduled in three ways: with the rounded assignment and the left-shift order, with that order but free machine choice, and by MWKR list scheduling. The best of the three is kept. Net-negative accepted jobs are also dropped.
4. **Rollout and random sampling with rejection.** The base policy accepts each job at random, with the LP value y_j or with probability 0.5 for net-positive jobs, then schedules the accepted jobs with randomized MWKR list scheduling. A job whose ready time plus its minimum remaining work exceeds H is dropped, and if no job can place its next operation before H, the unfinished job with the lowest density is dropped. Rollout decides jobs in decreasing density order; for each job it tries accept and reject, completes the remaining jobs 3 times with the base policy, and keeps the better action. The best solution seen is kept, and both methods restart or continue until the time budget is used.
5. **CP-SAT.** Optional intervals with a presence literal per job, maximising net gain, with 1 or 8 workers, plain or hinted. The hinted runs spend the first 20% of the budget on random sampling and pass the best solution found to CP-SAT.

Every returned solution is checked by `check_acceptance`: all operations of accepted jobs are scheduled, none of rejected jobs, precedences hold, machines are disjoint, and every operation ends by H.

## Results


Data: g_j = 1.0 * W_j * U(0.8, 1.6), c_j = 1.0 * W_j * U(0.6, 1.2), W_j = total minimum processing time of job j, seed 1.

| Job | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 |
|---|---|---|---|---|---|---|---|---|---|---|
| Gain g_j | 29.95 | 46.56 | 39.48 | 43.60 | 28.88 | 48.46 | 46.52 | 38.16 | 32.44 | 50.20 |
| Cost c_j | 36.58 | 24.85 | 28.70 | 35.42 | 20.36 | 28.37 | 19.84 | 34.09 | 38.52 | 20.41 |
| Net w_j | -6.63 | 21.71 | 10.78 | 8.18 | 8.52 | 20.09 | 26.68 | 4.07 | -6.08 | 29.79 |

## H = 29

Acceptance LP upper bound: 0.00 (without heads/tails filtering: 0.00); trivial bound sum max(w_j, 0): 129.82. LP values y_j: 0.000, -0.000, -0.000, -0.000, -0.000, -0.000, -0.000, -0.000, 0.000, -0.000.

| Method | 0.5 s | 1 s | 2 s | 5 s |
|---|---|---|---|---|
| Greedy by density | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 |
| Randomized rounding + delays | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 |
| Rollout with rejection | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 |
| Random sampling with rejection | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 |
| CP-SAT, 1 worker | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 |
| CP-SAT, 8 workers | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 |
| CP-SAT + hint, 1 worker | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 |
| CP-SAT + hint, 8 workers | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 |

Cells: best / median profit over 3 seeds; in parentheses best profit / LP upper bound.

| Method (5 s, best seed) | Profit | LP UB - profit | Profit / LP UB | Accepted jobs | Net-positive jobs rejected |
|---|---|---|---|---|---|
| Greedy by density | 0.00 | 0.00 | - | 0 () | 8 |
| Randomized rounding + delays | 0.00 | 0.00 | - | 0 () | 8 |
| Rollout with rejection | 0.00 | 0.00 | - | 0 () | 8 |
| Random sampling with rejection | 0.00 | 0.00 | - | 0 () | 8 |
| CP-SAT, 1 worker | 0.00 | 0.00 | - | 0 () | 8 |
| CP-SAT, 8 workers | 0.00 | 0.00 | - | 0 () | 8 |
| CP-SAT + hint, 1 worker | 0.00 | 0.00 | - | 0 () | 8 |
| CP-SAT + hint, 8 workers | 0.00 | 0.00 | - | 0 () | 8 |
| CP-SAT 60 s, 1 workers (OPTIMAL, bound -0.00) | 0.00 | 0.00 | - | 0 () | 8 |
| CP-SAT 60 s, 8 workers (OPTIMAL, bound -0.00) | 0.00 | 0.00 | - | 0 () | 8 |

Randomized rounding, 300 seeds per alpha:

| alpha | min | median | mean | max |
|---|---|---|---|---|
| 1.0 | 0.00 | 0.00 | 0.00 | 0.00 |
| 0.8 | 0.00 | 0.00 | 0.00 | 0.00 |
| 0.6 | 0.00 | 0.00 | 0.00 | 0.00 |

## H = 44

Acceptance LP upper bound: 129.82 (without heads/tails filtering: 129.82); trivial bound sum max(w_j, 0): 129.82. LP values y_j: 0.000, 1.000, 1.000, 1.000, 1.000, 1.000, 1.000, 1.000, 0.000, 1.000.

| Method | 0.5 s | 1 s | 2 s | 5 s |
|---|---|---|---|---|
| Greedy by density | 98.27 / 98.27 (0.757) | 98.27 / 98.27 (0.757) | 98.27 / 98.27 (0.757) | 98.27 / 98.27 (0.757) |
| Randomized rounding + delays | 98.27 / 78.18 (0.757) | 98.27 / 98.27 (0.757) | 98.27 / 98.27 (0.757) | 98.27 / 98.27 (0.757) |
| Rollout with rejection | 85.08 / 85.08 (0.655) | 98.27 / 85.08 (0.757) | 98.27 / 98.27 (0.757) | 98.27 / 98.27 (0.757) |
| Random sampling with rejection | 98.27 / 80.63 (0.757) | 98.27 / 98.27 (0.757) | 98.27 / 98.27 (0.757) | 98.27 / 98.27 (0.757) |
| CP-SAT, 1 worker | 40.67 / 40.67 (0.313) | 62.28 / 62.28 (0.480) | 70.46 / 70.46 (0.543) | 109.05 / 95.86 (0.840) |
| CP-SAT, 8 workers | 98.27 / 98.27 (0.757) | 102.34 / 98.27 (0.788) | 109.05 / 98.27 (0.840) | 109.05 / 109.05 (0.840) |
| CP-SAT + hint, 1 worker | 78.18 / 71.59 (0.602) | 98.27 / 98.27 (0.757) | 109.05 / 98.27 (0.840) | 109.05 / 109.05 (0.840) |
| CP-SAT + hint, 8 workers | 98.27 / 98.27 (0.757) | 102.34 / 102.34 (0.788) | 109.05 / 109.05 (0.840) | 109.05 / 109.05 (0.840) |

Cells: best / median profit over 3 seeds; in parentheses best profit / LP upper bound.

| Method (5 s, best seed) | Profit | LP UB - profit | Profit / LP UB | Accepted jobs | Net-positive jobs rejected |
|---|---|---|---|---|---|
| Greedy by density | 98.27 | 31.55 | 0.757 | 4 (1 5 6 9) | 4 |
| Randomized rounding + delays | 98.27 | 31.55 | 0.757 | 4 (1 5 6 9) | 4 |
| Rollout with rejection | 98.27 | 31.55 | 0.757 | 4 (1 5 6 9) | 4 |
| Random sampling with rejection | 98.27 | 31.55 | 0.757 | 4 (1 5 6 9) | 4 |
| CP-SAT, 1 worker | 109.05 | 20.77 | 0.840 | 5 (1 2 5 6 9) | 3 |
| CP-SAT, 8 workers | 109.05 | 20.77 | 0.840 | 5 (1 2 5 6 9) | 3 |
| CP-SAT + hint, 1 worker | 109.05 | 20.77 | 0.840 | 5 (1 2 5 6 9) | 3 |
| CP-SAT + hint, 8 workers | 109.05 | 20.77 | 0.840 | 5 (1 2 5 6 9) | 3 |
| CP-SAT 60 s, 1 workers (FEASIBLE, bound 129.82) | 109.05 | 20.77 | 0.840 | 5 (1 2 5 6 9) | 3 |
| CP-SAT 60 s, 8 workers (FEASIBLE, bound 121.30) | 109.05 | 20.77 | 0.840 | 5 (1 2 5 6 9) | 3 |

Randomized rounding, 300 seeds per alpha:

| alpha | min | median | mean | max |
|---|---|---|---|---|
| 1.0 | 10.78 | 41.80 | 43.70 | 78.18 |
| 0.8 | 10.78 | 49.09 | 48.89 | 98.27 |
| 0.6 | 8.18 | 50.32 | 50.82 | 98.27 |

## H = 58

Acceptance LP upper bound: 129.82 (without heads/tails filtering: 129.82); trivial bound sum max(w_j, 0): 129.82. LP values y_j: 0.000, 1.000, 1.000, 1.000, 1.000, 1.000, 1.000, 1.000, 0.000, 1.000.

| Method | 0.5 s | 1 s | 2 s | 5 s |
|---|---|---|---|---|
| Greedy by density | 121.64 / 121.64 (0.937) | 121.64 / 121.64 (0.937) | 121.64 / 121.64 (0.937) | 121.64 / 121.64 (0.937) |
| Randomized rounding + delays | 125.75 / 125.75 (0.969) | 125.75 / 125.75 (0.969) | 125.75 / 125.75 (0.969) | 125.75 / 125.75 (0.969) |
| Rollout with rejection | 129.82 / 129.82 (1.000) | 129.82 / 129.82 (1.000) | 129.82 / 129.82 (1.000) | 129.82 / 129.82 (1.000) |
| Random sampling with rejection | 129.82 / 129.82 (1.000) | 129.82 / 129.82 (1.000) | 129.82 / 129.82 (1.000) | 129.82 / 129.82 (1.000) |
| CP-SAT, 1 worker | 97.14 / 78.98 (0.748) | 117.23 / 117.23 (0.903) | 125.75 / 125.75 (0.969) | 129.82 / 129.82 (1.000) |
| CP-SAT, 8 workers | 113.12 / 105.66 (0.871) | 125.75 / 125.75 (0.969) | 129.82 / 129.82 (1.000) | 129.82 / 129.82 (1.000) |
| CP-SAT + hint, 1 worker | 129.82 / 129.82 (1.000) | 129.82 / 129.82 (1.000) | 129.82 / 129.82 (1.000) | 129.82 / 129.82 (1.000) |
| CP-SAT + hint, 8 workers | 129.82 / 129.82 (1.000) | 129.82 / 129.82 (1.000) | 129.82 / 129.82 (1.000) | 129.82 / 129.82 (1.000) |

Cells: best / median profit over 3 seeds; in parentheses best profit / LP upper bound.

| Method (5 s, best seed) | Profit | LP UB - profit | Profit / LP UB | Accepted jobs | Net-positive jobs rejected |
|---|---|---|---|---|---|
| Greedy by density | 121.64 | 8.18 | 0.937 | 7 (1 2 4 5 6 7 9) | 1 |
| Randomized rounding + delays | 125.75 | 4.07 | 0.969 | 7 (1 2 3 4 5 6 9) | 1 |
| Rollout with rejection | 129.82 | 0.00 | 1.000 | 8 (1 2 3 4 5 6 7 9) | 0 |
| Random sampling with rejection | 129.82 | 0.00 | 1.000 | 8 (1 2 3 4 5 6 7 9) | 0 |
| CP-SAT, 1 worker | 129.82 | 0.00 | 1.000 | 8 (1 2 3 4 5 6 7 9) | 0 |
| CP-SAT, 8 workers | 129.82 | 0.00 | 1.000 | 8 (1 2 3 4 5 6 7 9) | 0 |
| CP-SAT + hint, 1 worker | 129.82 | 0.00 | 1.000 | 8 (1 2 3 4 5 6 7 9) | 0 |
| CP-SAT + hint, 8 workers | 129.82 | 0.00 | 1.000 | 8 (1 2 3 4 5 6 7 9) | 0 |
| CP-SAT 60 s, 1 workers (OPTIMAL, bound 129.82) | 129.82 | 0.00 | 1.000 | 8 (1 2 3 4 5 6 7 9) | 0 |
| CP-SAT 60 s, 8 workers (OPTIMAL, bound 129.82) | 129.82 | 0.00 | 1.000 | 8 (1 2 3 4 5 6 7 9) | 0 |

Randomized rounding, 300 seeds per alpha:

| alpha | min | median | mean | max |
|---|---|---|---|---|
| 1.0 | 117.23 | 117.23 | 117.47 | 125.75 |
| 0.8 | 31.55 | 104.04 | 99.37 | 125.75 |
| 0.6 | 12.25 | 71.03 | 74.63 | 125.75 |



![Profit versus time](results/acceptance_anytime.png)

## Findings

* **H = 29 is degenerate.** Every job has minimum work 33 > 29, so no job can finish by 29. The optimum is 0, and the acceptance LP gives 0. All 8 net-positive jobs are necessarily rejected.
* **H = 44.** The acceptance LP equals the trivial bound 129.82: it accepts every net-positive job fully (y_j = 1), so it does not see the scheduling conflicts. The best solution found is 109.05 (jobs 1, 2, 5, 6, 9), by CP-SAT with 8 workers from 2 s, and by the hinted runs. The greedy, randomized rounding, rollout and random sampling methods reach 98.27 (jobs 1, 5, 6, 9) and do not improve further within 5 s. CP-SAT with 1 worker without hint reaches 109.05 only at 5 s.
* At H = 44, CP-SAT did not prove optimality within 60 s: 109.05 with bound 129.82 (1 worker) and 121.30 (8 workers). So the optimum is between 109.05 and 121.30, and the LP gap of 20.77 overstates the true gap.
* At H = 44 the best solution rejects 3 of the 8 net-positive jobs, and the heuristics reject 4. No method accepts a net-negative job.
* **H = 58.** All 8 net-positive jobs can be accepted together, for a profit of 129.82, which equals the LP bound. Rollout and random sampling find it within 0.5 s, and so does hinted CP-SAT. Randomized rounding reaches 125.75 and greedy 121.64.
* The acceptance LP with heads and tails gives the same value as without, for all three horizons.

## Limitations

* One instance and one synthetic cost draw; all jobs have the same minimum work, so density is proportional to net gain.
* H = 29 gives no information about the methods.
* The LP certificate is weak at H = 44 because it ignores sequencing.
* The repair step of randomized rounding is heuristic, and the delay pipeline produces long schedules that then need many drops.
* Machine-dependent processing costs are implemented but not tested experimentally beyond the unit tests.
* Timings come from one machine.

## Reproduce

~~~
PYTHONPATH=. .venv/bin/python experiments/acceptance_mk06/run_acceptance_mk06.py
.venv/bin/python -m pytest -q tests
~~~

Files: `results/summary.md`, `results/summary.json`, `results/timed_runs.csv`, `results/traces.csv`, `results/rr_distribution.csv`, `results/acceptance_anytime.png`.
