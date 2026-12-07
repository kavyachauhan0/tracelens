"""
FastAPI entrypoint: app-level singletons, every route (upload, investigate
+ SSE stream, history), then the static frontend mount — one deployable
service, with optional CORS for a separate static UI. Run with: uvicorn app.main:app --reload
"""

import asyncio
import json
import logging
import uuid
import secrets
import hashlib
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, HTTPException, UploadFile, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.agent_engine import AgentLoop, Planner
from app.analytics import resolve_columns
from app.bounded_workflow import bounded_settings
from app.config import get_settings
from app.data import DatasetStore, IngestionError, build_profile
from app.db import InvestigationRecord, get_session
from app.llm_client import LLMClient
from app.llm_schemas import WORKFLOW_VERSION
from app.tools import ToolContext, build_default_registry

logger = logging.getLogger(__name__)

# ============================================================================
# App-level singletons — one per process, simple module-level state rather
# than FastAPI's dependency-injection machinery.
# ============================================================================

settings = get_settings()
dataset_store = DatasetStore(settings.duckdb_path)
tool_registry = build_default_registry()
active_investigation: str | None = None
upload_lock = asyncio.Lock()
ROOT = Path(__file__).resolve().parent.parent

# investigation_id -> event list, in-memory, for the SSE stream while an
# investigation is running. The final state is what gets persisted to
# SQLite (app/db.py) so history survives a restart; this dict does not.
investigation_events: dict[str, list[dict]] = {}

app = FastAPI(title="TraceLens - Data Investigator")
app.add_middleware(CORSMiddleware, allow_origins=settings.allowed_origins,
                   allow_methods=["GET", "POST", "DELETE"], allow_headers=["Content-Type", "X-Access-Token"])


@app.middleware("http")
async def access_control(request: Request, call_next):
    protected = request.url.path.startswith(("/datasets", "/investigations", "/demo", "/plots"))
    if protected and request.method != "OPTIONS" and settings.app_access_token:
        supplied = request.headers.get("X-Access-Token", "")
        if not secrets.compare_digest(supplied.encode(), settings.app_access_token.encode()):
            return JSONResponse({"detail": "Enter the demo access password in Settings."}, status_code=401)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    if protected:
        response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/config")
def public_config():
    return {"workflow_version": WORKFLOW_VERSION, "provider": settings.llm_provider, "critic_enabled": settings.critic_enabled,
            "critic_provider": settings.critic_provider or settings.llm_provider,
            "fallback_provider": "gemini" if settings.llm_provider=="groq" and settings.gemini_fallback_enabled else None,
            "max_steps": 3, "max_upload_bytes": settings.max_upload_bytes,
            "max_files": settings.max_datasets_per_upload, "password_required": bool(settings.app_access_token)}



@app.get("/health")
def health():
    return {"status": "ok"}


# ============================================================================
# POST /datasets — upload a CSV, load it into DuckDB, return its profile
# ============================================================================


def ingest_file(dataset_id, dest, filename):
    with dataset_store.lock:
        dataset_store.load_csv(dataset_id, dest, source_filename=filename)
        try:
            return build_profile(dataset_store, dataset_id)
        except Exception as exc:
            dataset_store.remove(dataset_id)
            raise IngestionError(f"Could not profile this CSV: {exc}") from exc


@app.post("/datasets")
async def upload_dataset(file: UploadFile):
    if not file.filename or Path(file.filename).suffix.lower() != ".csv":
        raise HTTPException(400, "Please upload a .csv file.")
    dataset_id = uuid.uuid4().hex
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    dest = settings.upload_dir / f"{dataset_id}.csv"
    async with upload_lock:
        if len(dataset_store.known_dataset_ids()) >= settings.max_stored_datasets:
            raise HTTPException(429, "Dataset storage limit reached. Remove an unused dataset first.")
        try:
            size = 0
            with dest.open("wb") as output:
                while chunk := await file.read(64 * 1024):
                    size += len(chunk)
                    if size > settings.max_upload_bytes:
                        raise HTTPException(413, "CSV exceeds the upload size limit.")
                    output.write(chunk)
            if not size:
                raise HTTPException(400, "The CSV is empty.")
            profile = await asyncio.to_thread(ingest_file, dataset_id, dest, file.filename)
        except IngestionError as exc:
            raise HTTPException(400, str(exc)) from exc
        finally:
            # The warehouse is authoritative. Do not retain duplicate uploads.
            dest.unlink(missing_ok=True)
            await file.close()
    return {"dataset_id": dataset_id, "filename": file.filename, "profile": profile.to_llm_json()}


@app.delete("/datasets/{dataset_id}")
async def delete_dataset(dataset_id: str):
    if active_investigation:
        raise HTTPException(409, "Wait until the current investigation finishes.")
    if dataset_id not in dataset_store.known_dataset_ids():
        raise HTTPException(404, "Unknown dataset.")
    await asyncio.to_thread(dataset_store.remove, dataset_id)
    return {"deleted": dataset_id}


