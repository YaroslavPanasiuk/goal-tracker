import time
from datetime import datetime, timedelta

import gi
import pytest

gi.require_version("Gtk", "4.0")

from goal_tracker.dateparse import Edge, parse_when, presets  # noqa: E402
from goal_tracker.model import Goal, new_subtask  # noqa: E402
from goal_tracker.widgets.datetime_button import DateTimeButton  # noqa: E402
from goal_tracker.widgets.goal_card import GoalCard  # noqa: E402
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


def test_copy_button_sets_clipboard():
    from gi.repository import GLib

    button, _ = make(Edge.END, datetime(2026, 11, 8, 23, 59, 59, tzinfo=NOW.tzinfo))
    button._copy_btn.emit("clicked")
    result = []
    clipboard = button.get_clipboard()
    clipboard.read_text_async(None, lambda cb, res: result.append(cb.read_text_finish(res)))
    ctx = GLib.MainContext.default()
    deadline = time.monotonic() + 2
    while not result and time.monotonic() < deadline:
        ctx.iteration(False)
    assert result == ["08.11.2026"]


def test_set_error_toggles_class():
    button, _ = make()
    button.set_error(True)
    assert button.has_css_class("error")
    button.set_error(False)
    assert not button.has_css_class("error")


# -- GoalCard ---------------------------------------------------------------


def make_goal(**kw):
    base = dict(
        id="g1",
        name="Goal",
        progress=0,
        target=10,
        start=NOW - timedelta(days=1),
        end=NOW + timedelta(days=1),
    )
    base.update(kw)
    return Goal(**base)


def make_card(goal=None, is_subtask=False):
    goal = goal or make_goal()
    card = GoalCard(goal, is_subtask=is_subtask, clock=lambda: NOW)
    fired = []
    card.connect("edited", lambda _c: fired.append(1))
    card.refresh(NOW)
    return card, fired


def test_spin_writes_model_and_emits_edited():
    card, fired = make_card()
    card._progress_spin.set_value(4)
    assert card.goal.progress == 4
    assert len(fired) == 1
    card.refresh(NOW)
    assert card._progress_bar.get_fraction() == pytest.approx(0.4)


def test_parent_shows_average_and_hides_spins():
    card, _ = make_card()
    for pct in (10, 0):
        sub = new_subtask(card.goal)
        sub.progress = pct
        card.goal.add_subtask(sub)
    card._rebuild_subtasks()
    card.refresh(NOW)
    assert card._progress_bar.get_fraction() == pytest.approx(0.5)
    assert not card._progress_spin.get_visible()
    assert not card._target_spin.get_visible()
    assert card._average_label.get_text() == "Average of 2 subtasks"
    assert len(card._subtask_cards) == 2


def test_deleting_last_subtask_reshows_spins():
    card, _ = make_card()
    card._add_subtask()
    assert not card._progress_spin.get_visible()
    deleted = []
    card.connect("subtask-deleted", lambda _c, child, idx: deleted.append(idx))
    card._subtask_cards[0].emit("delete-requested")
    assert deleted == [0]
    assert card.goal.subtasks == []
    assert card._progress_spin.get_visible()
    assert not card._average_label.get_visible()


def test_subtask_card_has_no_add_subtask_action():
    parent, _ = make_card()
    assert parent._actions.lookup_action("add-subtask") is not None
    sub, _ = make_card(make_goal(id="s"), is_subtask=True)
    assert sub._actions.lookup_action("add-subtask") is None


def test_invalid_range_shows_error():
    card, _ = make_card(make_goal(end=NOW - timedelta(days=1), start=NOW - timedelta(days=1)))
    assert card._time_label.get_text() == "End is before start"
    assert card._time_label.has_css_class("error")
    assert card._start_btn.has_css_class("error")
    assert card._time_bar.get_fraction() == 0


def test_not_started_label():
    card, _ = make_card(make_goal(start=NOW + timedelta(hours=1), end=NOW + timedelta(days=1)))
    assert card._time_label.get_text().startswith("Starts in")
    assert not card._time_label.has_css_class("error")


def test_large_fractional_target():
    card, _ = make_card()
    card._target_spin.set_value(250000.5)
    assert card.goal.target == 250000.5


def test_name_entry_sets_model_and_move_delete_signals():
    card, fired = make_card()
    card._name.set_text("Renamed")
    assert card.goal.name == "Renamed"
    assert fired
    moves = []
    card.connect("move-requested", lambda _c, d: moves.append(d))
    card._actions.lookup_action("move-up").activate(None)
    card._actions.lookup_action("move-down").activate(None)
    assert moves == [-1, 1]


