# UI Simplification, Drag Reorder, Copy Dates Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Bring back the original calm card look while keeping subtasks, the quick date picker and undo. Add grip-handle drag reordering and copying dates to the clipboard.

**Architecture:**
- Pure ordering helpers go in a new gi-free module, `goal_tracker/order.py`.
- `DateTimeButton` gains a copy button. Its text comes from a pure `timefmt.format_copy`.
- `GoalCard` is restructured to the original layout:
  - grip, title, subtask `+` and `×` in the header
  - labels around two thin bars
  - a compact progress row with Time left
  - a date-range label that opens a popover holding the Start and End pickers
- Drag and drop uses a `Gtk.DragSource` on the grip and a `Gtk.DropTarget` per list: the window's goal list and each parent's subtask box.
- `style.css` is rewritten to the original look.

**Tech Stack:** Python 3.14, PyGObject, GTK 4.24, pytest, ruff, Nix flake.

**Spec:** `docs/superpowers/specs/2026-12-08-ui-simplify-design.md`

**Visual reference for the original look:**
- `git show e345000:style.css` (original CSS)
- `git show e345000:main.py` (original layout, `add_task`)
- Screenshot: `docs/superpowers/specs/2026-12-08-original-look.png`

## Global Constraints

- **Pure modules stay gi-free:** `model`, `timefmt`, `dateparse`, `storage`, `order`, and the pure parts of `theme`. The flake check runs `pytest -m "not gui"` headless.
- **Datetimes are always timezone-aware.**
- **No icon fonts.** Use symbolic icons, each with a tooltip:
  - grip: `list-drag-handle-symbolic`, "Drag to reorder"
  - subtask `+`: `list-add-symbolic`, "Add subtask"
  - delete: `window-close-symbolic`, "Delete goal" / "Delete subtask"
  - New goal: `list-add-symbolic`, "New goal (Ctrl+N)"
  - copy: `edit-copy-symbolic`, "Copy date"
- **Bar colours are fixed, not pywal:**
  - progress: `background-color: #3dcd39; background-image: linear-gradient(135deg, #0cea6a, #3dcd39, #8aea0c)`
  - time: `background-color: #c00d07; background-image: linear-gradient(135deg, #bd420e, #ec1717, #ea043d)`
  - progress bar on top with `border-radius: 6px 6px 0 0`, time bar below with `0 0 6px 6px`
- **Original card look:**
  - `border: 2px dashed @color3; border-radius: 10px; padding: 15px`
  - `background-image: linear-gradient(135deg, @color4a, @color5a, @color6a)`
  - title bold and large, transparent background, no frame
  - meta labels italic and small
  - compact-row labels monospace in `@cursor`
- **Delete `×`:** red `#ec1717`, hover `#660000`, no background.
- **New goal button:** small pill (`border-radius: 20px`), gradient `@color4, @color5, @color6`, icon only, left-aligned under the list. Never full width.
- **Stylesheet:** first line stays `/* goal-tracker-style: 2 */`. Use `em` sizes, no `*` font-size rule, no `caret-color: transparent`. Every `@colour` used must be defined in `fallback-colors.css`.
- **Drag rules:** a drag never moves an item between lists (goal ↔ subtask, or to another parent). After a drop the model order equals the widget order, and the result is saved.
- **Storage schema v2 is unchanged.**

## Review Focus

1. **Typing in the title or number fields must not start a drag:** text selection by mouse in the title entry, and clicking the +/− steppers, behave normally. Only the grip starts a drag. Manual check in Task 6, plus a test asserting the `DragSource` is attached only to the grip (Task 4).
2. **A drop onto its own slot, or the slot right after itself, is a no-op:** no reorder and no save. Tested in Task 1 (`move_to`) and Task 4.
3. **A subtask dragged onto the goal list, or onto another parent, is rejected:** the drop handler returns False and both models are unchanged. Tested in Task 4.
4. **Copy for an end-of-day deadline gives `dd.mm.yyyy`, and pasting it back restores 23:59:59:** tested in Task 2 (round-trip through `parse_when`).
5. **The nested popover (range label → popover → DateTimeButton popover) must open and apply:** choosing a preset in the inner picker updates the goal and both labels. Tested in Task 3.

