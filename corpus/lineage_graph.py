import os

from neo4j import GraphDatabase, Query


def connect_graph():
    password = os.environ.get("CHITRAGUPT_GRAPH_PASSWORD")
    if not password:
        raise OSError("The local lineage graph is not configured.")
    return GraphDatabase.driver(
        os.environ.get("CHITRAGUPT_GRAPH_URI", "bolt://127.0.0.1:7687"),
        auth=("neo4j", password),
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
        dependencies = connection.execute(
            "SELECT policy_id, provision_id FROM lineage_demo_dependency ORDER BY policy_id, provision_id"
        ).fetchall()
        with driver.session(database="neo4j") as session, session.begin_transaction(timeout=120) as tx:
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
            _project_dependencies(tx, dependencies)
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


def graph_impact(driver, revision_ids):
    query = Query(
        """MATCH (r:ChitraguptPublicRevision)-[:AMENDS]->(p:ChitraguptPublicRevision)
           WHERE r.id IN $revision_ids AND p.provision_id = r.provision_id
           OPTIONAL MATCH (d:ChitraguptDemoPolicy)-[:DEPENDS_ON]->(c:ChitraguptPublicProvision)
           WHERE c.id = r.provision_id
           RETURN r.id AS revision, p.id AS predecessor, d.id AS policy""",
        timeout=10,
    )
    rows, _, _ = driver.execute_query(query, revision_ids=revision_ids, database_="neo4j", routing_="r")
    return {(row["revision"], row["predecessor"], row["policy"]) for row in rows}


def _project_dependencies(tx, dependencies):
    tx.run(
        """MATCH (n) WHERE n:ChitraguptDemoPolicy OR n:ChitraguptPublicProvision
           DETACH DELETE n"""
    ).consume()
    tx.run(
        """UNWIND $rows AS row
           MERGE (d:ChitraguptDemoPolicy {id: row.policy_id})
           MERGE (p:ChitraguptPublicProvision {id: row.provision_id})
           CREATE (d)-[:DEPENDS_ON]->(p)""",
        rows=dependencies,
    ).consume()


if __name__ == "__main__":
    from corpus.catalog import connect

    with connect() as connection, connect_graph() as driver:
        print(f"Projected {rebuild_graph(connection, driver)} public provision revisions.")
