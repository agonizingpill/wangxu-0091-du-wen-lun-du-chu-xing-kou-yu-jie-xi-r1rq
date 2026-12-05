"""Deterministic fixture for the fictional South Bay ferry desk."""

from datetime import date

from domain.text_normalization import normalize


def seed(conn):
    docks = (
        ("SOUTH", "南湾渡口", "南湾"),
        ("STONE_E", "石港东码头", "海湾东岸"),
        ("STONE_I", "石港岛码头", "石岛"),
        ("WEST", "白汐客运码头", "海湾西岸"),
    )
    for dock in docks:
        conn.execute(
            """INSERT INTO ferry_docks(code,label,municipality) VALUES (%s,%s,%s)
               ON CONFLICT DO NOTHING""",
            dock,
        )

    day = date(2026, 12, 4)
    sailings = (
        ("SW-E-000", "SOUTH", "STONE_E", day, 470, 28, 0, 4, "scheduled"),
        ("SW-E-081", "SOUTH", "STONE_E", day, 490, 24, 5, 0, "scheduled"),
        ("SW-E-082", "SOUTH", "STONE_E", day, 500, 24, 4, 2, "cancelled"),
        ("SW-E-091", "SOUTH", "STONE_E", day, 550, 0, 4, 0, "scheduled"),
        ("SW-E-132", "SOUTH", "STONE_E", day, 800, 22, 3, 0, "scheduled"),
        ("SW-I-085", "SOUTH", "STONE_I", day, 510, 21, 4, 0, "scheduled"),
        ("WT-E-094", "WEST", "STONE_E", day, 580, 12, 3, 1, "scheduled"),
        ("E-SW-112", "STONE_E", "SOUTH", day, 680, 35, 10, 0, "scheduled"),
    )
    for sailing in sailings:
        conn.execute(
            """INSERT INTO ferry_sailings(code,departure_dock,arrival_dock,sailing_day,
                        departure_minute,passenger_space,cycle_space,car_space,state)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
            sailing,
        )

    for surface, dock, scope in (
        ("南岸", "SOUTH", "shared"),
        ("石港", "STONE_E", "bay"),
        ("石港", "STONE_I", "island"),
        ("石港东", "STONE_E", "shared"),
        ("白汐", "WEST", "shared"),
    ):
        conn.execute(
            """INSERT INTO ferry_aliases(surface,alias_key,dock_code,scope,state,review_reason)
               VALUES (%s,%s,%s,%s,'approved','首班发布词表') ON CONFLICT DO NOTHING""",
            (surface, normalize(surface), dock, scope),
        )
