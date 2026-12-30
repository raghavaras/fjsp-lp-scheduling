# Mk06: equal wall-clock comparison

Each cell: best / median makespan over 3 seeds. The number in parentheses is the best makespan divided by LB = 48. A dash means no feasible schedule was found in any seed. [k/3] means that only k of the 3 seeds found a schedule.

| Method | 0.5 s | 1 s | 2 s | 5 s |
|---|---|---|---|---|
| Rollout with restarts | 70 / 70 (1.46) | 70 / 70 (1.46) | 70 / 70 (1.46) | 68 / 69 (1.42) |
| Random sampling | 68 / 69 (1.42) | 68 / 69 (1.42) | 68 / 69 (1.42) | 68 / 69 (1.42) |
| Random delays | 77 / 77 (1.60) | 76 / 76 (1.58) | 74 / 76 (1.54) | 74 / 76 (1.54) |
| CP-SAT, 1 worker | - | - | - | - |
| CP-SAT, 8 workers | 72 / 73 (1.50) [2/3] | 65 / 69 (1.35) | 65 / 65 (1.35) | 62 / 63 (1.29) |
| CP-SAT + hint, 1 worker | 70 / 71 (1.46) | 67 / 69 (1.40) | 64 / 65 (1.33) | 62 / 62 (1.29) |
| CP-SAT + hint, 8 workers | 64 / 66 (1.33) | 64 / 64 (1.33) | 63 / 64 (1.31) | 62 / 62 (1.29) |

## CP-SAT bounds and first solutions

| Method | Budget (s) | Seed | Makespan | CP-SAT bound | First solution (s) | Runtime (s) | Hint |
|---|---|---|---|---|---|---|---|
| CP-SAT, 1 worker | 0.5 | 0 | - | 33 | - | 0.505 | - |
| CP-SAT, 8 workers | 0.5 | 0 | 73 | 33 | 0.328 | 0.514 | - |
| CP-SAT + hint, 1 worker | 0.5 | 0 | 72 | 33 | 0.002 | 0.510 | 72 in 0.100 s |
| CP-SAT + hint, 8 workers | 0.5 | 0 | 66 | 33 | 0.002 | 0.517 | 72 in 0.101 s |
| CP-SAT, 1 worker | 0.5 | 1 | - | 33 | - | 0.511 | - |
| CP-SAT, 8 workers | 0.5 | 1 | 72 | 33 | 0.516 | 0.516 | - |
| CP-SAT + hint, 1 worker | 0.5 | 1 | 70 | 33 | 0.002 | 0.509 | 70 in 0.100 s |
| CP-SAT + hint, 8 workers | 0.5 | 1 | 64 | 33 | 0.002 | 0.517 | 70 in 0.101 s |
| CP-SAT, 1 worker | 0.5 | 2 | - | 33 | - | 0.508 | - |
| CP-SAT, 8 workers | 0.5 | 2 | - | 33 | - | 0.512 | - |
| CP-SAT + hint, 1 worker | 0.5 | 2 | 71 | 33 | 0.003 | 0.508 | 71 in 0.100 s |
| CP-SAT + hint, 8 workers | 0.5 | 2 | 67 | 33 | 0.002 | 0.514 | 71 in 0.100 s |
| CP-SAT, 1 worker | 1 | 0 | - | 33 | - | 1.005 | - |
| CP-SAT, 8 workers | 1 | 0 | 69 | 33 | 0.331 | 1.013 | - |
| CP-SAT + hint, 1 worker | 1 | 0 | 70 | 33 | 0.003 | 1.010 | 72 in 0.200 s |
| CP-SAT + hint, 8 workers | 1 | 0 | 66 | 33 | 0.002 | 1.016 | 72 in 0.200 s |
| CP-SAT, 1 worker | 1 | 1 | - | 33 | - | 1.004 | - |
| CP-SAT, 8 workers | 1 | 1 | 73 | 33 | 1.016 | 1.016 | - |
| CP-SAT + hint, 1 worker | 1 | 1 | 69 | 33 | 0.002 | 1.009 | 70 in 0.200 s |
| CP-SAT + hint, 8 workers | 1 | 1 | 64 | 33 | 0.002 | 1.018 | 70 in 0.200 s |
| CP-SAT, 1 worker | 1 | 2 | - | 33 | - | 1.005 | - |
| CP-SAT, 8 workers | 1 | 2 | 65 | 33 | 0.457 | 1.013 | - |
| CP-SAT + hint, 1 worker | 1 | 2 | 67 | 33 | 0.002 | 1.012 | 68 in 0.200 s |
| CP-SAT + hint, 8 workers | 1 | 2 | 64 | 33 | 0.002 | 1.015 | 68 in 0.201 s |
| CP-SAT, 1 worker | 2 | 0 | - | 33 | - | 2.004 | - |
| CP-SAT, 8 workers | 2 | 0 | 65 | 34 | 0.339 | 2.014 | - |
| CP-SAT + hint, 1 worker | 2 | 0 | 65 | 33 | 0.002 | 2.008 | 70 in 0.401 s |
| CP-SAT + hint, 8 workers | 2 | 0 | 64 | 33 | 0.002 | 2.017 | 70 in 0.400 s |
| CP-SAT, 1 worker | 2 | 1 | - | 33 | - | 2.006 | - |
| CP-SAT, 8 workers | 2 | 1 | 66 | 34 | 1.029 | 2.014 | - |
| CP-SAT + hint, 1 worker | 2 | 1 | 68 | 33 | 0.002 | 2.011 | 70 in 0.400 s |
| CP-SAT + hint, 8 workers | 2 | 1 | 64 | 33 | 0.002 | 2.018 | 70 in 0.400 s |
| CP-SAT, 1 worker | 2 | 2 | - | 33 | - | 2.006 | - |
| CP-SAT, 8 workers | 2 | 2 | 65 | 34 | 1.152 | 2.018 | - |
| CP-SAT + hint, 1 worker | 2 | 2 | 64 | 33 | 0.002 | 2.010 | 68 in 0.400 s |
| CP-SAT + hint, 8 workers | 2 | 2 | 63 | 33 | 0.002 | 2.018 | 68 in 0.401 s |
| CP-SAT, 1 worker | 5 | 0 | - | 33 | - | 5.005 | - |
| CP-SAT, 8 workers | 5 | 0 | 63 | 47 | 0.369 | 5.018 | - |
| CP-SAT + hint, 1 worker | 5 | 0 | 62 | 33 | 0.002 | 5.007 | 69 in 1.000 s |
| CP-SAT + hint, 8 workers | 5 | 0 | 62 | 45 | 0.002 | 5.019 | 69 in 1.001 s |
| CP-SAT, 1 worker | 5 | 1 | - | 33 | - | 5.006 | - |
| CP-SAT, 8 workers | 5 | 1 | 66 | 47 | 1.049 | 5.017 | - |
| CP-SAT + hint, 1 worker | 5 | 1 | 62 | 33 | 0.002 | 5.012 | 69 in 1.001 s |
| CP-SAT + hint, 8 workers | 5 | 1 | 62 | 45 | 0.002 | 5.025 | 69 in 1.001 s |
| CP-SAT, 1 worker | 5 | 2 | - | 33 | - | 5.005 | - |
| CP-SAT, 8 workers | 5 | 2 | 62 | 47 | 0.554 | 5.021 | - |
| CP-SAT + hint, 1 worker | 5 | 2 | 63 | 33 | 0.002 | 5.008 | 68 in 1.001 s |
| CP-SAT + hint, 8 workers | 5 | 2 | 62 | 43 | 0.002 | 5.023 | 68 in 1.000 s |
| CP-SAT, 8 workers, long run | 60 | 0 | 60 | 50 | 0.330 | 60.032 | - |
| CP-SAT, 8 workers, long run | 60 | 1 | 59 | 50 | 1.033 | 60.030 | - |

