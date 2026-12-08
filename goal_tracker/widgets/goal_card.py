"""GoalCard: the widget for one goal or subtask."""

import locale
import logging
from collections.abc import Callable
from datetime import datetime

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gio, GLib, GObject, Gtk  # noqa: E402

from goal_tracker.dateparse import Edge  # noqa: E402
from goal_tracker.model import Goal, TimeState, new_subtask  # noqa: E402
from goal_tracker.timefmt import (  # noqa: E402
    format_duration,
    format_duration_coarse,
    format_number,
    remaining_text,
)
from goal_tracker.widgets.datetime_button import DateTimeButton  # noqa: E402

log = logging.getLogger(__name__)

# Expander state per goal id; lives for the process only.
_EXPANDED: dict[str, bool] = {}


def _now() -> datetime:
    return datetime.now().astimezone()


def _meta_label(text: str = "", xalign: float = 0) -> Gtk.Label:
    label = Gtk.Label(label=text, xalign=xalign)
    label.add_css_class("meta-label")
    return label


_DECIMAL_KEYS = (Gdk.KEY_period, Gdk.KEY_comma, Gdk.KEY_KP_Decimal, Gdk.KEY_KP_Separator)


def _decimal_point() -> str:
    return locale.localeconv()["decimal_point"] or "."


def _spin_text(value: float) -> str:
    """Spin text in the locale's own notation, which a numeric spin can parse back."""
    return format_number(value).replace(".", _decimal_point())


def _on_spin_key(_controller, keyval, _keycode, _state, spin: Gtk.SpinButton) -> bool:
    # A numeric spin only accepts the locale separator; let '.' and ',' both type it.
    if keyval not in _DECIMAL_KEYS:
        return False
    text = spin.get_delegate()
    text.delete_selection()
    pos = text.insert_text(_decimal_point(), text.get_position())
    text.set_position(pos)
    return True


def _spin() -> Gtk.SpinButton:
    adjustment = Gtk.Adjustment(value=0, lower=0, upper=1e12, step_increment=1, page_increment=10)
    spin = Gtk.SpinButton(adjustment=adjustment, digits=2)
    spin.set_numeric(True)
    spin.connect("output", lambda s: s.set_text(_spin_text(s.get_value())) or True)
    keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
    keys.connect("key-pressed", _on_spin_key, spin)
    spin.add_controller(keys)
    return spin


