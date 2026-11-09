import argparse
import re
from hashlib import sha256
from secrets import token_urlsafe

from corpus.catalog import connect
from corpus.lineage_catalog import CORPUS


SLUG = r"^[a-z0-9][a-z0-9-]{0,79}$"
TOKEN = r"^[A-Za-z0-9_-]{43}$"
ROLES = ("reader", "reviewer", "administrator")


def connect_workspace():
    return connect(connect_timeout=3, options="-c statement_timeout=3000")


def identify(connection, credential):
    if not re.fullmatch(TOKEN, credential):
        return None
    return connection.execute(
        """SELECT id, department, role FROM workspace_actor
           WHERE token_digest = %s AND expires_at > now()""",
        (sha256(credential.encode()).digest(),),
    ).fetchone()


def visible_policies(connection, actor_id):
    return connection.execute(
        """SELECT p.id, p.title, p.department, access.can_manage
           FROM workspace_policy_access access JOIN workspace_policy p ON p.id = access.policy_id
           WHERE access.actor_id = %s ORDER BY p.department, p.id""",
        (actor_id,),
    ).fetchall()


def visible_policy(connection, actor_id, policy_id):
    record = connection.execute(
        """SELECT p.id, p.title, p.department, p.body, access.can_manage
           FROM workspace_policy_access access JOIN workspace_policy p ON p.id = access.policy_id
           WHERE access.actor_id = %s AND access.policy_id = %s""",
        (actor_id, policy_id),
    ).fetchone()
    if record is None:
        return None
    record["comments"] = connection.execute(
        """SELECT c.id, c.actor_id, c.body, c.created_at FROM workspace_comment c
           JOIN workspace_policy_access access ON access.policy_id = c.policy_id
           WHERE access.actor_id = %s AND access.policy_id = %s ORDER BY c.id DESC LIMIT 50""",
        (actor_id, policy_id),
    ).fetchall()
    record["grants"] = connection.execute(
        """SELECT g.actor_id FROM workspace_grant g
           JOIN workspace_policy_access access ON access.policy_id = g.policy_id
           WHERE access.actor_id = %s AND access.policy_id = %s AND access.can_manage ORDER BY g.actor_id""",
        (actor_id, policy_id),
    ).fetchall()
    return record


def add_comment(connection, actor_id, policy_id, body):
    return connection.execute(
        """INSERT INTO workspace_comment (policy_id, actor_id, body)
           SELECT policy_id, actor_id, %s FROM workspace_policy_access
           WHERE actor_id = %s AND policy_id = %s RETURNING id""",
        (body, actor_id, policy_id),
    ).fetchone() is not None


def grant_policy(connection, actor_id, policy_id, recipient):
    return connection.execute(
        """INSERT INTO workspace_grant (policy_id, actor_id)
           SELECT access.policy_id, recipient.id
           FROM workspace_policy_access access JOIN workspace_actor recipient ON recipient.id = %s
           WHERE access.actor_id = %s AND access.policy_id = %s AND access.can_manage
           ON CONFLICT (policy_id, actor_id) DO UPDATE SET actor_id = EXCLUDED.actor_id
           RETURNING policy_id""",
        (recipient, actor_id, policy_id),
    ).fetchone() is not None


def revoke_policy(connection, actor_id, policy_id, recipient):
    return connection.execute(
        """WITH permitted AS (
               SELECT policy_id FROM workspace_policy_access
               WHERE actor_id = %s AND policy_id = %s AND can_manage
           ), revoked AS (
               DELETE FROM workspace_grant WHERE actor_id = %s
               AND policy_id IN (SELECT policy_id FROM permitted)
           ) SELECT policy_id FROM permitted""",
        (actor_id, policy_id, recipient),
    ).fetchone() is not None


def issue_token(connection, actor_id, department, role):
    token = token_urlsafe(32)
    connection.execute(
        """INSERT INTO workspace_actor VALUES (%s, %s, %s, %s, now() + interval '7 days')
           ON CONFLICT (id) DO UPDATE SET department = EXCLUDED.department, role = EXCLUDED.role,
               token_digest = EXCLUDED.token_digest, expires_at = EXCLUDED.expires_at""",
        (actor_id, department, role, sha256(token.encode()).digest()),
    )
    return token


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Initialize the local workspace or issue a seven-day access token.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init")
    actor = commands.add_parser("issue")
    actor.add_argument("actor")
    actor.add_argument("department")
    actor.add_argument("role", choices=ROLES)
    args = parser.parse_args()
    if args.command == "init":
        with connect_workspace() as connection:
            connection.execute((CORPUS / "workspace.sql").read_text(encoding="utf-8"))
    else:
        if not re.fullmatch(SLUG, args.actor) or not re.fullmatch(SLUG, args.department):
            parser.error("Use lowercase actor and department identifiers.")
        with connect_workspace() as connection:
            token = issue_token(connection, args.actor, args.department, args.role)
        print(token)
