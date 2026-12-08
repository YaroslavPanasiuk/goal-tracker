"""Drag-and-drop wiring for reordering cards within one list."""

from collections.abc import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Graphene", "1.0")
from gi.repository import Gdk, GObject, Graphene, Gtk  # noqa: E402

from goal_tracker.order import insertion_slot  # noqa: E402

_INDICATORS = ("drop-above", "drop-below")


class _CardRef(GObject.Object):
    """Drag payload naming one card's goal.

    Payloads are private GTypes rather than strings: text widgets (whose drop
    targets accept strings) then never take a card drag, and each list accepts
    only its own kind, so goal and subtask drags never land on the wrong list.
    """

    __gtype_name__ = "GoalTrackerCardRef"
    goal_id = GObject.Property(type=str, default="")


class GoalRef(_CardRef):
    """A dragged top-level goal; only the window's goal list accepts it."""

    __gtype_name__ = "GoalTrackerGoalRef"


class SubtaskRef(_CardRef):
    """A dragged subtask; only subtask boxes accept it."""

    __gtype_name__ = "GoalTrackerSubtaskRef"


def _hotspot(grip: Gtk.Widget, card: Gtk.Widget, point: tuple[float, float]) -> tuple[int, int]:
    """Map a press point in ``grip`` coordinates to ``card`` coordinates."""
    ok, mapped = grip.compute_point(card, Graphene.Point().init(*point))
    return (int(mapped.x), int(mapped.y)) if ok else (0, 0)


def _begin_drag(
    source: Gtk.DragSource, grip: Gtk.Widget, card: Gtk.Widget, point: tuple[float, float]
) -> None:
    """Use a snapshot of ``card`` as the drag icon and dim the card while dragging."""
    hot_x, hot_y = _hotspot(grip, card, point)
    source.set_icon(Gtk.WidgetPaintable.new(card), hot_x, hot_y)
    card.add_css_class("dragging")


def attach_drag_source(
    grip: Gtk.Widget, card: Gtk.Widget, goal_id: str, ref_type: type[_CardRef] = GoalRef
) -> Gtk.DragSource:
    """Make ``grip`` the only handle that drags ``card`` (as a ``ref_type`` for ``goal_id``)."""
    source = Gtk.DragSource(actions=Gdk.DragAction.MOVE)
    content = Gdk.ContentProvider.new_for_value(ref_type(goal_id=goal_id))
    source.set_content(content)
    # Gtk.DragSource has no start point getter; remember where the press was.
    source._press_point = (0.0, 0.0)

    def on_prepare(src: Gtk.DragSource, x: float, y: float) -> Gdk.ContentProvider:
        src._press_point = (x, y)
        return content

    source.connect("prepare", on_prepare)
    source.connect("drag-begin", lambda src, _drag: _begin_drag(src, grip, card, src._press_point))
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
    ref_type: type[_CardRef] = GoalRef,
) -> Gtk.DropTarget:
    """Accept dragged ``ref_type`` payloads (exactly that type) on ``box``.

    ``move(goal_id, slot)`` decides; returning False rejects the drop.
    """
    target = Gtk.DropTarget.new(ref_type.__gtype__, Gdk.DragAction.MOVE)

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
        if type(value) is not ref_type:
            return False
        return bool(move(value.goal_id, _slot(box, current, y)))

    target.connect("motion", on_motion)
    target.connect("leave", lambda _t: _clear(cards()))
    target.connect("drop", on_drop)
    box.add_controller(target)
    return target
