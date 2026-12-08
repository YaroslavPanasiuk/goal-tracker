"""Main window: card list, debounced saving, undo, shortcuts."""

import logging
from collections.abc import Callable
from datetime import datetime

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gio, GLib, Gtk, Pango  # noqa: E402

from goal_tracker import storage  # noqa: E402
from goal_tracker.model import Goal, new_goal  # noqa: E402
from goal_tracker.order import move_to  # noqa: E402
from goal_tracker.widgets.goal_card import GoalCard  # noqa: E402
from goal_tracker.widgets.reorder import attach_drop_target  # noqa: E402

log = logging.getLogger("goal_tracker")

SAVE_DELAY_MS = 500
UNDO_SECONDS = 6


def _now() -> datetime:
    return datetime.now().astimezone()


class MainWindow(Gtk.ApplicationWindow):
    def __init__(
        self,
        app: Gtk.Application,
        load_result: storage.LoadResult,
        data_path=None,
        clock: Callable[[], datetime] = _now,
    ) -> None:
        w, h = load_result.window or (900, 700)
        super().__init__(application=app, title="Goal Tracker", default_width=w, default_height=h)
        self.add_css_class("goal-tracker")
        self._clock = clock
        self._data_path = data_path or storage.data_path()
        self._goals = load_result.goals
        self._safe_to_save = load_result.safe_to_save
        self._unsafe_logged = False
        self._save_source = 0
        self._tick_source = 0
        self._undo_source = 0
        self._undo: tuple[Goal, GoalCard | None, int] | None = None
        self._cards: list[GoalCard] = []

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.set_child(root)

        # warning bar
        self._warning_label = Gtk.Label(wrap=True, xalign=0, hexpand=True)
        dismiss = Gtk.Button(label="Dismiss")
        dismiss.connect("clicked", lambda _b: self._warning_revealer.set_reveal_child(False))
        wbox = Gtk.Box(spacing=8)
        wbox.add_css_class("warning-bar")
        wbox.append(self._warning_label)
        wbox.append(dismiss)
        self._warning_revealer = Gtk.Revealer(child=wbox)
        root.append(self._warning_revealer)
        if load_result.warning:
            self._show_warning(load_result.warning)

        # cards
        self._list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self._list.set_margin_top(12)
        self._list.set_margin_bottom(12)
        self._list.set_margin_start(12)
        self._list.set_margin_end(12)
        # new goal button, directly under the cards
        add = Gtk.Button(
            icon_name="list-add-symbolic",
            tooltip_text="New goal (Ctrl+N)",
            halign=Gtk.Align.START,
        )
        add.add_css_class("add-goal")
        add.set_action_name("win.new-goal")
        add.set_margin_start(12)
        add.set_margin_end(12)
        add.set_margin_bottom(12)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        content.append(self._list)
        content.append(add)
        scroller = Gtk.ScrolledWindow(
            vexpand=True, child=content, hscrollbar_policy=Gtk.PolicyType.NEVER
        )
        root.append(scroller)
        self._drop_target = attach_drop_target(
            self._list, lambda: list(self._cards), self.move_goal
        )
        for goal in self._goals:
            self._add_card(goal)

        # undo bar
        self._undo_label = Gtk.Label(xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END)
        undo_btn = Gtk.Button(label="Undo")
        undo_btn.set_action_name("win.undo")
        ubox = Gtk.Box(spacing=8)
        ubox.add_css_class("undo-bar")
        ubox.append(self._undo_label)
        ubox.append(undo_btn)
        self._undo_revealer = Gtk.Revealer(child=ubox)
        root.append(self._undo_revealer)

        # actions
        act_new = Gio.SimpleAction.new("new-goal", None)
        act_new.connect("activate", lambda *_: self.add_goal())
        self.add_action(act_new)
        self._act_undo = Gio.SimpleAction.new("undo", None)
        self._act_undo.connect("activate", lambda *_: self.undo())
        self._act_undo.set_enabled(False)
        self.add_action(self._act_undo)

        self.connect("notify::default-width", lambda *_: self.schedule_save())
        self.connect("notify::default-height", lambda *_: self.schedule_save())
        self._tick_source = GLib.timeout_add_seconds(1, self._tick)
        self._map_handler = self.connect("map", self._on_first_map)

    # -- helpers ------------------------------------------------------------
    def _show_warning(self, text: str) -> None:
        self._warning_label.set_text(text)
        self._warning_revealer.set_reveal_child(True)

    def _add_card(self, goal: Goal, index: int | None = None) -> GoalCard:
        card = GoalCard(goal, clock=self._clock)
        card.connect("edited", lambda _c: self.schedule_save())
        card.connect("delete-requested", self._on_delete_requested)
        card.connect("subtask-deleted", self._on_subtask_deleted)
        if index is None or index >= len(self._cards):
            self._list.append(card)
            self._cards.append(card)
        else:
            self._list.insert_child_after(card, self._cards[index - 1] if index > 0 else None)
            self._cards.insert(index, card)
        return card

    def move_goal(self, goal_id: str, slot: int) -> bool:
        """Move a top-level goal to insertion gap ``slot``; False if not top-level."""
        ids = [goal.id for goal in self._goals]
        if goal_id not in ids:
            return False
        index = ids.index(goal_id)
        if not move_to(self._goals, index, slot):
            return False
        move_to(self._cards, index, slot)
        previous = None
        for card in self._cards:
            self._list.reorder_child_after(card, previous)
            previous = card
        self.schedule_save()
        return True

    def _on_first_map(self, _window) -> None:
        self.disconnect(self._map_handler)
        GLib.idle_add(self._clear_initial_focus)

    def _clear_initial_focus(self) -> bool:
        """Undo GTK's initial focus, which selects the whole first title."""
        focus = self.get_focus()
        entry = focus.get_ancestor(Gtk.Entry) if focus is not None else None
        if entry is not None and any(entry is card._name for card in self._cards):
            entry.select_region(0, 0)
            self.set_focus(None)
        return GLib.SOURCE_REMOVE

    def _tick(self) -> bool:
        now = self._clock()
        for card in self._cards:
            card.refresh(now)
        return GLib.SOURCE_CONTINUE

    # -- saving -------------------------------------------------------------
    def schedule_save(self) -> None:
        if not self._safe_to_save:
            self._log_unsafe()
            return
        if self._save_source:
            GLib.source_remove(self._save_source)
        self._save_source = GLib.timeout_add(SAVE_DELAY_MS, self._do_scheduled_save)

    def _do_scheduled_save(self) -> bool:
        self._save_source = 0
        self._save_now()
        return GLib.SOURCE_REMOVE

    def _log_unsafe(self) -> None:
        if not self._unsafe_logged:
            self._unsafe_logged = True
            log.warning("not saving: existing data could not be read safely")

    def _save_now(self) -> None:
        if not self._safe_to_save:
            self._log_unsafe()
            return
        try:
            storage.save(self._data_path, self._goals, tuple(self.get_default_size()))
        except OSError as exc:
            log.error("save failed: %s", exc)
            self._show_warning(f"Could not save your goals: {exc}")

    # -- add / delete / undo ------------------------------------------
    def add_goal(self) -> None:
        goal = new_goal(self._clock())
        self._goals.append(goal)
        card = self._add_card(goal)
        self.schedule_save()
        GLib.idle_add(GoalCard._focus_name, card)

    def _show_undo(self, goal: Goal, parent: GoalCard | None, index: int) -> None:
        self._undo = (goal, parent, index)
        self._undo_label.set_text(f'Deleted "{goal.name}"')
        self._undo_revealer.set_reveal_child(True)
        self._act_undo.set_enabled(True)
        self._cancel_undo_timer()
        self._undo_source = GLib.timeout_add_seconds(UNDO_SECONDS, self._hide_undo)

    def _cancel_undo_timer(self) -> None:
        if self._undo_source:
            GLib.source_remove(self._undo_source)
            self._undo_source = 0

    def _hide_undo(self) -> bool:
        self._undo_source = 0
        self._undo = None
        self._undo_revealer.set_reveal_child(False)
        self._act_undo.set_enabled(False)
        return GLib.SOURCE_REMOVE

    def _on_delete_requested(self, card: GoalCard) -> None:
        index = self._cards.index(card)
        goal = self._goals.pop(index)
        self._cards.pop(index)
        self._list.remove(card)
        self._show_undo(goal, None, index)
        self.schedule_save()

    def _on_subtask_deleted(self, parent: GoalCard, child: GoalCard, index: int) -> None:
        self._show_undo(child.goal, parent, index)

    def undo(self) -> None:
        if self._undo is None or not self._undo_revealer.get_reveal_child():
            return
        goal, parent, index = self._undo
        self._cancel_undo_timer()
        self._hide_undo()
        if parent is None:
            index = min(index, len(self._goals))
            self._goals.insert(index, goal)
            self._add_card(goal, index)
        elif parent in self._cards:
            parent.restore_subtask(goal, index)
        self.schedule_save()

    # -- lifecycle ----------------------------------------------------------
    def do_close_request(self) -> bool:
        if self._tick_source:
            GLib.source_remove(self._tick_source)
            self._tick_source = 0
        self._cancel_undo_timer()
        if self._save_source:
            GLib.source_remove(self._save_source)
            self._save_source = 0
        self._save_now()
        return False
