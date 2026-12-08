# Goal Tracker Overhaul (GTK4, subtasks, quick date entry) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix every issue from the 2026-12-08 repository review, port the app from GTK3 to GTK4, add a two-level goal → subtask hierarchy, and replace the four free-text date/time fields with a fast date picker.

**Architecture:** Split the single `main.py` into a `goal_tracker` package: pure, unit-tested logic (`model`, `timefmt`, `dateparse`, `storage`, `theme` CSS assembly) and thin GTK4 widgets (`DateTimeButton`, `GoalCard`, window, `Gtk.Application`). The model is the source of truth; widgets render it and write user edits back into it. Plain GTK4, **no libadwaita**: libadwaita restyles everything and would fight the pywal CSS.

**Tech Stack:** Python 3.13, PyGObject 3.58, GTK 4.24 (nixpkgs), pytest, ruff, Nix flake.

**Spec:** this plan carries its own spec. It comes from the review in the planning conversation plus these decisions by the user:
- A parent's progress is the **average of its subtasks' fractions**. While a goal has subtasks, its own progress/target fields are read-only.
- Subtasks have **their own start/end, defaulting to the parent's** when created. Each subtask gets its own time bar and ahead/behind label.
- **Port to GTK4** as part of this plan.

## Global Constraints

- Exactly two levels: goals and subtasks. Subtasks can't have subtasks.
- Config directory: `$XDG_CONFIG_HOME/goal-tracker`, falling back to `~/.config/goal-tracker`. Cache: `$XDG_CACHE_HOME`, falling back to `~/.cache`. Pywal file: `<cache>/wal/gtk-theme.css`.
- Application ID: `io.github.YaroslavPanasiuk.GoalTracker`. Use it in `Gtk.Application`, as the `.desktop` file name, and for `StartupWMClass`.
- Data file `tasks.json`, schema `{"version": 2, "goals": [...], "window": {"width": int, "height": int}}`. Each goal is `{"id": str (uuid4 hex), "name": str, "progress": float, "target": float, "start": ISO-8601 with UTC offset, "end": ISO-8601 with UTC offset, "subtasks": [...]}`. Subtasks use the same shape with `"subtasks": []`.
- Datetimes in memory are always timezone-aware (`datetime.now().astimezone()`). Never create a naive datetime.
- No new runtime dependencies beyond PyGObject and GTK4. Natural-language date parsing is written in-house.
- Pure modules (`model`, `timefmt`, `dateparse`, `storage`, and `theme.build_css`/`theme.migrate_user_css`) must not import `gi`. Only then can `nix flake check` run their tests headless.
- No icon fonts. Use symbolic icon names (`list-add-symbolic`, `user-trash-symbolic`, `open-menu-symbolic`, `x-office-calendar-symbolic`), each with a tooltip.
- Tests use a fixed "now": `NOW = datetime(2026, 12, 8, 10, 0, tzinfo=timezone(timedelta(hours=2)))`, a Tuesday. Put it in `tests/conftest.py`.

## Review Focus

1. **The user's existing v1 `~/.config/goal-tracker/tasks.json` (3 goals, string fields, `dd.mm.yyyy`) must migrate with nothing lost.** Before the first v2 write, the original is copied to `tasks.json.v1-backup`. Tested in Task 4.
2. **The user's customised GTK3 `~/.config/goal-tracker/style.css`** (it already has a `style.css.backup` sibling) must not be silently deleted. It is renamed to `style.css.gtk3-backup` and the app falls back to the packaged GTK4 stylesheet. Tested in Task 6.
3. **The pywal file is missing at startup, or replaced while the app runs.** The app must start with the fallback colours and pick up new colours within ~300 ms. Tested in Task 6 (`build_css` with `None`) and checked by hand in Task 9.
4. **Edge cases in parent progress:** a subtask with target 0 or end ≤ start must not produce NaN, and removing the last subtask makes the parent's own fields editable again. Tested in Task 3.
5. **Date input that is impossible or past a month's end:** `31.02` is rejected, not rolled over; `+1m` from 31 Jan lands on 28 Feb; an end before its start is shown as an error state, not a negative bar. Tested in Tasks 3 and 5.

## How the review items map to tasks

| Review item | Task |
|---|---|
| Crash on missing `style.css` / missing pywal / hardcoded `/home/$USER` (bugs 1–2) | 6, 10 |
| Goal 0 kills the timer (3), goal-0 stale label (8), before-start time left (9) | 2, 3 |
| Corrupt JSON wiped (4), non-atomic writes (5), bad ids/types crash (12) | 4 |
| Leaked timers (6), one timer per task | 9 (single window timer) |
| Two instances (7), window size | 9 |
| Collapsing editors (10): the hide/show date box is removed entirely | 8 |
| Cap of 100 000 / integers only / spin text vs value (11) | 8 |
| Code-quality items: god-method, widget names, dead code, imports, `value-changed`, XDG | 2–9 (the rewrite) |
| Data format: numbers as strings, no timezone | 3, 4 |
| UX: delete undo, icon glyphs, caret, font scaling, hardcoded colours, reordering, defaults | 6, 8, 9 |
| Packaging: `setup.py`, flake, desktop, `tasks.json`, LICENSE, README, lock, tests/lint | 1, 10 |

## File Structure

