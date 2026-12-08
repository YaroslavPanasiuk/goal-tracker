"""Natural-language date entry and date presets. Pure Python, no GTK."""

import calendar
import re
from datetime import datetime, timedelta
from enum import Enum


class Edge(Enum):
    START = "start"
    END = "end"


_WEEKDAYS = {
    "mon": 0, "monday": 0,
    "tue": 1, "tues": 1, "tuesday": 1,
    "wed": 2, "wednesday": 2,
    "thu": 3, "thur": 3, "thurs": 3, "thursday": 3,
    "fri": 4, "friday": 4,
    "sat": 5, "saturday": 5,
    "sun": 6, "sunday": 6,
}
_WD = "|".join(sorted(_WEEKDAYS, key=len, reverse=True))

_REST = r"(?:\s+(?P<rest>.*))?$"
_DATE_FORMS = [
    ("next", re.compile(rf"next\s+(?P<wd>{_WD}){_REST}")),
    ("weekday", re.compile(rf"(?P<wd>{_WD}){_REST}")),
    ("today", re.compile(rf"today{_REST}")),
    ("tomorrow", re.compile(rf"(?:tomorrow|tmr){_REST}")),
    ("plus", re.compile(rf"\+(?P<n>\d{{1,6}})(?P<u>[dwmyh]){_REST}")),
    ("in", re.compile(rf"in\s+(?P<n>\d{{1,6}})\s*(?P<u>day|week|month|year|hour)s?{_REST}")),
    ("dmy", re.compile(rf"(?P<d>\d{{1,2}})\.(?P<m>\d{{1,2}})\.(?P<y>\d{{4}}){_REST}")),
    ("ymd", re.compile(rf"(?P<y>\d{{4}})-(?P<m>\d{{1,2}})-(?P<d>\d{{1,2}}){_REST}")),
    ("dm", re.compile(rf"(?P<d>\d{{1,2}})\.(?P<m>\d{{1,2}}){_REST}")),
]
_HOURS = re.compile(r"(?:\+\d{1,6}h|in\s+\d{1,6}\s*hours?)")
_TIME = re.compile(r"(?P<h>\d{1,2})(?::(?P<m>\d{2}))?\s*(?P<ap>am|pm)?")


def relocalize(dt: datetime, now: datetime) -> datetime:
    """Give a computed wall-clock time the local zone's UTC offset for that moment.

    ``now + timedelta(days=7)`` keeps ``now``'s fixed offset, which is an hour off
    across a DST change. When ``now`` is in the system zone, reinterpret the wall
    time there. For any other ``now`` (a fixed-offset zone with a different name) this is a no-op.
    """
    if dt.tzinfo is None or now.tzinfo is None:
        return dt
    local = now.replace(tzinfo=None).astimezone()
    # ``astimezone()`` yields a named fixed offset (e.g. EET); an unnamed one is a test/fixed zone.
    if (local.utcoffset(), local.tzname()) != (now.utcoffset(), now.tzname()):
        return dt
    return dt.replace(tzinfo=None).astimezone()


def add_months(dt: datetime, n: int) -> datetime:
    total = dt.year * 12 + (dt.month - 1) + n
    year, month = divmod(total, 12)
    month += 1
    day = min(dt.day, calendar.monthrange(year, month)[1])
    return dt.replace(year=year, month=month, day=day)


def _edge_time(edge: Edge) -> tuple[int, int, int]:
    return (0, 0, 0) if edge is Edge.START else (23, 59, 59)


def _at(base: datetime, hms: tuple[int, int, int]) -> datetime:
    return base.replace(hour=hms[0], minute=hms[1], second=hms[2], microsecond=0)


def _parse_time(text: str, require_marker: bool) -> tuple[int, int, int] | None:
    m = _TIME.fullmatch(text)
    if not m:
        return None
    hour = int(m["h"])
    minute = int(m["m"] or 0)
    ap = m["ap"]
    if require_marker and m["m"] is None and ap is None:
        return None
    if minute > 59:
        return None
    if ap:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if ap == "pm" else 0)
    elif hour > 23:
        return None
    return hour, minute, 0


