from datetime import datetime

import gi
import pytest

gi.require_version("Gtk", "4.0")

from goal_tracker.dateparse import Edge, parse_when, presets  # noqa: E402
from goal_tracker.widgets.datetime_button import DateTimeButton  # noqa: E402
from tests.conftest import NOW  # noqa: E402

pytestmark = pytest.mark.gui


def make(edge=Edge.END, value=None):
    value = value or datetime(2026, 12, 20, 12, 30, tzinfo=NOW.tzinfo)
    button = DateTimeButton(edge, value, clock=lambda: NOW)
    fired = []
    button.connect("value-changed", lambda _b: fired.append(1))
    return button, fired


def test_entry_enter_applies_parsed_value():
    button, fired = make()
    button._entry.set_text("+3d")
    button._entry.emit("activate")
    assert button.value == parse_when("+3d", NOW, Edge.END)
    assert len(fired) == 1


def test_entry_garbage_does_not_change_value():
    button, fired = make()
    before = button.value
    button._entry.set_text("someday")
    button._entry.emit("activate")
    assert button.value == before
    assert button._preview.has_css_class("error")
    assert fired == []


def test_preset_click_applies():
    button, fired = make()
    label, expected = presets(NOW, Edge.END)[1]
    btn = button._presets_box.get_child_at_index(1).get_child()
    assert btn.get_label() == label
    btn.emit("clicked")
    assert button.value == expected
    assert len(fired) == 1


def test_calendar_keeps_time():
    button, fired = make()
    button._calendar.select_day(
        button._calendar.get_date().add_days(3 - button._calendar.get_date().get_day_of_month())
    )
    button._calendar.emit("day-selected")
    assert button.value.day == 3
    assert (button.value.hour, button.value.minute) == (12, 30)
    assert len(fired) >= 1


def test_spin_changes_apply_without_feedback():
    button, fired = make()
    button._hour.set_value(7)
    assert button.value.hour == 7
    assert len(fired) == 1
    button.set_value(datetime(2026, 12, 21, 9, 15, tzinfo=NOW.tzinfo))
    assert (button._hour.get_value_as_int(), button._minute.get_value_as_int()) == (9, 15)
    assert len(fired) == 1


def test_set_error_toggles_class():
    button, _ = make()
    button.set_error(True)
    assert button.has_css_class("error")
    button.set_error(False)
    assert not button.has_css_class("error")
