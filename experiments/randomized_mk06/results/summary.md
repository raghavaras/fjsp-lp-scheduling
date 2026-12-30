# Randomized approximation on Mk06: results

Lower bound LB = lb_headtail = 48; best known makespan 58; CP-SAT 59 (60 s); best LP heuristic 68. Continuous optimum of the assignment/load LP: 47.4074.

Every schedule in these results passed fjsp.checker.check_schedule.

## Part A: rollout with LP pruning

Base policy: randomized MWKR (temperature 0.05, machine temperature 0.3). Rollout: top 4 ready operations by MWKR, 2 earliest-finishing machines each, 3 sampled completions per candidate. 5 seeds per budget.

| Method | Budget | First schedule (min/median/max) | Result makespan min / median / mean / max | Best | Left-shifted result min / median / max | Candidates evaluated | Pruned | Pruned share | Mean runtime (s) |
|---|---|---|---|---|---|---|---|---|---|
| rollout_prune | 250 | 75 / 76 / 82 | 69 / 70 / 69.6 / 70 | 69 | 68 / 70 / 70 | 415 | 0 | 0.0% | 0.25 |
| rollout_prune | 1000 | 75 / 76 / 82 | 69 / 70 / 69.6 / 70 | 69 | 68 / 70 / 70 | 1665 | 0 | 0.0% | 0.96 |
| rollout_prune | 4000 | 75 / 76 / 82 | 69 / 70 / 69.6 / 70 | 69 | 68 / 70 / 70 | 4568 | 499 | 10.9% | 1.96 |
| rollout_prune | 16000 | 75 / 76 / 82 | 69 / 70 / 69.6 / 70 | 69 | 68 / 70 / 70 | 4568 | 499 | 10.9% | 1.91 |
| rollout_noprune | 250 | 75 / 76 / 82 | 69 / 70 / 69.6 / 70 | 69 | 68 / 70 / 70 | 415 | 0 | 0.0% | 0.21 |
| rollout_noprune | 1000 | 75 / 76 / 82 | 69 / 70 / 69.6 / 70 | 69 | 68 / 70 / 70 | 1665 | 0 | 0.0% | 0.72 |
| rollout_noprune | 4000 | 75 / 76 / 82 | 69 / 70 / 69.6 / 70 | 69 | 68 / 70 / 70 | 5940 | 0 | 0.0% | 1.54 |
| rollout_noprune | 16000 | 75 / 76 / 82 | 69 / 70 / 69.6 / 70 | 69 | 68 / 70 / 70 | 5940 | 0 | 0.0% | 1.54 |
| random_sampling | 250 | 75 / 76 / 82 | 70 / 70 / 70.6 / 72 | 70 | 68 / 70 / 71 | 0 | 0 | - | 0.21 |
| random_sampling | 1000 | 75 / 76 / 82 | 69 / 70 / 69.6 / 70 | 69 | 68 / 69 / 70 | 0 | 0 | - | 0.85 |
| random_sampling | 4000 | 75 / 76 / 82 | 68 / 69 / 68.8 / 69 | 68 | 67 / 69 / 69 | 0 | 0 | - | 3.30 |
| random_sampling | 16000 | 75 / 76 / 82 | 68 / 68 / 68.4 / 69 | 68 | 67 / 68 / 69 | 0 | 0 | - | 13.36 |

Per seed (seed: first schedule -> rollout result, left-shifted; pruned/candidates):

* rollout_prune, budget 250: s0: 75 -> 70, 70 (0/83); s1: 76 -> 69, 68 (0/83); s2: 75 -> 70, 70 (0/83); s3: 82 -> 69, 69 (0/83); s4: 77 -> 70, 70 (0/83)
* rollout_prune, budget 1000: s0: 75 -> 70, 70 (0/333); s1: 76 -> 69, 68 (0/333); s2: 75 -> 70, 70 (0/333); s3: 82 -> 69, 69 (0/333); s4: 77 -> 70, 70 (0/333)
* rollout_prune, budget 4000: s0: 75 -> 70, 70 (104/984); s1: 76 -> 69, 68 (104/824); s2: 75 -> 70, 70 (72/968); s3: 82 -> 69, 69 (94/824); s4: 77 -> 70, 70 (125/968)
* rollout_prune, budget 16000: s0: 75 -> 70, 70 (104/984); s1: 76 -> 69, 68 (104/824); s2: 75 -> 70, 70 (72/968); s3: 82 -> 69, 69 (94/824); s4: 77 -> 70, 70 (125/968)
* rollout_noprune, budget 250: s0: 75 -> 70, 70 (0/83); s1: 76 -> 69, 68 (0/83); s2: 75 -> 70, 70 (0/83); s3: 82 -> 69, 69 (0/83); s4: 77 -> 70, 70 (0/83)
* rollout_noprune, budget 1000: s0: 75 -> 70, 70 (0/333); s1: 76 -> 69, 68 (0/333); s2: 75 -> 70, 70 (0/333); s3: 82 -> 69, 69 (0/333); s4: 77 -> 70, 70 (0/333)
* rollout_noprune, budget 4000: s0: 75 -> 70, 70 (0/1188); s1: 76 -> 69, 68 (0/1188); s2: 75 -> 70, 70 (0/1188); s3: 82 -> 69, 69 (0/1188); s4: 77 -> 70, 70 (0/1188)
* rollout_noprune, budget 16000: s0: 75 -> 70, 70 (0/1188); s1: 76 -> 69, 68 (0/1188); s2: 75 -> 70, 70 (0/1188); s3: 82 -> 69, 69 (0/1188); s4: 77 -> 70, 70 (0/1188)