---

### Task 1: `order` pure helpers

**Files:** Create `goal_tracker/order.py`, `tests/test_order.py`

**Interfaces:**
- Produces:
  - `move_to(items: list, from_index: int, slot: int) -> bool`
    - `slot` is the insertion gap in the ORIGINAL list (0..len).
    - Moves the item in place and returns True if the order changed.
    - `slot in (from_index, from_index + 1)` → no change, returns False.
    - IndexError if `from_index` is out of range.
  - `insertion_slot(y: float, midpoints: list[float]) -> int`
    - `midpoints` are each child's vertical centre, in list order.
    - Returns the number of midpoints `< y`.

- [ ] **Step 1: Write the failing tests:**

```python
def test_move_down():   l=[1,2,3,4]; assert move_to(l,0,3) and l==[2,3,1,4]
def test_move_to_end(): l=[1,2,3];   assert move_to(l,0,3) and l==[2,3,1]
def test_move_up():     l=[1,2,3,4]; assert move_to(l,3,1) and l==[1,4,2,3]
@pytest.mark.parametrize("slot",[1,2])
def test_noop_slots(slot): l=[1,2,3]; assert not move_to(l,1,slot) and l==[1,2,3]
def test_bad_index(): 
    with pytest.raises(IndexError): move_to([1],3,0)
def test_insertion_slot():
    m=[10.0,30.0,50.0]
    assert [insertion_slot(y,m) for y in (0,10.0,11,49,99)] == [0,0,1,2,3]
```

- [ ] **Step 2:** Run `nix develop -c pytest tests/test_order.py -v`. Expected: FAIL (ImportError).
- [ ] **Step 3:** Implement both functions.
- [ ] **Step 4:** Run the same command. Expected: PASS. Run `ruff check` too.
- [ ] **Step 5: Commit.** Message: `feat: pure reorder helpers`.

### Task 2: Copy date to the clipboard

**Files:**
- Modify: `goal_tracker/timefmt.py`, `goal_tracker/widgets/datetime_button.py`
- Test: `tests/test_timefmt.py`, `tests/test_widgets.py`

**Interfaces:**
- Consumes: `Edge`, `parse_when` (dateparse).
- Produces:
  - `format_copy(dt: datetime, edge: Edge) -> str`. Returns `"%d.%m.%Y %H:%M"` with zero-padded fields. Returns just `"%d.%m.%Y"` when the time is hidden by the same rule `format_point` uses: START at 00:00, END at 23:59.
  - `DateTimeButton.copy_to_clipboard() -> str`. Sets the display clipboard and returns the text.
  - A copy button (`edit-copy-symbolic`, tooltip "Copy date") on the popover's time row, exposed as `_copy_btn`. Clicking it copies, then briefly changes its tooltip to "Copied" (no popdown).

- [ ] **Step 1: Write the failing tests:**

```python
def test_format_copy(now):
    d=lambda *a: datetime(*a, tzinfo=now.tzinfo)
    assert format_copy(d(2026,11,8,15,49), Edge.END) == "08.11.2026 15:49"
    assert format_copy(d(2026,11,8,23,59,59), Edge.END) == "08.11.2026"
    assert format_copy(d(2026,11,8,0,0), Edge.START) == "08.11.2026"
    assert format_copy(d(2026,11,8,0,0), Edge.END) == "08.11.2026 00:00"

def test_format_copy_round_trips(now):
    for dt, edge in [(datetime(2027,1,5,23,59,59,tzinfo=now.tzinfo), Edge.END),
                     (datetime(2027,1,5,18,30,tzinfo=now.tzinfo), Edge.END),
                     (datetime(2027,1,5,0,0,tzinfo=now.tzinfo), Edge.START)]:
        assert parse_when(format_copy(dt, edge), now, edge) == dt
```

  Add a gui test, `test_copy_button_sets_clipboard`. Clicking `_copy_btn` (`emit("clicked")`) makes `self.get_clipboard().read_text_async` yield `"08.11.2026"` for an END value of 8 Nov 2026 23:59:59. Iterate the main context until the callback fires, with a 2 s timeout.

