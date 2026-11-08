CREATE TABLE IF NOT EXISTS lineage_provision (
    id text PRIMARY KEY,
    label text NOT NULL
);

CREATE TABLE IF NOT EXISTS lineage_source (
    edition_id text PRIMARY KEY,
    sha256 text NOT NULL,
    locator text NOT NULL,
    gazette_date date,
    FOREIGN KEY (edition_id, sha256) REFERENCES source_artifact(edition_id, sha256)
);

CREATE TABLE IF NOT EXISTS lineage_revision (
    id text PRIMARY KEY,
    provision_id text NOT NULL REFERENCES lineage_provision(id),
    edition_id text NOT NULL REFERENCES lineage_source(edition_id),
    first_year integer NOT NULL,
    end_year integer,
    predecessor_id text,
    evidence jsonb NOT NULL,
    UNIQUE (provision_id, edition_id),
    UNIQUE (provision_id, first_year),
    CHECK (end_year IS NULL OR end_year > first_year),
    CHECK (predecessor_id IS NULL OR predecessor_id <> id)
);
