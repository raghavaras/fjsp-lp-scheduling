# Order acceptance on Mk06: results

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

