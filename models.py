from dataclasses import dataclass
from datetime import datetime
from typing import Optional
import uuid


@dataclass
class Room:
    id: int
    name: str
    capacity: int
    timezone: str  # IANA tz name, e.g. "Europe/Berlin"


@dataclass
class Booking:
    id: str
    room_id: int
    user: str
    start: datetime  # timezone-aware internally
    end: datetime    # timezone-aware internally
    series_id: Optional[str] = None
    status: str = "active"  # "active" | "cancelled"

    @staticmethod
    def new_id() -> str:
        return uuid.uuid4().hex[:12]