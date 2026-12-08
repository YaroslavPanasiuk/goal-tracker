"""Quick date picker: a chip that opens a popover with free text, presets, calendar and time."""

from collections.abc import Callable
from datetime import datetime

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, GObject, Gtk  # noqa: E402

from goal_tracker.dateparse import Edge, parse_when, presets  # noqa: E402
from goal_tracker.timefmt import format_copy, format_point  # noqa: E402


def _now() -> datetime:
    return datetime.now().astimezone()


class DateTimeButton(Gtk.MenuButton):
    __gtype_name__ = "GoalTrackerDateTimeButton"
    __gsignals__ = {"value-changed": (GObject.SignalFlags.RUN_FIRST, None, ())}

    def __init__(
        self,
        edge: Edge,
        value: datetime,
        clock: Callable[[], datetime] = _now,
    ):
        super().__init__()
        self._edge = edge
        self._value = value
        self._clock = clock
        self._syncing = False
        self.add_css_class("date-chip")
        self.set_has_frame(False)

        self._popover = Gtk.Popover()
        self.set_popover(self._popover)
        self._popover.connect("show", self._on_show)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        for side in ("top", "bottom", "start", "end"):
            getattr(box, f"set_margin_{side}")(8)
        self._popover.set_child(box)

        self._entry = Gtk.Entry(placeholder_text="e.g. fri 18:00, +2w, 31.12")
        self._entry.connect("changed", self._on_entry_changed)
        self._entry.connect("activate", self._on_entry_activate)
        box.append(self._entry)

        self._preview = Gtk.Label(xalign=0)
        box.append(self._preview)

        self._presets_box = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE)
        self._presets_box.set_max_children_per_line(4)
        box.append(self._presets_box)

        self._calendar = Gtk.Calendar()
        self._calendar.connect("day-selected", self._on_day_selected)
        box.append(self._calendar)

        row = Gtk.Box(spacing=6)
        self._hour = Gtk.SpinButton.new_with_range(0, 23, 1)
        self._minute = Gtk.SpinButton.new_with_range(0, 59, 5)
        for spin in (self._hour, self._minute):
            spin.set_wrap(True)
            spin.set_numeric(True)
            spin.connect("output", self._on_spin_output)
            spin.connect("value-changed", self._on_spin_changed)
        row.append(self._hour)
        row.append(Gtk.Label(label=":"))
        row.append(self._minute)
        quick = Gtk.Button(label="Now" if edge is Edge.START else "End of day")
        quick.connect("clicked", self._on_quick)
        row.append(quick)
        self._copy_btn = Gtk.Button(icon_name="edit-copy-symbolic", tooltip_text="Copy date")
        self._copy_btn.set_hexpand(True)
        self._copy_btn.set_halign(Gtk.Align.END)
        self._copy_btn.connect("clicked", self._on_copy)
        row.append(self._copy_btn)
        box.append(row)

        self._rebuild_presets()
        self._refresh()

    # -- public API -------------------------------------------------------
    @property
    def value(self) -> datetime:
        return self._value

    def set_value(self, dt: datetime) -> None:
        """Set the value without emitting value-changed."""
        self._value = dt
        self._refresh()

    def copy_to_clipboard(self) -> str:
        text = format_copy(self._value, self._edge)
        self.get_clipboard().set(text)
        return text

    def set_error(self, error: bool) -> None:
        if error:
            self.add_css_class("error")
        else:
            self.remove_css_class("error")

    # -- internals --------------------------------------------------------
    def _refresh(self) -> None:
        self.set_label(format_point(self._value, self._clock(), self._edge))
        self._syncing = True
        try:
            v = self._value
            self._calendar.select_day(GLib.DateTime.new_local(v.year, v.month, v.day, 0, 0, 0))
            self._hour.set_value(v.hour)
            self._minute.set_value(v.minute)
        finally:
            self._syncing = False

    def _apply(self, dt: datetime, close: bool = False) -> None:
        self._value = dt
        self._refresh()
        self.emit("value-changed")
        if close:
            self._popover.popdown()

    def _rebuild_presets(self) -> None:
        while (child := self._presets_box.get_first_child()) is not None:
            self._presets_box.remove(child)
        for label, dt in presets(self._clock(), self._edge):
            button = Gtk.Button(label=label)
            button.connect("clicked", lambda _b, dt=dt: self._apply(dt, close=True))
            self._presets_box.append(button)

    def _on_show(self, _popover) -> None:
        self._rebuild_presets()
        self._entry.set_text("")
        self._entry.grab_focus()

    def _on_entry_changed(self, entry) -> None:
        text = entry.get_text()
        if not text.strip():
            self._preview.set_text("")
            self._preview.remove_css_class("error")
            return
        parsed = parse_when(text, self._clock(), self._edge)
        if parsed is None:
            self._preview.set_text("Not understood")
            self._preview.add_css_class("error")
        else:
            self._preview.set_text(format_point(parsed, self._clock(), self._edge))
            self._preview.remove_css_class("error")

    def _on_entry_activate(self, entry) -> None:
        text = entry.get_text()
        parsed = parse_when(text, self._clock(), self._edge)
        if parsed is None:
            self._preview.set_text("Not understood")
            self._preview.add_css_class("error")
            return
        self._apply(parsed, close=True)

    def _on_day_selected(self, calendar) -> None:
        if self._syncing:
            return
        d = calendar.get_date()
        y, m, day = d.get_year(), d.get_month(), d.get_day_of_month()
        v = self._value
        if (v.year, v.month, v.day) == (y, m, day):
            return
        self._apply(v.replace(year=y, month=m, day=day))

    @staticmethod
    def _on_spin_output(spin) -> bool:
        spin.set_text(f"{spin.get_value_as_int():02d}")
        return True

    def _on_spin_changed(self, _spin) -> None:
        if self._syncing:
            return
        hour, minute = self._hour.get_value_as_int(), self._minute.get_value_as_int()
        if (hour, minute) == (self._value.hour, self._value.minute):
            return
        # An end time reads as "to the end of that minute"; a start time as its first second.
        second = 59 if self._edge is Edge.END and minute == 59 else 0
        self._apply(self._value.replace(hour=hour, minute=minute, second=second, microsecond=0))

    def _on_quick(self, _button) -> None:
        if self._edge is Edge.START:
            self._apply(self._clock())
        else:
            self._apply(self._value.replace(hour=23, minute=59, second=59, microsecond=0))

    def _on_copy(self, button) -> None:
        self.copy_to_clipboard()
        button.set_tooltip_text("Copied")
        GLib.timeout_add_seconds(2, self._reset_copy_tooltip)

    def _reset_copy_tooltip(self) -> bool:
        self._copy_btn.set_tooltip_text("Copy date")
        return GLib.SOURCE_REMOVE
