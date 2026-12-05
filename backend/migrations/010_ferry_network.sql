CREATE TABLE ferry_docks (
    code text PRIMARY KEY CHECK (code ~ '^[A-Z][A-Z0-9_-]{1,15}$'),
    label text NOT NULL UNIQUE,
    municipality text NOT NULL
);

CREATE TABLE ferry_sailings (
    code text PRIMARY KEY,
    departure_dock text NOT NULL REFERENCES ferry_docks(code),
    arrival_dock text NOT NULL REFERENCES ferry_docks(code),
    sailing_day date NOT NULL,
    departure_minute smallint NOT NULL CHECK (departure_minute BETWEEN 0 AND 1439),
    passenger_space smallint NOT NULL CHECK (passenger_space >= 0),
    cycle_space smallint NOT NULL CHECK (cycle_space >= 0),
    car_space smallint NOT NULL CHECK (car_space >= 0),
    state text NOT NULL CHECK (state IN ('scheduled', 'cancelled')),
    CHECK (departure_dock <> arrival_dock)
);
CREATE INDEX ferry_sailings_route_window ON ferry_sailings
    (departure_dock, arrival_dock, sailing_day, departure_minute);
