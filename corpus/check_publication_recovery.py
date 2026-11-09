import json
import os
import subprocess
import sys
from contextlib import closing, redirect_stdout
from io import StringIO
from uuid import uuid4

from confluent_kafka.admin import AdminClient, NewTopic

from corpus.catalog import connect
from corpus.lineage_catalog import CORPUS, SOURCES, import_edition
from corpus.publication import publish_edition
from corpus.publication_relay import BROKER, publication_producer, publication_topic, relay_one
from corpus.publication_worker import consume_one, publication_consumer
from corpus.review_cases import process_publication


EDITION = "ugc-odl-online-2024"
PROVISO = "ugc-odl-online-3-a-i-proviso-1"


def check_recovery():
    _prepare_test_catalog()
    topic = f"chitragupt.phase6.test.{uuid4().hex}"
    os.environ["CHITRAGUPT_PUBLICATION_TOPIC"] = topic
    admin = AdminClient({"bootstrap.servers": BROKER})
    topics = admin.create_topics([NewTopic(topic, num_partitions=1, replication_factor=1)], request_timeout=55)
    topics[topic].result(60)
    producer = publication_producer()

    with connect() as db:
        publication_id = publish_edition(db, EDITION)
        assert publication_id == publish_edition(db, EDITION)
    _check_unresolved_reference(publication_id)

    with connect() as db:
        # Kafka keeps the event even if the relay dies before its PostgreSQL commit.
        with db.transaction(force_rollback=True):
            assert relay_one(db, producer, topic)
        assert relay_one(db, producer, topic)
        assert not relay_one(db, producer, topic)

    interrupted = _run("check_publication_recovery", "--interrupt-worker")
    assert interrupted.returncode == 91, interrupted.stderr
    original = _cases()
    assert len(original) == 1
    case = original[0]
    assert case["revision_id"] == f"{PROVISO}@2024"
    assert case["subject_id"] == "synthetic-odl-admissions" and case["owner"] == "odl-admissions-office"
    assert case["rule_version"] == "dependent-policy@1"
    comparison = case["evidence"]["comparison"]
    assert comparison["left"]["evidence"]["citation"]["revision_id"] == f"{PROVISO}@2021"
    assert comparison["right"]["evidence"]["citation"]["revision_id"] == case["revision_id"]
    print("Worker stopped after the database commit with one review case and no Kafka offset commit.", flush=True)

    _expect_outcome(0, "duplicate")
    _expect_outcome(1, "duplicate")
    with connect() as db:
        old_id = publish_edition(db, "ugc-odl-online-2021")
        assert relay_one(db, producer, topic)
    _expect_outcome(2, "stale")
    with connect() as db:
        assert db.execute(
            "SELECT outcome FROM publication_receipt WHERE publication_id = %s", (old_id,),
        ).fetchone()["outcome"] == "stale"
    assert _cases() == original
    opened = _run("review_cases", str(publication_id))
    assert opened.returncode == 0, opened.stderr
    displayed, = json.loads(opened.stdout)
    assert displayed["id"] == case["id"] and displayed["evidence"] == case["evidence"]
    print("Restart, duplicate delivery, and a late 2021 event preserved the same 2024 case.", flush=True)


def _prepare_test_catalog():
    with connect() as db:
        if not db.info.dbname.startswith("chitragupt_phase6_"):
            raise ValueError("Use a fresh database with a name that starts with chitragupt_phase6_.")
        if db.execute("SELECT to_regclass('edition_publication') AS existing").fetchone()["existing"]:
            raise ValueError("The recovery check requires a fresh database.")
        for name in ("catalog.sql", "lineage.sql"):
            db.execute((CORPUS / name).read_text(encoding="utf-8"))
        for edition_id in SOURCES:
            import_edition(db, edition_id)
        for name in ("lineage-impact.sql", "publication.sql", "review_cases.sql"):
            db.execute((CORPUS / name).read_text(encoding="utf-8"))


def _check_unresolved_reference(publication_id):
    with connect() as db:
        with db.transaction(force_rollback=True):
            db.execute("DELETE FROM lineage_revision WHERE id = %s", (f"{PROVISO}@2021",))
            assert process_publication(db, publication_id) == "evidence_gap"
            assert process_publication(db, publication_id) == "evidence_gap"
            case, = db.execute("SELECT rule_version, owner FROM review_case").fetchall()
            assert case == {"rule_version": "unresolved-amendment@1", "owner": "catalog-review"}
            assert db.execute("SELECT 1 FROM publication_receipt").fetchone() is None
    print("A missing predecessor opened one catalog review and left the event retryable.", flush=True)


def _cases():
    with connect() as db:
        return db.execute("SELECT * FROM review_case ORDER BY id").fetchall()


def _run(module, *args):
    return subprocess.run(
        [sys.executable, "-m", f"corpus.{module}", *args], capture_output=True, text=True, timeout=240,
    )


def _expect_outcome(offset, outcome):
    with connect() as db, closing(publication_consumer(publication_topic())) as worker:
        with redirect_stdout(StringIO()) as output:
            assert consume_one(db, worker, timeout=60)
    assert f"at offset {offset}: {outcome}" in output.getvalue(), output.getvalue()


def _interrupt_worker():
    consumer = publication_consumer(publication_topic())

    class InterruptedConsumer:
        poll = consumer.poll

        def commit(self, **_):
            os._exit(91)

    with connect() as db:
        assert consume_one(db, InterruptedConsumer(), timeout=45)


if __name__ == "__main__":
    if sys.argv[1:] == ["--interrupt-worker"]:
        _interrupt_worker()
    else:
        check_recovery()
