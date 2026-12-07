"""Process isolation and bounded, dataset-scoped SQL/Python execution."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from app.data import quote_ident

WORKER = Path(__file__).with_name("sandbox_worker.py").resolve()


def run_worker(payload, settings, output_limit=None):
    settings.sandbox_dir.mkdir(parents=True, exist_ok=True)
    output_limit = output_limit or settings.max_tool_output_bytes
    # Provider secrets and the parent's environment are not inherited.
    env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR", "PATH") if k in os.environ}
    # Limit glibc arenas: idle arenas otherwise consume the Linux worker's
    # address-space allowance before even a small DuckDB query can allocate.
    env.update({"MALLOC_ARENA_MAX": "2", "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "MPLBACKEND": "Agg"})
    with tempfile.TemporaryDirectory(dir=settings.sandbox_dir.resolve()) as task_dir:
        env.update({"TEMP": task_dir, "TMP": task_dir, "HOME": task_dir})
        try:
            completed = subprocess.run(
                [sys.executable, "-I", str(WORKER)], input=json.dumps({
                    **payload, "timeout": settings.tool_timeout_seconds,
                    "output_limit": output_limit,
                }, default=str), text=True, encoding="utf-8", capture_output=True,
                timeout=settings.tool_timeout_seconds, cwd=task_dir, env=env,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except subprocess.TimeoutExpired as exc:
            raise ValueError(f"Tool timed out after {settings.tool_timeout_seconds:g} seconds; simplify the calculation.") from exc
        if completed.returncode or not completed.stdout:
            raise ValueError("Tool worker exited before producing a result (resource limit or process failure).")
        if len(completed.stdout.encode("utf-8")) > output_limit + 1024:
            raise ValueError("Tool output exceeds the byte limit.")
        result = json.loads(completed.stdout)
        if not result["success"]:
            raise ValueError(result["error"])
        return result["data"]


def isolated_sql(context, dataset_id, query, max_rows, *, internal=False):
    settings = context.settings
    settings.sandbox_dir.mkdir(parents=True, exist_ok=True)
    ids = context.allowed_dataset_ids or [dataset_id]
    if dataset_id not in ids:
        raise ValueError("Dataset is outside this investigation's scope.")
    with tempfile.TemporaryDirectory(dir=settings.sandbox_dir.resolve()) as snapshot_dir:
        snapshots = []
        # Only authorized uploaded tables enter the child database. Preserve
        # original types with Parquet; do not expose the application database.
        with context.store.lock:
            for i, current_id in enumerate(ids):
                table = context.store.table_for(current_id)
                dest = str(Path(snapshot_dir) / f"table_{i}.parquet")
                # Older DuckDB releases cannot bind COPY's destination. This
                # server-generated path is escaped as a SQL string literal.
                literal = "'" + dest.replace("'", "''") + "'"
                context.store.con.execute(f"COPY {quote_ident(table)} TO {literal} (FORMAT PARQUET)")
                snapshots.append({"table": table, "path": dest})
        return run_worker({"mode": "sql", "query": query, "snapshots": snapshots, "max_rows": max_rows}, settings,
                          output_limit=2_000_000 if internal else None)


def isolated_python(context, dataset_id, code):
    if context.allowed_dataset_ids and dataset_id not in context.allowed_dataset_ids:
        raise ValueError("Dataset is outside this investigation's scope.")
    profile = context.get_profile(dataset_id)
    with context.store.lock:
        cursor = context.store.con.execute(
            f"SELECT * FROM {quote_ident(context.store.table_for(dataset_id))} LIMIT ?",
            [context.settings.max_python_rows],
        )
        columns = [d[0] for d in cursor.description]
        rows = cursor.fetchall()
    data = {c: [row[i] for row in rows] for i, c in enumerate(columns)}
    return run_worker({"mode": "python", "code": code, "data": data,
                       "sample_size": len(rows), "total_rows": profile.row_count}, context.settings)
