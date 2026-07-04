# RoomLoop Booking Service

Meeting room booking core, built as a REST API with FastAPI.

## Why REST, not CLI
C2 needs a live `GET /rooms` endpoint for the facilities dashboard.
A REST API lets that be real, not simulated. Other internal tools already
talk to this service over HTTP per the brief - REST keeps that contract.

## Setup
    python -m venv venv
    source venv/bin/activate   # venv\Scripts\activate on Windows
    pip install -r requirements.txt

## Run tests
    pytest -v

## Run the server
    uvicorn app:app --reload
Docs at http://127.0.0.1:8000/docs

## Data
In-memory only (see store.py). Resets on restart - see DECISIONS.md.
4 seed rooms match the brief's sample exactly: ids 3, 4, 9, 17.
Each room has an office timezone (Berlin or Denver), used only
internally for recurrence math - never exposed to the dashboard.

## Endpoints
- GET /rooms
- GET /bookings?room_id=&user=
- GET /bookings/{booking_id}
- POST /bookings {room_id, start, end, user}
- POST /bookings/recurring {room_id, start, end, repeat_until, user}
- DELETE /bookings/{booking_id}
- DELETE /bookings/series/{series_id}

All start/end values are naive local ISO strings, e.g. "2026-07-06T09:00:00"
- no offset. Required by C1 for the nightly reporting job. "Local" means
local to the room's office.

## Manual demo
Easiest: use /docs in a browser and click through.

Or curl (Mac/Linux):

    curl http://127.0.0.1:8000/rooms

    curl -X POST http://127.0.0.1:8000/bookings \
      -H "Content-Type: application/json" \
      -d '{"room_id":9,"start":"2026-03-01T09:00:00","end":"2026-03-01T10:00:00","user":"dave"}'

    curl -X POST http://127.0.0.1:8000/bookings/recurring \
      -H "Content-Type: application/json" \
      -d '{"room_id":9,"start":"2026-03-01T09:00:00","end":"2026-03-01T10:00:00","repeat_until":"2026-03-29","user":"dave"}'

The second call books March 1 in Denver. The third call requests a weekly
series starting the same slot, running through March 8 (DST day) to
March 29. It skips the March 1 clash and creates the other 4 - every one
still at 09:00 local time, DST or not.