- [ ] **Step 2:** Run `nix develop -c pytest tests/test_timefmt.py tests/test_widgets.py -v`. Expected: new tests FAIL.
- [ ] **Step 3:** Implement `format_copy` and the button. Use `self.get_clipboard().set(text)`.
- [ ] **Step 4:** Run it again. Expected: PASS (gui tests run, not skipped).
- [ ] **Step 5: Commit.** Message: `feat: copy date to clipboard from the date picker`.

### Task 3: GoalCard original layout and stylesheet

**Files:**
- Modify: `goal_tracker/widgets/goal_card.py`, `goal_tracker/data/style.css`, `goal_tracker/data/fallback-colors.css` (only if new colour names are used), `tests/test_widgets.py`

**Interfaces:**
- Consumes: `DateTimeButton` (Task 2), `format_range`, `format_duration`, `format_duration_coarse`, `remaining_text`, `format_number`.
- Produces: `GoalCard(goal, is_subtask=False, clock=...)`, keeping:
  - `refresh(now)`, `restore_subtask(goal, index)`
  - signals `edited`, `delete-requested`, `subtask-deleted`
  - exposed child attributes: `_name`, `_progress_spin`, `_target_spin`, `_progress_bar`, `_time_bar`, `_time_label`, `_schedule_label`, `_remaining_label`, `_start_btn`, `_end_btn`, `_subtask_cards`, `_average_label`

  It also adds:
  - `_grip` (Gtk.Image `list-drag-handle-symbolic` with class `grip`; inert in this task)
  - `_add_sub_btn` (top-level only, else None)
  - `_delete_btn`
  - `_range_btn` (a flat `Gtk.MenuButton` whose label is `format_range(start, end, now)` with class `date-range`)
  - `_percent_label`, `_time_percent_label`
  - `_subtasks_toggle` (top-level only)

  It REMOVES the `card` action group, the ⋮ menu and the `move-requested` signal. The window's connection to `move-requested` must be removed in this task too, so the app still runs. Move handling returns via drag in Task 4.

Layout, top to bottom:
1. **Header:** `[grip] [title entry, hexpand] [+ (top-level only)] [×]`.
2. **Upper labels:** progress % (left), schedule label (centre, hexpand), `remaining_text` (right).
3. **Bars:** the progress bar, then the time bar.
4. **Lower labels:** time % (left) and `_range_btn` (right).
   - `_range_btn`'s popover holds a grid: `Start [_start_btn]` / `End [_end_btn]`.
   - The range label and both chips update on `value-changed`.
   - INVALID state: the range button gets class `error`, its tooltip is "End is before start", and both chips are `set_error(True)`.
5. **Compact row:**
   - `Current progress: [spin]`, `Goal: [spin]`, `Time left: …` in monospace (`.mono`). NOT_STARTED shows "Starts in X", ENDED shows "Ended".
   - When the goal has subtasks, the two spins and their captions are hidden and `_average_label` "Average of N subtasks" is shown instead.
6. **Subtasks (top-level only):**
   - `_subtasks_toggle` is a flat button "N subtasks ▾/▸", hidden when N = 0, with the expanded state kept in `_EXPANDED`.
   - A `Gtk.Revealer` holds the `.subtasks` box.
   - Subtask cards use the same layout with class `subtask-card` (lighter, smaller padding, 24 px indent) and no `+`.

**Behaviour:**
- The subtask `+` calls the existing `_add_subtask()`, which expands the toggle.
- `×` emits `delete-requested`.
- Everything else (spin locale handling, the `_syncing` guard, refresh never raising, the popover-open guard) is unchanged.

