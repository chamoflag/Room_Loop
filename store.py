from models import Room, Booking
import threading

# Matches the sample GET /rooms payload from the brief exactly.
# Note the ids: 3, 4, 9, 17 - NOT sequential from 1. See DECISIONS.md.
ROOMS = {
    3: Room(id=3, name="Aurora", capacity=8, timezone="Europe/Berlin"),
    4: Room(id=4, name="Basalt", capacity=4, timezone="Europe/Berlin"),
    9: Room(id=9, name="Cinder", capacity=12, timezone="America/Denver"),
    17: Room(id=17, name="Dune", capacity=6, timezone="America/Denver"),
}

BOOKINGS: dict[str, Booking] = {}
# FastAPI runs sync `def` routes in a threadpool, so two requests can hit
# this dict at the same instant. This lock protects the check-then-write
# sequence (has_conflict -> insert) so two concurrent bookings can't both
# pass the conflict check and then both get saved into the same slot.
LOCK = threading.Lock()

def reset_store():
    """Wipes bookings. Used between test cases."""
    BOOKINGS.clear()