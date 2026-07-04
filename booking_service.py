from datetime import datetime, timedelta, date
from zoneinfo import ZoneInfo
from typing import Optional

from models import Booking
from store import ROOMS, BOOKINGS, LOCK

# Hard safety ceiling, independent of whatever business horizon the PM
# eventually sets for repeat_until. Without this, a bad or malicious
# request (e.g. repeat_until decades out) generates thousands of instances
# and O(n) conflict-checks each one against the whole store on every
# request - a real resource-exhaustion risk, not just a style concern.
MAX_RECURRING_INSTANCES = 260  # ~5 years of weekly bookings


class RoomLoopError(Exception):
    """Carries an HTTP-ish status code so app.py can translate it directly."""
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def get_room(room_id: int):
    room = ROOMS.get(room_id)
    if room is None:
        raise RoomLoopError(f"Room {room_id} does not exist", 404)
    return room


def parse_naive(naive_iso: str) -> datetime:
    """Parses a naive local ISO string like '2026-07-02T09:00:00'."""
    dt = datetime.fromisoformat(naive_iso)
    if dt.tzinfo is not None:
        raise RoomLoopError("Timestamps must be naive local ISO strings, no offset", 400)
    return dt


def localize(naive_dt: datetime, tz_name: str) -> datetime:
    """Attaches the room's timezone to a naive wall-clock datetime."""
    return naive_dt.replace(tzinfo=ZoneInfo(tz_name))


def to_naive_iso(aware_dt: datetime) -> str:
    """Strips tzinfo for output, per C1. Wall-clock value is unchanged."""
    return aware_dt.replace(tzinfo=None).isoformat()


def overlaps(start_a, end_a, start_b, end_b) -> bool:
    """R4: back-to-back is not a conflict, so this is strict less-than."""
    return start_a < end_b and start_b < end_a


def has_conflict(room_id: int, start, end, ignore_booking_id: Optional[str] = None) -> bool:
    for b in BOOKINGS.values():
        if b.room_id != room_id or b.status != "active":
            continue
        if b.id == ignore_booking_id:
            continue
        if overlaps(start, end, b.start, b.end):
            return True
    return False


def create_single_booking(room_id: int, start_naive: str, end_naive: str, user: str) -> Booking:
    room = get_room(room_id)
    start = localize(parse_naive(start_naive), room.timezone)
    end = localize(parse_naive(end_naive), room.timezone)
    if end <= start:
        raise RoomLoopError("end must be after start", 400)

    with LOCK:
        if has_conflict(room_id, start, end):
            raise RoomLoopError("Requested slot conflicts with an existing booking", 409)
        booking = Booking(id=Booking.new_id(), room_id=room_id, user=user, start=start, end=end)
        BOOKINGS[booking.id] = booking
    return booking


def generate_weekly_instances(start_naive: datetime, end_naive: datetime, repeat_until: date, tz_name: str):
    """
    One (start, end) pair per week, same LOCAL wall-clock time, up to and
    including repeat_until.

    The key trick: attach ZoneInfo once, then add plain 7-day timedeltas.
    zoneinfo recomputes the UTC offset from the datetime's own fields every
    time it's read, so jumping 7 days across a DST boundary still lands on
    09:00 local time - not 08:00 or 10:00. That's the fix for the "Denver
    bookings an hour off" bug: the old prototype most likely did the math in
    UTC or with a fixed offset instead of a real tz-aware value.
    """
    duration = end_naive - start_naive
    current_start = localize(start_naive, tz_name)
    instances = []
    while current_start.date() <= repeat_until:
        current_end = current_start + duration
        instances.append((current_start, current_end))
        current_start = current_start + timedelta(weeks=1)
    return instances


def create_recurring_booking(room_id: int, start_naive: str, end_naive: str, repeat_until_str: str, user: str):
    room = get_room(room_id)
    start_dt = parse_naive(start_naive)
    end_dt = parse_naive(end_naive)
    if end_dt <= start_dt:
        raise RoomLoopError("end must be after start", 400)
    if end_dt - start_dt >= timedelta(weeks=1):
        # A booking this long would overlap its own next weekly occurrence.
        raise RoomLoopError("Booking duration must be under 1 week for weekly recurrence", 400)

    try:
        repeat_until = date.fromisoformat(repeat_until_str)
    except ValueError:
        raise RoomLoopError("repeat_until must be a YYYY-MM-DD date", 400)
    if repeat_until < start_dt.date():
        raise RoomLoopError("repeat_until is before the first occurrence", 400)

    span_days = (repeat_until - start_dt.date()).days
    instance_count = span_days // 7 + 1
    if instance_count > MAX_RECURRING_INSTANCES:
        raise RoomLoopError(
            f"Requested range produces {instance_count} occurrences, "
            f"over the {MAX_RECURRING_INSTANCES} limit",
            400,
        )

    instances = generate_weekly_instances(start_dt, end_dt, repeat_until, room.timezone)

    instances = generate_weekly_instances(start_dt, end_dt, repeat_until, room.timezone)
    if not instances:
        raise RoomLoopError("No occurrences generated in that range", 400)

    with LOCK:
        conflicting = []
        free = []
        for inst_start, inst_end in instances:
            if has_conflict(room_id, inst_start, inst_end):
                conflicting.append((inst_start, inst_end))
            else:
                free.append((inst_start, inst_end))

        if len(conflicting) > 2:
            raise RoomLoopError(
                f"{len(conflicting)} occurrences conflict; recurring booking was not created (all-or-nothing)",
                409,
            )
        if not free:
            raise RoomLoopError("Every occurrence in this series conflicts; nothing was created", 409)

        series_id = Booking.new_id()
        created = []
        for inst_start, inst_end in free:
            booking = Booking(id=Booking.new_id(), room_id=room_id, user=user,
                               start=inst_start, end=inst_end, series_id=series_id)
            BOOKINGS[booking.id] = booking
            created.append(booking)

    return created, conflicting, series_id


def cancel_booking(booking_id: str) -> Booking:
    booking = BOOKINGS.get(booking_id)
    if booking is None:
        raise RoomLoopError("Booking not found", 404)
    booking.status = "cancelled"
    return booking


def cancel_series(series_id: str) -> list:
    """Cancels future instances only. Past ones stay untouched (Office Manager's ask)."""
    now = datetime.now(ZoneInfo("UTC"))
    matches = [b for b in BOOKINGS.values() if b.series_id == series_id]
    if not matches:
        raise RoomLoopError("Series not found", 404)

    cancelled = []
    for b in matches:
        if b.status == "active" and b.start >= now:
            b.status = "cancelled"
            cancelled.append(b)
    return cancelled