**Stylesheet:** rewrite `style.css` to the original look per Global Constraints.
- Keep the classes the window uses: `goal-tracker`, `add-goal`, `undo-bar`, `warning-bar`, `error`.
- Delete the rules for removed widgets.
- `.grip` is `opacity: 0.35`, rising to `0.9` on `:hover`.
- Spin `button.up`/`button.down` use `shade(@color1, 1.1)` / `shade(@color1, 0.9)`, as in the original.

- [ ] **Step 1: Update and write the failing gui tests:**
  - `test_header_has_no_menu`: the card has no `Gtk.MenuButton` except `_range_btn`, and `card.get_action_group("card")` is None.
  - `test_add_subtask_button_only_on_top_level`: `_add_sub_btn` exists on top level and is None on subtasks. Clicking it adds a subtask.
  - `test_range_label_and_nested_picker`:
    1. Emit `clicked` on a preset inside `_end_btn` (via `_end_btn._presets_box`).
    2. Assert `goal.end` changed.
    3. Assert `_range_btn.get_label() == format_range(goal.start, goal.end, NOW)`.
  - `test_invalid_range_marks_range_button`
  - `test_average_label_for_parent`
  - Adapt existing GoalCard tests that used the removed menu or move actions. Delete the move tests; Task 4 replaces them.
- [ ] **Step 2:** Run `nix develop -c pytest tests/test_widgets.py -v`. Expected: new tests FAIL.
- [ ] **Step 3:** Implement the layout and rewrite `style.css`. Remove the `move-requested` connection in `window.py`.
- [ ] **Step 4:** Run `nix develop -c pytest -q` and `ruff check goal_tracker tests`. Expected: all pass.

  Then run the GTK parse check:
  ```
  nix develop -c python -c "import gi;gi.require_version('Gtk','4.0');from gi.repository import Gtk;from goal_tracker.theme import *;p=Gtk.CssProvider();p.connect('parsing-error',lambda *a:print('ERR',a[2].message));p.load_from_string(build_css(*read_css_sources()))"
  ```
  Use a scratch `XDG_CONFIG_HOME` so the user's style.css isn't read. Expected: no `ERR`.
- [ ] **Step 5: Commit.** Message: `feat: restore original card layout and styling`.

### Task 4: Drag-and-drop reordering

**Files:**
- Modify: `goal_tracker/widgets/goal_card.py`, `goal_tracker/window.py`
- Create: `goal_tracker/widgets/reorder.py`
- Test: `tests/test_widgets.py`, `tests/test_window.py`

**Interfaces:**
- Consumes: `move_to`, `insertion_slot` (Task 1); `GoalCard._grip` (Task 3).
- Produces in `goal_tracker/widgets/reorder.py`:
  - `attach_drag_source(grip: Gtk.Widget, card: Gtk.Widget, goal_id: str) -> Gtk.DragSource`
    - The content provider carries `goal_id` as a string, actions MOVE.
    - The drag icon is a `Gtk.WidgetPaintable` of the card.
    - Adds class `dragging` to the card during the drag.
  - `attach_drop_target(box: Gtk.Box, cards: Callable[[], list[Gtk.Widget]], move: Callable[[str, int], bool]) -> Gtk.DropTarget`
    - Accepts `str` with MOVE.
    - On `motion`, computes the slot from the card midpoints (`compute_bounds` relative to the box) via `insertion_slot`. It shows the indicator by adding class `drop-above` to the card at that slot, or `drop-below` to the last card, clearing the others. `leave` clears them.
    - On `drop`, calls `move(goal_id, slot)` and returns its result.
- Produces:
  - `GoalCard.move_subtask(goal_id: str, slot: int) -> bool`. Returns False if `goal_id` is not one of its subtasks. Otherwise it applies `move_to` to `goal.subtasks` and `_subtask_cards`, reorders the widgets, emits `edited` if anything changed, and returns True.
  - `MainWindow.move_goal(goal_id: str, slot: int) -> bool`. Same rules for top-level goals; it calls `schedule_save()` if anything changed.

