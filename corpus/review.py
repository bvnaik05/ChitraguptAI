import argparse
import json
import re
from uuid import UUID

from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from corpus.catalog import artifact_directory, connect
from corpus.import_source import EDITION_ID


NUMBER_PATTERN = r"\d{1,4}-\d{1,4}/\d{4}\s*\(DEB-I\)"


class NotificationEvidence(BaseModel):
    value: str = Field(pattern=f"^{NUMBER_PATTERN}$")
    page: int = Field(ge=1)
    start: int = Field(ge=0)
    end: int = Field(gt=0)


def notification_evidence(run):
    if run is None or run["method"] != "native" or run["status"] == "failed":
        return None
    path = artifact_directory(run["sha256"]) / f"{run['id']}.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    for page in document["pages"]:
        match = re.search(rf"\b{NUMBER_PATTERN}", page["text"])
        if match:
            return NotificationEvidence(
                value=match.group(), page=page["page"], start=match.start(), end=match.end()
            )
    return None


def record_decision(connection, extraction_id, decision):
    run = connection.execute(
        "SELECT * FROM extraction WHERE id = %s AND edition_id = %s",
        (extraction_id, EDITION_ID),
    ).fetchone()
    evidence = notification_evidence(run)
    if evidence is None:
        raise ValueError("This extraction has no notification number proposal.")
    connection.execute(
        """INSERT INTO review_decision (extraction_id, decision, evidence)
           VALUES (%s, %s, %s)""",
        (extraction_id, decision, Jsonb(evidence.model_dump())),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Record a decision using your PostgreSQL login.")
    parser.add_argument("extraction_id", type=UUID)
    parser.add_argument("decision", choices=["accepted", "rejected"])
    args = parser.parse_args()
    with connect() as connection:
        record_decision(connection, args.extraction_id, args.decision)
    print(f"Recorded {args.decision} for {args.extraction_id}")
