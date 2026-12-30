"""Tests for the FJSP LP-relaxation scheduling package."""

import math

import pytest

from fjsp.bounds import lb_headtail, lb_load, trivial_lower_bound
from fjsp.checker import check_schedule
from fjsp.cpsat import solve_cpsat
from fjsp.decoder import DISPATCH_RULES, best_dispatch, dispatch
from fjsp.heuristics import lp_lns, lp_rounding, relax_and_fix, solve_lp
from fjsp.instance import generate_instance, load_brandimarte, parse_fjs
from fjsp.models import solve_disjunctive, solve_time_indexed
from fjsp.schedule import Schedule, ScheduledOperation

TINY = """3 3
2 2 1 3 2 2 1 3 4
2 1 2 5 2 1 2 3 1
3 2 1 2 3 3 1 1 6 2 2 4 3 2
"""


def write(tmp_path, text, name="tiny.fjs"):
    p = tmp_path / name
    p.write_text(text)
    return p


def test_parse_small_instance(tmp_path):
    inst = parse_fjs(write(tmp_path, TINY))
    assert inst.n_jobs == 3
    assert inst.n_machines == 3
    assert inst.n_ops == 7
    assert [len(j) for j in inst.jobs] == [2, 2, 3]
    # machines are stored 0-based
    assert inst.jobs[0][0].machines == {0: 3, 1: 2}
    assert inst.jobs[1][1].machines == {0: 2, 2: 1}
    assert inst.jobs[2][2].machines == {1: 4, 2: 2}


def test_parse_optional_flexibility_and_zero_based(tmp_path):
    text = "2 2 1.5\n2 1 1 3 2 1 2 2 2\n1 2 1 2 2 1\n"
    inst = parse_fjs(write(tmp_path, text))
    assert inst.n_jobs == 2 and inst.n_ops == 3
    zero = "2 2\n2 1 0 3 2 0 1 1 1\n1 2 0 1 1 1\n"
    inst0 = parse_fjs(write(tmp_path, zero, "zero.fjs"))
    assert inst0.jobs[0][0].machines == {0: 3}
    assert inst0.jobs[0][1].machines == {0: 1, 1: 1}


def test_brandimarte_files_parse():
    expected_jobs = {1: 10, 2: 10, 3: 15, 4: 15, 5: 15, 6: 10, 7: 20, 8: 20, 9: 20, 10: 20}
    for k, nj in expected_jobs.items():
        inst = load_brandimarte(k)
        assert inst.n_jobs == nj
        assert inst.n_ops > 0
        assert len(inst.due_dates) == nj


def test_generated_due_dates_twk():
    inst = load_brandimarte(1)
    for j in range(inst.n_jobs):
        assert inst.due_dates[j] == math.ceil(1.5 * inst.total_min_work(j))


def _mk01_dispatch():
    inst = load_brandimarte(1)
    return inst, dispatch(inst, "mwkr")


def test_checker_accepts_feasible_schedule():
    inst, s = _mk01_dispatch()
    assert check_schedule(inst, s) == []


