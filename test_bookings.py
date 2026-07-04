from datetime import datetime, date
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

import store
import booking_service as svc
from app import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def clean_store():
    store.reset_store()
    yield
    store.reset_store()


def test_rooms_endpoint_matches_dashboard_shape():
    resp = client.get("/rooms")
    assert resp.status_code == 200
    data = resp.json()
    assert data == [
        {"id": 3, "name": "Aurora", "capacity": 8},
        {"id": 4, "name": "Basalt", "capacity": 4},
        {"id": 9, "name": "Cinder", "capacity": 12},
        {"id": 17, "name": "Dune", "capacity": 6},
    ]
    ids = [r["id"] for r in data]
    assert ids != list(range(1, len(ids) + 1))


def test_back_to_back_is_not_a_conflict():
    svc.create_single_booking(3, "2026-07-06T09:00:00", "2026-07-06T10:00:00", "alice")
    booking = svc.create_single_booking(3, "2026-07-06T10:00:00", "2026-07-06T11:00:00", "bob")
    assert booking.id in store.BOOKINGS


def test_overlapping_single_booking_is_rejected():
    svc.create_single_booking(3, "2026-07-06T09:00:00", "2026-07-06T10:00:00", "alice")
    with pytest.raises(svc.RoomLoopError) as exc:
        svc.create_single_booking(3, "2026-07-06T09:30:00", "2026-07-06T10:30:00", "bob")
    assert exc.value.status_code == 409


def test_recurring_skips_up_to_two_conflicts_and_still_creates_the_rest():
    svc.create_single_booking(4, "2026-07-13T09:00:00", "2026-07-13T10:00:00", "existing1")
    svc.create_single_booking(4, "2026-07-20T09:00:00", "2026-07-20T10:00:00", "existing2")

    created, conflicting, series_id = svc.create_recurring_booking(
        4, "2026-07-06T09:00:00", "2026-07-06T10:00:00", "2026-08-03", "carol"
    )
    assert len(created) == 3
    assert len(conflicting) == 2
    assert series_id


def test_recurring_with_three_plus_conflicts_creates_nothing():
    for d in ["2026-07-06", "2026-07-13", "2026-07-20"]:
        svc.create_single_booking(4, f"{d}T09:00:00", f"{d}T10:00:00", "blocker")

    before_count = len(store.BOOKINGS)
    with pytest.raises(svc.RoomLoopError) as exc:
        svc.create_recurring_booking(
            4, "2026-07-06T09:00:00", "2026-07-06T10:00:00", "2026-08-03", "carol"
        )
    assert exc.value.status_code == 409
    assert len(store.BOOKINGS) == before_count


def test_denver_recurrence_keeps_wall_clock_across_dst_change():
    start = datetime(2026, 3, 1, 9, 0, 0)
    end = datetime(2026, 3, 1, 10, 0, 0)
    instances = svc.generate_weekly_instances(start, end, date(2026, 3, 29), "America/Denver")

    assert len(instances) == 5
    for inst_start, inst_end in instances:
        assert inst_start.hour == 9
        assert inst_end.hour == 10

    offset_before = instances[0][0].utcoffset()
    offset_after = instances[-1][0].utcoffset()
    assert offset_before != offset_after


def test_cancel_series_leaves_past_instances_intact():
    series_id = "series-test"
    past = svc.Booking(id="b-past", room_id=3, user="dave", series_id=series_id,
                        start=datetime(2020, 1, 6, 9, 0, tzinfo=ZoneInfo("Europe/Berlin")),
                        end=datetime(2020, 1, 6, 10, 0, tzinfo=ZoneInfo("Europe/Berlin")))
    future = svc.Booking(id="b-future", room_id=3, user="dave", series_id=series_id,
                          start=datetime(2099, 1, 5, 9, 0, tzinfo=ZoneInfo("Europe/Berlin")),
                          end=datetime(2099, 1, 5, 10, 0, tzinfo=ZoneInfo("Europe/Berlin")))
    store.BOOKINGS[past.id] = past
    store.BOOKINGS[future.id] = future

    cancelled = svc.cancel_series(series_id)

    assert len(cancelled) == 1
    assert store.BOOKINGS["b-past"].status == "active"
    assert store.BOOKINGS["b-future"].status == "cancelled"


def test_api_end_to_end_single_booking():
    resp = client.post("/bookings", json={
        "room_id": 3, "start": "2026-07-06T09:00:00",
        "end": "2026-07-06T10:00:00", "user": "alice",
    })
    assert resp.status_code == 200
    body = resp.json()
    assert body["start"] == "2026-07-06T09:00:00"
    assert "T" in body["start"] and "+" not in body["start"]

def test_root_redirects_to_docs():
    resp = client.get("/", follow_redirects=False)
    assert resp.status_code in (302, 307)
    assert resp.headers["location"] == "/docs"


def test_get_single_booking_by_id():
    created = client.post("/bookings", json={
        "room_id": 3, "start": "2026-07-06T09:00:00",
        "end": "2026-07-06T10:00:00", "user": "alice",
    }).json()

    resp = client.get(f"/bookings/{created['id']}")
    assert resp.status_code == 200
    assert resp.json()["id"] == created["id"]


def test_get_unknown_booking_returns_404():
    resp = client.get("/bookings/does-not-exist")
    assert resp.status_code == 404


def test_booking_unknown_room_returns_404():
    resp = client.post("/bookings", json={
        "room_id": 999, "start": "2026-07-06T09:00:00",
        "end": "2026-07-06T10:00:00", "user": "alice",
    })
    assert resp.status_code == 404


def test_booking_end_before_start_returns_400():
    resp = client.post("/bookings", json={
        "room_id": 3, "start": "2026-07-06T10:00:00",
        "end": "2026-07-06T09:00:00", "user": "alice",
    })
    assert resp.status_code == 400


def test_booking_rejects_timestamp_with_offset():
    resp = client.post("/bookings", json={
        "room_id": 3, "start": "2026-07-06T09:00:00+02:00",
        "end": "2026-07-06T10:00:00", "user": "alice",
    })
    assert resp.status_code == 400


def test_cancel_unknown_booking_returns_404():
    resp = client.delete("/bookings/does-not-exist")
    assert resp.status_code == 404


def test_cancel_unknown_series_returns_404():
    resp = client.delete("/bookings/series/does-not-exist")
    assert resp.status_code == 404


def test_recurring_repeat_until_before_start_returns_400():
    resp = client.post("/bookings/recurring", json={
        "room_id": 3, "start": "2026-07-06T09:00:00", "end": "2026-07-06T10:00:00",
        "repeat_until": "2026-07-01", "user": "alice",
    })
    assert resp.status_code == 400

def test_recurring_rejects_absurdly_far_repeat_until():
    # 500 years out would generate 26,000+ instances and conflict-check
    # each one - a real resource-exhaustion risk, not just an edge case.
    before_count = len(store.BOOKINGS)
    resp = client.post("/bookings/recurring", json={
        "room_id": 3, "start": "2026-01-05T09:00:00", "end": "2026-01-05T10:00:00",
        "repeat_until": "2526-01-05", "user": "alice",
    })
    assert resp.status_code == 400
    assert len(store.BOOKINGS) == before_count  # rejected before any work happened

def test_recurring_rejects_duration_of_a_week_or_more():
    resp = client.post("/bookings/recurring", json={
        "room_id": 3, "start": "2026-07-06T09:00:00", "end": "2026-07-14T09:00:00",
        "repeat_until": "2026-08-03", "user": "alice",
    })
    assert resp.status_code == 400