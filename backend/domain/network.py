"""Read the timetable as an itinerary with departure and arrival dock labels."""

from datetime import date

from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction

router = APIRouter(tags=["Ferry network"])

SAILING_FIELDS = """
    s.code,s.sailing_day,s.departure_minute,s.passenger_space,s.cycle_space,s.car_space,s.state,
    s.departure_dock,s.arrival_dock,departure.label AS departure_label,arrival.label AS arrival_label
"""
SAILING_DOCKS = """
    JOIN ferry_docks departure ON departure.code=s.departure_dock
    JOIN ferry_docks arrival ON arrival.code=s.arrival_dock
"""


@router.get("/docks")
def docks(_user=Depends(allow())):
    with transaction() as conn:
        rows = conn.execute("SELECT code,label,municipality FROM ferry_docks ORDER BY code").fetchall()
    return {"docks": rows}


@router.get("/sailings")
def sailings(day: date, _user=Depends(allow())):
    with transaction() as conn:
        rows = conn.execute(
            f"""SELECT {SAILING_FIELDS} FROM ferry_sailings s {SAILING_DOCKS}
                WHERE s.sailing_day=%s ORDER BY s.departure_minute,s.code LIMIT 100""",
            (day,),
        ).fetchall()
    return {"day": day, "sailings": rows}
