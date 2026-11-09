import argparse
import json
from uuid import UUID

from confluent_kafka import Consumer, KafkaException

from corpus.catalog import connect
from corpus.lineage_catalog import CORPUS
from corpus.publication_relay import BROKER, publication_topic
from corpus.review_cases import process_publication


def publication_consumer(topic: str) -> Consumer:
    consumer = Consumer({
        "bootstrap.servers": BROKER,
        "group.id": f"{topic}.review",
        "auto.offset.reset": "earliest",
        "enable.auto.commit": False,
        "enable.auto.offset.store": False,
        "allow.auto.create.topics": False,
        "session.timeout.ms": 15000,
        "heartbeat.interval.ms": 3000,
    })
    consumer.subscribe([topic])
    return consumer


def consume_one(connection, consumer: Consumer, timeout: float = 1) -> bool:
    message = consumer.poll(timeout)
    if message is None:
        return False
    if message.error():
        raise KafkaException(message.error())

    publication_id = _publication_id(message.key(), message.value())
    status = process_publication(connection, publication_id) if publication_id else "invalid"
    if status in ("evidence_gap", "dependency_error"):
        raise RuntimeError(f"Publication {publication_id} stopped on {status}. Restore evidence and restart the worker.")

    # A crash before this commit causes a redelivery. PostgreSQL already has the outcome.
    for offset in consumer.commit(message=message, asynchronous=False):
        if offset.error:
            raise KafkaException(offset.error)
    print(f"Publication {publication_id or 'unknown'} at offset {message.offset()}: {status}", flush=True)
    return True


def _publication_id(key: bytes | None, value: bytes | None) -> UUID | None:
    if key is None or len(key) != 36 or value is None or len(value) > 128:
        return None
    try:
        payload = json.loads(value.decode("utf-8"))
        if not isinstance(payload, dict) or set(payload) != {"publication_id"}:
            return None
        if not isinstance(payload["publication_id"], str):
            return None
        publication_id = UUID(payload["publication_id"])
    except ValueError:
        return None
    canonical = str(publication_id)
    return publication_id if canonical == payload["publication_id"] and canonical.encode() == key else None


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Consume approved publication events and open local review cases.")
    parser.add_argument("--once", action="store_true", help="Process one event or wait up to 45 seconds.")
    args = parser.parse_args()
    with connect(connect_timeout=3, options="-c statement_timeout=10000") as connection:
        connection.execute((CORPUS / "review_cases.sql").read_text(encoding="utf-8"))
        connection.commit()
        consumer = publication_consumer(publication_topic())
        try:
            if args.once:
                if not consume_one(connection, consumer, timeout=45):
                    parser.exit(1, "No publication event arrived.\n")
            else:
                while True:
                    consume_one(connection, consumer)
        except KeyboardInterrupt:
            pass
        except RuntimeError as error:
            parser.exit(1, f"{error}\n")
        finally:
            consumer.close()