DEMOS = {
    "orders": ("ecommerce_orders.csv", "How does total_amount vary by region, and could order mix explain the difference?"),
    "support": ("support_tickets.csv", "Which factors are associated with longer resolution times?"),
    "students": ("student_grades.csv", "What is associated with higher student scores?"),
    "churn": ("subscription_churn.csv", "How does churn rate vary by country, and how does the plan mix benchmark compare?"),
    "traffic": ("website_traffic.csv", "Which Traffic Source has the highest average Conversions?"),
}


@app.post("/demo/{name}")
async def load_demo(name: str):
    if name not in DEMOS:
        raise HTTPException(404, "Unknown demo.")
    filename, question = DEMOS[name]
    async with upload_lock:
        source = ROOT / "sample_data" / filename
        fingerprint = hashlib.sha256(source.read_bytes()).hexdigest()
        matching = next((key for key in dataset_store.known_dataset_ids()
                         if dataset_store.source_filename_for(key) == filename and
                         dataset_store.fingerprint_for(key) == fingerprint), None)
        if matching:
            dataset_id = matching
            context = ToolContext(dataset_store, settings, allowed_dataset_ids=[dataset_id])
            profile = await asyncio.to_thread(context.get_profile, dataset_id)
        else:
            if len(dataset_store.known_dataset_ids()) >= settings.max_stored_datasets:
                raise HTTPException(429, "Dataset storage limit reached. Remove an unused dataset first.")
            dataset_id = uuid.uuid4().hex
            profile = await asyncio.to_thread(ingest_file, dataset_id, source, filename)
    return {"dataset_id": dataset_id, "filename": filename, "profile": profile.to_llm_json(), "question": question}


# ============================================================================
# POST /investigations — start an investigation as a background task,
# return its id immediately; GET .../events streams progress via SSE
# (hand-rolled with StreamingResponse — no extra dependency needed).
# ============================================================================


class StartInvestigationRequest(BaseModel):
    dataset_id: str = Field(min_length=1, max_length=100)
    dataset_ids: list[str] = Field(default_factory=list, max_length=8)
    question: str = Field(min_length=3, max_length=2000)
    metric: str | None = Field(default=None, max_length=256)
    group: str | None = Field(default=None, max_length=256)
    control: str | None = Field(default=None, max_length=256)
    use_ai: bool = True


@app.post("/investigations")
async def start_investigation(req: StartInvestigationRequest, background_tasks: BackgroundTasks):
    global active_investigation
    ids = list(dict.fromkeys([req.dataset_id, *req.dataset_ids]))
    if len(ids) > settings.max_datasets_per_upload:
        raise HTTPException(400, "Too many datasets for one investigation.")
    if any(key not in dataset_store.known_dataset_ids() for key in ids):
        raise HTTPException(404, "Unknown dataset. Upload the CSV again if this free host restarted.")
    if not req.question.strip():
        raise HTTPException(422, "Please enter a question.")
    if active_investigation:
        raise HTTPException(429, "One investigation is already running. Please wait for it to finish.")
    investigation_id = uuid.uuid4().hex
    # Bound retained in-memory histories. Completed runs are also in SQLite.
    while len(investigation_events) >= settings.max_history_records:
        investigation_events.pop(next(iter(investigation_events)))
    investigation_events[investigation_id] = []
    # Reserve the single worker before profiling yields to another request.
    active_investigation = investigation_id
    context = ToolContext(store=dataset_store, settings=settings, allowed_dataset_ids=ids)
    selections = {"metric": req.metric, "group": req.group, "control": req.control}
    try:
        profile = await asyncio.to_thread(context.get_profile, req.dataset_id)
        resolve_columns(profile.to_llm_json(), req.question, selections)
    except Exception as exc:
        investigation_events.pop(investigation_id, None)
        active_investigation = None
        raise HTTPException(400, str(exc)) from exc
    planner = None
    try:
        if req.use_ai and settings.llm_provider != "mock":
            planner = Planner(LLMClient(bounded_settings(settings)))
    except Exception:
        logger.info("AI configuration unavailable; using local analysis.")
    loop = AgentLoop(planner=planner, registry=tool_registry, settings=settings)
    active_investigation = investigation_id

    async def run_and_record():
        global active_investigation
        collected = []
        def publish_provider_event(event):
            from datetime import datetime, timezone
            stamped = {**event, "timestamp": datetime.now(timezone.utc).isoformat()}
            investigation_events[investigation_id].append(stamped)
            collected.append(stamped)
        if loop.planner:
            loop.planner.llm.event_callbacks.append(publish_provider_event)
        try:
            async for event in loop.run(req.dataset_id, req.question, context, investigation_id=investigation_id,
                                        selections=selections, use_ai=req.use_ai):
                investigation_events[investigation_id].append(event)
                collected.append(event)
        except Exception as exc:  # noqa: BLE001 — convert task failures into a terminal SSE event
            logger.exception("Investigation %s failed", investigation_id)
            failure = {"event": "FINISHED", "status": "failed", "reason": str(exc), "report": None}
            investigation_events[investigation_id].append(failure)
            collected.append(failure)
        finally:
            if loop.planner:
                loop.planner.llm.event_callbacks.remove(publish_provider_event)

        session = None
        try:
            final = collected[-1] if collected else {}
            session = get_session()
            filename = dataset_store.source_filename_for(req.dataset_id)
            record = InvestigationRecord(
                id=investigation_id, dataset_id=req.dataset_id, dataset_filename=filename,
                question=req.question, status=final.get("status", "failed"),
                final_report=final.get("report"), events=collected,
            )
            session.merge(record)
            session.commit()
            stale = session.query(InvestigationRecord).order_by(InvestigationRecord.created_at.desc()).offset(settings.max_history_records).all()
            for old in stale:
                session.delete(old)
                try:
                    (settings.trace_dir / f"{uuid.UUID(old.id).hex}.json").unlink(missing_ok=True)
                except ValueError:
                    pass
            session.commit()
        except Exception:
            logger.exception("Could not persist investigation %s; live events remain available", investigation_id)
        finally:
            if session is not None:
                session.close()
            active_investigation = None

    background_tasks.add_task(run_and_record)
    return {"investigation_id": investigation_id}


