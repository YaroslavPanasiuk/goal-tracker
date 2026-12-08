"""Versioned, atomic persistence for goals, with v1 migration. No GTK here."""

import json
import math
import os
import shutil
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from goal_tracker.model import Goal, new_goal

VERSION = 2


def config_dir() -> Path:
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else Path.home() / ".config"
    return base / "goal-tracker"


def data_path() -> Path:
    return config_dir() / "tasks.json"


@dataclass
class LoadResult:
    goals: list[Goal]
    window: tuple[int, int] | None
    warning: str | None
    migrated_from_v1: bool
    safe_to_save: bool = True


# --- serialisation -----------------------------------------------------------


def _goal_to_json(g: Goal) -> dict:
    return {
        "id": g.id,
        "name": g.name,
        "progress": g.progress,
        "target": g.target,
        "start": g.start.isoformat(),
        "end": g.end.isoformat(),
        "subtasks": [_goal_to_json(s) for s in g.subtasks],
    }


def goals_to_json(goals: list[Goal], window: tuple[int, int] | None) -> dict:
    return {
        "version": VERSION,
        "goals": [_goal_to_json(g) for g in goals],
        "window": None if window is None else {"width": window[0], "height": window[1]},
    }


def _is_num(x) -> bool:
    return isinstance(x, int | float) and not isinstance(x, bool) and math.isfinite(x)


def _parse_dt(s) -> datetime:
    if not isinstance(s, str):
        raise ValueError("date must be a string")
    dt = datetime.fromisoformat(s)
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError("date has no UTC offset")
    return dt


def _goal_from_json(d) -> Goal:
    """Parse one goal dict (without subtasks). Raises ValueError/KeyError/TypeError."""
    if not isinstance(d, dict):
        raise ValueError("goal must be an object")
    if not isinstance(d["id"], str) or not isinstance(d["name"], str):
        raise ValueError("id and name must be strings")
    if not _is_num(d["progress"]) or not _is_num(d["target"]):
        raise ValueError("progress and target must be numbers")
    return Goal(
        id=d["id"],
        name=d["name"],
        progress=float(d["progress"]),
        target=float(d["target"]),
        start=_parse_dt(d["start"]),
        end=_parse_dt(d["end"]),
    )


def _flatten(d, out: list[Goal], skipped: list[int]) -> None:
    """Append every parseable descendant of d (pre-order) to out."""
    subs = d.get("subtasks") if isinstance(d, dict) else None
    if subs is None:
        return
    if not isinstance(subs, list):
        raise ValueError("subtasks must be a list")
    for sd in subs:
        try:
            child = _goal_from_json(sd)
        except (ValueError, KeyError, TypeError):
            skipped[0] += 1
            continue
        out.append(child)
        try:
            _flatten(sd, out, skipped)
        except ValueError:
            skipped[0] += 1


def _parse_v2(data: dict) -> tuple[list[Goal], tuple[int, int] | None, int]:
    skipped = [0]
    goals: list[Goal] = []
    for gd in data["goals"]:
        try:
            g = _goal_from_json(gd)
            subs: list[Goal] = []
            _flatten(gd, subs, skipped)
        except (ValueError, KeyError, TypeError):
            skipped[0] += 1
            continue
        g.subtasks = subs
        goals.append(g)
    return goals, _parse_window(data.get("window")), skipped[0]


def _parse_window(w) -> tuple[int, int] | None:
    if not isinstance(w, dict):
        return None
    width, height = w.get("width"), w.get("height")
    ok = all(isinstance(v, int) and not isinstance(v, bool) and v > 0 for v in (width, height))
    return (width, height) if ok else None


def goals_from_json(data) -> tuple[list[Goal], tuple[int, int] | None]:
    """Parse v2 data. Raises ValueError on wrong shape; bad entries are skipped."""
    if (
        not isinstance(data, dict)
        or data.get("version") != VERSION
        or not isinstance(data.get("goals"), list)
    ):
        raise ValueError("not a version 2 goals document")
    goals, window, _ = _parse_v2(data)
    return goals, window


# --- v1 migration -------------------------------------------------------------


