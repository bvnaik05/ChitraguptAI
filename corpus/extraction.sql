CREATE TABLE IF NOT EXISTS extraction (
    id uuid PRIMARY KEY,
    edition_id text NOT NULL,
    sha256 text NOT NULL,
    method text NOT NULL CHECK (method IN ('native', 'layout')),
    parser_version text NOT NULL,
    status text NOT NULL CHECK (status IN ('ready', 'needs_ocr', 'partial', 'failed')),
    detail text,
    created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (edition_id, sha256) REFERENCES source_artifact(edition_id, sha256)
);
