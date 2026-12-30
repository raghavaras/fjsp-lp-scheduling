"""Tests for the randomized scheduling methods (fjsp/randomized.py)."""

import random

import pytest

from fjsp.checker import check_schedule
from fjsp.decoder import best_dispatch
from fjsp.instance import generate_instance, load_brandimarte, parse_fjs
from fjsp.models import solve_time_indexed
from fjsp.randomized import (
    BasePolicy,
    PartialState,
    RemainingLoadLP,
    assignment_lp,
    assignment_stats,
    dependent_rounding,
    independent_rounding,
    lst_rounding,
    machine_prefix_end,
    random_delay_trial,
    rollout,
    valid_assignment,
    work_remaining,
)

TINY = """3 3
2 2 1 3 2 2 1 3 4
2 1 2 5 2 1 2 3 1
3 2 1 2 3 3 1 1 6 2 2 4 3 2
"""


@pytest.fixture
def tiny(tmp_path):
    p = tmp_path / "tiny.fjs"
    p.write_text(TINY)
    return parse_fjs(p)


def small_instances():
    return [generate_instance(n_jobs=3, n_machines=3, seed=s) for s in range(4)]


def test_rollout_never_worse_than_first_schedule(tiny):
    for inst in [tiny, load_brandimarte(6)] + small_instances():
        for seed in range(3):
            for prune in (True, False):
                r = rollout(inst, budget=150, seed=seed, prune=prune)
                assert r.incumbent_makespan <= r.first_makespan
                assert r.schedule.makespan == r.incumbent_makespan
                assert not check_schedule(inst, r.schedule)
                # the incumbent trace is non-increasing
                vals = [v for _, v in r.trace]
                assert all(b <= a for a, b in zip(vals, vals[1:]))


def test_rollout_tiny_budget_returns_first_schedule(tiny):
    r = rollout(tiny, budget=1, seed=0)
    assert r.schedule.makespan == r.first_makespan
    assert r.base_policy_calls == 1


def _nondelay_completions(inst, st):
    """All non-delay completions of a partial state (tiny instances only)."""
    if st.done:
        yield st.makespan
        return
    for j in st.ready_jobs():
        for m in inst.jobs[j][st.next_op[j]].machines:
            nxt = st.copy()
            nxt.apply(j, m)
            yield from _nondelay_completions(inst, nxt)


def test_pruning_bound_below_optimal_completion(tiny):
    rng = random.Random(0)
    for inst in [tiny] + small_instances()[:3]:
        lp = RemainingLoadLP(inst)
        policy = BasePolicy()
        mwkr = work_remaining(inst)
        for trial in range(6):
            st = PartialState(inst)
            # random non-delay prefix
            for _ in range(rng.randint(0, inst.n_ops - 1)):
                j = rng.choice(st.ready_jobs())
                m = rng.choice(sorted(inst.jobs[j][st.next_op[j]].machines))
                st.apply(j, m)
            lb = lp.bound_state(st)
            best = min(_nondelay_completions(inst, st))
            assert lb <= best + 1e-6, (inst.name, lb, best)
            assert lp.trivial_bound_state(st) <= lb + 1e-6


def test_pruning_bound_at_root_below_optimum(tiny):
    for inst in [tiny, generate_instance(n_jobs=3, n_machines=2, seed=5)]:
        lp = RemainingLoadLP(inst)
        lb = lp.bound_state(PartialState(inst))
        horizon = best_dispatch(inst).makespan
        res = solve_time_indexed(inst, horizon, "makespan", relax=False, time_limit=30)
        assert res.schedule is not None
        assert lb <= res.schedule.makespan + 1e-6


def test_machine_prefix_end():
    from fjsp.schedule import ScheduledOperation

    assert machine_prefix_end([]) == 0
    assert machine_prefix_end([ScheduledOperation(0, 0, 0, 2, 4)]) == 0
    assert machine_prefix_end([ScheduledOperation(0, 0, 0, 0, 3), ScheduledOperation(1, 0, 0, 3, 5)]) == 5


@pytest.mark.parametrize("k", [1, 6])
def test_rounding_returns_valid_assignment(k):
    inst = load_brandimarte(k)
    for T in (None, None):
        pass
    sols = [assignment_lp(inst), assignment_lp(inst, best_dispatch(inst).makespan)]
    rng = random.Random(1)
    for sol in sols:
        x = sol["x"]
        assert x is not None
        for jk, d in x.items():
            assert abs(sum(d.values()) - 1) < 1e-6
        for _ in range(20):
            a = independent_rounding(inst, x, rng)
            assert valid_assignment(inst, a)
            a, _ = dependent_rounding(inst, x, rng)
            assert valid_assignment(inst, a)
        a, info = lst_rounding(inst, x, rng)
        assert valid_assignment(inst, a)


def test_lst_matching_on_load_only_lp():
    inst = load_brandimarte(6)
    sol = assignment_lp(inst, 48, job_length_limits=False)
    a, info = lst_rounding(inst, sol["x"])
    assert valid_assignment(inst, a)
    assert info["matching_found"]
    st = assignment_stats(inst, a)
    p_max = max(max(op.machines.values()) for _, _, op in inst.operations())
    assert st["Pi"] <= 48 + p_max


def test_randomized_schedules_feasible():
    inst = load_brandimarte(6)
    x = assignment_lp(inst, 48)["x"]
    rng = random.Random(3)
    for v in ("independent", "dependent"):
        for seed in range(10):
            a = independent_rounding(inst, x, rng) if v == "independent" else dependent_rounding(inst, x, rng)[0]
            for c in (0.5, 1.0, 2.0):
                tr = random_delay_trial(inst, a, c, rng)
                assert tr["flat_feasible"] and tr["shifted_feasible"]
                assert tr["shifted_makespan"] <= tr["flat_makespan"]
                assert tr["congestion"] >= 1
