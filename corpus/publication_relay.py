import json
import os
from uuid import UUID

from confluent_kafka import KafkaException, Producer

from corpus.catalog import connect


BROKER = os.environ.get("CHITRAGUPT_KAFKA_BROKER", "127.0.0.1:9092")


def publication_topic() -> str:
    return os.environ.get("CHITRAGUPT_PUBLICATION_TOPIC", "chitragupt.publication.v1")


def relay_one(connection, producer: Producer, topic: str) -> bool:
    with connection.transaction():
        pending = connection.execute(
            """SELECT o.publication_id FROM publication_outbox o
               JOIN edition_publication p ON p.id = o.publication_id
               WHERE o.sent_at IS NULL ORDER BY p.published_at, o.publication_id
               LIMIT 1 FOR UPDATE OF o SKIP LOCKED""",
        ).fetchone()
        if pending is None:
            return False

        publication_id = pending["publication_id"]
        send_publication(producer, topic, publication_id)
        connection.execute(
            "UPDATE publication_outbox SET sent_at = now() WHERE publication_id = %s", (publication_id,),
        )
    return True


def send_publication(producer: Producer, topic: str, publication_id: UUID):
    delivery = []
    producer.produce(
        topic, key=str(publication_id), value=json.dumps({"publication_id": str(publication_id)}),
        on_delivery=lambda error, _message: delivery.append(error),
    )
    if producer.flush(10) or not delivery:
        raise TimeoutError("Kafka did not acknowledge the publication event.")
    if delivery[0] is not None:
        raise KafkaException(delivery[0])


def publication_producer() -> Producer:
    return Producer({"bootstrap.servers": BROKER, "enable.idempotence": True, "delivery.timeout.ms": 8000})


if __name__ == "__main__":
    producer = publication_producer()
    topic = publication_topic()
    with connect(connect_timeout=3, options="-c statement_timeout=10000") as connection:
        count = 0
        while relay_one(connection, producer, topic):
            count += 1
    print(f"Relayed {count} publication events.")