class GoalCard(Gtk.Box):
    __gtype_name__ = "GoalTrackerGoalCard"
    __gsignals__ = {
        "edited": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "delete-requested": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "move-requested": (GObject.SignalFlags.RUN_FIRST, None, (int,)),
        "subtask-deleted": (GObject.SignalFlags.RUN_FIRST, None, (GObject.TYPE_PYOBJECT, int)),
    }

    def __init__(
        self,
        goal: Goal,
        is_subtask: bool = False,
        clock: Callable[[], datetime] = _now,
    ):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.goal = goal
        self._is_subtask = is_subtask
        self._clock = clock
        self._syncing = False
        self._subtask_cards: list[GoalCard] = []
        self.add_css_class("subtask-card" if is_subtask else "goal-card")

        self._build_header()
        self._build_progress_row()
        self._build_bars()
        self._build_dates()
        if not is_subtask:
            self._build_subtasks()
        self._sync_spins()

    # -- construction -----------------------------------------------------
    def _build_header(self) -> None:
        header = Gtk.Box(spacing=6)
        self._name = Gtk.Entry(text=self.goal.name, hexpand=True)
        self._name.add_css_class("goal-title")
        self._name.connect("changed", self._on_name_changed)
        header.append(self._name)

        self._actions = Gio.SimpleActionGroup()
        names = ["move-up", "move-down", "delete"]
        if not self._is_subtask:
            names.insert(0, "add-subtask")
        handlers = {
            "add-subtask": lambda *_: self._add_subtask(),
            "move-up": lambda *_: self.emit("move-requested", -1),
            "move-down": lambda *_: self.emit("move-requested", 1),
            "delete": lambda *_: self.emit("delete-requested"),
        }
        for name in names:
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", handlers[name])
            self._actions.add_action(action)
        self.insert_action_group("card", self._actions)

        menu = Gio.Menu()
        if not self._is_subtask:
            menu.append("Add subtask", "card.add-subtask")
        menu.append("Move up", "card.move-up")
        menu.append("Move down", "card.move-down")
        menu.append("Delete", "card.delete")
        menu_btn = Gtk.MenuButton(
            icon_name="open-menu-symbolic", menu_model=menu, tooltip_text="More actions"
        )
        menu_btn.set_has_frame(False)
        header.append(menu_btn)

        delete_btn = Gtk.Button(
            icon_name="user-trash-symbolic",
            tooltip_text="Delete subtask" if self._is_subtask else "Delete goal",
        )
        delete_btn.add_css_class("delete-button")
        delete_btn.connect("clicked", lambda _b: self.emit("delete-requested"))
        header.append(delete_btn)
        self.append(header)

    def _build_progress_row(self) -> None:
        row = Gtk.Box(spacing=6)
        self._progress_spin = _spin()
        self._target_spin = _spin()
        self._progress_spin.connect("value-changed", self._on_spin_changed)
        self._target_spin.connect("value-changed", self._on_spin_changed)
        self._spin_widgets = [
            _meta_label("Progress"),
            self._progress_spin,
            _meta_label("of"),
            self._target_spin,
        ]
        for widget in self._spin_widgets:
            row.append(widget)
        self._average_label = _meta_label()
        row.append(self._average_label)
        self.append(row)

    def _build_bars(self) -> None:
        self._progress_bar = Gtk.ProgressBar()
        self._progress_bar.add_css_class("bar-progress")
        self._time_bar = Gtk.ProgressBar()
        self._time_bar.add_css_class("bar-time")
        bars = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        bars.append(self._progress_bar)
        bars.append(self._time_bar)
        self.append(bars)

        row = Gtk.Box(spacing=12)
        self._percent_label = _meta_label()
        self._remaining_label = _meta_label()
        self._time_label = _meta_label()
        self._schedule_label = _meta_label()
        for label in (
            self._percent_label,
            self._remaining_label,
            self._time_label,
            self._schedule_label,
        ):
            row.append(label)
        self.append(row)

    def _build_dates(self) -> None:
        row = Gtk.Box(spacing=6)
        clock = self._clock
        self._start_btn = DateTimeButton(Edge.START, self.goal.start, clock=clock)
        self._end_btn = DateTimeButton(Edge.END, self.goal.end, clock=clock)
        self._start_btn.connect("value-changed", self._on_start_changed)
        self._end_btn.connect("value-changed", self._on_end_changed)
        row.append(_meta_label("Start"))
        row.append(self._start_btn)
        row.append(_meta_label("End"))
        row.append(self._end_btn)
        self.append(row)

    def _build_subtasks(self) -> None:
        self._subtasks_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self._subtasks_box.add_css_class("subtasks")
        self._expander = Gtk.Expander()
        self._expander.set_child(self._subtasks_box)
        self._expander.set_expanded(_EXPANDED.get(self.goal.id, True))
        self._expander.connect("notify::expanded", self._on_expanded)
        self.append(self._expander)
        self._rebuild_subtasks()

    # -- subtasks ---------------------------------------------------------
    def _make_child(self, sub: Goal) -> "GoalCard":
        child = GoalCard(sub, is_subtask=True, clock=self._clock)
        child.connect("edited", self._on_child_edited)
        child.connect("delete-requested", self._on_child_delete)
        child.connect("move-requested", self._on_child_move)
        return child

    def _rebuild_subtasks(self) -> None:
        while (child := self._subtasks_box.get_first_child()) is not None:
            self._subtasks_box.remove(child)
        self._subtask_cards = []
        for sub in self.goal.subtasks:
            card = self._make_child(sub)
            self._subtask_cards.append(card)
            self._subtasks_box.append(card)
        self._update_subtask_state()

    def _update_subtask_state(self) -> None:
        count = len(self.goal.subtasks)
        self._expander.set_label(f"Subtasks ({count})")
        self._expander.set_visible(count > 0)
        self._sync_spins()
        self.refresh(self._clock())

    def _add_subtask(self) -> None:
        sub = new_subtask(self.goal)
        self.goal.add_subtask(sub)
        card = self._make_child(sub)
        self._subtask_cards.append(card)
        self._subtasks_box.append(card)
        self._expander.set_expanded(True)
        self._update_subtask_state()
        self.emit("edited")
        GLib.idle_add(self._focus_name, card)

    @staticmethod
    def _focus_name(card: "GoalCard") -> bool:
        card._name.grab_focus()
        card._name.select_region(0, -1)
        return GLib.SOURCE_REMOVE

    def restore_subtask(self, sub: Goal, index: int) -> None:
        """Re-insert a deleted subtask (for undo)."""
        self.goal.add_subtask(sub, index)
        self._rebuild_subtasks()
        self.emit("edited")

    def _on_child_edited(self, _child) -> None:
        self.refresh(self._clock())
        self.emit("edited")

    def _on_child_delete(self, child: "GoalCard") -> None:
        index = self._subtask_cards.index(child)
        self.goal.subtasks.pop(index)
        self._subtask_cards.pop(index)
        self._subtasks_box.remove(child)
        self._update_subtask_state()
        self.emit("subtask-deleted", child, index)
        self.emit("edited")

    def _on_child_move(self, child: "GoalCard", direction: int) -> None:
        index = self._subtask_cards.index(child)
        new = index + direction
        if not 0 <= new < len(self._subtask_cards):
            return
        for items in (self.goal.subtasks, self._subtask_cards):
            items[index], items[new] = items[new], items[index]
        previous = None
        for card in self._subtask_cards:
            self._subtasks_box.reorder_child_after(card, previous)
            previous = card
        self.emit("edited")

    def _on_expanded(self, expander, _pspec) -> None:
        _EXPANDED[self.goal.id] = expander.get_expanded()

    # -- model -> UI ------------------------------------------------------
    def _sync_spins(self) -> None:
        has_subtasks = self.goal.has_subtasks()
        self._syncing = True
        try:
            self._progress_spin.set_value(self.goal.progress)
            self._target_spin.set_value(self.goal.target)
        finally:
            self._syncing = False
        for widget in self._spin_widgets:
            widget.set_visible(not has_subtasks)
        self._average_label.set_visible(has_subtasks)
        if has_subtasks:
            self._average_label.set_text(f"Average of {len(self.goal.subtasks)} subtasks")

    def refresh(self, now: datetime) -> None:
        try:
            self._refresh(now)
        except Exception:  # runs from a GLib timer; must not raise
            log.exception("GoalCard.refresh failed")

    def _refresh(self, now: datetime) -> None:
        goal = self.goal
        fraction = goal.progress_fraction()
        self._progress_bar.set_fraction(fraction)
        self._percent_label.set_text(f"{fraction * 100:.0f}%")
        self._remaining_label.set_visible(not goal.has_subtasks())
        self._remaining_label.set_text(remaining_text(goal.progress, goal.target))

        state = goal.time_state(now)
        self._time_bar.set_fraction(goal.time_fraction(now))
        invalid = state is TimeState.INVALID
        if invalid:
            text = "End is before start"
        elif state is TimeState.NOT_STARTED:
            text = f"Starts in {format_duration(goal.seconds_until_start(now))}"
        elif state is TimeState.RUNNING:
            text = f"Time left: {format_duration(goal.seconds_left(now))}"
        else:
            text = "Ended"
        self._time_label.set_text(text)
        if invalid:
            self._time_label.add_css_class("error")
        else:
            self._time_label.remove_css_class("error")

        delta = goal.schedule_delta(now)
        coarse = None if delta is None else format_duration_coarse(delta)
        if coarse is None or coarse == "0s":
            self._schedule_label.set_visible(False)
        else:
            word = "Ahead by" if delta > 0 else "Behind by"
            self._schedule_label.set_text(f"{word} {coarse}")
            self._schedule_label.set_visible(True)

        for button, value in ((self._start_btn, goal.start), (self._end_btn, goal.end)):
            button.set_error(invalid)
            if not button.get_popover().get_visible():
                button.set_value(value)

        for card in self._subtask_cards:
            card.refresh(now)

    # -- UI -> model ------------------------------------------------------
    def _changed(self) -> None:
        self.refresh(self._clock())
        self.emit("edited")

    def _on_name_changed(self, entry) -> None:
        self.goal.name = entry.get_text()
        self.emit("edited")

    def _on_spin_changed(self, _spin) -> None:
        if self._syncing:
            return
        self.goal.progress = self._progress_spin.get_value()
        self.goal.target = self._target_spin.get_value()
        self._changed()

    def _on_start_changed(self, button) -> None:
        self.goal.start = button.value
        self._changed()

    def _on_end_changed(self, button) -> None:
        self.goal.end = button.value
        self._changed()
