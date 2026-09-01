"""Pipeline management endpoints – trigger runs, view history."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from clvforge.api.schemas.clv import (
    ModelRegistryOut,
    PipelineRunOut,
    PipelineTriggerRequest,
)
from clvforge.db.session import get_db
from clvforge.utils.logger import get_logger

router = APIRouter(prefix="/pipeline", tags=["pipeline"])
log = get_logger(__name__)


# ---------------------------------------------------------------------------
# Trigger pipeline run
# ---------------------------------------------------------------------------

@router.post("/run", status_code=status.HTTP_202_ACCEPTED, summary="Trigger pipeline run")
async def trigger_pipeline(
    request: PipelineTriggerRequest,
    background_tasks: BackgroundTasks,
) -> dict:
    """
    Trigger a pipeline run asynchronously.
    Returns immediately with a run_id; check /pipeline/runs/{run_id} for status.
    """
    background_tasks.add_task(_run_pipeline, request)
    return {
        "message": f"Pipeline '{request.run_type}' triggered",
        "status": "accepted",
    }


def _run_pipeline(request: PipelineTriggerRequest) -> None:
    """Background task that executes the requested pipeline stage."""
    import traceback
    from clvforge.pipeline.runner import (
        stage_features,
        stage_ingest,
        stage_score,
        stage_segment,
        stage_train_models,
    )
    from clvforge.db.session import get_sync_session
    from sqlalchemy import text as sync_text

    log.info(f"Background pipeline starting: type={request.run_type}")

    with get_sync_session() as session:
        result = session.execute(
            sync_text("INSERT INTO clv.pipeline_runs (run_name, status) VALUES (:n, 'running') RETURNING run_id"),
            {"n": f"api_{request.run_type}"},
        )
        run_id = result.scalar_one()

    rows_ingested = rows_scored = None
    error_msg = None
    final_status = "success"

    try:
        if request.run_type in ("full", "ingest"):
            rows_ingested = stage_ingest(
                file_path=request.file_path,
                generate_synthetic=request.generate_synthetic,
            )
        if request.run_type in ("full", "features"):
            stage_features()
        if request.run_type in ("full", "score"):
            mv = stage_train_models(model_version=request.model_version) if request.run_type == "full" else request.model_version
            rows_scored = stage_score(model_version=mv)
        if request.run_type in ("full", "segment"):
            stage_segment()
    except Exception as exc:
        log.error(f"Pipeline failed: {exc}")
        error_msg = traceback.format_exc()
        final_status = "failed"

    with get_sync_session() as session:
        session.execute(
            sync_text("""
                UPDATE clv.pipeline_runs
                SET finished_at=now(), status=:s, rows_ingested=:ri, rows_scored=:rs, error_msg=:err
                WHERE run_id=:rid
            """),
            {"s": final_status, "ri": rows_ingested, "rs": rows_scored, "err": error_msg, "rid": run_id},
        )
    log.info(f"Pipeline run {run_id} finished with status={final_status}")


# ---------------------------------------------------------------------------
# List pipeline runs
# ---------------------------------------------------------------------------

@router.get("/runs", response_model=list[PipelineRunOut], summary="List pipeline runs")
async def list_pipeline_runs(
    limit: int = Query(default=20, ge=1, le=100),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    db: AsyncSession = Depends(get_db),
) -> list[PipelineRunOut]:
    where = "WHERE status = :status" if status_filter else ""
    sql = text(f"""
        SELECT run_id, run_name, started_at, finished_at, status,
               rows_ingested, rows_scored, error_msg
        FROM clv.pipeline_runs
        {where}
        ORDER BY started_at DESC
        LIMIT :limit
    """)
    params: dict = {"limit": limit}
    if status_filter:
        params["status"] = status_filter

    result = await db.execute(sql, params)
    return [
        PipelineRunOut(
            run_id=r[0], run_name=r[1], started_at=r[2], finished_at=r[3],
            status=r[4], rows_ingested=r[5], rows_scored=r[6], error_msg=r[7],
        )
        for r in result.fetchall()
    ]


@router.get("/runs/{run_id}", response_model=PipelineRunOut, summary="Get pipeline run")
async def get_pipeline_run(
    run_id: int,
    db: AsyncSession = Depends(get_db),
) -> PipelineRunOut:
    sql = text("""
        SELECT run_id, run_name, started_at, finished_at, status,
               rows_ingested, rows_scored, error_msg
        FROM clv.pipeline_runs WHERE run_id = :run_id
    """)
    result = await db.execute(sql, {"run_id": run_id})
    row = result.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Pipeline run not found")
    return PipelineRunOut(
        run_id=row[0], run_name=row[1], started_at=row[2], finished_at=row[3],
        status=row[4], rows_ingested=row[5], rows_scored=row[6], error_msg=row[7],
    )


# ---------------------------------------------------------------------------
# Model registry
# ---------------------------------------------------------------------------

@router.get("/models", response_model=list[ModelRegistryOut], summary="List trained models")
async def list_models(
    db: AsyncSession = Depends(get_db),
) -> list[ModelRegistryOut]:
    sql = text("""
        SELECT model_id, model_name, model_version, artifact_path,
               trained_at, training_rows, metrics, hyperparams, is_active, notes
        FROM clv.model_registry
        ORDER BY trained_at DESC
    """)
    result = await db.execute(sql)
    return [
        ModelRegistryOut(
            model_id=r[0], model_name=r[1], model_version=r[2],
            artifact_path=r[3], trained_at=r[4], training_rows=r[5],
            metrics=r[6], hyperparams=r[7], is_active=r[8],
        )
        for r in result.fetchall()
    ]