```
goal_tracker/
  __init__.py          version string
  __main__.py          main() -> int; python -m goal_tracker
  model.py             Goal dataclass, derived fractions/status, new_goal/new_subtask
  timefmt.py           duration/number/range formatting
  dateparse.py         parse_when(), presets
  storage.py           paths, load/save, v1 migration, atomic write
  theme.py             build_css, migrate_user_css (pure) + ThemeManager (GTK)
  app.py               GoalTrackerApp(Gtk.Application)
  window.py            MainWindow: list, single timer, debounced save, undo bar
  widgets/
    __init__.py
    datetime_button.py DateTimeButton (MenuButton + popover picker)
    goal_card.py       GoalCard (one goal or subtask)
  data/
    style.css          GTK4 stylesheet; first line "/* goal-tracker-style: 2 */"
    fallback-colors.css @define-color for every colour name style.css uses
tests/
  conftest.py  test_timefmt.py  test_model.py  test_storage.py
  test_dateparse.py  test_theme.py  test_widgets.py (marked gui)
pyproject.toml  LICENSE  README.md  flake.nix  io.github.YaroslavPanasiuk.GoalTracker.desktop
```

Removed: `main.py` (Task 9), `setup.py`, the tracked `tasks.json` and `goal-tracker.desktop` (Task 1/10). `style.css` moves to `goal_tracker/data/style.css` (Task 6).

---

### Task 1: Tooling skeleton

**Files:**
- Create: `pyproject.toml`, `goal_tracker/__init__.py`, `tests/conftest.py`, `LICENSE`
- Modify: `flake.nix` (devShell only), `.gitignore`
- Delete: `setup.py`; untrack `tasks.json` (`git rm --cached`, keep it on disk)

**Interfaces:**
- Produces: `goal_tracker.__version__ = "0.2.0"`; `tests/conftest.py` fixture `now() -> datetime` returning `NOW` (see Global Constraints), plus the module constant `NOW`.

- [ ] **Step 1:** Write `pyproject.toml`:
  - setuptools build backend; project `goal-tracker` 0.2.0, `requires-python >=3.11`, `dependencies = ["PyGObject>=3.50"]`, script `goal-tracker = "goal_tracker.__main__:main"`
  - package data `goal_tracker/data/*.css`
  - `[tool.ruff]` with `line-length = 100` and rules `E,F,I,B,UP`
  - `[tool.pytest.ini_options]` with `markers = ["gui: needs a display"]`
- [ ] **Step 2:** devShell in `flake.nix`: replace `gtk3` with `gtk4`, and add `python.pkgs.pytest`, `pkgs.ruff` and `python.pkgs.setuptools`. Leave the package output alone until Task 10.
- [ ] **Step 3:** Add MIT `LICENSE` (copyright Yaroslav Panasiuk 2025–2026). Add `result`, `*.egg-info`, `.pytest_cache`, `.ruff_cache` to `.gitignore`.
- [ ] **Step 4: Verify.** Run `nix develop -c sh -c 'pytest -q; ruff check goal_tracker tests'`. Expected: pytest reports "no tests ran" (exit 5 is fine here) and ruff reports no errors.
- [ ] **Step 5: Commit.** Message: `chore: package skeleton, pytest/ruff, drop stale setup.py and tracked tasks.json`.

### Task 2: `timefmt`, the formatting helpers

**Files:** Create `goal_tracker/timefmt.py`, `tests/test_timefmt.py`

**Interfaces:**
- Produces:
  - `format_duration(seconds: float) -> str`: units `y mo d h min s`, years = 365 d, months = 30 d. Drop zero units, show `0s` for anything under 1 s, take abs of negatives.
  - `format_duration_coarse(seconds: float) -> str`: same, but seconds trimmed to whole minutes (this replaces `trim_seconds`).
  - `format_number(x: float) -> str`: drop trailing zeros, max 2 decimals.
  - `remaining_text(progress: float, target: float) -> str`
  - `format_range(start: datetime, end: datetime, now: datetime) -> str`

- [ ] **Step 1: Write the failing tests.**

```python
def test_format_duration():
    assert format_duration(0) == "0s"
    assert format_duration(59) == "59s"
    assert format_duration(3600 + 61) == "1h 1min 1s"
    assert format_duration(400 * 86400) == "1y 1mo 5d"
    assert format_duration(-90) == "1min 30s"

def test_format_duration_coarse():
    assert format_duration_coarse(119) == "1min"
    assert format_duration_coarse(30) == "0s"

def test_format_number():
    assert format_number(10.0) == "10"
    assert format_number(2.5) == "2.5"
    assert format_number(1 / 3) == "0.33"

def test_remaining_text():
    assert remaining_text(4, 5) == "1 step left"
    assert remaining_text(1, 5) == "4 steps left"
    assert remaining_text(2.5, 5) == "2.5 steps left"
    assert remaining_text(5, 5) == "Goal reached"
    assert remaining_text(0, 0) == "Goal reached"

def test_format_range(now):
    d = lambda *a: datetime(*a, tzinfo=now.tzinfo)
    assert format_range(d(2026,12,8,9,0), d(2026,12,8,18,0), now) == "Tue 8 Dec 09:00 – 18:00"
    assert format_range(d(2026,12,8,0,0), d(2026,12,11,23,59,59), now) == "Tue 8 Dec – Fri 11 Dec"
    assert format_range(d(2026,12,8,9,0), d(2027,1,5,18,0), now) == "Tue 8 Dec 2026 09:00 – Tue 5 Jan 2027 18:00"
```