def _valid_date(now: datetime, y: int, m: int, d: int) -> datetime | None:
    try:
        return now.replace(year=y, month=m, day=d, hour=0, minute=0, second=0, microsecond=0)
    except ValueError:
        return None


def _date_part(kind: str, m: re.Match, now: datetime, edge: Edge) -> datetime | None:
    midnight = _at(now, (0, 0, 0))
    if kind in ("next", "weekday"):
        target = _WEEKDAYS[m["wd"]]
        if kind == "next":
            ahead = 7 - now.weekday() + target  # same weekday slot in the following Mon-Sun week
        else:
            ahead = (target - now.weekday()) % 7
        return midnight + timedelta(days=ahead)
    if kind == "today":
        return midnight
    if kind == "tomorrow":
        return midnight + timedelta(days=1)
    if kind in ("plus", "in"):
        n = int(m["n"])
        unit = m["u"][0]
        if unit == "d":
            return midnight + timedelta(days=n)
        if unit == "w":
            return midnight + timedelta(weeks=n)
        if unit == "m":
            return add_months(midnight, n)
        if unit == "y":
            return add_months(midnight, 12 * n)
    if kind in ("dmy", "ymd"):
        return _valid_date(now, int(m["y"]), int(m["m"]), int(m["d"]))
    if kind == "dm":
        d, mo = int(m["d"]), int(m["m"])
        this = _valid_date(now, now.year, mo, d)
        if this is None:
            return None
        if _at(this, _edge_time(edge)) < now:
            return _valid_date(now, now.year + 1, mo, d)
        return this
    return None


def parse_when(text: str, now: datetime, edge: Edge) -> datetime | None:
    try:
        result = _parse_when(text, now, edge)
        if result is None or _HOURS.fullmatch(text.strip().lower()):
            return result  # "+Nh" is exact elapsed time: keep it as computed
        return relocalize(result, now)
    except (OverflowError, ValueError):
        return None


def _parse_when(text: str, now: datetime, edge: Edge) -> datetime | None:
    text = text.strip().lower()
    if not text:
        return None

    for kind, regex in _DATE_FORMS:
        m = regex.match(text)
        if not m:
            continue
        rest = (m.groupdict().get("rest") or "").strip()
        if kind in ("plus", "in") and m["u"][0] == "h":
            return now + timedelta(hours=int(m["n"])) if not rest else None
        day = _date_part(kind, m, now, edge)
        if day is None:
            return None
        if rest:
            hms = _parse_time(rest, require_marker=False)
            if hms is None:
                return None
        else:
            hms = _edge_time(edge)
        return _at(day, hms)

    hms = _parse_time(text, require_marker=True)
    if hms is None:
        return None
    result = _at(now, hms)
    if edge is Edge.END and result < now:
        result += timedelta(days=1)
    return result


def presets(now: datetime, edge: Edge) -> list[tuple[str, datetime]]:
    midnight = _at(now, (0, 0, 0))
    day = timedelta(days=1)
    if edge is Edge.START:
        to_monday = 7 - now.weekday()
        return [("Now", now)] + [
            (label, relocalize(dt, now))
            for label, dt in (
                ("Today", midnight),
                ("Tomorrow", midnight + day),
                ("Next Monday", midnight + timedelta(days=to_monday)),
            )
        ]
    end = (23, 59, 59)
    last_of_month = now.replace(day=calendar.monthrange(now.year, now.month)[1])
    items = [
        ("Today", _at(now, end)),
        ("Tomorrow", _at(now + day, end)),
        ("End of week", _at(now + timedelta(days=6 - now.weekday()), end)),
        ("End of month", _at(last_of_month, end)),
        ("In 1 week", _at(now + timedelta(weeks=1), end)),
        ("In 1 month", _at(add_months(now, 1), end)),
        ("In 3 months", _at(add_months(now, 3), end)),
        ("End of year", _at(now.replace(month=12, day=31), end)),
    ]
    return [(label, relocalize(dt, now)) for label, dt in items]
