CREATE TABLE IF NOT EXISTS edition_publication (
    id uuid PRIMARY KEY,
    edition_id text NOT NULL UNIQUE REFERENCES lineage_source(edition_id),
    source_sha256 text NOT NULL,
    approved_by text NOT NULL DEFAULT session_user,
    published_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (edition_id, source_sha256) REFERENCES source_artifact(edition_id, sha256)
);

CREATE TABLE IF NOT EXISTS publication_outbox (
    publication_id uuid PRIMARY KEY REFERENCES edition_publication(id),
    sent_at timestamptz
);
