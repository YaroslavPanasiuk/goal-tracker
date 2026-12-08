"""Gtk.Application: loads data and theme, owns the single main window."""

import logging
import sys

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gio, Gtk  # noqa: E402

from goal_tracker import storage  # noqa: E402
from goal_tracker.theme import (  # noqa: E402
    ThemeManager,
    legacy_user_css_is_symlink,
    migrate_user_css,
    user_style_path,
)
from goal_tracker.window import MainWindow  # noqa: E402

APP_ID = "io.github.YaroslavPanasiuk.GoalTracker"
log = logging.getLogger("goal_tracker")


class GoalTrackerApp(Gtk.Application):
    def __init__(self) -> None:
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        self._theme: ThemeManager | None = None
        self.set_accels_for_action("win.new-goal", ["<Control>n"])
        self.set_accels_for_action("win.undo", ["<Control>z"])

    def do_activate(self) -> None:
        window = self.props.active_window
        if window is not None:
            window.present()
            return
        warnings: list[str] = []
        try:
            backup = migrate_user_css(user_style_path())
        except OSError as exc:
            log.warning("could not migrate user stylesheet: %s", exc)
            warnings.append(f"Could not migrate your old stylesheet: {exc}")
        else:
            if backup is not None:
                warnings.append(f"Your old stylesheet was saved as {backup.name}")
        if legacy_user_css_is_symlink(user_style_path()):
            warnings.append(
                "style.css is managed outside the app (a symlink) and is a GTK3-era file, "
                "so it is being ignored. Update it for GTK4 and add the first line "
                "/* goal-tracker-style: 2 */"
            )
        result = storage.load(storage.data_path())
        if result.warning:
            warnings.insert(0, result.warning)
        result.warning = "\n".join(warnings) or None
        window = MainWindow(self, result)
        self._theme = ThemeManager(window.get_display())
        window.present()


def main() -> int:
    logging.basicConfig(level=logging.INFO)
    return GoalTrackerApp().run(sys.argv)
