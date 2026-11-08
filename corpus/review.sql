CREATE TABLE IF NOT EXISTS review_decision (
    extraction_id uuid PRIMARY KEY REFERENCES extraction(id),
    decision text NOT NULL CHECK (decision IN ('accepted', 'rejected')),
    evidence jsonb NOT NULL,
    reviewer text NOT NULL DEFAULT current_user,
    decided_at timestamptz NOT NULL DEFAULT now()
);
