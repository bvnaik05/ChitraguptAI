CREATE TABLE IF NOT EXISTS workspace_actor (
    id text PRIMARY KEY CHECK (id ~ '^[a-z0-9][a-z0-9-]{0,79}$'),
    department text NOT NULL CHECK (department ~ '^[a-z0-9][a-z0-9-]{0,79}$'),
    role text NOT NULL CHECK (role IN ('reader', 'reviewer', 'administrator')),
    token_digest bytea NOT NULL UNIQUE,
    expires_at timestamptz NOT NULL
);

CREATE TABLE IF NOT EXISTS workspace_policy (
    id text PRIMARY KEY,
    title text NOT NULL,
    department text NOT NULL,
    body text NOT NULL
);

CREATE TABLE IF NOT EXISTS workspace_grant (
    policy_id text REFERENCES workspace_policy(id) ON DELETE CASCADE,
    actor_id text REFERENCES workspace_actor(id) ON DELETE CASCADE,
    PRIMARY KEY (policy_id, actor_id)
);

CREATE OR REPLACE VIEW workspace_policy_access AS
SELECT actor.id AS actor_id, policy.id AS policy_id,
       (actor.role = 'administrator' OR
        (actor.role = 'reviewer' AND actor.department = policy.department)) AS can_manage
FROM workspace_actor actor CROSS JOIN workspace_policy policy
WHERE actor.expires_at > now()
  AND (actor.role = 'administrator'
       OR (actor.role = 'reviewer' AND actor.department = policy.department)
       OR EXISTS (SELECT 1 FROM workspace_grant grant_row
                  WHERE grant_row.policy_id = policy.id AND grant_row.actor_id = actor.id));

CREATE TABLE IF NOT EXISTS workspace_comment (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    policy_id text NOT NULL REFERENCES workspace_policy(id) ON DELETE CASCADE,
    actor_id text NOT NULL REFERENCES workspace_actor(id),
    body text NOT NULL CHECK (char_length(body) BETWEEN 1 AND 1000),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS workspace_comment_policy_idx ON workspace_comment (policy_id, id DESC);

INSERT INTO workspace_policy (id, title, department, body) VALUES (
    'synthetic-admissions-workspace',
    'Synthetic admissions working policy',
    'odl-admissions-office',
    'Training fixture. Before the next intake, confirm the revised ODL eligibility conditions and record the internal approval.'
) ON CONFLICT DO NOTHING;
