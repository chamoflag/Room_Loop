from typing import Optional
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from store import ROOMS, BOOKINGS
from fastapi.responses import RedirectResponse

import booking_service as svc

app = FastAPI(title="RoomLoop")


class SingleBookingRequest(BaseModel):
    room_id: int
    start: str
    end: str
    user: str


class RecurringBookingRequest(BaseModel):
    room_id: int
    start: str
    end: str
    repeat_until: str
    user: str


def booking_to_dict(b):
    return {
        "id": b.id,
        "room_id": b.room_id,
        "user": b.user,
        "start": svc.to_naive_iso(b.start),
        "end": svc.to_naive_iso(b.end),
        "series_id": b.series_id,
        "status": b.status,
    }

@app.get("/")
def root():
    return RedirectResponse(url="/docs")

@app.get("/rooms")
def get_rooms():
    # Shape matches the facilities dashboard exactly (C2): id, name,
    # capacity only. No assumption that ids run 1..N.
    return [{"id": r.id, "name": r.name, "capacity": r.capacity} for r in ROOMS.values()]


@app.get("/bookings/{booking_id}")
def get_booking(booking_id: str):
    booking = BOOKINGS.get(booking_id)
    if booking is None:
        raise HTTPException(status_code=404, detail="Booking not found")
    return booking_to_dict(booking)

@app.get("/bookings")
def get_bookings(room_id: Optional[int] = None, user: Optional[str] = None):
    results = list(BOOKINGS.values())
    if room_id is not None:
        results = [b for b in results if b.room_id == room_id]
    if user is not None:
        results = [b for b in results if b.user == user]
    return [booking_to_dict(b) for b in results]


@app.post("/bookings")
def post_booking(req: SingleBookingRequest):
    try:
        booking = svc.create_single_booking(req.room_id, req.start, req.end, req.user)
    except svc.RoomLoopError as e:
        raise HTTPException(status_code=e.status_code, detail=e.message)
    return booking_to_dict(booking)


@app.post("/bookings/recurring")
def post_recurring_booking(req: RecurringBookingRequest):
    try:
        created, conflicting, series_id = svc.create_recurring_booking(
            req.room_id, req.start, req.end, req.repeat_until, req.user
        )
    except svc.RoomLoopError as e:
        raise HTTPException(status_code=e.status_code, detail=e.message)
    return {
        "series_id": series_id,
        "created": [booking_to_dict(b) for b in created],
        "skipped_conflicts": [
            {"start": svc.to_naive_iso(s), "end": svc.to_naive_iso(e)} for s, e in conflicting
        ],
    }


@app.delete("/bookings/{booking_id}")
def delete_booking(booking_id: str):
    try:
        booking = svc.cancel_booking(booking_id)
    except svc.RoomLoopError as e:
        raise HTTPException(status_code=e.status_code, detail=e.message)
    return booking_to_dict(booking)


@app.delete("/bookings/series/{series_id}")
def delete_series(series_id: str):
    try:
        cancelled = svc.cancel_series(series_id)
    except svc.RoomLoopError as e:
        raise HTTPException(status_code=e.status_code, detail=e.message)
    return {"cancelled_count": len(cancelled), "cancelled": [booking_to_dict(b) for b in cancelled]}