from datetime import datetime

from goal_tracker.dateparse import Edge, parse_when
from goal_tracker.timefmt import (
    format_copy,
    format_duration,
    format_duration_coarse,
    format_number,
    format_point,
    format_range,
    remaining_text,
)


def test_format_duration():
    assert format_duration(0) == "0s"
    assert format_duration(59) == "59s"
    assert format_duration(3600 + 61) == "1h 1min 1s"
    assert format_duration(400 * 86400) == "1y 1mo 5d"
    assert format_duration(-90) == "1min 30s"
    assert format_duration(0.9) == "0s"


def test_format_duration_coarse():
    assert format_duration_coarse(119) == "1min"
    assert format_duration_coarse(30) == "0s"
    assert format_duration_coarse(3661) == "1h 1min"


def test_format_number():
    assert format_number(10.0) == "10"
    assert format_number(2.5) == "2.5"
    assert format_number(1 / 3) == "0.33"


def test_remaining_text():
    assert remaining_text(4, 5) == "1 step left"
    assert remaining_text(1, 5) == "4 steps left"
    assert remaining_text(2.5, 5) == "2.5 steps left"
    assert remaining_text(5, 5) == "Goal reached"
    assert remaining_text(0, 0) == "Goal reached"


def test_format_range(now):
    def d(*a):
        return datetime(*a, tzinfo=now.tzinfo)

    same_day = format_range(d(2026, 12, 8, 9, 0), d(2026, 12, 8, 18, 0), now)
    assert same_day == "Tue 8 Dec 09:00 – 18:00"
    multi = format_range(d(2026, 12, 8, 0, 0), d(2026, 12, 11, 23, 59, 59), now)
    assert multi == "Tue 8 Dec – Fri 11 Dec"
    assert (
        format_range(d(2026, 12, 8, 9, 0), d(2027, 1, 5, 18, 0), now)
        == "Tue 8 Dec 2026 09:00 – Tue 5 Jan 2027 18:00"
    )
    past = format_range(d(2025, 12, 8, 0, 0), d(2025, 12, 9, 23, 59), now)
    assert past == "Mon 8 Dec 2025 – Tue 9 Dec 2025"


def test_format_point_hides_edge_times():
    now = datetime(2026, 12, 8, 10, 0)
    assert format_point(datetime(2026, 12, 11, 0, 0), now, Edge.START) == "Fri 11 Dec"
    assert format_point(datetime(2026, 12, 11, 23, 59), now, Edge.END) == "Fri 11 Dec"


def test_format_point_shows_other_times():
    now = datetime(2026, 12, 8, 10, 0)
    assert format_point(datetime(2026, 12, 11, 18, 0), now, Edge.END) == "Fri 11 Dec 18:00"
    assert format_point(datetime(2026, 12, 11, 23, 59), now, Edge.START) == "Fri 11 Dec 23:59"
    assert format_point(datetime(2026, 12, 11, 0, 0), now, Edge.END) == "Fri 11 Dec 00:00"


def test_format_point_year_only_when_different():
    now = datetime(2026, 12, 8, 10, 0)
    assert format_point(datetime(2027, 1, 1, 9, 30), now, Edge.START) == "Fri 1 Jan 2027 09:30"


def test_format_copy(now):
    def d(*a):
        return datetime(*a, tzinfo=now.tzinfo)

    assert format_copy(d(2026, 11, 8, 15, 49), Edge.END) == "08.11.2026 15:49"
    assert format_copy(d(2026, 11, 8, 23, 59, 59), Edge.END) == "08.11.2026"
    assert format_copy(d(2026, 11, 8, 0, 0), Edge.START) == "08.11.2026"
    assert format_copy(d(2026, 11, 8, 0, 0), Edge.END) == "08.11.2026 00:00"


def test_format_copy_round_trips(now):
    tz = now.tzinfo
    for dt, edge in [
        (datetime(2027, 1, 5, 23, 59, 59, tzinfo=tz), Edge.END),
        (datetime(2027, 1, 5, 18, 30, tzinfo=tz), Edge.END),
        (datetime(2027, 1, 5, 0, 0, tzinfo=tz), Edge.START),
    ]:
        assert parse_when(format_copy(dt, edge), now, edge) == dt
