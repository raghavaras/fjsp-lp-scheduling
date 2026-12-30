# Benchmark instances

`brandimarte/mk01.fjs` to `brandimarte/mk10.fjs` are the standard Brandimarte (1993) flexible job-shop instances Mk01 to Mk10.

P. Brandimarte, "Routing and scheduling in a flexible job shop by tabu search", Annals of Operations Research 41, 157-183, 1993.

The files use the common `.fjs` text format: the first line gives the number of jobs, the number of machines and (optionally) the average number of eligible machines per operation; each following line describes one job. The copies here are identical, operation by operation, to the Brandimarte instances distributed by

- https://github.com/cls1277/FJSP-benchmark (folder `Mk`; Mk06 differs only in the optional third number of the first line, which is ignored), and
- https://github.com/SchedulingLab/fjsp-instances (folder `brandimarte`, machines numbered from 0; the parser detects this).

## Best-known upper bounds

Best-known makespan values used for comparison in the results come from `instances.json` in the SchedulingLab repository:

https://github.com/SchedulingLab/fjsp-instances/blob/main/instances.json

| Instance | Best-known upper bound | Status in the source |
|---|---|---|
| Mk01 | 40 | optimum |
| Mk02 | 26 | upper bound (lower bound 24) |
| Mk03 | 204 | optimum |
| Mk04 | 60 | optimum |
| Mk05 | 172 | upper bound (lower bound 168) |
| Mk06 | 58 | upper bound (lower bound 33) |
| Mk07 | 139 | upper bound (lower bound 133) |
| Mk08 | 523 | optimum |
| Mk09 | 307 | optimum |
| Mk10 | 197 | upper bound (lower bound 175) |

The same file lists 15 machines for Mk06, while the instance files (here and in both repositories) have 10 machines; this looks like a metadata typo and is not used anywhere.

## Due dates

Brandimarte's instances have no due dates. For the weighted-tardiness results the code generates them with the total-work-content rule d_j = ceil(1.5 * sum of the minimum processing times of the operations of job j), with weight 1 for every job.
