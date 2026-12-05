"""Enforce route, service-day, departure time and vehicle capacity together."""

from datetime import date


def eligible_sailings(conn, intent: dict) -> list[str]:
    origin, destination = (intent["docks"][role]["selected"] for role in ("departure", "arrival"))
    rows = conn.execute(
        """SELECT code FROM ferry_sailings WHERE sailing_day=%s AND departure_dock=%s
           AND arrival_dock=%s AND departure_minute >= %s AND departure_minute < %s
           AND state='scheduled' AND passenger_space > 0
           AND (%s <> 'bicycle' OR cycle_space > 0) AND (%s <> 'car' OR car_space > 0)
           ORDER BY departure_minute,code LIMIT 12""",
        (
            date.fromisoformat(intent["day"]), origin, destination,
            intent["start_minute"], intent["end_minute"], intent["vehicle"], intent["vehicle"],
        ),
    )
    return [row["code"] for row in rows]
