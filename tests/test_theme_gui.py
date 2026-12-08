import gi
import pytest

gi.require_version("Gtk", "4.0")

from gi.repository import Gdk, Gtk  # noqa: E402

from goal_tracker.theme import ThemeManager  # noqa: E402

pytestmark = pytest.mark.gui


def test_app_css_overrides_user_gtk_css(monkeypatch, tmp_path):
    # ~/.config/gtk-4.0/gtk.css (the desktop theme) is loaded at USER priority;
    # the app's own stylesheet must win over it.
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    seen = []
    orig = Gtk.StyleContext.add_provider_for_display

    def spy(display, provider, priority):
        seen.append(priority)
        orig(display, provider, priority)

    monkeypatch.setattr(Gtk.StyleContext, "add_provider_for_display", staticmethod(spy))
    ThemeManager(Gdk.Display.get_default())
    assert seen and seen[0] > Gtk.STYLE_PROVIDER_PRIORITY_USER
