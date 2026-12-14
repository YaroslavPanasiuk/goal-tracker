# Goal Tracker

A small GTK4 desktop app for tracking goals against their deadlines. Each goal has a
progress/target pair and a start and end date. It shows two bars (work done vs. time
elapsed) and how far ahead or behind schedule you are. Goals can have subtasks. A parent's
progress is computed from its subtasks. It follows your Matugen colours and falls back to a
built-in palette.

<!-- screenshot: add docs/screenshot.png and link it here -->
*(Screenshot placeholder.)*

## Run and build

```sh
nix run                    # build and launch
nix build && ./result/bin/goal-tracker
nix develop                # dev shell: python, PyGObject, GTK4, pytest, ruff
python -m goal_tracker     # run from the repo inside the dev shell
nix flake check            # pytest (non-GUI) + ruff
pytest                     # all tests; GUI tests need a display (-m "not gui" to skip)
ruff check goal_tracker tests
```

## Reordering, subtasks and copying dates

- Drag a goal by the grip handle on its card to reorder goals. Subtasks have their own handle
  and can be reordered within their parent.
- The `+` button on a goal adds a subtask.
- The date picker has a copy button. It copies the date as `dd.mm.yyyy HH:MM` (or `dd.mm.yyyy`
  when there is no time), which you can paste into any date field.
- Click the date range label on a card to open the Start and End pickers.
- The small `+` button under the cards (or Ctrl+N) adds a new goal.

## Where data lives

- Goals: `$XDG_CONFIG_HOME/goal-tracker/tasks.json` (falls back to `~/.config/goal-tracker/`).
- Safety copies next to it: `tasks.json.v1-backup` (made when an old-format file is migrated),
  `tasks.json.corrupt-*` (unreadable file set aside), `tasks.json.partial-*` (copy made when some
  goals in a file could not be loaded).
- Colours: read from `$XDG_CACHE_HOME/matugen/gtk-theme.css` (Matugen), reloaded live when it changes.
  Without it, a built-in palette is used.

## Entering dates

Click a start or end chip, type, and press Enter. A live preview shows how the text was
understood. Anything unparseable, or an end before the start, is shown in red.

| Input | Meaning |
| --- | --- |
| `today`, `tomorrow`, `tmr` | that day |
| `mon` ... `sun` (also `monday`, `tues`, `thurs`, ...) | the next occurrence, today included |
| `next fri` | that weekday in the following Monday-Sunday week |
| `+3d`, `+2w`, `+1m`, `+1y`, `+6h` | offset from now (`h` is an exact offset and takes no time) |
| `in 3 days`, `in 2 weeks`, `in 1 month`, `in 1 year`, `in 5 hours` | same, spelled out |
| `31.12`, `31.12.2026`, `2026-12-31` | a date (without a year: the next time it occurs) |

A date can be followed by a time: `fri 18:00`, `tmr 9am`, `31.12 6:30pm`, `+2w 18`. A bare `HH`
is accepted only after a date. A time alone must be `HH:MM`, `9am` or `6:30pm`.

With no time, a start means 00:00 and an end means 23:59:59, and the chip hides those times.
The popover also has presets. Start: Now, Today, Tomorrow, Next Monday. End: Today, Tomorrow,
End of week, End of month, In 1 week, In 1 month, In 3 months, End of year.

## Customising the CSS

Copy `goal_tracker/data/style.css` to `$XDG_CONFIG_HOME/goal-tracker/style.css` and edit it.
Keep the first line, `/* goal-tracker-style: 2 */`. It marks the file as GTK4-compatible. A
`style.css` without it (for example one from the old GTK3 version) is renamed to
`style.css.gtk3-backup` and the packaged style is used. Edits are applied live.

If `style.css` is a symlink (for example managed by home-manager) it is never renamed. An
unmarked symlinked file is ignored and the app shows a warning at startup; update the
file for GTK4 and add the marker as its first line.
