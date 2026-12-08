from datetime import datetime

import pytest

from goal_tracker.dateparse import Edge, add_months, parse_when, presets
from tests.conftest import NOW


def D(*a):
    return datetime(*a, tzinfo=NOW.tzinfo)


END = Edge.END
START = Edge.START


@pytest.mark.parametrize("text,edge,expected", [
    ("today", END, D(2026,12,8,23,59,59)),
    ("tmr 18:00", END, D(2026,12,9,18,0)),
    ("fri", END, D(2026,12,11,23,59,59)),
    ("tue", END, D(2026,12,8,23,59,59)),
    ("next tue", END, D(2026,12,15,23,59,59)),
    ("next fri", END, D(2026,12,18,23,59,59)),
    ("+3d", END, D(2026,12,11,23,59,59)),
    ("+2w", START, D(2026,12,22,0,0)),
    ("+5h", END, D(2026,12,8,15,0)),
    ("in 2 weeks", END, D(2026,12,22,23,59,59)),
    ("in 3 hours", START, D(2026,12,8,13,0)),
    ("+1m", END, D(2027,1,8,23,59,59)),
    ("+1y", START, D(2027,12,8,0,0)),
    ("31.12", END, D(2026,12,31,23,59,59)),
    ("1.03", END, D(2027,3,1,23,59,59)),
    ("05.01", END, D(2027,1,5,23,59,59)),
    ("8.12.2027", START, D(2027,12,8,0,0)),
    ("2027-06-01 9am", START, D(2027,6,1,9,0)),
    ("  TMR 18  ", END, D(2026,12,9,18,0)),
    ("tomorrow 6:30pm", END, D(2026,12,9,18,30)),
    ("9:30", END, D(2026,12,9,9,30)),
    ("9:30", START, D(2026,12,8,9,30)),
    ("6pm", END, D(2026,12,8,18,0)),
    ("12am", START, D(2026,12,8,0,0)),
])
def test_parse_when(text, edge, expected, now):
    assert parse_when(text, now, edge) == expected
    assert parse_when(text, now, edge).tzinfo is now.tzinfo


@pytest.mark.parametrize("bad", ["", "  ", "31.02", "25:00", "+d", "someday", "32.1.2027",
                                 "9", "+5h 18:00", "tmr 25", "13pm", "tmr xyz"])
def test_parse_when_rejects(bad, now):
    assert parse_when(bad, now, END) is None


@pytest.mark.parametrize("bad", [
    "+99999999d", "+9999999999h", "+9999y", "in 99999999 days", "+" + "9" * 5000 + "d",
    "+999999w", "+999999m",
])
def test_parse_when_huge_numbers_return_none(bad, now):
    assert parse_when(bad, now, END) is None


def test_add_months_clamps():
    assert add_months(D(2027,1,31,12,0), 1) == D(2027,2,28,12,0)
    assert add_months(D(2028,1,31,12,0), 1) == D(2028,2,29,12,0)
    assert add_months(D(2026,11,15,1,0), 3) == D(2027,2,15,1,0)


def test_end_presets(now):
    p = dict(presets(now, END))
    assert p["End of week"] == D(2026,12,13,23,59,59)
    assert p["End of month"] == D(2026,12,31,23,59,59)
    assert p["In 1 week"] == D(2026,12,15,23,59,59)
    assert p["In 1 month"] == D(2027,1,8,23,59,59)
    assert p["End of year"] == D(2026,12,31,23,59,59)
    assert list(p) == [
        "Today", "Tomorrow", "End of week", "End of month",
        "In 1 week", "In 1 month", "In 3 months", "End of year",
    ]


def test_start_presets(now):
    assert presets(now, START) == [
        ("Now", now),
        ("Today", D(2026,12,8,0,0)),
        ("Tomorrow", D(2026,12,9,0,0)),
        ("Next Monday", D(2026,12,14,0,0)),
    ]
