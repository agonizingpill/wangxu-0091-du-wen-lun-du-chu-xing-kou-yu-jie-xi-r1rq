CREATE TABLE ferry_aliases (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    surface text NOT NULL,
    alias_key text NOT NULL CHECK (length(alias_key) BETWEEN 2 AND 30),
    dock_code text NOT NULL REFERENCES ferry_docks(code),
    scope text NOT NULL CHECK (scope IN ('shared', 'bay', 'island')),
    state text NOT NULL DEFAULT 'pending' CHECK (state IN ('pending', 'approved', 'rejected')),
    proposed_by bigint REFERENCES users(id),
    reviewed_by bigint REFERENCES users(id),
    review_reason text,
    UNIQUE (alias_key, scope, dock_code),
    CHECK ((state = 'pending') = (review_reason IS NULL))
);
CREATE UNIQUE INDEX ferry_aliases_unique_active ON ferry_aliases (alias_key, scope)
    WHERE state = 'approved';
