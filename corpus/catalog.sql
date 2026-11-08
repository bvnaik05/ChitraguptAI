CREATE TABLE IF NOT EXISTS instrument (
    id text PRIMARY KEY,
    issuer text NOT NULL
);

CREATE TABLE IF NOT EXISTS edition (
    id text PRIMARY KEY,
    instrument_id text NOT NULL REFERENCES instrument(id),
    kind text NOT NULL CHECK (kind IN ('principal', 'amendment')),
    notification_date date NOT NULL,
    notification_number text NOT NULL
);

CREATE TABLE IF NOT EXISTS source_artifact (
    edition_id text NOT NULL REFERENCES edition(id),
    sha256 text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    source_url text NOT NULL,
    retrieved_at timestamptz NOT NULL,
    PRIMARY KEY (edition_id, sha256)
);
