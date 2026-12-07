"""API smoke tests: actual upload -> agent -> stream -> persisted history."""
import importlib
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import Settings, get_settings
from app.data import DatasetStore
from app.db import Base


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("DUCKDB_PATH", str(tmp_path / "initial.duckdb"))
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    get_settings.cache_clear()
    main = importlib.import_module("app.main")
    settings = Settings(_env_file=None,llm_provider="mock",upload_dir=tmp_path/"uploads",
                        plot_dir=tmp_path/"plots",trace_dir=tmp_path/"traces",sandbox_dir=tmp_path/"sandbox")
    store = DatasetStore()
    engine = create_engine("sqlite://",connect_args={"check_same_thread":False},poolclass=StaticPool)
    Base.metadata.create_all(engine)
    monkeypatch.setattr(main,"settings",settings)
    monkeypatch.setattr(main,"dataset_store",store)
    monkeypatch.setattr(main,"get_session",sessionmaker(bind=engine))
    monkeypatch.setattr(main,"investigation_events",{})
    monkeypatch.setattr(main,"active_investigation",None)
    with TestClient(main.app) as client:
        yield client,main
    store.con.close();engine.dispose();get_settings.cache_clear()


def test_end_to_end_api_and_trace(api):
    client,main=api
    assert client.get("/health").json()=={"status":"ok"}
    assert "Evidence-backed answers" in client.get("/").text
    assert client.get("/config").json()["provider"]=="mock"
    data=client.post("/datasets",files={"file":("custom.csv",b"team,value\na,10.5\na,20.5\nb,3.5\nb,4.5\n","text/csv")}).json()
    response=client.post("/investigations",json={"dataset_id":data["dataset_id"],"question":"Why does value differ by team?"})
    assert response.status_code==200,response.text
    run_id=response.json()["investigation_id"]
    stream=client.get(f"/investigations/{run_id}/events")
    events=[json.loads(line[6:]) for line in stream.text.splitlines() if line.startswith("data: ")]
    assert events[-1]["event"]=="FINISHED" and events[-1]["report"]["supporting_evidence"]
    record=client.get(f"/investigations/{run_id}").json()
    assert record["final_report"]==events[-1]["report"]
    trace=client.get(f"/investigations/{run_id}/trace").json()
    assert trace["version"]==1 and trace["steps"]
    assert main.active_investigation is None
    assert client.get("/investigations").json()[0]["id"]==run_id
    main.investigation_events.clear()
    assert "FINISHED" in client.get(f"/investigations/{run_id}/events").text
    assert client.delete(f"/datasets/{data['dataset_id']}").status_code==200


def test_api_limits_and_access_control(api):
    client,main=api
    assert client.post("/datasets",files={"file":("file.txt",b"a,b\n1,2")}).status_code==400
    main.settings.max_upload_bytes=4
    assert client.post("/datasets",files={"file":("file.csv",b"a,b\n1,2")}).status_code==413
    assert client.post("/investigations",json={"dataset_id":"missing","question":"why?"}).status_code==404
    assert client.get("/investigations/not-a-uuid/trace").status_code==404
    assert client.post("/demo/not-a-demo").status_code==404
    main.settings.app_access_token="test-password"
    assert client.get("/config").status_code==200
    assert client.get("/investigations").status_code==401
    assert client.get("/investigations",headers={"X-Access-Token":"test-password"}).status_code==200


def test_demo_endpoint_and_concurrency(api):
    client,main=api
    data=client.post("/demo/students").json()
    assert data["profile"]["row_count"]>0
    main.active_investigation="another-run"
    assert client.post("/investigations",json={"dataset_id":data["dataset_id"],"question":"why?"}).status_code==429
    assert client.delete(f"/datasets/{data['dataset_id']}").status_code==409


def test_free_tier_wait_events_reach_stream_history_and_trace(api, monkeypatch):
    from app.llm_client import LLMClient
    from app.llm_providers import MockLLMProvider, LLMProviderError
    client, main = api
    class RateLimitedMock(MockLLMProvider):
        failed = False
        async def complete_json(self, **kwargs):
            if kwargs["schema_name"] == "AgentDecision" and not self.failed:
                self.failed = True
                raise LLMProviderError("Temporary quota", category="rate_limited", retry_after_seconds=.01)
            return await super().complete_json(**kwargs)
    created = []
    async def fake_sleep(seconds): pass
    def make_client(settings):
        llm = LLMClient(settings, primary=RateLimitedMock(), sleep=fake_sleep)
        created.append(llm)
        return llm
    monkeypatch.setattr(main, "LLMClient", make_client)
    data = client.post("/demo/orders").json()
    run_id = client.post("/investigations", json={"dataset_id": data["dataset_id"],
                                                  "question": data["question"]}).json()["investigation_id"]
    stream = client.get(f"/investigations/{run_id}/events").text
    events = [json.loads(line[6:]) for line in stream.splitlines() if line.startswith("data: ")]
    assert sum(e["event"] == "RATE_LIMIT_WAIT" for e in events) == 1
    assert sum(e["event"] == "RATE_LIMIT_RESUMED" for e in events) == 1
    assert events[-1]["status"] == "finished" and events[-1]["report"]["supporting_evidence"]
    trace = client.get(f"/investigations/{run_id}/trace").json()
    assert sum(e["event"] == "RATE_LIMIT_WAIT" for e in trace["events"]) == 1
    assert created[0].event_callbacks == []
