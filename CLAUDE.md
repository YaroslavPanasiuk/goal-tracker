# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A single-file GTK3 desktop app (Python + PyGObject) that tracks goals: each goal has a numeric progress/goal pair and a start/end datetime, and shows two progress bars (work done vs. time elapsed) plus how far ahead/behind schedule you are. Packaged with Nix; targets Linux with a pywal-themed desktop.

## Commands

There is no test suite, linter config, or build step beyond Nix.

```sh
nix develop          # shell with python3, pygobject3, gtk3, gobject-introspection
python main.py       # run from the repo root (see style.css note below)
nix build            # build package into ./result
nix run              # build and launch
```

`setup.py` is stale (points at a nonexistent `goal_tracker` module) — `flake.nix` is the real packaging. The flake's `installPhase` copies `main.py` to `$out/bin/goal-tracker` and installs the `.desktop` file and icons; any new runtime file must be added there explicitly.

## Architecture

Everything lives in `main.py`, in one `ProgressBarWindow(Gtk.Window)` class:

- **`add_task`** builds the entire widget tree for one goal (name, progress/goal entries, date/time entries, two progress bars, labels) and wires signals. Per-task widgets are stored as a dict in `self.tasks`; there is no separate model layer — the `Gtk.Entry` texts *are* the state.
- **Persistence**: every entry's `changed` signal calls `export_tasks_to_json()`, which rewrites `~/.config/goal-tracker/tasks.json` from the widgets. `load_tasks_from_json()` replays it through `add_task` at startup. All fields are stored as strings; dates are `%d.%m.%Y`, times `%H:%M:%S`. The repo's `tasks.json` is sample data and is not read by the app.
- **Updates**: progress bar updates on entry change; the time bar and "Ahead/Behind schedule by" label refresh via a per-task `GLib.timeout_add(1000, ...)` callback (returns `True` to keep running). Parse failures (`ValueError`) reset the widgets to empty rather than erroring.
- **Styling**: on first run, repo `style.css` is copied to `~/.config/goal-tracker/style.css` with `$VAR` env substitution (`string.Template.safe_substitute`) — it's read via a **relative path**, so first run must happen with CWD = repo root. After that, edits to the repo `style.css` don't affect an existing install; edit/delete the config copy. The CSS `@import`s `~/.cache/wal/gtk-theme.css` for pywal colors (`@background`, `@colorN`). `_watch_css` uses `Gio.FileMonitor`s on both files and debounces reloads (300 ms) so wallpaper changes re-theme live. Widgets are styled by `set_name(...)` IDs (e.g. `#main_task_box`, `#add_task_button`).
- The date/time entry box per task is hidden by default (`main()` hides them after `show_all()`) and toggled by clicking the datetime label.