Rollout results worse than their first base-policy schedule: 0.

## Part B: LP -> rounding -> random delays

* LP point Tstar_48 (T = 48.0000): fractional values in the vertex of the LP with job-length limits: 24; in the vertex of the load-only LP: 9. LST matching on the load-only LP: {'fractional_ops': 4, 'matching_found': True, 'fallback': None}; on the job-limited LP: {'fractional_ops': 12, 'matching_found': False, 'fallback': 'dependent_rounding', 'steps': 11}.
* LP point Topt (T = 47.4074): fractional values in the vertex of the LP with job-length limits: 26; in the vertex of the load-only LP: 16. LST matching on the load-only LP: {'fractional_ops': 8, 'matching_found': True, 'fallback': None}; on the job-limited LP: {'fractional_ops': 13, 'matching_found': False, 'fallback': 'dependent_rounding', 'steps': 13}.

### Rounding: machine load Pi and job length P relative to T

| LP point | Rounding | Pi min / median / mean / max | Pi/T min / median / mean / max | P min / median / mean / max | P/T min / median / mean / max | max(Pi, P)/T median |
|---|---|---|---|---|---|---|
| Tstar_48 | independent | 49 / 55 / 54.5 / 72 | 1.021 / 1.146 / 1.135 / 1.500 | 47 / 53 / 51.8 / 54 | 0.979 / 1.104 / 1.078 / 1.125 | 1.146 |
| Tstar_48 | dependent | 49 / 50 / 50.3 / 55 | 1.021 / 1.042 / 1.048 / 1.146 | 49 / 53 / 52.2 / 54 | 1.021 / 1.104 / 1.088 / 1.125 | 1.104 |
| Tstar_48 | lst_load_only | 51 / 51 / 51.0 / 51 | 1.062 / 1.062 / 1.062 / 1.062 | 50 / 50 / 50.0 / 50 | 1.042 / 1.042 / 1.042 / 1.042 | 1.062 |
| Tstar_48 | lst_job_limited_fallback | 49 / 50 / 50.3 / 55 | 1.021 / 1.042 / 1.048 / 1.146 | 49 / 53 / 52.0 / 54 | 1.021 / 1.104 / 1.084 / 1.125 | 1.104 |
| Topt | independent | 48 / 55 / 53.7 / 62 | 1.013 / 1.160 / 1.132 / 1.308 | 47 / 50 / 49.8 / 51 | 0.991 / 1.055 / 1.051 / 1.076 | 1.160 |
| Topt | dependent | 48 / 50 / 50.8 / 55 | 1.013 / 1.055 / 1.071 / 1.160 | 48 / 50 / 50.0 / 51 | 1.013 / 1.055 / 1.055 / 1.076 | 1.076 |
| Topt | lst_load_only | 52 / 52 / 52.0 / 52 | 1.097 / 1.097 / 1.097 / 1.097 | 53 / 53 / 53.0 / 53 | 1.118 / 1.118 / 1.118 / 1.118 | 1.118 |
| Topt | lst_job_limited_fallback | 48 / 50 / 50.6 / 55 | 1.013 / 1.055 / 1.068 / 1.160 | 47 / 50 / 50.0 / 54 | 0.991 / 1.055 / 1.054 / 1.139 | 1.076 |

### Delays, flattening and left shift

