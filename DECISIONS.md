# Decisions

- **Decision:** Assigned each room a timezone (Berlin or Denver). Brief
  mentions two offices but never links a room to one - had to pick
  something to do the recurrence math. Kept it internal, not shown on
  GET /rooms.
- **Decision:** Only weekly recurrence built, and durations of 7 days or
  more are rejected outright (400) since a booking that long would overlap
  its own next occurrence. Brief only ever mentions a "weekly repeat rule"
  - no generic RRULE engine.
- **Decision:** R1 vs R2 read as: 0-2 conflicting instances -> skip those,
  create the rest, whole thing counts as success. 3+ conflicting -> reject
  the whole series, nothing saved. Conflict count is computed before any
  writes, so it's atomic without a real rollback. Same rule means a short
  series where every instance conflicts is still a failure - a
  zero-instance "series" isn't useful to anyone.
- **Decision:** Concurrency - routes run sync and FastAPI threadpools
  them, so two requests could race on the same slot. Added a lock around
  the check-conflict-then-write sequence for both single and recurring
  bookings. Still single-process only - multiple workers in a real
  deployment would need this enforced at the database level instead.
- **Question for PM:** R5 says iterate rooms 1..N. Real GET /rooms sample
  has ids 3, 4, 9, 17 - not sequential. Built around the real sample (dict
  by id), ignored R5. Need to know which one is actually true before this
  ships, in case other code still assumes 1..N.
- **Question for PM:** no cap on repeat_until. Someone could book 10 years
  of weekly slots up front. That's also literally the Office Manager's
  complaint about stale rooms. Worth a max horizon.
- **AI use:** architecture and approach (REST API, in-memory store,
  timezone per room, the R1/R2 skip-vs-reject threshold) were already
  decided before writing any code. Used AI as a second opinion and for
  boilerplate - FastAPI route wiring, dataclass scaffolding, the pytest
  suite.
- **Left out:** persistence (in-memory only, resets on restart - next step
  is SQLite), auth (user is a free string), and pagination on GET
  /bookings.