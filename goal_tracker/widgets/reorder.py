"""Drag-and-drop wiring for reordering cards within one list."""

from collections.abc import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Graphene", "1.0")
from gi.repository import Gdk, GObject, Graphene, Gtk  # noqa: E402

from goal_tracker.order import insertion_slot  # noqa: E402

_INDICATORS = ("drop-above", "drop-below")


def attach_drag_source(grip: Gtk.Widget, card: Gtk.Widget, goal_id: str) -> Gtk.DragSource:
    """Make ``grip`` the only handle that drags ``card`` (carrying ``goal_id``)."""
    source = Gtk.DragSource(actions=Gdk.DragAction.MOVE)
    source.set_content(Gdk.ContentProvider.new_for_value(goal_id))

    def on_begin(src: Gtk.DragSource, _drag) -> None:
        ok, x, y = src.get_start_point()
        hot_x = hot_y = 0
        if ok:
            ok, point = grip.compute_point(card, Graphene.Point().init(x, y))
            if ok:
                hot_x, hot_y = int(point.x), int(point.y)
        src.set_icon(Gtk.WidgetPaintable.new(card), hot_x, hot_y)
        card.add_css_class("dragging")

    source.connect("drag-begin", on_begin)
    source.connect("drag-end", lambda _s, _d, _del: card.remove_css_class("dragging"))
    grip.add_controller(source)
    grip.set_cursor(Gdk.Cursor.new_from_name("grab", None))
    return source


def _clear(cards: list[Gtk.Widget]) -> None:
    for card in cards:
        for name in _INDICATORS:
            card.remove_css_class(name)


def _slot(box: Gtk.Widget, cards: list[Gtk.Widget], y: float) -> int:
    midpoints = []
    for card in cards:
        ok, rect = card.compute_bounds(box)
        if ok:
            midpoints.append(rect.get_y() + rect.get_height() / 2)
        else:  # not laid out yet; keep the slot count consistent
            midpoints.append(float("inf"))
    return insertion_slot(y, midpoints)


def attach_drop_target(
    box: Gtk.Box,
    cards: Callable[[], list[Gtk.Widget]],
    move: Callable[[str, int], bool],
) -> Gtk.DropTarget:
    """Accept a dragged goal id on ``box``; ``move(goal_id, slot)`` decides."""
    target = Gtk.DropTarget.new(GObject.TYPE_STRING, Gdk.DragAction.MOVE)

    def on_motion(_t, _x, y) -> Gdk.DragAction:
        current = cards()
        _clear(current)
        if current:
            slot = _slot(box, current, y)
            if slot < len(current):
                current[slot].add_css_class("drop-above")
            else:
                current[-1].add_css_class("drop-below")
        return Gdk.DragAction.MOVE

    def on_drop(_t, value, _x, y) -> bool:
        current = cards()
        _clear(current)
        if not isinstance(value, str):
            return False
        return bool(move(value, _slot(box, current, y)))

    target.connect("motion", on_motion)
    target.connect("leave", lambda _t: _clear(cards()))
    target.connect("drop", on_drop)
    box.add_controller(target)
    return target
