"""Pure formatting helpers for durations, numbers and date ranges."""

from datetime import datetime

from goal_tracker.dateparse import Edge

_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")

_UNITS = (("y", 365 * 86400), ("mo", 30 * 86400), ("d", 86400), ("h", 3600), ("min", 60), ("s", 1))


def _duration(seconds: float, with_seconds: bool) -> str:
    left = int(abs(seconds))
    parts = []
    for name, size in _UNITS:
        count, left = divmod(left, size)
        if name == "s" and not with_seconds:
            continue
        if count:
            parts.append(f"{count}{name}")
    return " ".join(parts) or "0s"


def format_duration(seconds: float) -> str:
    return _duration(seconds, True)


def format_duration_coarse(seconds: float) -> str:
    return _duration(seconds, False)


def format_number(x: float) -> str:
    text = f"{x:.2f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def remaining_text(progress: float, target: float) -> str:
    left = target - progress
    if left <= 0:
        return "Goal reached"
    if left == 1:
        return "1 step left"
    return f"{format_number(left)} steps left"


def _date(dt: datetime, with_year: bool) -> str:
    text = f"{_DAYS[dt.weekday()]} {dt.day} {_MONTHS[dt.month - 1]}"
    return f"{text} {dt.year}" if with_year else text


def format_range(start: datetime, end: datetime, now: datetime) -> str:
    with_year = start.year != end.year or start.year != now.year or end.year != now.year
    show_start_time = (start.hour, start.minute) != (0, 0)
    show_end_time = (end.hour, end.minute) != (23, 59)
    start_time = f"{start:%H:%M}"
    end_time = f"{end:%H:%M}"

    if start.date() == end.date():
        text = _date(start, with_year)
        if show_start_time and show_end_time:
            return f"{text} {start_time} – {end_time}"
        if not show_start_time and not show_end_time:
            return text
        left = f"{text} {start_time}" if show_start_time else text
        right = end_time if show_end_time else text
        return f"{left} – {right}"

    left = _date(start, with_year) + (f" {start_time}" if show_start_time else "")
    right = _date(end, with_year) + (f" {end_time}" if show_end_time else "")
    return f"{left} – {right}"


def _time_hidden(dt: datetime, edge: Edge) -> bool:
    hidden = (0, 0) if edge is Edge.START else (23, 59)
    return (dt.hour, dt.minute) == hidden


def format_point(dt: datetime, now: datetime, edge: Edge) -> str:
    text = _date(dt, dt.year != now.year)
    if _time_hidden(dt, edge):
        return text
    return f"{text} {dt:%H:%M}"


def format_copy(dt: datetime, edge: Edge) -> str:
    """Numeric, parseable date for the clipboard; the time is omitted when implied by the edge."""
    if _time_hidden(dt, edge):
        return f"{dt:%d.%m.%Y}"
    return f"{dt:%d.%m.%Y %H:%M}"
