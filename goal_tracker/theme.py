"""Theme: packaged GTK4 stylesheet, Matugen colours, live reload.

The pure helpers do not import ``gi`` so they work headless; ``ThemeManager``
imports it lazily.
"""

from __future__ import annotations

import logging
import os
from importlib.resources import files
from pathlib import Path

from .storage import config_dir

STYLE_MARKER = "/* goal-tracker-style: 2 */"


def matugen_path() -> Path:
    cache = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(cache) / "matugen" / "gtk-theme.css"


def user_style_path() -> Path:
    return config_dir() / "style.css"


def build_css(fallback: str, matugen: str | None, style: str) -> str:
    return fallback + "\n" + (matugen or "") + "\n" + style


def legacy_user_css_is_symlink(path: Path) -> bool:
    """True for an unmarked (GTK3-era) stylesheet that is a symlink (e.g. home-manager)."""
    path = Path(path)
    if not path.is_symlink():
        return False
    try:
        return STYLE_MARKER not in path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False


def migrate_user_css(path: Path) -> Path | None:
    """Move an unmarked (GTK3-era) user stylesheet out of the way.

    A symlink is never renamed (its target is managed elsewhere, and the link
    would come back after every rebuild); see ``legacy_user_css_is_symlink``.
    """
    path = Path(path)
    if path.is_symlink() or not path.exists():
        return None
    try:
        if STYLE_MARKER in path.read_text(encoding="utf-8", errors="replace"):
            return None
    except OSError:
        return None
    target = path.with_name(path.name + ".gtk3-backup")
    n = 2
    while target.exists():
        target = path.with_name(f"{path.name}.gtk3-backup-{n}")
        n += 1
    path.rename(target)
    return target


def _packaged(name: str) -> str:
    return (files("goal_tracker") / "data" / name).read_text(encoding="utf-8")


def _read(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def read_css_sources() -> tuple[str, str | None, str]:
    fallback = _packaged("fallback-colors.css")
    matugen = _read(matugen_path())
    style = _read(user_style_path())
    if style is None or STYLE_MARKER not in style:
        style = _packaged("style.css")
    return fallback, matugen, style


class ThemeManager:
    """Applies the stylesheet to a display and reloads it when files change."""

    def __init__(self, display) -> None:
        import gi

        gi.require_version("Gtk", "4.0")
        from gi.repository import Gio, GLib, Gtk

        self._GLib = GLib
        self._Gio = Gio
        self._pending = 0
        self._monitors = []
        self._provider = Gtk.CssProvider()
        self._provider.connect(
            "parsing-error",
            lambda _p, section, error: logging.warning(
                "CSS error: %s (%s)", error.message, section.to_string()
            ),
        )
        # Above USER priority: the desktop theme's ~/.config/gtk-4.0/gtk.css is
        # loaded at USER and would otherwise restyle the cards' buttons/padding.
        Gtk.StyleContext.add_provider_for_display(
            display, self._provider, Gtk.STYLE_PROVIDER_PRIORITY_USER + 1
        )
        self.reload()
        for p in (matugen_path(), user_style_path()):
            try:
                f = Gio.File.new_for_path(str(p))
                m = f.monitor_file(Gio.FileMonitorFlags.WATCH_MOVES, None)
            except GLib.Error as e:
                logging.warning("cannot watch %s: %s", p, e.message)
                continue
            m.connect("changed", self._on_change)
            self._monitors.append(m)  # a monitor stops when garbage collected

    def reload(self) -> None:
        self._provider.load_from_string(build_css(*read_css_sources()))

    def _on_change(self, _monitor, _file, _other, event) -> None:
        Ev = self._Gio.FileMonitorEvent
        if event not in (Ev.CHANGES_DONE_HINT, Ev.CREATED, Ev.CHANGED, Ev.MOVED_IN, Ev.RENAMED):
            return
        if self._pending:
            self._GLib.source_remove(self._pending)
        self._pending = self._GLib.timeout_add(300, self._debounced)

    def _debounced(self):
        self._pending = 0
        self.reload()
        return self._GLib.SOURCE_REMOVE
