# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A GTK4 desktop app (Python + PyGObject) that tracks goals: each goal has a progress/target pair and a start/end datetime, shows work-done vs. time-elapsed bars and schedule delta, and can have subtasks (parent progress is computed). Packaged with Nix; targets Linux with Matugen theming.

## Commands

```sh
nix develop                  # python, pygobject3, gtk4, pytest, ruff
python -m goal_tracker       # run (or the `goal-tracker` console script)
pytest -m "not gui"          # pure tests; plain `pytest` also runs gui-marked tests (need a display)
ruff check goal_tracker tests
nix flake check              # runs the two above (non-gui) in the sandbox
nix build / nix run          # package via buildPythonApplication + wrapGAppsHook4
```

Only git-tracked files are visible to `nix build`/`nix flake check`: `git add` new files first. The desktop file and icons are installed in `flake.nix` `postInstall` under the app id `io.github.YaroslavPanasiuk.GoalTracker`; new runtime data files need `package-data` in `pyproject.toml`.

## Architecture

`goal_tracker/` package, entry point `__main__:main` -> `app.main`.

- **Pure modules (no GTK, unit-tested):** `model.py` (Goal tree, progress/schedule maths), `timefmt.py` (labels), `dateparse.py` (`parse_when(text, now, Edge)` and `presets`), `order.py` (pure reorder helpers for drag-and-drop), `storage.py` (versioned JSON load/save at `$XDG_CONFIG_HOME/goal-tracker/tasks.json`; migrates v1, quarantines corrupt files, writes `.v1-backup`/`.corrupt-*`/`.partial-*` copies).
- **GTK:** `app.py` (Gtk.Application, actions), `window.py` (main window, load/save, undo), `theme.py` (`ThemeManager`: packaged `data/fallback-colors.css` + Matugen `gtk-theme.css` + `data/style.css` or user override, live reload via file monitors; user CSS must start with `/* goal-tracker-style: 2 */`, otherwise it is moved to `style.css.gtk3-backup`), `widgets/goal_card.py`, `widgets/datetime_button.py`, `widgets/reorder.py` (DragSource/DropTarget wiring that calls the `order.py` helpers).
- **Tests:** `tests/`; anything needing a display is marked `gui`.
