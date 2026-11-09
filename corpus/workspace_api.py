from contextlib import contextmanager
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from psycopg import OperationalError
from psycopg.errors import QueryCanceled, UndefinedTable
from pydantic import BaseModel, ConfigDict, StringConstraints

from corpus.workspace import (
    SLUG, add_comment, connect_workspace, grant_policy, identify, revoke_policy, visible_policies, visible_policy,
)
from corpus.workspace_cases import resolve_case, visible_case, visible_cases


router = APIRouter(prefix="/workspace")
Bearer = Annotated[HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))]
PolicyId = Annotated[str, Path(pattern=SLUG)]
CaseId = Annotated[int, Path(ge=1, le=9223372036854775807)]
NO_STORE = {"Cache-Control": "no-store"}


class Comment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    body: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class Resolution(BaseModel):
    model_config = ConfigDict(extra="forbid")

    disposition: Literal["accepted", "dismissed"]
    rationale: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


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


@router.get("/cases")
def cases(credential: Bearer, response: Response):
    with workspace_session(credential, response) as (connection, actor):
        if actor["role"] == "reader":
            return []
        return visible_cases(connection, actor["id"])


@router.get("/cases/{case_id}")
def review_case(case_id: CaseId, credential: Bearer, response: Response):
    with workspace_session(credential, response) as (connection, actor):
        record = visible_case(connection, actor["id"], case_id) if actor["role"] != "reader" else None
    if record is None:
        raise HTTPException(404, "Case not found.", headers=NO_STORE)
    return record


@router.post("/cases/{case_id}/resolution", status_code=201)
def resolution(case_id: CaseId, request: Resolution, credential: Bearer, response: Response):
    with workspace_session(credential, response) as (connection, actor):
        if actor["role"] == "reader":
            raise HTTPException(404, "Case not found.", headers=NO_STORE)
        result = resolve_case(connection, actor["id"], case_id, request.disposition, request.rationale)
        if not result["permitted"]:
            raise HTTPException(404, "Case not found.", headers=NO_STORE)
        if not result["saved"]:
            raise HTTPException(409, "This case already has a disposition.", headers=NO_STORE)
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
