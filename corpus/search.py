import re

from corpus.import_source import EDITION_ID
from corpus.review import notification_evidence


# This preview searches one verified public artifact version.
PUBLIC_CHECKSUM = "dfa47c40b697f9a7dd0d058529e648de4149d9cc5296fd24bf4560c49849e93c"


def lookup_identifier(connection, query):
    artifact = connection.execute(
        """SELECT a.*, e.notification_number, e.notification_date, i.issuer
           FROM source_artifact a
           JOIN edition e ON a.edition_id = e.id
           JOIN instrument i ON e.instrument_id = i.id
           WHERE a.edition_id = %s AND a.sha256 = %s""",
        (EDITION_ID, PUBLIC_CHECKSUM),
    ).fetchone()
    if artifact is None or _identifier(query) != _identifier(artifact["notification_number"]):
        return None

    run = public_native_run(connection)
    review_state = None
    if run:
        decision = connection.execute(
            "SELECT decision, evidence FROM review_decision WHERE extraction_id = %s",
            (run["id"],),
        ).fetchone()
        review_state = decision["decision"] if decision else "pending"
    evidence = None if review_state == "rejected" else notification_evidence(run)
    if review_state == "accepted" and evidence and evidence.model_dump() != decision["evidence"]:
        evidence = None
    if evidence and _identifier(evidence.value) == _identifier(query):
        return {**artifact, "evidence": evidence, "page_url": page_url(evidence.page), "review_state": review_state}
    return {**artifact, "evidence": None, "page_url": None, "review_state": review_state}


def public_native_run(connection, extraction_id=None):
    return next(iter(public_native_runs(connection, extraction_id, limit=1)), None)


def public_native_runs(connection, extraction_id=None, limit=None):
    return connection.execute(
        """SELECT * FROM extraction
           WHERE edition_id = %s AND sha256 = %s AND method = 'native'
             AND status IN ('ready', 'needs_ocr')
             AND (%s::uuid IS NULL OR id = %s)
           ORDER BY created_at DESC, id DESC LIMIT %s""",
        (EDITION_ID, PUBLIC_CHECKSUM, extraction_id, extraction_id, limit),
    ).fetchall()


def page_url(page):
    return f"/artifacts/{PUBLIC_CHECKSUM}/page?page={page}"


def _identifier(value):
    return re.sub(r"\s+\(", "(", value.strip().casefold())
