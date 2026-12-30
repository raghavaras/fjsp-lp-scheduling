"""Schedule representation."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class ScheduledOperation:
    job: int
    index: int  # operation index inside the job
    machine: int  # 0-based
    start: int
    end: int

    @property
    def duration(self) -> int:
        return self.end - self.start


@dataclass
class Schedule:
    operations: list[ScheduledOperation]
    method: str = ""
    info: dict = field(default_factory=dict)

    def by_key(self) -> dict[tuple[int, int], ScheduledOperation]:
        return {(o.job, o.index): o for o in self.operations}

    @property
    def makespan(self) -> int:
        return max((o.end for o in self.operations), default=0)

    def completion_times(self, n_jobs: int) -> list[int]:
        comp = [0] * n_jobs
        for o in self.operations:
            comp[o.job] = max(comp[o.job], o.end)
        return comp

    def weighted_tardiness(self, inst) -> float:
        comp = self.completion_times(inst.n_jobs)
        return float(
            sum(w * max(0.0, c - d) for w, c, d in zip(inst.weights, comp, inst.due_dates))
        )

    def on_machine(self, m: int) -> list[ScheduledOperation]:
        return sorted((o for o in self.operations if o.machine == m), key=lambda o: o.start)
