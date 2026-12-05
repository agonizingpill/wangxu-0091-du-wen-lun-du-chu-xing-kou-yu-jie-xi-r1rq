CREATE TABLE ferry_inquiries (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    previous_id bigint REFERENCES ferry_inquiries(id),
    utterance text NOT NULL CHECK (char_length(utterance) BETWEEN 2 AND 200),
    service_day date NOT NULL,
    context_scope text CHECK (context_scope IN ('bay', 'island')),
    explicit_departure text REFERENCES ferry_docks(code),
    explicit_arrival text REFERENCES ferry_docks(code),
    requested_by bigint NOT NULL REFERENCES users(id),
    state text NOT NULL DEFAULT 'queued'
        CHECK (state IN ('queued', 'clarify', 'ready', 'no_sailing')),
    interpretation jsonb,
    CHECK ((state = 'queued') = (interpretation IS NULL)),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE ferry_inquiry_matches (
    inquiry_id bigint NOT NULL REFERENCES ferry_inquiries(id) ON DELETE CASCADE,
    sailing_code text NOT NULL REFERENCES ferry_sailings(code),
    rank smallint NOT NULL CHECK (rank BETWEEN 1 AND 12),
    PRIMARY KEY (inquiry_id, sailing_code),
    UNIQUE (inquiry_id, rank)
);
