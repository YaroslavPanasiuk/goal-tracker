import gi
import pytest

gi.require_version("Gtk", "4.0")

from gi.repository import GLib  # noqa: E402

from goal_tracker import storage  # noqa: E402
from goal_tracker.model import new_goal  # noqa: E402
from goal_tracker.window import MainWindow  # noqa: E402
from tests.conftest import NOW  # noqa: E402

pytestmark = pytest.mark.gui


def spin(ms):
    ctx = GLib.MainContext.default()
    loop = GLib.MainLoop()
    GLib.timeout_add(ms, loop.quit)
    loop.run()
    while ctx.pending():
        ctx.iteration(False)


def make(tmp_path, goals=0, safe=True):
    gs = []
    for i in range(goals):
        g = new_goal(NOW)
        g.name = f"g{i}"
        gs.append(g)
    result = storage.LoadResult(gs, None, None, False, safe)
    return MainWindow(None, result, data_path=tmp_path / "tasks.json", clock=lambda: NOW)


@pytest.fixture
def saves(monkeypatch):
    calls = []
    monkeypatch.setattr(storage, "save", lambda *a, **k: calls.append(a))
    return calls


def test_debounce_coalesces(tmp_path, saves):
    win = make(tmp_path)
    for _ in range(5):
        win.schedule_save()
    spin(900)
    assert len(saves) == 1


def test_no_save_when_unsafe(tmp_path, saves):
    win = make(tmp_path, safe=False)
    win.schedule_save()
    spin(900)
    win.do_close_request()
    assert saves == []


def test_delete_and_undo_restores_index(tmp_path, saves):
    win = make(tmp_path, goals=3)
    middle = win._goals[1]
    win._cards[1].emit("delete-requested")
    assert win._goals == [g for g in win._goals if g is not middle] and len(win._goals) == 2
    win.undo()
    assert win._goals[1] is middle
    assert win._cards[1].goal is middle
    assert len(win._cards) == 3


def test_new_goal_action(tmp_path, saves):
    win = make(tmp_path)
    win.activate_action("win.new-goal", None)
    assert len(win._goals) == 1 and len(win._cards) == 1


def test_undo_action_enabled_only_while_pending(tmp_path, saves):
    win = make(tmp_path, goals=2)
    action = win.lookup_action("undo")
    assert not action.get_enabled()
    win._cards[0].emit("delete-requested")
    assert action.get_enabled()
    win.undo()
    assert not action.get_enabled()
    win._cards[0].emit("delete-requested")
    assert action.get_enabled()
    win._hide_undo()
    assert not action.get_enabled()


def _list_children(win):
    out = []
    child = win._list.get_first_child()
    while child is not None:
        out.append(child)
        child = child.get_next_sibling()
    return out


def _own(saves, tmp_path):
    # Windows from earlier tests may still have debounced saves pending.
    return [call for call in saves if call[0] == tmp_path / "tasks.json"]


def test_move_goal_reorders_model_widgets_and_saves(tmp_path, saves):
    win = make(tmp_path, goals=3)
    goals = list(win._goals)
    cards = list(win._cards)
    assert win.move_goal(goals[0].id, 3) is True
    assert win._goals == [goals[1], goals[2], goals[0]]
    assert win._cards == [cards[1], cards[2], cards[0]]
    assert _list_children(win) == [cards[1], cards[2], cards[0]]
    spin(900)
    assert len(_own(saves, tmp_path)) == 1


def test_move_goal_noop_slot_does_not_save(tmp_path, saves):
    win = make(tmp_path, goals=3)
    goals = list(win._goals)
    assert win.move_goal(goals[1].id, 2) is False
    assert win.move_goal(goals[1].id, 1) is False
    assert win._goals == goals
    spin(900)
    assert _own(saves, tmp_path) == []


def test_move_goal_rejects_subtask_id(tmp_path, saves):
    win = make(tmp_path, goals=2)
    win._cards[0]._add_subtask()
    spin(900)
    saves.clear()
    goals = list(win._goals)
    sub = win._goals[0].subtasks[0]
    assert win.move_goal(sub.id, 0) is False
    assert win._goals == goals
    assert win._goals[0].subtasks == [sub]
    spin(900)
    assert _own(saves, tmp_path) == []


def test_drop_target_on_list_moves_goal(tmp_path, saves):
    win = make(tmp_path, goals=3)
    goals = list(win._goals)
    from goal_tracker.widgets.reorder import GoalRef, SubtaskRef

    target = win._drop_target
    assert target.get_gtypes() == [GoalRef.__gtype__]
    assert target.emit("drop", GoalRef(goal_id=goals[2].id), 0.0, -100.0) is True
    assert win._goals == [goals[2], goals[0], goals[1]]
    assert target.emit("drop", GoalRef(goal_id="no-such-id"), 0.0, -100.0) is False
    # a subtask payload is never accepted by the goal list
    assert target.emit("drop", SubtaskRef(goal_id=goals[0].id), 0.0, -100.0) is False
    assert win._goals == [goals[2], goals[0], goals[1]]


def _title_focused(win, card):
    from gi.repository import Gtk

    focus = win.get_focus()  # the entry's inner GtkText holds focus
    return focus is not None and focus.get_ancestor(Gtk.Entry) is card._name


def test_startup_has_no_selected_title(tmp_path, saves):
    win = make(tmp_path, goals=3)
    win.present()
    spin(500)
    try:
        for card in win._cards:
            assert card._name.get_selection_bounds() == ()
            assert not _title_focused(win, card)
    finally:
        win.close()


def test_new_goal_focuses_and_selects_its_title(tmp_path, saves):
    win = make(tmp_path, goals=1)
    win.present()
    spin(300)
    try:
        win.add_goal()
        spin(300)
        assert _title_focused(win, win._cards[-1])
        assert win._cards[-1]._name.get_selection_bounds()
    finally:
        win.close()