| LP point | Rounding | c | Congestion median (max) | Flattened min / median / mean / max | Flattened / LB median | Left-shifted min / median / mean / max | Left-shifted / LB min / median / mean / max | Left-shifted best / LB |
|---|---|---|---|---|---|---|---|---|
| Tstar_48 | independent | 0.5 | 4 (6) | 109 / 139 / 139.8 / 180 | 2.90 | 79 / 94 / 94.6 / 115 | 1.65 / 1.96 / 1.97 / 2.40 | 1.65 |
| Tstar_48 | independent | 1.0 | 4 (6) | 129 / 161 / 161.6 / 195 | 3.35 | 85 / 101 / 101.2 / 120 | 1.77 / 2.10 / 2.11 / 2.50 | 1.77 |
| Tstar_48 | independent | 2.0 | 3 (5) | 156 / 202 / 202.0 / 274 | 4.21 | 87 / 104 / 104.9 / 129 | 1.81 / 2.17 / 2.19 / 2.69 | 1.81 |
| Tstar_48 | dependent | 0.5 | 4 (6) | 106 / 138 / 137.6 / 169 | 2.88 | 82 / 93 / 93.4 / 113 | 1.71 / 1.94 / 1.95 / 2.35 | 1.71 |
| Tstar_48 | dependent | 1.0 | 4 (5) | 127 / 158 / 157.6 / 188 | 3.29 | 84 / 100 / 100.1 / 118 | 1.75 / 2.08 / 2.09 / 2.46 | 1.75 |
| Tstar_48 | dependent | 2.0 | 3 (5) | 162 / 198 / 197.4 / 233 | 4.12 | 86 / 104 / 104.0 / 132 | 1.79 / 2.17 / 2.17 / 2.75 | 1.79 |
| Tstar_48 | lst_load_only | 0.5 | 4 (6) | 110 / 132 / 132.6 / 163 | 2.75 | 76 / 87 / 86.9 / 105 | 1.58 / 1.81 / 1.81 / 2.19 | 1.58 |
| Tstar_48 | lst_load_only | 1.0 | 4 (6) | 123 / 155 / 155.2 / 189 | 3.23 | 79 / 95 / 94.9 / 114 | 1.65 / 1.98 / 1.98 / 2.38 | 1.65 |
| Tstar_48 | lst_load_only | 2.0 | 3 (5) | 155 / 195 / 194.2 / 239 | 4.06 | 82 / 100 / 99.5 / 120 | 1.71 / 2.08 / 2.07 / 2.50 | 1.71 |
| Tstar_48 | lst_job_limited_fallback | 0.5 | 4 (6) | 116 / 138 / 137.9 / 171 | 2.88 | 80 / 93 / 93.6 / 117 | 1.67 / 1.94 / 1.95 / 2.44 | 1.67 |
| Tstar_48 | lst_job_limited_fallback | 1.0 | 4 (6) | 123 / 156 / 157.5 / 189 | 3.25 | 84 / 99 / 99.6 / 120 | 1.75 / 2.06 / 2.08 / 2.50 | 1.75 |
| Tstar_48 | lst_job_limited_fallback | 2.0 | 3 (5) | 157 / 198 / 197.1 / 229 | 4.12 | 85 / 104 / 104.1 / 129 | 1.77 / 2.16 / 2.17 / 2.69 | 1.77 |
| Topt | independent | 0.5 | 4 (6) | 112 / 138 / 138.6 / 176 | 2.88 | 83 / 93 / 94.1 / 112 | 1.73 / 1.94 / 1.96 / 2.33 | 1.73 |
| Topt | independent | 1.0 | 4 (6) | 125 / 161 / 160.9 / 199 | 3.35 | 86 / 101 / 101.4 / 120 | 1.79 / 2.10 / 2.11 / 2.50 | 1.79 |
| Topt | independent | 2.0 | 3 (5) | 149 / 201 / 200.5 / 242 | 4.19 | 87 / 104 / 104.2 / 124 | 1.81 / 2.17 / 2.17 / 2.58 | 1.81 |
| Topt | dependent | 0.5 | 4 (7) | 112 / 137 / 136.8 / 168 | 2.85 | 81 / 94 / 93.7 / 109 | 1.69 / 1.96 / 1.95 / 2.27 | 1.69 |
| Topt | dependent | 1.0 | 4 (6) | 129 / 159 / 158.2 / 205 | 3.31 | 87 / 100 / 99.6 / 117 | 1.81 / 2.08 / 2.08 / 2.44 | 1.81 |
| Topt | dependent | 2.0 | 3 (5) | 155 / 198 / 196.9 / 238 | 4.12 | 90 / 104 / 104.3 / 127 | 1.88 / 2.17 / 2.17 / 2.65 | 1.88 |
| Topt | lst_load_only | 0.5 | 4 (6) | 116 / 137 / 138.3 / 171 | 2.85 | 81 / 91 / 91.7 / 104 | 1.69 / 1.90 / 1.91 / 2.17 | 1.69 |
| Topt | lst_load_only | 1.0 | 4 (6) | 130 / 160 / 160.2 / 197 | 3.33 | 84 / 98 / 98.4 / 126 | 1.75 / 2.04 / 2.05 / 2.62 | 1.75 |
| Topt | lst_load_only | 2.0 | 3 (5) | 153 / 201 / 200.3 / 236 | 4.19 | 87 / 101 / 101.7 / 123 | 1.81 / 2.10 / 2.12 / 2.56 | 1.81 |
| Topt | lst_job_limited_fallback | 0.5 | 4 (7) | 113 / 136 / 136.7 / 167 | 2.83 | 80 / 92 / 93.4 / 109 | 1.67 / 1.93 / 1.95 / 2.27 | 1.67 |
| Topt | lst_job_limited_fallback | 1.0 | 4 (6) | 124 / 156 / 156.7 / 201 | 3.25 | 87 / 99 / 99.4 / 116 | 1.81 / 2.06 / 2.07 / 2.42 | 1.81 |
| Topt | lst_job_limited_fallback | 2.0 | 3 (5) | 150 / 197 / 197.0 / 238 | 4.10 | 87 / 104 / 104.0 / 124 | 1.81 / 2.17 / 2.17 / 2.58 | 1.81 |

Best left-shifted schedule in Part B: makespan 76 (Tstar_48, lst_load_only, c = 0.5, seed 48). Best flattened schedule: 106.
