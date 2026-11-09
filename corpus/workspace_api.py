from contextlib import contextmanager
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from psycopg import OperationalError
from psycopg.errors import QueryCanceled, UndefinedTable

from corpus.workspace import SLUG, connect_workspace, identify, visible_policies, visible_policy


router = APIRouter(prefix="/workspace")
Bearer = Annotated[HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))]
PolicyId = Annotated[str, Path(pattern=SLUG)]
NO_STORE = {"Cache-Control": "no-store"}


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
