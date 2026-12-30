"""Instance data model and parsers for the flexible job-shop scheduling problem (FJSP).

An instance is a set of jobs and machines. Job j is an ordered sequence of
operations; operation (j, k) can be processed by any machine in a set of
eligible machines, with a processing time that may depend on the machine.

Machine indices are stored 0-based internally. The standard .fjs text format
numbers machines from 1.

Due dates and weights
---------------------
Benchmarks such as Brandimarte's do not define due dates. We generate them
reproducibly with the total-work-content (TWK) rule::

    d_j = ceil(tightness * sum_k min_m p_{jkm})

where min_m p_{jkm} is the shortest processing time of operation (j, k)
over its eligible machines, and tightness defaults to 1.5. All jobs are
released at time 0 and have weight 1 unless given otherwise.

Setup times
-----------
setup_times[m][(a, b)] is reserved for a sequence-dependent setup time on
machine m between operation a and operation b (keys are global operation ids).
Version 1 does not optimise with setup times: the checker validates them when
present, and the solvers refuse instances that define them.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "brandimarte"


@dataclass(frozen=True)
class Operation:
    """One operation: eligible machines mapped to processing times."""

    job: int
    index: int  # position inside the job, 0-based
    machines: dict[int, int]  # machine (0-based) -> processing time

    @property
    def min_processing_time(self) -> int:
        return min(self.machines.values())


@dataclass
class Instance:
    name: str
    n_machines: int
    jobs: list[list[Operation]]
    due_dates: list[float] | None = None
    weights: list[float] | None = None
    tightness: float = 1.5
    # machine -> {(prev_op_id, next_op_id): setup}; None means no setups (v1 default)
    setup_times: dict[int, dict[tuple[int, int], int]] | None = None
    op_ids: dict[tuple[int, int], int] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        self.op_ids = {}
        oid = 0
        for j, ops in enumerate(self.jobs):
            for k in range(len(ops)):
                self.op_ids[(j, k)] = oid
                oid += 1
        if self.due_dates is None:
            self.due_dates = [
                float(math.ceil(self.tightness * sum(op.min_processing_time for op in ops)))
                for ops in self.jobs
            ]
        if self.weights is None:
            self.weights = [1.0] * len(self.jobs)

    @property
    def n_jobs(self) -> int:
        return len(self.jobs)

    @property
    def n_ops(self) -> int:
        return len(self.op_ids)

    def operations(self):
        """Iterate (job, index, Operation) in job order."""
        for j, ops in enumerate(self.jobs):
            for k, op in enumerate(ops):
                yield j, k, op

    def op(self, j: int, k: int) -> Operation:
        return self.jobs[j][k]

    def total_min_work(self, j: int) -> int:
        return sum(op.min_processing_time for op in self.jobs[j])

    @property
    def trivial_horizon(self) -> int:
        """Upper bound on the makespan: every operation in sequence, slowest machine."""
        return sum(max(op.machines.values()) for _, _, op in self.operations())

    def summary(self) -> str:
        flex = sum(len(op.machines) for _, _, op in self.operations()) / max(1, self.n_ops)
        return (
            f"{self.name}: {self.n_jobs} jobs, {self.n_machines} machines, "
            f"{self.n_ops} operations, avg {flex:.2f} machines/operation"
        )


def parse_fjs(path: str | Path, name: str | None = None, tightness: float = 1.5) -> Instance:
    """Parse the standard FJSP .fjs text format.

    First line: number of jobs, number of machines, optionally the average
    number of machines per operation (ignored). Then one line per job: number
    of operations, and for each operation the number of eligible machines
    followed by that many (machine, processing time) pairs. Machines are
    numbered from 1; files numbering machines from 0 are detected (a machine
    index of 0) and handled as well.
    """
    path = Path(path)
    tokens = path.read_text().split()
    if len(tokens) < 2:
        raise ValueError(f"{path}: empty or truncated instance file")
    pos = 0

    def take() -> int:
        nonlocal pos
        if pos >= len(tokens):
            raise ValueError(f"{path}: unexpected end of file")
        val = tokens[pos]
        pos += 1
        return int(float(val))

    n_jobs = take()
    n_machines = take()
    # An optional third number on the first line (average machines per operation)
    # is ignored. It is detected from the line structure, because it may be an
    # integer and could otherwise be mistaken for the first job's operation count.
    first_line = next(ln for ln in path.read_text().splitlines() if ln.strip())
    rest = tokens[pos + 1 :] if len(first_line.split()) >= 3 else tokens[pos:]

    def read_jobs(start: int):
        p = start
        jobs_raw = []
        for _ in range(n_jobs):
            if p >= len(rest):
                raise ValueError("truncated")
            n_ops = int(float(rest[p]))
            p += 1
            ops = []
            for _ in range(n_ops):
                n_alt = int(float(rest[p]))
                p += 1
                if n_alt < 1:
                    raise ValueError("operation without eligible machine")
                alts = []
                for _ in range(n_alt):
                    alts.append((int(float(rest[p])), int(float(rest[p + 1]))))
                    p += 2
                ops.append(alts)
            jobs_raw.append(ops)
        return jobs_raw, p

    try:
        jobs_raw, end = read_jobs(0)
        if end != len(rest):
            raise ValueError("trailing tokens")
    except (ValueError, IndexError):
        jobs_raw, end = read_jobs(1)  # skip the optional average-flexibility field
        if end != len(rest):
            raise ValueError(f"{path}: cannot parse instance (token count mismatch)")

    all_machines = [m for job in jobs_raw for op in job for m, _ in op]
    offset = 0 if min(all_machines) == 0 else 1
    jobs: list[list[Operation]] = []
    for j, ops in enumerate(jobs_raw):
        job = []
        for k, alts in enumerate(ops):
            machines: dict[int, int] = {}
            for m, p in alts:
                m0 = m - offset
                if not 0 <= m0 < n_machines:
                    raise ValueError(f"{path}: machine index {m} out of range")
                if p <= 0:
                    raise ValueError(f"{path}: non-positive processing time {p}")
                machines[m0] = min(p, machines.get(m0, p))
            job.append(Operation(j, k, machines))
        jobs.append(job)
    return Instance(name or path.stem, n_machines, jobs, tightness=tightness)


def load_brandimarte(k: int, tightness: float = 1.5) -> Instance:
    """Load Brandimarte instance Mk01..Mk10 shipped in data/brandimarte."""
    if not 1 <= k <= 10:
        raise ValueError("Brandimarte instances shipped here are Mk01..Mk10")
    return parse_fjs(DATA_DIR / f"mk{k:02d}.fjs", name=f"Mk{k:02d}", tightness=tightness)


def generate_instance(
    n_jobs: int = 3,
    n_machines: int = 3,
    ops_per_job: tuple[int, int] = (2, 4),
    max_eligible: int = 2,
    proc_range: tuple[int, int] = (1, 10),
    seed: int = 0,
    name: str | None = None,
    tightness: float = 1.5,
) -> Instance:
    """Generate a small reproducible random FJSP instance."""
    rng = random.Random(seed)
    jobs = []
    for j in range(n_jobs):
        n_ops = rng.randint(*ops_per_job)
        ops = []
        for k in range(n_ops):
            n_alt = rng.randint(1, min(max_eligible, n_machines))
            ms = rng.sample(range(n_machines), n_alt)
            ops.append(Operation(j, k, {m: rng.randint(*proc_range) for m in ms}))
        jobs.append(ops)
    return Instance(name or f"rand_j{n_jobs}_m{n_machines}_s{seed}", n_machines, jobs, tightness=tightness)
