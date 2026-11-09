CASE_FIELDS = """c.id::text AS id, c.revision_id, c.subject_id, c.rule_version, c.owner,
                 c.opened_at, r.disposition"""
CASE_ACCESS = """
FROM review_case c JOIN workspace_actor a ON a.id = %s AND a.expires_at > now()
LEFT JOIN review_case_resolution r ON r.case_id = c.id
WHERE (a.role = 'administrator' OR (a.role = 'reviewer' AND c.owner = a.department))
"""


def visible_cases(connection, actor_id):
    return connection.execute(
        f"""SELECT {CASE_FIELDS} {CASE_ACCESS}
            ORDER BY c.opened_at DESC, c.id DESC LIMIT 100""",
        (actor_id,),
    ).fetchall()


def visible_case(connection, actor_id, case_id):
    return connection.execute(
        f"""SELECT {CASE_FIELDS}, c.evidence, r.rationale, r.resolved_by, r.resolved_at
            {CASE_ACCESS} AND c.id = %s""",
        (actor_id, case_id),
    ).fetchone()


def resolve_case(connection, actor_id, case_id, disposition, rationale):
    return connection.execute(
        f"""WITH permitted AS (
                SELECT c.id {CASE_ACCESS} AND c.id = %s
            ), saved AS (
                INSERT INTO review_case_resolution (case_id, resolved_by, disposition, rationale)
                SELECT id, %s, %s, %s FROM permitted ON CONFLICT (case_id) DO NOTHING RETURNING case_id
            )
            SELECT EXISTS (SELECT 1 FROM permitted) AS permitted, EXISTS (SELECT 1 FROM saved) AS saved""",
        (actor_id, case_id, actor_id, disposition, rationale),
    ).fetchone()