`format_range` rules:
- Hide a time when it is `00:00` on a start or `23:59(:59)` on an end.
- Show the year on both sides only when start and end fall in different years, or when either is outside `now`'s year.
- Use English day and month abbreviations from fixed tables, not `strftime`. The machine locale is Ukrainian.

- [ ] **Step 2:** Run `nix develop -c pytest tests/test_timefmt.py -v`. Expected: FAIL (ImportError).
- [ ] **Step 3:** Implement the five functions with the signatures above.
- [ ] **Step 4:** Run the same command. Expected: PASS.
- [ ] **Step 5: Commit.** Message: `feat: timefmt helpers`.

### Task 3: `model`, Goal and derived values

**Files:** Create `goal_tracker/model.py`, `tests/test_model.py`

**Interfaces:**
- Consumes: nothing.
- Produces:

```python
class TimeState(Enum): NOT_STARTED, RUNNING, ENDED, INVALID   # INVALID: end <= start

@dataclass
class Goal:
    id: str; name: str; progress: float; target: float
    start: datetime; end: datetime
    subtasks: list["Goal"] = field(default_factory=list)
    def has_subtasks(self) -> bool
    def progress_fraction(self) -> float      # [0,1]; mean of subtasks' fractions if has_subtasks; target<=0 -> 1.0
    def time_fraction(self, now) -> float     # [0,1]; 0.0 when INVALID
    def time_state(self, now) -> TimeState
    def seconds_until_start(self, now) -> float
    def seconds_left(self, now) -> float      # max(0, end-now)
    def schedule_delta(self, now) -> float | None
        # (progress_fraction - time_fraction) * duration_seconds; None if INVALID or NOT_STARTED
    def add_subtask(self, child: "Goal", index: int | None = None) -> None
        # ValueError if child.has_subtasks()

def new_goal(now: datetime) -> Goal       # name "New goal", progress 0, target 10, start=now,
                                          # end = (now + 7 days) at 23:59:59, uuid4().hex id
def new_subtask(parent: Goal) -> Goal     # name "New subtask", start/end copied from parent, target 10
def default_end(now: datetime) -> datetime
```

The model can't tell on its own whether a goal is a subtask. Depth is enforced in two places: by `add_subtask` here, and by the UI never offering "Add subtask" on a subtask card (Task 8).

- [ ] **Step 1: Write the failing tests** (`now` fixture; helper `g(**kw)` builds a Goal with defaults start=NOW-1d, end=NOW+1d, target 10):

```python
def test_progress_fraction_basic_and_clamped():
    assert g(progress=5).progress_fraction() == 0.5
    assert g(progress=15).progress_fraction() == 1.0
    assert g(progress=0, target=0).progress_fraction() == 1.0

def test_parent_is_mean_of_subtasks():
    p = g(progress=0)
    p.add_subtask(g(progress=10)); p.add_subtask(g(progress=0)); p.add_subtask(g(progress=0, target=0))
    assert p.progress_fraction() == pytest.approx(2 / 3)

def test_removing_last_subtask_restores_own_progress():
    p = g(progress=3); s = g(); p.add_subtask(s); p.subtasks.remove(s)
    assert p.progress_fraction() == 0.3

def test_two_levels_only():
    c = g(); c.add_subtask(g())
    with pytest.raises(ValueError): g().add_subtask(c)

def test_time_states(now):
    assert g(start=now + H, end=now + 2*H).time_state(now) is TimeState.NOT_STARTED
    assert g().time_state(now) is TimeState.RUNNING
    assert g(start=now - 2*H, end=now - H).time_state(now) is TimeState.ENDED
    assert g(start=now, end=now).time_state(now) is TimeState.INVALID
    assert g(start=now, end=now - H).time_fraction(now) == 0.0

def test_schedule_delta(now):
    x = g(start=now - 5*H, end=now + 5*H, progress=7)        # 70% done, 50% elapsed
    assert x.schedule_delta(now) == pytest.approx(0.2 * 10 * 3600)
    assert g(start=now + H, end=now + 2*H).schedule_delta(now) is None
    assert g(start=now, end=now).schedule_delta(now) is None

def test_new_goal_and_subtask_defaults(now):
    n = new_goal(now)
    assert n.start == now and n.end == datetime(2026,12,15,23,59,59, tzinfo=now.tzinfo)
    s = new_subtask(n)
    assert (s.start, s.end) == (n.start, n.end) and s.id != n.id
```

`H = timedelta(hours=1)`

- [ ] **Step 2:** Run `nix develop -c pytest tests/test_model.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implement `model.py` to the interface above.
- [ ] **Step 4:** Run it again. Expected: PASS.
- [ ] **Step 5: Commit.** Message: `feat: Goal model with subtasks and schedule maths`.

### Task 4: `storage`, safe load/save and v1 migration

**Files:** Create `goal_tracker/storage.py`, `tests/test_storage.py`

**Interfaces:**
- Consumes: `Goal` (Task 3).
- Produces:

```python
def config_dir() -> Path          # XDG rule from Global Constraints; does NOT create it
def data_path() -> Path           # config_dir() / "tasks.json"