def test_subtask_move_reorders_in_parent():
    card, _ = make_card()
    card._add_subtask()
    card._add_subtask()
    first = card.goal.subtasks[0]
    card._subtask_cards[0].emit("move-requested", 1)
    assert card.goal.subtasks[1] is first
    assert [c.goal for c in card._subtask_cards] == card.goal.subtasks


def test_end_spin_edit_keeps_end_of_minute_seconds():
    button, _ = make(value=datetime(2026, 12, 20, 23, 59, 59, tzinfo=NOW.tzinfo))
    button._hour.set_value(22)
    assert (button.value.hour, button.value.minute, button.value.second) == (22, 59, 59)
    button._minute.set_value(30)
    assert (button.value.minute, button.value.second) == (30, 0)


def test_start_spin_edit_uses_zero_seconds():
    button, _ = make(Edge.START, datetime(2026, 12, 20, 0, 0, tzinfo=NOW.tzinfo))
    button._minute.set_value(59)
    assert button.value.second == 0


@pytest.fixture
def comma_locale():
    import locale

    old = locale.setlocale(locale.LC_NUMERIC)
    try:
        locale.setlocale(locale.LC_NUMERIC, "uk_UA.UTF-8")
    except locale.Error:
        pytest.skip("uk_UA.UTF-8 locale not available")
    yield
    locale.setlocale(locale.LC_NUMERIC, old)


def _type(spin, text):
    from gi.repository import Gdk, Gtk

    spin.set_text("")
    spin.get_delegate().set_position(0)
    keys = [c for c in spin.observe_controllers() if isinstance(c, Gtk.EventControllerKey)]
    for ch in text:
        if ch in ".,":
            assert keys[0].emit("key-pressed", Gdk.KEY_period, 0, 0)
        else:
            d = spin.get_delegate()
            d.set_position(d.insert_text(ch, d.get_position()))  # like real typing


def test_fractional_values_survive_comma_locale(comma_locale):
    card, fired = make_card(make_goal(progress=2.5, target=10.25))
    assert card._progress_spin.get_text() == "2,5"
    assert card._target_spin.get_text() == "10,25"
    card._progress_spin.update()
    assert card.goal.progress == 2.5
    assert fired == []


def test_typing_dot_or_comma_gives_same_value_in_comma_locale(comma_locale):
    card, _ = make_card()
    for text in ("2.5", "2,5"):
        _type(card._progress_spin, text)
        card._progress_spin.update()
        assert card.goal.progress == 2.5, text
        assert card._progress_spin.get_text() == "2,5"


def test_fractional_values_in_c_locale():
    import locale

    old = locale.setlocale(locale.LC_NUMERIC)
    locale.setlocale(locale.LC_NUMERIC, "C")
    try:
        _check_c_locale()
    finally:
        locale.setlocale(locale.LC_NUMERIC, old)


def _check_c_locale():
    card, _ = make_card(make_goal(progress=2.5))
    assert card._progress_spin.get_text() == "2.5"
    _type(card._progress_spin, "3,5")
    card._progress_spin.update()
    assert card.goal.progress == 3.5


def test_separator_key_advances_cursor_so_next_digit_follows(comma_locale):
    from gi.repository import Gdk, Gtk

    card, _ = make_card()
    spin = card._progress_spin
    keys = [c for c in spin.observe_controllers() if isinstance(c, Gtk.EventControllerKey)][0]
    for key in (Gdk.KEY_period, Gdk.KEY_comma):
        spin.set_text("")
        d = spin.get_delegate()
        d.set_position(d.insert_text("2", 0))
        assert keys.emit("key-pressed", key, 0, 0)
        assert d.get_position() == 2
        d.set_position(d.insert_text("5", d.get_position()))
        assert spin.get_text() == "2,5"
        spin.update()
        assert card.goal.progress == 2.5


def test_separator_key_replaces_selection(comma_locale):
    from gi.repository import Gdk, Gtk

    card, _ = make_card()
    spin = card._progress_spin
    keys = [c for c in spin.observe_controllers() if isinstance(c, Gtk.EventControllerKey)][0]
    spin.set_text("12")
    spin.get_delegate().select_region(0, 2)
    assert keys.emit("key-pressed", Gdk.KEY_period, 0, 0)
    assert spin.get_text() == ","
