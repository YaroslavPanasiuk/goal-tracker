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