@dataclass
class LoadResult:
    goals: list[Goal]
    window: tuple[int, int] | None
    warning: str | None           # shown to the user by the window (Task 9)
    migrated_from_v1: bool

def load(path: Path) -> LoadResult
def save(path: Path, goals: list[Goal], window: tuple[int, int] | None) -> None
def goals_to_json(goals, window) -> dict
def goals_from_json(data) -> tuple[list[Goal], tuple[int,int] | None]   # raises ValueError on wrong shape
```

Rules:
- **Missing file** → empty result, no warning.
- **Unreadable JSON or wrong shape** → rename the file to `tasks.json.corrupt-YYYYmmdd-HHMMSS` and return an empty list. The warning names the backup file.
- **v1 input** (a top-level list) is converted:
  - `goal` → `target`
  - numeric strings → float; empty or invalid → 0 progress and 10 target
  - `dd.mm.yyyy` + `HH:MM:SS` → local aware datetime; unparseable → `new_goal` defaults
  - new uuid ids
  - Before returning, copy the original to `tasks.json.v1-backup`, unless that file already exists.
- **v2 input:** entries that fail to parse are skipped and counted in the warning; the others load. Subtasks nested deeper than level 2 are promoted to subtasks of the same top-level goal, keeping their order.
- **`save`** creates the parent directory, writes `tasks.json.tmp`, calls `flush`/`fsync`, then `os.replace` onto the target. Output uses `indent=2, ensure_ascii=False`.

- [ ] **Step 1: Write the failing tests** using `tmp_path` and `monkeypatch.setenv("XDG_CONFIG_HOME", ...)`:
  - `test_config_dir_respects_xdg` and `test_config_dir_default` (with `HOME` unset from XDG)
  - `test_roundtrip`: a goal with 2 subtasks plus window `(800, 600)`. After save then load, the goals compare equal (dataclass eq), including tz offsets.
  - `test_v1_migration`: write the exact v1 sample below and load it. Assert `migrated_from_v1`, 2 goals, `goals[0].target == 80.0`, `goals[0].start == datetime(2002,2,19,9,35,4).astimezone()`, `goals[1].name == "Поприбирати"`, and that `tasks.json.v1-backup` exists with the original bytes.
  - `test_corrupt_file_is_backed_up_not_overwritten`: file content `"{not json"`. Assert `goals == []`, the warning contains `"corrupt-"`, a `tasks.json.corrupt-*` file holds the original bytes, and `tasks.json` no longer exists.
  - `test_wrong_shape_is_corrupt`: `{"version": 2, "goals": 5}` behaves as corrupt.
  - `test_bad_entry_skipped`: v2 with one goal whose `start` is `"nope"`. One goal loads and the warning mentions `1`.
  - `test_deep_nesting_promoted`: a goal → sub → subsub file loads as a goal with 2 subtasks in the order [sub, subsub].
  - `test_save_is_atomic`: monkeypatch `json.dump` to raise after the file is opened. The previous `tasks.json` is unchanged and no `.tmp` file is left behind (clean it up in `finally`).

v1 sample (the user's real format):
```json
[{"id":1,"name":"My ultimate life goal","progress":"23","goal":"80","start_date":"19.02.2002","start_time":"09:35:04","end_date":"23.08.2082","end_time":"12:35:04"},
 {"id":2,"name":"Поприбирати","progress":"1","goal":"5","start_date":"23.08.2025","start_time":"12:37:21","end_date":"23.08.2025","end_time":"19:00:00"}]
```

- [ ] **Step 2:** Run `nix develop -c pytest tests/test_storage.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implement `storage.py` to the interface and rules above.
- [ ] **Step 4:** Run it again. Expected: PASS.
- [ ] **Step 5: Commit.** Message: `feat: versioned atomic storage with v1 migration and corrupt-file backup`.

### Task 5: `dateparse`, quick date entry

**Files:** Create `goal_tracker/dateparse.py`, `tests/test_dateparse.py`

**Interfaces:**
- Produces:

```python
class Edge(Enum): START, END
def parse_when(text: str, now: datetime, edge: Edge) -> datetime | None
def presets(now: datetime, edge: Edge) -> list[tuple[str, datetime]]
def add_months(dt: datetime, n: int) -> datetime     # clamps the day to the month's length
```

Grammar (case-insensitive, surrounding whitespace ignored):
- A **date part** is optional. If there is no date part:
  - a bare time means today, or tomorrow if that time has already passed and `edge is END`;
  - an empty string → `None`.
- **Date forms:**
  - `today`, `tomorrow`/`tmr`
  - weekday `mon`…`sun` or full name: the next occurrence, where today counts
  - `next <weekday>`: strictly after this week
  - `+Nd`, `+Nw`, `+Nm`, `+Ny`, `+Nh` (`+Nh` is relative to now, including the time)
  - `in N day(s)/week(s)/month(s)/year(s)/hour(s)`
  - `dd.mm`: this year, or next year if it's already past
  - `dd.mm.yyyy`, `yyyy-mm-dd`
- **Time forms**, after an optional space: `HH:MM`, `HH`, `HHam`/`HHpm`, `HH:MMpm`.
- When there's no time and it isn't `+Nh`: `00:00:00` for `START` and `23:59:59` for `END`.
- **Invalid calendar dates** (`31.02`, `25:00`) → `None`. Never roll over.
- **End-edge presets:** Today, Tomorrow, End of week (Sunday), End of month, In 1 week, In 1 month, In 3 months, End of year. All except "In …" end at 23:59:59. "In …" uses the date at 23:59:59.
- **Start-edge presets:** Now, Today, Tomorrow, Next Monday.

