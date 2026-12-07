"""Offline deployment smoke check. Run from the repo root or pipe into the image.

Starts a temporary server, exercises real HTTP/SSE/history and Linux workers,
then stops the server. Does not use provider keys or publish anything.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from urllib.request import Request, urlopen


def main():
    # Works as `python scripts/check_deployment.py` and `python -` in /app.
    sys.path.insert(0, str(Path.cwd()))
    base = "http://127.0.0.1:8768"
    with tempfile.TemporaryDirectory(prefix="lens-check-") as directory:
        work = Path(directory)
        env = {**os.environ, "LLM_PROVIDER": "mock", "CRITIC_PROVIDER": "mock",
               "APP_ACCESS_TOKEN": "", "DUCKDB_PATH": str(work / "data.duckdb"),
               "DATABASE_URL": "sqlite:///" + str(work / "history.db"),
               "TRACE_DIR": str(work / "traces"), "SANDBOX_DIR": str(work / "sandbox"),
               "UPLOAD_DIR": str(work / "uploads"), "PLOT_DIR": str(work / "plots")}
        with (work / "server.log").open("w+", encoding="utf-8") as log:
            server = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app",
                                       "--host", "127.0.0.1", "--port", "8768"],
                                      env=env, stdout=log, stderr=log)
            def fetch(path, body=None):
                data = json.dumps(body).encode() if body is not None else None
                request = Request(base + path, data=data,
                                  headers={"Content-Type": "application/json"} if data else {})
                with urlopen(request, timeout=90) as response:
                    return response.read()
            try:
                deadline = time.monotonic() + 30
                while True:
                    try:
                        assert json.loads(fetch("/health"))["status"] == "ok"
                        break
                    except Exception:
                        if server.poll() is not None or time.monotonic() > deadline:
                            raise RuntimeError("Container server did not become healthy.")
                        time.sleep(.2)
                assert b"Evidence-backed answers" in fetch("/")
                demo = json.loads(fetch("/demo/orders", {}))
                started = json.loads(fetch("/investigations", {
                    "dataset_id": demo["dataset_id"], "question": demo["question"]}))
                run_id = started["investigation_id"]
                stream = fetch(f"/investigations/{run_id}/events").decode()
                events = [json.loads(line[6:]) for line in stream.splitlines() if line.startswith("data: ")]
                final = events[-1]
                assert final["event"] == "FINISHED" and final["status"] == "finished", final
                assert final["report"]["supporting_evidence"], final
                assert final["metrics"]["tool_errors"] == 0, final
                trace = json.loads(fetch(f"/investigations/{run_id}/trace"))
                assert trace["version"] == 2 and trace["steps"]
                assert json.loads(fetch("/investigations"))[0]["id"] == run_id
                summary = {"http_and_sse": "passed", "history_and_trace": "passed",
                           "claims": len(final["report"]["supporting_evidence"]),
                           "tool_errors": final["metrics"]["tool_errors"],
                           "non_root": os.geteuid() != 0 if hasattr(os, "geteuid") else None,
                           "image_contains_env_file": Path(".env").exists()}
            except Exception:
                log.flush(); log.seek(0)
                print(log.read()[-4000:], file=sys.stderr)
                raise
            finally:
                server.terminate()
                try:
                    server.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    server.kill(); server.wait(timeout=5)
        # Exercise the restricted Python worker too; mock investigations use SQL.
        from app.config import Settings
        from app.data import DatasetStore
        from app.tools import ToolContext, build_default_registry
        settings = Settings(_env_file=None, llm_provider="mock", sandbox_dir=work / "python-sandbox")
        source = work / "tiny.csv"
        source.write_text("metric\n1.5\n2.5\n", encoding="utf-8")
        store = DatasetStore()
        try:
            store.load_csv("tiny", source)
            result = build_default_registry().invoke("run_python", {
                "dataset_id": "tiny", "code": "import statistics\nresult = statistics.mean(data['metric'])"},
                context=ToolContext(store, settings, allowed_dataset_ids=["tiny"]))
            assert result.success and result.data["result"] == 2.0, result
        finally:
            store.con.close()
        summary["restricted_python"] = "passed"
        print(json.dumps(summary))


if __name__ == "__main__":
    main()
