"""GoalCard: the widget for one goal or subtask."""

import locale
import logging
from collections.abc import Callable
from datetime import datetime

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GLib, GObject, Gtk  # noqa: E402

from goal_tracker.dateparse import Edge  # noqa: E402
from goal_tracker.model import Goal, TimeState, new_subtask  # noqa: E402
from goal_tracker.order import move_to  # noqa: E402
from goal_tracker.timefmt import (  # noqa: E402
    format_duration,
    format_duration_coarse,
    format_number,
    format_range,
    remaining_text,
)
from goal_tracker.widgets.datetime_button import DateTimeButton  # noqa: E402
from goal_tracker.widgets.reorder import (  # noqa: E402
    GoalRef,
    SubtaskRef,
    attach_drag_source,
    attach_drop_target,
)

log = logging.getLogger(__name__)

# Subtask list expanded state per goal id; lives for the process only.
_EXPANDED: dict[str, bool] = {}


def _now() -> datetime:
    return datetime.now().astimezone()


def _meta_label(text: str = "", xalign: float = 0) -> Gtk.Label:
    label = Gtk.Label(label=text, xalign=xalign)
    label.add_css_class("meta-label")
    return label


def _mono_label(text: str = "", xalign: float = 0) -> Gtk.Label:
    label = Gtk.Label(label=text, xalign=xalign)
    label.add_css_class("mono")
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
    spin = Gtk.SpinButton(adjustment=adjustment, digits=2, width_chars=5)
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
        self._add_sub_btn: Gtk.Button | None = None
        self._subtasks_toggle: Gtk.Button | None = None
        self.add_css_class("subtask-card" if is_subtask else "goal-card")

        self._build_header()
        self._build_upper_labels()
        self._build_bars()
        self._build_lower_labels()
        self._build_compact_row()
        if not is_subtask:
            self._build_subtasks()
        self._sync_spins()

    # -- construction -----------------------------------------------------
    def _build_header(self) -> None:
        header = Gtk.Box(spacing=6)
        self._grip = Gtk.Image.new_from_icon_name("list-drag-handle-symbolic")
        self._grip.add_css_class("grip")
        self._grip.set_tooltip_text("Drag to reorder")
        ref_type = SubtaskRef if self._is_subtask else GoalRef
        attach_drag_source(self._grip, self, self.goal.id, ref_type)
        header.append(self._grip)

        self._name = Gtk.Entry(text=self.goal.name, hexpand=True, has_frame=False)
        self._name.add_css_class("goal-title")
        self._name.connect("changed", self._on_name_changed)
        header.append(self._name)

        if not self._is_subtask:
            self._add_sub_btn = Gtk.Button(
                icon_name="list-add-symbolic", tooltip_text="Add subtask"
            )
            self._add_sub_btn.add_css_class("add-subtask")
            self._add_sub_btn.set_valign(Gtk.Align.CENTER)
            self._add_sub_btn.connect("clicked", lambda _b: self._add_subtask())
            header.append(self._add_sub_btn)

        self._delete_btn = Gtk.Button(
            icon_name="window-close-symbolic",
            tooltip_text="Delete subtask" if self._is_subtask else "Delete goal",
        )
        self._delete_btn.add_css_class("delete-button")
        self._delete_btn.set_valign(Gtk.Align.CENTER)
        self._delete_btn.connect("clicked", lambda _b: self.emit("delete-requested"))
        header.append(self._delete_btn)
        self.append(header)

    def _build_upper_labels(self) -> None:
        self._percent_label = _meta_label()
        self._schedule_label = _meta_label(xalign=0.5)
        self._remaining_label = _meta_label(xalign=1)
        row = Gtk.CenterBox()
        row.set_start_widget(self._percent_label)
        row.set_center_widget(self._schedule_label)
        row.set_end_widget(self._remaining_label)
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

    def _build_lower_labels(self) -> None:
        self._time_percent_label = _meta_label()

        clock = self._clock
        self._start_btn = DateTimeButton(Edge.START, self.goal.start, clock=clock)
        self._end_btn = DateTimeButton(Edge.END, self.goal.end, clock=clock)
        self._start_btn.connect("value-changed", self._on_start_changed)
        self._end_btn.connect("value-changed", self._on_end_changed)
        grid = Gtk.Grid(row_spacing=6, column_spacing=6)
        for row, (caption, button) in enumerate(
            (("Start", self._start_btn), ("End", self._end_btn))
        ):
            grid.attach(Gtk.Label(label=caption, xalign=0), 0, row, 1, 1)
            grid.attach(button, 1, row, 1, 1)
        popover = Gtk.Popover(child=grid)

        self._range_btn = Gtk.MenuButton(popover=popover)
        self._range_btn.set_has_frame(False)
        self._range_btn.add_css_class("date-range")

        row = Gtk.CenterBox()
        row.set_start_widget(self._time_percent_label)
        row.set_end_widget(self._range_btn)
        self.append(row)

    def _build_compact_row(self) -> None:
        self._progress_spin = _spin()
        self._target_spin = _spin()
        self._progress_spin.connect("value-changed", self._on_spin_changed)
        self._target_spin.connect("value-changed", self._on_spin_changed)

        progress_caption = _mono_label("Current progress:")
        goal_caption = _mono_label("Goal:")
        self._spin_widgets = [
            progress_caption,
            self._progress_spin,
            goal_caption,
            self._target_spin,
        ]

        progress_box = Gtk.Box(spacing=6)
        progress_box.append(progress_caption)
        progress_box.append(self._progress_spin)
        self._average_label = _mono_label()
        start = Gtk.Box(spacing=6)
        start.append(progress_box)
        start.append(self._average_label)

        goal_box = Gtk.Box(spacing=6)
        goal_box.append(goal_caption)
        goal_box.append(self._target_spin)
        self._spin_widgets += [progress_box, goal_box]

        self._time_label = _mono_label(xalign=1)
        self._time_label.set_hexpand(True)
        row = Gtk.Box(spacing=18)
        row.add_css_class("compact-row")
        for widget in (start, goal_box, self._time_label):
            row.append(widget)
        self.append(row)

    def _build_subtasks(self) -> None:
        self._subtasks_toggle = Gtk.Button(halign=Gtk.Align.START)
        self._subtasks_toggle.set_has_frame(False)
        self._subtasks_toggle.add_css_class("subtasks-toggle")
        self._subtasks_toggle.connect("clicked", self._on_toggle_clicked)
        self.append(self._subtasks_toggle)

        self._subtasks_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self._subtasks_box.add_css_class("subtasks")
        self._subtask_drop_target = attach_drop_target(
            self._subtasks_box, lambda: list(self._subtask_cards), self.move_subtask, SubtaskRef
        )
        self._subtasks_revealer = Gtk.Revealer(child=self._subtasks_box)
        self._subtasks_revealer.set_reveal_child(_EXPANDED.get(self.goal.id, True))
        self.append(self._subtasks_revealer)
        self._rebuild_subtasks()

    # -- subtasks ---------------------------------------------------------
    def _make_child(self, sub: Goal) -> "GoalCard":
        child = GoalCard(sub, is_subtask=True, clock=self._clock)
        child.connect("edited", self._on_child_edited)
        child.connect("delete-requested", self._on_child_delete)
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
        expanded = self._subtasks_revealer.get_reveal_child()
        noun = "subtask" if count == 1 else "subtasks"
        self._subtasks_toggle.set_label(f"{count} {noun} {'▾' if expanded else '▸'}")
        self._subtasks_toggle.set_visible(count > 0)
        # An empty revealer still adds a spacing gap at the bottom of the card.
        self._subtasks_revealer.set_visible(count > 0)
        self._sync_spins()
        self.refresh(self._clock())

    def _set_expanded(self, expanded: bool) -> None:
        _EXPANDED[self.goal.id] = expanded
        self._subtasks_revealer.set_reveal_child(expanded)

    def _on_toggle_clicked(self, _button) -> None:
        self._set_expanded(not self._subtasks_revealer.get_reveal_child())
        self._update_subtask_state()

    def _add_subtask(self) -> None:
        sub = new_subtask(self.goal)
        self.goal.add_subtask(sub)
        card = self._make_child(sub)
        self._subtask_cards.append(card)
        self._subtasks_box.append(card)
        self._set_expanded(True)
        self._update_subtask_state()
        self.emit("edited")
        GLib.idle_add(self._focus_name, card)

    @staticmethod
    def _focus_name(card: "GoalCard") -> bool:
        card._name.grab_focus()
        card._name.select_region(0, -1)
        return GLib.SOURCE_REMOVE

    def move_subtask(self, goal_id: str, slot: int) -> bool:
        """Move one of this card's own subtasks to insertion gap ``slot``.

        Returns False (and changes nothing) for an id that is not one of its
        subtasks or a no-op slot; otherwise reorders, emits ``edited`` and
        returns True.
        """
        ids = [sub.id for sub in self.goal.subtasks]
        if goal_id not in ids:
            return False
        index = ids.index(goal_id)
        if not move_to(self.goal.subtasks, index, slot):
            return False
        move_to(self._subtask_cards, index, slot)
        previous = None
        for card in self._subtask_cards:
            self._subtasks_box.reorder_child_after(card, previous)
            previous = card
        self.emit("edited")
        return True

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
        time_fraction = goal.time_fraction(now)
        self._time_bar.set_fraction(time_fraction)
        self._time_percent_label.set_text(f"{time_fraction * 100:.0f}%")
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
        self._range_btn.set_label(format_range(goal.start, goal.end, now))
        for widget in (self._time_label, self._range_btn):
            if invalid:
                widget.add_css_class("error")
            else:
                widget.remove_css_class("error")
        self._range_btn.set_tooltip_text("End is before start" if invalid else "Set start and end")

        delta = goal.schedule_delta(now)
        coarse = None if delta is None else format_duration_coarse(delta)
        if coarse is None or coarse == "0s":
            self._schedule_label.set_visible(False)
        else:
            word = "Ahead of schedule by" if delta > 0 else "Behind schedule by"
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
