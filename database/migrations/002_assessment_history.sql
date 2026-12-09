CREATE TABLE assessment (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    telegram_user_id bigint NOT NULL CHECK (telegram_user_id > 0),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    raw_input text NOT NULL,
    ingredients text[] NOT NULL CHECK (cardinality(ingredients) > 0),
    score smallint NOT NULL CHECK (score BETWEEN 0 AND 100)
);

CREATE INDEX assessment_owner_history_idx
    ON assessment (telegram_user_id, created_at DESC, id DESC);
