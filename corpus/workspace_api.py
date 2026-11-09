from contextlib import contextmanager
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from psycopg import OperationalError
from psycopg.errors import QueryCanceled, UndefinedTable
from pydantic import BaseModel, ConfigDict, StringConstraints

from corpus.workspace import (
    SLUG, add_comment, connect_workspace, grant_policy, identify, revoke_policy, visible_policies, visible_policy,
)


router = APIRouter(prefix="/workspace")
Bearer = Annotated[HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))]
PolicyId = Annotated[str, Path(pattern=SLUG)]
NO_STORE = {"Cache-Control": "no-store"}


class Comment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    body: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


@router.get("/session")
def session(credential: Bearer, response: Response):
    with workspace_session(credential, response) as (_connection, actor):
        return actor


@router.get("/policies")
def policies(credential: Bearer, response: Response):
    with workspace_session(credential, response) as (connection, actor):
        return visible_policies(connection, actor["id"])


@router.get("/policies/{policy_id}")
def policy(policy_id: PolicyId, credential: Bearer, response: Response):
    with workspace_session(credential, response) as (connection, actor):
        record = visible_policy(connection, actor["id"], policy_id)
    if record is None:
        raise HTTPException(404, "Policy not found.", headers=NO_STORE)
    return record


@router.post("/policies/{policy_id}/comments", status_code=201)
def comment(policy_id: PolicyId, request: Comment, credential: Bearer, response: Response):
    with workspace_session(credential, response) as (connection, actor):
        if not add_comment(connection, actor["id"], policy_id, request.body):
            raise HTTPException(404, "Policy not found.", headers=NO_STORE)
    return {"saved": True}


@router.put("/policies/{policy_id}/grants/{recipient}")
def grant(policy_id: PolicyId, recipient: PolicyId, credential: Bearer, response: Response):
    with workspace_session(credential, response) as (connection, actor):
        if not grant_policy(connection, actor["id"], policy_id, recipient):
            raise HTTPException(404, "Policy or recipient unavailable.", headers=NO_STORE)
    return {"saved": True}


@router.delete("/policies/{policy_id}/grants/{recipient}")
def revoke(policy_id: PolicyId, recipient: PolicyId, credential: Bearer, response: Response):
    with workspace_session(credential, response) as (connection, actor):
        if not revoke_policy(connection, actor["id"], policy_id, recipient):
            raise HTTPException(404, "Policy not found.", headers=NO_STORE)
    return {"saved": True}


@contextmanager
def workspace_session(credential, response):
    response.headers.update(NO_STORE)
    if credential is None:
        raise _unauthorized()
    try:
        with connect_workspace() as connection:
            actor = identify(connection, credential.credentials)
            if actor is None:
                raise _unauthorized()
            yield connection, actor
    except (OperationalError, QueryCanceled, UndefinedTable) as error:
        raise HTTPException(503, "The workspace is unavailable.", headers=NO_STORE) from error


def _unauthorized():
    return HTTPException(401, "Workspace sign-in required.", headers={**NO_STORE, "WWW-Authenticate": "Bearer"})
