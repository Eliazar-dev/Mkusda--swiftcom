"""Pure time rules (no Django), so they are easy to test."""
from datetime import date, datetime, time, timedelta, timezone as dt_timezone
from zoneinfo import ZoneInfo


def _parse(hhmm):
    h, m = hhmm.split(":")
    return time(int(h), int(m))


def _in_quiet(t, qs, qe):
    return (t >= qs or t < qe) if qs > qe else (qs <= t < qe)


def _at(cur, t, days=0):
    return cur.replace(hour=t.hour, minute=t.minute, second=0, microsecond=0) + timedelta(days=days)


def add_active_hours(start, hours, quiet_start="22:00", quiet_end="06:00", tz="Africa/Nairobi"):
    """`start` plus `hours`, where the clock pauses during quiet hours. Returns UTC."""
    zone = ZoneInfo(tz)
    cur = start.astimezone(zone)
    remaining = timedelta(hours=hours)
    qs, qe = _parse(quiet_start), _parse(quiet_end)
    if qs == qe:
        return (cur + remaining).astimezone(dt_timezone.utc)
    for _ in range(2000):
        if _in_quiet(cur.time(), qs, qe):
            end = _at(cur, qe)
            cur = end if end > cur else end + timedelta(days=1)
        nxt = _at(cur, qs)
        if nxt <= cur:
            nxt += timedelta(days=1)
        free = nxt - cur
        if remaining <= free:
            return (cur + remaining).astimezone(dt_timezone.utc)
        remaining -= free
        cur = nxt
    raise ValueError("Timer could not be computed")


def effective_hours(base_hours, event_date, today, urgent_days=2):
    """Urgent events (very soon) get half the time at each level."""
    if event_date and 0 <= (event_date - today).days <= urgent_days:
        return base_hours / 2
    return base_hours


def is_next_month(event_date, today):
    if not event_date:
        return False
    nm = (today.year + (today.month // 12), today.month % 12 + 1)
    return (event_date.year, event_date.month) == nm


def days_until(event_date, today):
    return (event_date - today).days