def _v1_number(value, default: float) -> float:
    try:
        x = float(str(value).strip())
    except (ValueError, TypeError):
        return default
    return x if math.isfinite(x) else default


def _v1_dt(date, time) -> datetime:
    text = f"{str(date).strip()} {str(time).strip()}"
    return datetime.strptime(text, "%d.%m.%Y %H:%M:%S").astimezone()


def _goal_from_v1(d) -> Goal:
    if not isinstance(d, dict):
        raise ValueError("v1 entry must be an object")
    default = new_goal(datetime.now().astimezone())
    try:
        start = _v1_dt(d.get("start_date"), d.get("start_time"))
        end = _v1_dt(d.get("end_date"), d.get("end_time"))
    except (ValueError, OverflowError, OSError):
        start, end = default.start, default.end
    return Goal(
        id=uuid.uuid4().hex,
        name=str(d.get("name", "")),
        progress=_v1_number(d.get("progress"), 0.0),
        target=_v1_number(d.get("goal"), 10.0),
        start=start,
        end=end,
    )


# --- load / save -------------------------------------------------------------


def _unique_backup_name(path: Path, kind: str) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = path.with_name(f"{path.name}.{kind}-{stamp}")
    n = 1
    while target.exists():
        target = path.with_name(f"{path.name}.{kind}-{stamp}-{n}")
        n += 1
    return target


def _quarantine(path: Path) -> Path | None:
    target = _unique_backup_name(path, "corrupt")
    try:
        os.rename(path, target)
    except OSError:
        return None
    return target


def _copy_partial(path: Path) -> Path | None:
    target = _unique_backup_name(path, "partial")
    try:
        shutil.copy2(path, target)
    except OSError:
        return None
    return target


def load(path: Path) -> LoadResult:
    path = Path(path)
    if not path.exists():
        return LoadResult([], None, None, False)
    try:
        raw = path.read_bytes()
    except OSError as e:
        msg = f"Could not read {path.name}: {e}. Changes will not be saved."
        return LoadResult([], None, msg, False, safe_to_save=False)

    try:
        data = json.loads(raw)
        if isinstance(data, list):
            return _load_v1(path, data)
        if (
            not isinstance(data, dict)
            or data.get("version") != VERSION
            or not isinstance(data.get("goals"), list)
        ):
            raise ValueError("wrong shape")
        goals, window, skipped = _parse_v2(data)
    except ValueError:  # includes JSONDecodeError and UnicodeDecodeError
        backup = _quarantine(path)
        if backup is None:
            msg = (
                f"{path.name} could not be read and could not be backed up. "
                "Changes will not be saved."
            )
        else:
            msg = (
                f"{path.name} was unreadable. It was kept as {backup.name} "
                "and a fresh list was started."
            )
        return LoadResult([], None, msg, False, safe_to_save=backup is not None)

    warning = None
    safe = True
    if skipped:
        noun = "entry" if skipped == 1 else "entries"
        warning = f"{skipped} {noun} in {path.name} could not be read and were skipped."
        partial = _copy_partial(path)
        if partial is None:
            safe = False
            warning += " The original could not be backed up, so changes will not be saved."
        else:
            warning += f" The original was kept as {partial.name}."
    return LoadResult(goals, window, warning, False, safe_to_save=safe)


def _load_v1(path: Path, data: list) -> LoadResult:
    backup = path.with_name(path.name + ".v1-backup")
    warning = None
    safe = True
    if not backup.exists():
        try:
            shutil.copy2(path, backup)
        except OSError as e:
            safe = False
            warning = f"Could not back up the old {path.name}: {e}. Changes will not be saved."
    goals = []
    skipped = 0
    for d in data:
        try:
            goals.append(_goal_from_v1(d))
        except ValueError:
            skipped += 1
    if skipped:
        extra = f"{skipped} old entries could not be converted."
        warning = f"{warning} {extra}" if warning else extra
    return LoadResult(goals, None, warning, True, safe_to_save=safe)


def save(path: Path, goals: list[Goal], window: tuple[int, int] | None) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(goals_to_json(goals, window), f, indent=2, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        try:
            tmp.unlink()
        except FileNotFoundError:
            pass