## Long run: CP-SAT, 8 workers, 60 s, seed 0

| Time (s) | Makespan | Makespan / 48 | CP-SAT bound at this solution |
|---|---|---|---|
| 0.330 | 73 | 1.52 | 33 |
| 1.027 | 72 | 1.50 | 33 |
| 1.452 | 71 | 1.48 | 33 |
| 1.950 | 69 | 1.44 | 34 |
| 2.104 | 68 | 1.42 | 34 |
| 2.919 | 65 | 1.35 | 34 |
| 3.912 | 64 | 1.33 | 46 |
| 4.864 | 63 | 1.31 | 47 |
| 12.746 | 62 | 1.29 | 48 |
| 22.766 | 61 | 1.27 | 49 |
| 30.850 | 60 | 1.25 | 49 |

First makespan <= 59: - s. Final CP-SAT bound: 50.

## Additional long run: CP-SAT, 8 workers, 60 s, seed 1

| Time (s) | Makespan | Makespan / 48 | CP-SAT bound at this solution |
|---|---|---|---|
| 1.033 | 73 | 1.52 | 33 |
| 2.252 | 72 | 1.50 | 34 |
| 2.669 | 71 | 1.48 | 34 |
| 3.294 | 70 | 1.46 | 46 |
| 3.396 | 68 | 1.42 | 46 |
| 3.486 | 67 | 1.40 | 46 |
| 3.688 | 66 | 1.38 | 46 |
| 4.464 | 65 | 1.35 | 47 |
| 5.228 | 64 | 1.33 | 47 |
| 5.827 | 63 | 1.31 | 48 |
| 7.581 | 62 | 1.29 | 48 |
| 15.577 | 60 | 1.25 | 49 |
| 19.391 | 59 | 1.23 | 49 |

First makespan <= 59: 19.391 s. Final CP-SAT bound: 50.

## First solution, 5 s runs

| Method | Median time of first solution, 5 s runs (s) |
|---|---|
| Rollout with restarts | 0.0031 |
| Random sampling | 0.0016 |
| Random delays | 0.0242 |
| CP-SAT, 1 worker | - |
| CP-SAT, 8 workers | 0.5537 |
| CP-SAT + hint, 1 worker | 0.0017 |
| CP-SAT + hint, 8 workers | 0.0017 |
