"""Tests for order acceptance with a fixed horizon (fjsp/acceptance.py)."""

import random
import time

from fjsp.acceptance import (
    AcceptanceData,
    acceptance_lp,
    check_acceptance,
    generate_acceptance_data,
    greedy,
    randomized_rounding,
    random_sampling_acceptance,
    rollout_acceptance,
    schedule_subset,
    solve_acceptance_cpsat,
    trivial_upper_bound,
)
from fjsp.instance import load_brandimarte
from fjsp.schedule import Schedule, ScheduledOperation


def setup():
    inst = load_brandimarte(6)
    return inst, generate_acceptance_data(inst, seed=1)


def test_generated_data_has_some_negative_jobs():
    inst, data = setup()
    neg = sum(1 for w in data.net if w < 0)
    assert 1 <= neg <= 3  # 10-30% of 10 jobs; seed 1 gives 2


def test_checker_detects_horizon_and_missing_operations():
    inst, data = setup()
    sched, kept = schedule_subset(inst, [1], 58, data=data)
    assert kept == [1]
    assert check_acceptance(inst, sched, [1], 58) == []
    assert check_acceptance(inst, sched, [1], 10)  # ends after H
    assert check_acceptance(inst, sched, [1, 2], 58)  # job 2 missing
    assert check_acceptance(inst, sched, [], 58)  # rejected job scheduled
    bad = Schedule([ScheduledOperation(1, 0, 0, 0, 3)])
    assert check_acceptance(inst, bad, [1], 58)


def test_lp_upper_bounds_feasible_solutions_and_trivial_bound():
    inst, data = setup()
    for H in (29, 44, 58):
        lp = acceptance_lp(inst, data, H)
        assert lp["objective"] <= trivial_upper_bound(data) + 1e-6
        g = greedy(inst, data, H)
        assert check_acceptance(inst, g.schedule, g.accepted, H) == []
        assert g.profit <= lp["objective"] + 1e-6
        c = solve_acceptance_cpsat(inst, data, H, 5.0, 1)
        if c["solution"] is not None:
            assert check_acceptance(inst, c["solution"].schedule, c["solution"].accepted, H) == []
            assert c["solution"].profit <= lp["objective"] + 1e-6


def test_short_horizon_accepts_nothing():
    inst, data = setup()
    # every job has minimum work 33 > 29
    assert all(inst.total_min_work(j) > 29 for j in range(inst.n_jobs))
    lp = acceptance_lp(inst, data, 29)
    assert abs(lp["objective"]) < 1e-6
    c = solve_acceptance_cpsat(inst, data, 29, 5.0, 1)
    assert c["status"] == "OPTIMAL" and abs(c["profit"]) < 1e-6


def test_randomized_methods_return_valid_solutions():
    inst, data = setup()
    H = 44
    lp = acceptance_lp(inst, data, H)
    rng = random.Random(0)
    for a in (1.0, 0.6):
        for _ in range(20):
            s = randomized_rounding(inst, data, H, lp, rng, a)
            assert check_acceptance(inst, s.schedule, s.accepted, H) == []
            assert s.profit <= lp["objective"] + 1e-6
    s, n = random_sampling_acceptance(inst, data, H, random.Random(1), time.perf_counter() + 0.3, lp)
    assert n > 0 and check_acceptance(inst, s.schedule, s.accepted, H) == []
    s, info = rollout_acceptance(inst, data, H, random.Random(1), time.perf_counter() + 0.3, lp)
    assert info["restarts"] >= 1 and check_acceptance(inst, s.schedule, s.accepted, H) == []
    assert s.profit <= lp["objective"] + 1e-6


def test_machine_rates_option_changes_profit():
    inst, data = setup()
    H = 58
    g = greedy(inst, data, H)
    rated = AcceptanceData(data.gains, data.costs, [0.1] * inst.n_machines)
    lp0 = acceptance_lp(inst, data, H)
    lp1 = acceptance_lp(inst, rated, H)
    assert lp1["objective"] < lp0["objective"]
    c = solve_acceptance_cpsat(inst, rated, H, 5.0, 1)
    assert c["solution"] is not None
    assert check_acceptance(inst, c["solution"].schedule, c["solution"].accepted, H) == []
    assert c["solution"].profit <= lp1["objective"] + 1e-6