- [ ] **Step 1: Write the failing tests** (NOW is Tue 8 Dec 2026 10:00 +02:00; `D(...)` builds an aware datetime in that tz):

```python
@pytest.mark.parametrize("text,edge,expected", [
    ("today", END, D(2026,12,8,23,59,59)),
    ("tmr 18:00", END, D(2026,12,9,18,0)),
    ("fri", END, D(2026,12,11,23,59,59)),
    ("tue", END, D(2026,12,8,23,59,59)),
    ("next tue", END, D(2026,12,15,23,59,59)),
    ("+3d", END, D(2026,12,11,23,59,59)),
    ("+2w", START, D(2026,12,22,0,0)),
    ("+5h", END, D(2026,12,8,15,0)),
    ("in 2 weeks", END, D(2026,12,22,23,59,59)),
    ("31.12", END, D(2026,12,31,23,59,59)),
    ("1.03", END, D(2027,3,1,23,59,59)),
    ("05.01", END, D(2027,1,5,23,59,59)),
    ("2027-06-01 9am", START, D(2027,6,1,9,0)),
    ("9:30", END, D(2026,12,9,9,30)),        # passed today -> tomorrow for END
    ("9:30", START, D(2026,12,8,9,30)),
    ("6pm", END, D(2026,12,8,18,0)),
])
def test_parse_when(text, edge, expected, now): assert parse_when(text, now, edge) == expected

@pytest.mark.parametrize("bad", ["", "31.02", "25:00", "+d", "someday", "32.1.2027"])
def test_parse_when_rejects(bad, now): assert parse_when(bad, now, END) is None

def test_add_months_clamps():
    assert add_months(D(2027,1,31,12,0), 1) == D(2027,2,28,12,0)
    assert add_months(D(2028,1,31,12,0), 1) == D(2028,2,29,12,0)

def test_end_presets(now):
    p = dict(presets(now, END))
    assert p["End of week"] == D(2026,12,13,23,59,59)
    assert p["End of month"] == D(2026,12,31,23,59,59)
    assert p["In 1 month"] == D(2027,1,8,23,59,59)
    assert list(p) == ["Today","Tomorrow","End of week","End of month","In 1 week","In 1 month","In 3 months","End of year"]
```

- [ ] **Step 2:** Run `nix develop -c pytest tests/test_dateparse.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implement with one regex per form, tried in order, and build every datetime with `now.tzinfo`.
- [ ] **Step 4:** Run it again. Expected: PASS.
- [ ] **Step 5: Commit.** Message: `feat: natural-language date parsing and presets`.

### Task 6: Theme: GTK4 stylesheet, pywal fallback, live reload

**Files:**
- Create: `goal_tracker/theme.py`, `goal_tracker/data/style.css`, `goal_tracker/data/fallback-colors.css`, `tests/test_theme.py`
- Delete: root `style.css` (`git mv` it to `goal_tracker/data/style.css`, then rewrite it)

**Interfaces:**
- Produces:

```python
STYLE_MARKER = "/* goal-tracker-style: 2 */"
def pywal_path() -> Path                          # <XDG cache>/wal/gtk-theme.css
def user_style_path() -> Path                     # config_dir()/"style.css"
def build_css(fallback: str, pywal: str | None, style: str) -> str   # fallback + "\n" + pywal + "\n" + style
def migrate_user_css(path: Path) -> Path | None   # if path exists and lacks STYLE_MARKER: rename to
                                                  # style.css.gtk3-backup (or -2, -3… if taken), return the new path
def read_css_sources() -> tuple[str, str | None, str]   # packaged fallback; pywal text or None;
                                                  # user style if it has the marker, else packaged style
class ThemeManager:                               # GTK part; imports gi lazily
    def __init__(self, display: Gdk.Display) -> None   # add provider at APPLICATION priority, load, watch
    def reload(self) -> None
