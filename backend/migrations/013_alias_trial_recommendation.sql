-- 试读推荐：记录别名数据版本，并缓存最近一次推荐快照。
ALTER TABLE ferry_aliases ADD COLUMN changed_at timestamptz NOT NULL DEFAULT now();

CREATE OR REPLACE FUNCTION ferry_aliases_touch() RETURNS trigger AS $$
BEGIN
    NEW.changed_at := now();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER ferry_aliases_changed
    BEFORE INSERT OR UPDATE ON ferry_aliases
    FOR EACH ROW EXECUTE FUNCTION ferry_aliases_touch();

CREATE TABLE ferry_alias_recommendation_snapshots (
    id smallint PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    fingerprint text NOT NULL,
    payload jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
