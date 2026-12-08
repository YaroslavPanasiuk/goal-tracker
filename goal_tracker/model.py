"""Goal model: the source of truth for progress and schedule maths. No GTK here."""

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum, auto

from goal_tracker.dateparse import relocalize


class TimeState(Enum):
    NOT_STARTED = auto()
    RUNNING = auto()
    ENDED = auto()
    INVALID = auto()  # end <= start


def _clamp(x: float) -> float:
    return max(0.0, min(1.0, x))


@dataclass
class Goal:
    id: str
    name: str
    progress: float
    target: float
    start: datetime
    end: datetime
    subtasks: list["Goal"] = field(default_factory=list)

    def has_subtasks(self) -> bool:
        return bool(self.subtasks)

    def progress_fraction(self) -> float:
        if self.subtasks:
            return sum(s.progress_fraction() for s in self.subtasks) / len(self.subtasks)
        if self.target <= 0:
            return 1.0
        return _clamp(self.progress / self.target)

    def duration_seconds(self) -> float:
        return (self.end - self.start).total_seconds()

    def time_state(self, now: datetime) -> TimeState:
        if self.end <= self.start:
            return TimeState.INVALID
        if now < self.start:
            return TimeState.NOT_STARTED
        if now >= self.end:
            return TimeState.ENDED
        return TimeState.RUNNING

    def time_fraction(self, now: datetime) -> float:
        if self.time_state(now) is TimeState.INVALID:
            return 0.0
        return _clamp((now - self.start).total_seconds() / self.duration_seconds())

    def seconds_until_start(self, now: datetime) -> float:
        return max(0.0, (self.start - now).total_seconds())

    def seconds_left(self, now: datetime) -> float:
        return max(0.0, (self.end - now).total_seconds())

    def schedule_delta(self, now: datetime) -> float | None:
        if self.time_state(now) in (TimeState.INVALID, TimeState.NOT_STARTED):
            return None
        return (self.progress_fraction() - self.time_fraction(now)) * self.duration_seconds()

    def add_subtask(self, child: "Goal", index: int | None = None) -> None:
        if child.has_subtasks():
            raise ValueError("subtasks cannot have subtasks of their own")
        if index is None:
            self.subtasks.append(child)
        else:
            self.subtasks.insert(index, child)


def default_end(now: datetime) -> datetime:
    end = (now + timedelta(days=7)).replace(hour=23, minute=59, second=59, microsecond=0)
    return relocalize(end, now)


def new_goal(now: datetime) -> Goal:
    return Goal(
        id=uuid.uuid4().hex,
        name="New goal",
        progress=0,
        target=10,
        start=now,
        end=default_end(now),
    )


def new_subtask(parent: Goal) -> Goal:
    return Goal(
        id=uuid.uuid4().hex,
        name="New subtask",
        progress=0,
        target=10,
        start=parent.start,
        end=parent.end,
    )