```

`ThemeManager`:
- Use `Gtk.CssProvider.load_from_string(build_css(*read_css_sources()))`.
- Connect `parsing-error` to `logging.warning`.
- Watch pywal and user style with `Gio.FileMonitor` (`WATCH_MOVES`), debounced to 300 ms. This is the logic of the current `_watch_css`.
- Keep a reference to every monitor.

The `@import` goes away: colours are concatenated in, so a missing pywal file can't break parsing.

`style.css`:
- Port the current look to GTK4 node names (`progressbar > trough > progress`).
- Use **style classes**, not widget names: `.goal-card`, `.subtask-card`, `.goal-title`, `.meta-label`, `.bar-progress`, `.bar-time`, `.date-chip`, `.error`, `.undo-bar`, `.subtasks`.
- No `*` font-size; use `em` sizes. No `caret-color: transparent`.
- Progress bar uses `@color2`/`@color5`; time bar uses `@color1`/`@color9`; delete uses `@color1`.
- Subtask cards are indented 24 px and get a lighter background, `alpha(@color4, 0.12)`.

`fallback-colors.css` must define every `@name` that `style.css` uses: `foreground`, `background`, `cursor`, `color0`–`color15` and `color0a`–`color15a`. Use a neutral dark palette.

- [ ] **Step 1: Write the failing tests:**
  - `test_build_css_order`: the pywal text appears after the fallback and before the style.
  - `test_build_css_without_pywal`: the result has no `@import` and contains the fallback.
  - `test_every_colour_used_is_defined`: regex all `@[a-z0-9_]+` references in `data/style.css`, excluding `@define-color`, and assert each name is defined in `fallback-colors.css`.
  - `test_migrate_user_css_backs_up_gtk3_file`: an old file is renamed and its content preserved; a second call returns `None`.
  - `test_migrate_user_css_keeps_marked_file`
  - `test_read_css_sources_ignores_unmarked_user_css`
  - `test_pywal_path_respects_xdg_cache`
- [ ] **Step 2:** Run `nix develop -c pytest tests/test_theme.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implement `theme.py`, `style.css` and `fallback-colors.css`.
- [ ] **Step 4:** Run it again. Expected: PASS. Also check that GTK parses the CSS cleanly:
  `nix develop -c python -c "import gi;gi.require_version('Gtk','4.0');from gi.repository import Gtk;from goal_tracker.theme import *;p=Gtk.CssProvider();p.connect('parsing-error',lambda *a:print('ERR',a[2].message));p.load_from_string(build_css(*read_css_sources()))"`
  Expected: no `ERR` lines.
- [ ] **Step 5: Commit.** Message: `feat: GTK4 stylesheet with pywal fallback and live reload`.

### Task 7: `DateTimeButton`, the quick date picker widget

**Files:** Create `goal_tracker/widgets/__init__.py`, `goal_tracker/widgets/datetime_button.py`, `tests/test_widgets.py`

