"""NYSE regular-session calendar (2026-2027) in America/New_York. Pure functions, no network."""
import datetime as dt
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")

HOLIDAYS = {
    # 2026
    "2026-01-01", "2026-01-19", "2026-02-16", "2026-04-03", "2026-05-25", "2026-06-19",
    "2026-07-03", "2026-09-07", "2026-11-26", "2026-12-25",
    # 2027
    "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31", "2027-06-18",
    "2027-07-05", "2027-09-06", "2027-11-25", "2027-12-24",
}
EARLY_CLOSE = {"2026-11-27": 13, "2026-12-24": 13, "2027-11-26": 13}

OPEN_T = dt.time(9, 30)


def is_session(d: dt.date) -> bool:
    return d.weekday() < 5 and d.isoformat() not in HOLIDAYS


def close_hour(d: dt.date) -> int:
    return EARLY_CLOSE.get(d.isoformat(), 16)


def session_open(d: dt.date) -> dt.datetime:
    return dt.datetime.combine(d, OPEN_T, ET)


def session_close(d: dt.date) -> dt.datetime:
    return dt.datetime(d.year, d.month, d.day, close_hour(d), 0, tzinfo=ET)


def prev_session(d: dt.date) -> dt.date:
    d -= dt.timedelta(days=1)
    while not is_session(d):
        d -= dt.timedelta(days=1)
    return d


def next_session(d: dt.date) -> dt.date:
    d += dt.timedelta(days=1)
    while not is_session(d):
        d += dt.timedelta(days=1)
    return d


def state(now: dt.datetime):
    """Return (phase, last_closed_session, next_open_session).

    phase is 'open' during the regular session, otherwise 'overnight' (next open is the next
    calendar day) or 'weekend' (a weekend or holiday sits between the last close and the next open).
    During the session, last_closed_session is the previous session and next_open is today.
    """
    now = now.astimezone(ET)
    today = now.date()
    if is_session(today) and session_open(today) <= now < session_close(today):
        return "open", prev_session(today), today
    if is_session(today) and now < session_open(today):
        last, nxt = prev_session(today), today
    elif is_session(today):
        last, nxt = today, next_session(today)
    else:
        last, nxt = prev_session(today), next_session(today)
    phase = "weekend" if (nxt - last).days > 1 else "overnight"
    return phase, last, nxt
