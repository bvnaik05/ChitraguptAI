import os

from neo4j import GraphDatabase, Query


def connect_graph():
    return GraphDatabase.driver(
        "bolt://127.0.0.1:7687",
        auth=("neo4j", os.environ["CHITRAGUPT_GRAPH_PASSWORD"]),
        connection_timeout=3,
        connection_acquisition_timeout=5,
        max_transaction_retry_time=0,
    )


def rebuild_graph(connection, driver):
    with connection.transaction():
        # Serialize full rebuilds so an older snapshot cannot overwrite a newer one.
        connection.execute("SELECT pg_advisory_xact_lock(4981034)")
        revisions = connection.execute(
            """SELECT id, provision_id, predecessor_id
               FROM lineage_revision ORDER BY id"""
        ).fetchall()
        with driver.session(database="neo4j") as session, session.begin_transaction(timeout=45) as tx:
            tx.run("MATCH (r:ChitraguptPublicRevision) DETACH DELETE r").consume()
            tx.run(
                """UNWIND $rows AS row
                   CREATE (:ChitraguptPublicRevision {id: row.id, provision_id: row.provision_id})""",
                rows=revisions,
            ).consume()
            tx.run(
                """UNWIND $rows AS row
                   MATCH (r:ChitraguptPublicRevision {id: row.id, provision_id: row.provision_id})
                   MATCH (p:ChitraguptPublicRevision {id: row.predecessor_id, provision_id: row.provision_id})
                   CREATE (r)-[:AMENDS]->(p)""",
                rows=revisions,
            ).consume()
            tx.commit()
    return len(revisions)


def graph_path(driver, provision_id, revision_id):
    query = Query(
        """MATCH path=(r:ChitraguptPublicRevision {id: $revision_id})
                      -[:AMENDS*0..8]->(:ChitraguptPublicRevision)
           WHERE all(node IN nodes(path) WHERE node.provision_id = $provision_id)
           WITH path ORDER BY length(path) DESC LIMIT 1
           RETURN [node IN nodes(path) | node.id] AS revisions""",
        timeout=10,
    )
    rows, _, _ = driver.execute_query(
        query, provision_id=provision_id, revision_id=revision_id, database_="neo4j", routing_="r"
    )
    return rows[0]["revisions"] if rows else []


if __name__ == "__main__":
    from corpus.catalog import connect

    with connect() as connection, connect_graph() as driver:
        print(f"Projected {rebuild_graph(connection, driver)} public provision revisions.")