def test_checker_detects_overlap_precedence_and_missing():
    inst, s = _mk01_dispatch()
    ops = list(s.operations)
    # machine overlap: move an operation on top of another on the same machine
    m_ops = s.on_machine(ops[0].machine)
    target = ops[0].machine
    for m in range(inst.n_machines):
        if len(s.on_machine(m)) >= 2:
            target = m
            break
    a, b = s.on_machine(target)[:2]
    moved = [
        ScheduledOperation(o.job, o.index, o.machine, a.start, a.start + o.duration) if o is b else o
        for o in ops
    ]
    assert any("overlap" in e for e in check_schedule(inst, Schedule(moved)))
    # missing operation
    assert any("not scheduled" in e for e in check_schedule(inst, Schedule(ops[1:])))
    # ineligible machine
    o = ops[0]
    bad_machine = next(m for m in range(inst.n_machines) if m not in inst.op(o.job, o.index).machines)
    bad = [ScheduledOperation(o.job, o.index, bad_machine, o.start, o.start + o.duration)] + ops[1:]
    assert any("ineligible" in e for e in check_schedule(inst, Schedule(bad)))
    # precedence: put the second operation of a job before its first
    by = s.by_key()
    first, second = by[(0, 0)], by[(0, 1)]
    swapped = []
    for op in ops:
        if op is second:
            swapped.append(ScheduledOperation(op.job, op.index, op.machine, 0, op.duration))
        else:
            swapped.append(op)
    errs = check_schedule(inst, Schedule(swapped))
    assert errs  # either precedence or overlap, but not feasible
    assert first.end > 0


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_every_method_feasible_on_tiny_instance(seed):
    inst = generate_instance(n_jobs=3, n_machines=3, ops_per_job=(2, 3), seed=seed)
    schedules = [dispatch(inst, r) for r in DISPATCH_RULES]
    bd = best_dispatch(inst)
    H = bd.makespan
    model, lp = solve_lp(inst, H, time_limit=30)
    assert lp.bound is not None
    rounded, _ = lp_rounding(inst, model, lp.extra["x"])
    schedules.append(rounded)
    rf, info = relax_and_fix(inst, H, n_windows=3, time_limit=20, model=model, fallback=bd)
    assert rf is not None
    schedules.append(rf)
    lns, _ = lp_lns(inst, rounded, H, time_limit=2, sub_time_limit=1, lp_x=lp.extra["x"], model=model)
    schedules.append(lns)
    milp = solve_time_indexed(inst, H, time_limit=30, mip_start=bd)
    schedules.append(milp.schedule)
    disj = solve_disjunctive(inst, H, time_limit=30)
    schedules.append(disj.schedule)
    cp = solve_cpsat(inst, time_limit=10, workers=2)
    schedules.append(cp["schedule"])
    warm = solve_cpsat(inst, time_limit=10, workers=2, hint=rounded)
    schedules.append(warm["schedule"])
    for s in schedules:
        assert s is not None
        assert check_schedule(inst, s) == [], s.method
    # heuristics cannot beat the optimum
    for s in schedules:
        assert s.makespan >= milp.objective - 1e-6


def test_relax_and_fix_falls_back_when_time_runs_out():
    inst = load_brandimarte(1)
    bd = best_dispatch(inst)
    s, info = relax_and_fix(inst, bd.makespan, n_windows=4, time_limit=0.0, fallback=bd)
    assert info["fallback_used"]
    assert s.makespan == bd.makespan
    assert check_schedule(inst, s) == []


@pytest.mark.parametrize("seed", list(range(8)))
def test_disjunctive_milp_equals_time_indexed_milp(seed):
    inst = generate_instance(n_jobs=3, n_machines=3, ops_per_job=(2, 3), seed=seed)
    H = best_dispatch(inst).makespan
    ti = solve_time_indexed(inst, H, time_limit=30)
    dj = solve_disjunctive(inst, H, time_limit=30)
    assert ti.status == "Optimal" and dj.status == "Optimal"
    assert ti.objective == dj.objective
    assert check_schedule(inst, ti.schedule) == []
    assert check_schedule(inst, dj.schedule) == []
    cp = solve_cpsat(inst, time_limit=10, workers=2)
    assert cp["status"] == "OPTIMAL"
    assert cp["makespan"] == ti.objective


@pytest.mark.parametrize("seed", list(range(8)))
def test_lb_headtail_is_valid(seed):
    inst = generate_instance(n_jobs=3, n_machines=3, ops_per_job=(2, 4), seed=seed)
    H = best_dispatch(inst).makespan
    opt = solve_time_indexed(inst, H, time_limit=30).objective
    b, _ = lb_headtail(inst, H)
    load, _ = lb_load(inst, H)
    assert b <= opt
    assert load <= b  # head/tail filtering can only tighten the load bound
    assert trivial_lower_bound(inst) <= load
    lp = solve_time_indexed(inst, H, relax=True, time_limit=30)
    assert lp.bound <= opt + 1e-6


def test_cpsat_hint_matches_optimum_and_is_feasible():
    inst = generate_instance(n_jobs=4, n_machines=3, ops_per_job=(2, 3), seed=5)
    bd = best_dispatch(inst)
    plain = solve_cpsat(inst, time_limit=10, workers=2)
    warm = solve_cpsat(inst, time_limit=10, workers=2, hint=bd)
    assert plain["status"] == "OPTIMAL" and warm["status"] == "OPTIMAL"
    assert plain["makespan"] == warm["makespan"]
    assert warm["hinted"]
    assert check_schedule(inst, warm["schedule"]) == []
    assert warm["makespan"] <= bd.makespan
