"""Tests for the wall-clock comparison."""

import pytest

from fjsp.anytime import timed_randomized, value_at
from fjsp.checker import check_schedule
from fjsp.cpsat import solve_cpsat
from fjsp.instance import generate_instance


@pytest.mark.parametrize("method", ["rollout", "random_sampling", "random_delays"])
def test_timed_randomized_feasible_and_monotone(method):
    inst = generate_instance(n_jobs=2, n_machines=2, ops_per_job=(2, 2), seed=1)
    r = timed_randomized(inst, method, 0.2, seed=0)
    assert r["schedule"] is not None
    assert not check_schedule(inst, r["schedule"])
    trace = r["trace"]
    assert trace[-1]["makespan"] == r["makespan"] == r["schedule"].makespan
    assert all(a["time"] <= b["time"] for a, b in zip(trace, trace[1:]))
    assert all(b["makespan"] < a["makespan"] for a, b in zip(trace, trace[1:]))
    assert all(e["time"] <= 0.2 for e in trace)
    assert value_at(trace, 0.0) is None
    assert value_at(trace, 0.2) == r["makespan"]
    if method == "rollout":
        assert r["restarts"] > 1


def test_cpsat_trace_records_solutions():
    inst = generate_instance(n_jobs=2, n_machines=2, ops_per_job=(2, 2), seed=1)
    hint = timed_randomized(inst, "random_sampling", 0.05, seed=0)["schedule"]
    for h in (None, hint):
        r = solve_cpsat(inst, time_limit=2.0, workers=1, hint=h, record_trace=True)
        assert not check_schedule(inst, r["schedule"])
        tr = r["trace"]
        assert tr
        assert tr[-1]["makespan"] == r["makespan"]
        assert all(b["makespan"] < a["makespan"] for a, b in zip(tr, tr[1:]))
        assert r["bound"] <= r["makespan"]
    plain = solve_cpsat(inst, time_limit=2.0, workers=1)
    assert plain["trace"] == []