Wiring:
- Each `GoalCard` attaches the drag source to `_grip` only.
- The window attaches a drop target to `self._list`.
- Each top-level card attaches one to its `.subtasks` box.

Returning False when the id isn't in that list is what rejects cross-list drops.

CSS: add `.drop-above { box-shadow: inset 0 3px 0 @color1; }`, `.drop-below { box-shadow: inset 0 -3px 0 @color1; }` and `.dragging { opacity: 0.5; }`.

- [ ] **Step 1: Write the failing tests:**
  - `test_move_goal_reorders_model_widgets_and_saves`: 3 goals, `move_goal(ids[0], 3)` → order `[1, 2, 0]` in `_goals`, in `_cards` and in the `_list` child order. Exactly 1 save after the debounce (monkeypatch `storage.save`).
  - `test_move_goal_noop_slot_does_not_save`: `move_goal(ids[1], 2)` returns False and nothing is saved.
  - `test_move_goal_rejects_subtask_id`: a subtask's id returns False and nothing changes.
  - `test_move_subtask_reorders_and_rejects_foreign`: `move_subtask` on a parent with 3 subtasks reorders and emits `edited` once. The id of another parent's subtask returns False.
  - `test_drag_source_only_on_grip`: only `_grip` has a `Gtk.DragSource` controller (iterate `observe_controllers()` on the card, the name entry and the spins).
- [ ] **Step 2:** Run `nix develop -c pytest tests/test_widgets.py tests/test_window.py -v`. Expected: new tests FAIL.
- [ ] **Step 3:** Implement `reorder.py`, `move_subtask`, `move_goal` and the wiring. Remove the old move-up/down code paths.
- [ ] **Step 4:** Run `nix develop -c pytest -q` and `ruff check goal_tracker tests`. Expected: all pass.
- [ ] **Step 5: Commit.** Message: `feat: drag-and-drop reordering via grip handle`.

### Task 5: Small New goal button, docs, home-manager stylesheet

**Files:**
- Modify: `goal_tracker/window.py`, `README.md`, `CLAUDE.md`, `/home/yaros/nixos/hosts/default/home-manager/goal-tracker/style.css` (outside the repo: copy the packaged file over it, don't commit there)

**Interfaces:** consumes `style.css` `.add-goal` (Task 3).

- [ ] **Step 1:** In `window.py`, the New goal button becomes an icon-only `Gtk.Button(icon_name="list-add-symbolic", tooltip_text="New goal (Ctrl+N)")` with class `add-goal` and `halign=START`, in the original position directly under the cards inside the scrolled list. Adjust the existing window tests if they look the button up.
- [ ] **Step 2: Docs.** Update the README (drag handle, copy button, subtask `+`) and the CLAUDE.md architecture line for `order.py` / `widgets/reorder.py`.
- [ ] **Step 3: Verify.** Run `nix develop -c pytest -q`, `ruff check` and `nix flake check` (`git add` first). Then take a screenshot:
  1. Copy `~/.config/goal-tracker` to a scratch `XDG_CONFIG_HOME` and delete `style.css` from the copy.
  2. Run `timeout 12 nix develop -c python -m goal_tracker` from there.
  3. Find the window with `hyprctl clients -j` (class `io.github.YaroslavPanasiuk.GoalTracker`).
  4. Capture it with `$(nix build --no-link --print-out-paths nixpkgs#grim)/bin/grim -g "x,y wxh" <scratch>/after.png`.
  5. Report the screenshot path.
  Never run against the real `~/.config`.
- [ ] **Step 4:** Copy `goal_tracker/data/style.css` to `/home/yaros/nixos/hosts/default/home-manager/goal-tracker/style.css`.
- [ ] **Step 5: Commit** (repo only). Message: `feat: small New goal button; docs`.

### Task 6: Manual check by the controller (no subagent)

- [ ] Compare the Task 5 screenshot with `docs/superpowers/specs/2026-12-08-original-look.png`: layout, bar colours and button size.
- [ ] Ask the user to try dragging and text selection in the real app after their rebuild (Review Focus 1).