**Interfaces:**
- Consumes: `parse_when`, `presets`, `Edge` (Task 5); `format_range`-style day formatting from `timefmt` (add `format_point(dt, now) -> str` there, e.g. `"Fri 11 Dec"` / `"Fri 11 Dec 18:00"`, with the same hide-midnight/23:59 rule as `format_range`).
- Produces: `class DateTimeButton(Gtk.MenuButton)`, with:
  - `__init__(edge: Edge, value: datetime)`
  - property `value: datetime`
  - signal `"value-changed"` (no args)
  - `set_value(dt)` (doesn't emit)
  - `set_error(bool)`, which toggles the `.error` class

Popover layout, top to bottom:
1. **Free-text entry.** Placeholder `e.g. fri 18:00, +2w, 31.12`. A live preview label underneath shows the parsed `format_point` result, or "Not understood" with the `.error` class. **Enter** applies and closes the popover; **Esc** closes without applying.
2. **Preset buttons.** A `Gtk.FlowBox` filled from `presets(now, edge)`. One click applies and closes.
3. **`Gtk.Calendar`.** Picking a day keeps the current time.
4. **Time row.** Two wrapping `Gtk.SpinButton`s (hours 0–23, minutes 0–59 step 5, `%02d` output), plus a **"Now"** button (START) or **"End of day"** button (END). Changes apply immediately.

The entry gets focus when the popover opens, so keyboard-only use is: click or Enter on the chip → type `fri` → Enter.

- [ ] **Step 1: Write the failing tests** (mark the module `pytestmark = pytest.mark.gui`; in a `conftest` hook, skip it when `Gtk.init_check()` is False):
  - `test_entry_enter_applies_parsed_value`: set the entry text to `"+3d"` and emit `activate`. `value` equals `parse_when("+3d", <now captured>, END)` and `value-changed` fired once.
  - `test_entry_garbage_does_not_change_value`: the text `"someday"` plus activate leaves `value` unchanged and adds `.error` to the preview.
  - `test_preset_click_applies`
  - `test_calendar_keeps_time`
- [ ] **Step 2:** Run `nix develop -c pytest tests/test_widgets.py -v -m gui`. Expected: FAIL.
- [ ] **Step 3:** Implement. Inject `now` through an optional `clock: Callable[[], datetime] = lambda: datetime.now().astimezone()` constructor argument so the tests are deterministic.
- [ ] **Step 4:** Run it again. Expected: PASS.
- [ ] **Step 5: Commit.** Message: `feat: DateTimeButton quick date picker`.

### Task 8: `GoalCard`, one goal or subtask

**Files:** Create `goal_tracker/widgets/goal_card.py`; extend `tests/test_widgets.py`

**Interfaces:**
- Consumes: `Goal`, `TimeState`, `new_subtask` (Task 3); `DateTimeButton` (Task 7); `format_duration`, `format_duration_coarse`, `remaining_text`, `format_number` (Task 2).
- Produces: `class GoalCard(Gtk.Box)`, with:
  - `__init__(goal: Goal, is_subtask: bool, clock)`
  - `goal` attribute
  - `refresh(now: datetime) -> None`, which updates bars and labels and recurses into child cards
  - signals: `"edited"` (model changed, so save), `"delete-requested"`, `"move-requested"` (int: -1/+1), `"subtask-deleted"` (`GoalCard` child, int index)

Layout:
- **Header:**
  - name `Gtk.Entry` (`.goal-title`; the `changed` signal sets `goal.name`)
  - menu button (`open-menu-symbolic`) with **Add subtask** (top-level cards only), **Move up**, **Move down**, **Delete**
  - a direct delete button (`user-trash-symbolic`, tooltip "Delete goal")
- **Progress row:**
  - two `Gtk.SpinButton`s, Progress and Target: `digits=2`, upper `1e12`, step 1, connected through `value-changed`. They read and write with `get_value`/`set_value`, and an `output` handler displays `format_number`.
  - When `goal.has_subtasks()`, both spin buttons are hidden and replaced by the label `"Average of N subtasks"`.
- **Bars:** the progress bar and the time bar. Labels: progress %, `remaining_text`, a time label and the schedule label.
  - The time label shows `"Starts in X"` for NOT_STARTED, `"Time left: X"` for RUNNING and `"Ended"` for ENDED.
  - For INVALID, the time label reads `"End is before start"` with `.error`, the bar is 0, and both date chips are `set_error(True)`.
  - The schedule label reads `"Ahead by X"` / `"Behind by X"` using `format_duration_coarse`, and is hidden when the delta is None or rounds to `0s`.
- **Dates:** two `DateTimeButton`s side by side, always visible (`.date-chip`), labelled with small "Start"/"End" captions. This replaces the hidden-box toggle entirely.
- **Subtasks:**
  - Top-level cards only: a `.subtasks` box with child `GoalCard(sub, is_subtask=True)` per subtask, and a `Gtk.Expander` header "Subtasks (N)" that remembers its expanded state per goal id in memory.
  - Child `edited` signals re-emit as the parent's `edited`, and call `refresh` so the parent's average updates immediately.
  - When a child sends `delete-requested`, the card removes it from `goal.subtasks` and the UI, then emits `subtask-deleted(child, index)` so the window can offer undo. It also re-shows the spin buttons if no subtasks remain.
  - **Add subtask** calls `new_subtask(self.goal)`, appends it, builds the card, and focuses the new name entry with its text selected.
  - Move up/down inside the parent's list is handled by the parent card itself.

- [ ] **Step 1: Write the failing tests** (gui-marked; fixed clock = NOW):
  - `test_spin_writes_model_and_emits_edited`
  - `test_parent_shows_average_and_hides_spins`: add 2 subtasks at 100% and 0%. The parent bar fraction is 0.5 and the spins are not visible.
  - `test_deleting_last_subtask_reshows_spins`
  - `test_subtask_card_has_no_add_subtask_action`: query the action group; `add-subtask` is disabled or absent.
  - `test_invalid_range_shows_error`: end = start → the time label text is `"End is before start"` and has `.error`.
  - `test_not_started_label`: start = NOW+1h → the time label starts with `"Starts in"`.
  - `test_large_fractional_target`: target `250000.5` round-trips through the spin button to `goal.target`.
- [ ] **Step 2:** Run `nix develop -c pytest tests/test_widgets.py -v -m gui`. Expected: new tests FAIL.
- [ ] **Step 3:** Implement `GoalCard`.
- [ ] **Step 4:** Run it again. Expected: PASS.
- [ ] **Step 5: Commit.** Message: `feat: GoalCard with subtasks, computed parent progress, inline date chips`.

### Task 9: Window and application; remove `main.py`

**Files:**
- Create: `goal_tracker/app.py`, `goal_tracker/window.py`, `goal_tracker/__main__.py`
- Delete: `main.py`

**Interfaces:**
- Consumes: `storage.load/save/data_path`, `ThemeManager`, `GoalCard`, `new_goal`.
- Produces:
  - `main() -> int`, which runs `GoalTrackerApp().run(sys.argv)`
  - `class GoalTrackerApp(Gtk.Application)` with app id from Global Constraints and `Gio.ApplicationFlags.DEFAULT_FLAGS`. `do_activate` presents the existing window if there is one; otherwise it calls `migrate_user_css(user_style_path())` (if that returns a path, its name goes into the window's warning bar), then `storage.load(data_path())`, then creates the `ThemeManager` and the `MainWindow`.
  - `class MainWindow(Gtk.ApplicationWindow)`: `__init__(app, load_result: LoadResult)` and `schedule_save()`

`MainWindow` behaviour:
- **Layout:** title "Goal Tracker". The default size comes from `load_result.window`, otherwise 900×700. Inside is a `Gtk.ScrolledWindow` holding a vertical box of top-level `GoalCard`s, plus a "New goal" button (`list-add-symbolic` + label) at the bottom.
- **Warnings:** if `load_result.warning` is set, show it in a dismissible `Gtk.InfoBar`-style revealer at the top.
- **One** `GLib.timeout_add_seconds(1, ...)` for the whole window calls `card.refresh(now)` for every card. Remove it in `do_close_request`/`unrealize`.
- **Saving:** `schedule_save()` debounces to 500 ms. Card `edited` signals, adds, deletes, moves, undo and window resize (`notify::default-width/height`) all call it. `close-request` saves right away. A failed save is logged and shown in the warning bar; it doesn't crash the app.
- **Delete and undo:** removing a goal or subtask removes it, saves, and shows an `.undo-bar` revealer for 6 s: `Deleted "<name>"` with an **Undo** button. Undo puts the same `Goal` object back at its original index (for subtasks, under the same parent) and rebuilds its card. A second delete replaces the pending undo.
- **Moves:** `move-requested(±1)` reorders `goals`, moves the card widget and saves. It does nothing at the ends.
- **Shortcuts:** `Ctrl+N` adds a new goal; `Ctrl+Z` undoes while the undo bar is visible.

- [ ] **Step 1:** Implement `app.py`, `window.py` and `__main__.py`. Delete `main.py`.
- [ ] **Step 2:** Run `nix develop -c sh -c 'pytest -q && ruff check goal_tracker tests'`. Expected: all pass, no lint errors.
- [ ] **Step 3: Manual verification.** Run `nix develop -c python -m goal_tracker` with the real `~/.config/goal-tracker` and confirm each item:
  - [ ] The 3 existing goals appear with their names, numbers and dates; `tasks.json.v1-backup` exists.
  - [ ] The old `style.css` was renamed to `style.css.gtk3-backup` and the app is themed with the current pywal colours.
  - [ ] Running `wal -i <other image>` while the app is open re-themes it within about a second.
  - [ ] With `XDG_CACHE_HOME=/tmp/empty`, the app starts with fallback colours.
  - [ ] Launching a second time only focuses the existing window.
  - [ ] Add a subtask, then set its progress: the parent's bar moves to the average and the parent's spins are hidden.
  - [ ] Delete a goal, then Undo: it returns in the same place with its subtasks.
  - [ ] Typing `fri 18:00` and pressing Enter in the End chip sets it; the "End of month" preset works.
  - [ ] Setting a target of 0 shows "Goal reached", and the time bar keeps ticking.
  - [ ] Resize, quit and relaunch: the window size is restored.
- [ ] **Step 4: Commit.** Message: `feat: GTK4 application window; remove legacy main.py`.

### Task 10: Packaging, desktop entry, docs

**Files:**
- Modify: `flake.nix`, `flake.lock`, `CLAUDE.md`
- Create: `README.md`
- Rename: `goal-tracker.desktop` → `io.github.YaroslavPanasiuk.GoalTracker.desktop`

**Interfaces:** consumes the `goal-tracker` console script from `pyproject.toml` (Task 1).

- [ ] **Step 1: Package in `flake.nix`.** Use `buildPythonApplication` with `pyproject = true` and `build-system = [ setuptools ]`, `dependencies = [ pygobject3 ]`, `nativeBuildInputs = [ wrapGAppsHook4 gobject-introspection ]` and `buildInputs = [ gtk4 ]`. In `postInstall`, install the desktop file and loop over `16 24 32 64 128 256` to install the icons as `io.github.YaroslavPanasiuk.GoalTracker.png`.
- [ ] **Step 2: Flake checks.** Add a `checks.default` that runs `pytest -m "not gui"` and `ruff check` against the source. Add `formatter = pkgs.nixfmt-rfc-style`.
- [ ] **Step 3: Desktop file.** Set:
  - `Name=Goal Tracker`
  - `Comment=Track progress toward goals against their deadlines`
  - `Exec=goal-tracker`
  - `Icon=io.github.YaroslavPanasiuk.GoalTracker`
  - `Categories=Utility;GTK;`
  - `Keywords=goal;progress;deadline;todo;`
  - `StartupWMClass=io.github.YaroslavPanasiuk.GoalTracker`
- [ ] **Step 4: Update dependencies.** Run `nix flake update`.
- [ ] **Step 5: Docs.**
  - `README.md`: what the app does, a screenshot placeholder line, run/build commands, where data lives, the date-entry grammar from Task 5, and how to customise the CSS: copy `goal_tracker/data/style.css` to the config dir, keeping the marker line.
  - `CLAUDE.md`: rewrite the Commands and Architecture sections for the package layout.
- [ ] **Step 6: Verify.**
  - `nix flake check` → passes.
  - `nix build && ./result/bin/goal-tracker` → the window opens from outside the repo folder. This was bug 1.
  - `ls result/share/applications result/share/icons/hicolor/*/apps` → the desktop file and 6 icons are present.
- [ ] **Step 7: Commit.** Message: `build: GTK4 flake package, checks, desktop entry, README`.

---

## Date and time selection: what this plan does and why

What it replaces: today the user edits four free-text fields (`dd.mm.yyyy` and `HH:MM:SS` for each side) in a hidden row, with no feedback when the input is wrong.

1. **The dates are always visible, as two chips** ("Start: Tue 8 Dec", "End: Fri 11 Dec 18:00"). There is no hidden row to open first.
2. **Typing is the fastest path.** Click the chip, type `fri`, `+2w`, `tmr 18:00` or `31.12`, press Enter. A live preview shows what was understood before you commit.
3. **Presets cover the common deadlines in one click:** Today, Tomorrow, End of week, End of month, In 1 week / 1 month / 3 months, End of year.
4. **The calendar is for browsing.** Picking a day keeps the time.
5. **Time is optional.** Date-only input means 00:00 for a start and 23:59:59 for an end, and the label hides those times. Most goals never need a time typed at all.
6. **Defaults are sensible.** A new goal runs from now to the end of the day one week out, and a subtask copies its parent's dates. A new goal no longer starts out "already over".
7. **Errors are visible.** Input that can't be parsed, or an end before the start, turns red with a message instead of silently zeroing the bar.

Possible later additions, outside this plan: Ukrainian keywords in the parser (`завтра`, `пт`, `+2тижні`); a "duration" mode for the End chip ("for 3 weeks" from the start); a scroll wheel over a chip to nudge it by a day.
