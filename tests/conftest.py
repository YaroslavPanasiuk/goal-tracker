from datetime import datetime, timedelta, timezone

import pytest

NOW = datetime(2026, 12, 8, 10, 0, tzinfo=timezone(timedelta(hours=2)))


@pytest.fixture
def now():
    return NOW


def pytest_collection_modifyitems(config, items):
    gui_items = [item for item in items if item.get_closest_marker("gui")]
    if not gui_items:
        return
    try:
        import gi

        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk

        ok = bool(Gtk.init_check())
    except Exception:
        ok = False
    if not ok:
        skip = pytest.mark.skip(reason="GTK4 display not available")
        for item in gui_items:
            item.add_marker(skip)
