import uuid
from datetime import datetime, timedelta

import pytest

from goal_tracker.model import Goal, TimeState, new_goal, new_subtask
from tests.conftest import NOW

H = timedelta(hours=1)


def g(**kw):
    d = dict(
        id=uuid.uuid4().hex,
        name="x",
        progress=0,
        target=10,
        start=NOW - timedelta(days=1),
        end=NOW + timedelta(days=1),
        subtasks=[],
    )
    d.update(kw)
    return Goal(**d)


def test_progress_fraction_basic_and_clamped():
    assert g(progress=5).progress_fraction() == 0.5
    assert g(progress=15).progress_fraction() == 1.0
    assert g(progress=0, target=0).progress_fraction() == 1.0


def test_parent_is_mean_of_subtasks():
    p = g(progress=0)
    p.add_subtask(g(progress=10))
    p.add_subtask(g(progress=0))
    p.add_subtask(g(progress=0, target=0))
    assert p.progress_fraction() == pytest.approx(2 / 3)


def test_removing_last_subtask_restores_own_progress():
    p = g(progress=3)
    s = g()
    p.add_subtask(s)
    p.subtasks.remove(s)
    assert p.progress_fraction() == 0.3


def test_two_levels_only():
    c = g()
    c.add_subtask(g())
    with pytest.raises(ValueError):
        g().add_subtask(c)


def test_add_subtask_index():
    p = g()
    a, b = g(), g()
    p.add_subtask(a)
    p.add_subtask(b, 0)
    assert p.subtasks == [b, a]


def test_time_states(now):
    assert g(start=now + H, end=now + 2 * H).time_state(now) is TimeState.NOT_STARTED
    assert g().time_state(now) is TimeState.RUNNING
    assert g(start=now - 2 * H, end=now - H).time_state(now) is TimeState.ENDED
    assert g(start=now, end=now).time_state(now) is TimeState.INVALID
    assert g(start=now, end=now - H).time_fraction(now) == 0.0


def test_time_fraction_and_seconds(now):
    x = g(start=now - H, end=now + 3 * H)
    assert x.time_fraction(now) == 0.25
    assert x.seconds_left(now) == 3 * 3600
    assert g(start=now - 2 * H, end=now - H).seconds_left(now) == 0
    assert g(start=now - 2 * H, end=now - H).time_fraction(now) == 1.0
    f = g(start=now + H, end=now + 2 * H)
    assert f.time_fraction(now) == 0.0
    assert f.seconds_until_start(now) == 3600
    assert x.seconds_until_start(now) == 0


def test_schedule_delta(now):
    x = g(start=now - 5 * H, end=now + 5 * H, progress=7)  # 70% done, 50% elapsed
    assert x.schedule_delta(now) == pytest.approx(0.2 * 10 * 3600)
    assert g(start=now + H, end=now + 2 * H).schedule_delta(now) is None
    assert g(start=now, end=now).schedule_delta(now) is None


def test_new_goal_and_subtask_defaults(now):
    n = new_goal(now)
    assert n.start == now and n.end == datetime(2026, 12, 15, 23, 59, 59, tzinfo=now.tzinfo)
    s = new_subtask(n)
    assert (s.start, s.end) == (n.start, n.end) and s.id != n.id
