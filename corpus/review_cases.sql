CREATE TABLE IF NOT EXISTS policy_review_owner (
    policy_id text PRIMARY KEY,
    owner text NOT NULL
);

INSERT INTO policy_review_owner VALUES ('synthetic-odl-admissions', 'odl-admissions-office')
ON CONFLICT DO NOTHING;

CREATE TABLE IF NOT EXISTS review_case (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    publication_id uuid NOT NULL REFERENCES edition_publication(id),
    revision_id text NOT NULL REFERENCES lineage_revision(id),
    subject_id text NOT NULL,
    rule_version text NOT NULL,
    owner text NOT NULL,
    evidence jsonb NOT NULL,
    opened_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (revision_id, subject_id, rule_version)
);

CREATE TABLE IF NOT EXISTS publication_receipt (
    publication_id uuid PRIMARY KEY REFERENCES edition_publication(id),
    outcome text NOT NULL CHECK (outcome IN ('review_required', 'no_findings', 'stale')),
    processed_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS review_case_owner_idx ON review_case (owner, opened_at DESC, id DESC);

CREATE TABLE IF NOT EXISTS review_case_resolution (
    case_id bigint PRIMARY KEY REFERENCES review_case(id),
    disposition text NOT NULL CHECK (disposition IN ('accepted', 'dismissed')),
    rationale text NOT NULL CHECK (char_length(rationale) BETWEEN 1 AND 500),
    resolved_by text NOT NULL,
    resolved_at timestamptz NOT NULL DEFAULT now()
);
