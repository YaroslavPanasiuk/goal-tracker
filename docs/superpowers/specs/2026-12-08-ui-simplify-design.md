# UI simplification, drag reorder, copy dates — design

## Intent

The GTK4 overhaul made each goal card busy: boxed title, wide steppers, a separate Start/End row, a ⋮ menu, pywal-tinted bars, and a full-width "New goal" bar that pulls attention. The user wants the original, calmer look back while keeping the new features: subtasks, the quick date picker and undo. They also want faster reordering and a way to copy dates.

## Goals

- Restore the original card layout and look (reference: the GTK3 app at commit `e345000`, `main.py` + `style.css`):
  - plain bold title
  - two thin stacked bars: progress on top in green `#0cea6a → #3dcd39 → #8aea0c`, time below in red `#bd420e → #ec1717 → #ea043d`, both with 6 px rounded outer corners
  - small italic labels: progress % at top left, "Behind/Ahead of schedule by …" at top centre, "N steps left" at top right, time % at bottom left, date range at bottom right
  - one compact row: `Current progress: [n −+]   Goal: [n −+]   Time left: …` in monospace
- "New goal" becomes the original small rounded `+` button under the list.
- The ⋮ menu is removed. The header holds only:
  - a small `+` button that adds a subtask (top-level goals only)
  - the small red `×` delete button
- Reorder by dragging a grip handle (⠿) at the left of each title:
  - goals within the goal list, subtasks within their parent
  - a drop indicator line shows the target slot
  - the handle is dim until hovered
- Copy dates to the clipboard as text:
  - each Start/End picker popup gets a copy button
  - it copies `dd.mm.yyyy HH:MM`, or just `dd.mm.yyyy` when the time is hidden (start 00:00 / end 23:59)
  - `parse_when` already accepts both formats, so pasting into any date entry works

## Non-goals

- No new data fields. Storage schema v2 is unchanged.
- No drag between levels: a goal cannot become a subtask and a subtask cannot change parent.
- No GTK3 revert. This stays GTK4.

## Anti-goals

- Anything that makes the card busier than the original.
- A drag that interferes with text selection or the +/− steppers.

## Approaches considered (for drag)

1. **Grip handle (chosen):** a `Gtk.DragSource` lives only on the handle, so entries and steppers keep their normal gestures. Costs one small dim icon per card.
2. **Whole-card drag (rejected):** GTK4 drag gestures on a parent compete with child entries and buttons, so editing becomes unreliable.

## Decided

- **Dates:** the date-range label (bottom right of the bars, original wording) is the only date display. Clicking it opens one popover holding the existing Start and End `DateTimeButton` pickers. The separate Start/End row goes away. An invalid range still shows "End is before start" in the error style.
- **Bar colours:** fixed green and red as in the original, not following pywal. Card border, background, text and buttons still use pywal, as the original did.
- **Parent goals:** the compact row shows `Average of N subtasks` instead of the steppers, as now.
- **Subtasks:** indented below their parent as smaller cards in the same compact layout, collapsible via a quiet "N subtasks" toggle (my call). Subtasks have no subtask `+`.
- **Drag mechanics:** `Gtk.DragSource` on the handle carries the goal id. A `Gtk.DropTarget` on each list (the goal list and each parent's subtask box) computes the insertion index from the pointer y. Drops are rejected across lists. After a drop, the model list is reordered and saved.
- **Copy:** uses `Gdk.Clipboard.set(text)` from the widget's display clipboard. A brief "Copied" tooltip or label flash is enough feedback.
- **Stylesheet:** the packaged `goal_tracker/data/style.css` is rewritten to the original look. Because the user's home-manager copy at `/home/yaros/nixos/hosts/default/home-manager/goal-tracker/style.css` overrides it, that file is updated to the new packaged CSS afterwards. It keeps the `/* goal-tracker-style: 2 */` marker.

## Left to the builder

- Exact widget nesting and class names, as long as `style.css` and the widgets agree.
- Removing now-dead code: the menu action group and the move-up/down actions. Window move handling switches to drop-based reordering.
- Updating gui tests:
  - drop reorder: emulate by calling the drop handler with an index
  - subtask `+`
  - copy (assert clipboard text)
  - absence of the menu
