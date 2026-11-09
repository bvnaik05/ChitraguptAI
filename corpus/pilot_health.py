from fastapi import APIRouter
from fastapi.responses import JSONResponse
from psycopg import Error

from corpus.catalog import artifact_directory, connect
from corpus.lineage_catalog import SOURCES, source_path
from corpus.search import public_native_run


router = APIRouter(prefix="/health", include_in_schema=False)


@router.get("/live")
def liveness():
    return {"status": "alive"}


@router.get("/ready")
def readiness():
    try:
        with connect(connect_timeout=2, options="-c statement_timeout=1500") as connection:
            run = public_native_run(connection)
            catalog_ready = bool(run and run["status"] == "ready")
    except Error:
        catalog_ready = False
    if not catalog_ready:
        return JSONResponse({"status": "unavailable", "component": "catalog"}, status_code=503)

    try:
        snapshot = artifact_directory(run["sha256"]) / f"{run['id']}.json"
        artifacts_ready = snapshot.is_file() and all(source_path(edition).is_file() for edition in SOURCES)
    except OSError:
        artifacts_ready = False
    if not artifacts_ready:
        return JSONResponse({"status": "unavailable", "component": "artifacts"}, status_code=503)
    return {"status": "ready"}