@app.get("/investigations/{investigation_id}/events")
async def stream_events(investigation_id: str, after: int = 0):
    if investigation_id not in investigation_events:
        session = get_session()
        try:
            record = session.get(InvestigationRecord, investigation_id)
            if record is None:
                raise HTTPException(404, "Unknown investigation_id")
            investigation_events[investigation_id] = record.events or []
        finally:
            session.close()

    async def event_generator():
        sent = max(0, after)
        heartbeat_at = asyncio.get_running_loop().time()
        yield ": connected\n\n"
        while True:
            events = investigation_events.get(investigation_id, [])
            while sent < len(events):
                yield f"data: {json.dumps(events[sent])}\n\n"
                finished = events[sent].get("event") == "FINISHED"
                sent += 1
                if finished:
                    return
            if asyncio.get_running_loop().time() - heartbeat_at >= 10:
                # Keep proxies/browser connections alive during free-tier waits.
                yield ": keep-alive\n\n"
                heartbeat_at = asyncio.get_running_loop().time()
            await asyncio.sleep(0.3)

    return StreamingResponse(event_generator(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ============================================================================
# GET /investigations (list), GET /investigations/{id} (one record)
# ============================================================================


@app.get("/investigations")
def list_investigations():
    session = get_session()
    try:
        records = session.query(InvestigationRecord).order_by(InvestigationRecord.created_at.desc()).limit(settings.max_history_records).all()
        return [
            {"id": r.id, "question": r.question, "status": r.status, "created_at": r.created_at.isoformat() + "Z", "dataset_filename": r.dataset_filename}
            for r in records
        ]
    finally:
        session.close()


@app.get("/investigations/{investigation_id}")
def get_investigation(investigation_id: str):
    session = get_session()
    try:
        record = session.get(InvestigationRecord, investigation_id)
        if record is None:
            raise HTTPException(status_code=404, detail="Not found")
        return {
            "id": record.id, "dataset_id": record.dataset_id, "question": record.question,
            "status": record.status, "final_report": record.final_report, "events": record.events,
        }
    finally:
        session.close()


# Registered last: every route above takes precedence, this catches
# everything else (the frontend's index.html).
@app.get("/investigations/{investigation_id}/trace")
def download_trace(investigation_id: str):
    try:
        safe_id = uuid.UUID(investigation_id).hex
    except ValueError as exc:
        raise HTTPException(404, "Unknown trace") from exc
    path = settings.trace_dir / f"{safe_id}.json"
    if not path.exists():
        # Old history and ephemeral-host restarts may not have a separate trace.
        record = get_investigation(investigation_id)
        return JSONResponse(record, headers={"Content-Disposition": f'attachment; filename="trace-{safe_id}.json"'})
    return FileResponse(path, filename=f"trace-{safe_id}.json", media_type="application/json")


@app.get("/plots/{plot_id}.png")
def get_plot(plot_id: str):
    import re
    if not re.fullmatch(r"plot_[a-f0-9]{12}", plot_id):
        raise HTTPException(404, "Unknown plot")
    path = settings.plot_dir / f"{plot_id}.png"
    if not path.exists():
        raise HTTPException(404, "Plot not found")
    return FileResponse(path, media_type="image/png")


app.mount("/", StaticFiles(directory=ROOT / "frontend", html=True), name="frontend")
