"""Offline tests for the agent boundary, evidence/critic contract and limits."""
import json

import pytest

from app.config import Settings
from app.critic import Critic
from app.data import DatasetStore
from app.llm_client import LLMClient
from app.llm_providers import LLMProvider, MockLLMProvider
from app.llm_schemas import EvidenceItem, FinalReport, Observation
from app.tools import ToolContext, build_default_registry


@pytest.fixture
def context(tmp_path):
    source = tmp_path / "odd.csv"
    source.write_text("segment,metric\na,10.5\na,20.5\nb,3.5\nb,4.5\n", encoding="utf-8")
    store = DatasetStore()
    store.load_csv("odd", source)
    settings = Settings(_env_file=None, llm_provider="mock", trace_dir=tmp_path / "traces",
                        sandbox_dir=tmp_path / "sandbox", plot_dir=tmp_path / "plots")
    return ToolContext(store=store, settings=settings, allowed_dataset_ids=["odd"])


def invoke(context, name, **params):
    return build_default_registry().invoke(name, {"dataset_id": "odd", **params}, context=context)


def test_python_calculates_real_values(context):
    result = invoke(context, "run_python", code="import statistics\nresult = {'mean': statistics.mean(data['metric']), 'n': len(data['metric'])}")
    assert result.success, result.summary
    assert result.data["result"] == {"mean": 9.75, "n": 4}


@pytest.mark.parametrize("code", [
    "import os\nresult = 1", "import socket\nresult = 1", "import pathlib\nresult = 1",
    "result = open('.env').read()", "result = data.__class__", "result = eval('1')",
    "data['metric'] = (0,)\nresult = 1", "data = {}\nresult = 1",
    "import math\nmath = 1\nresult = 1", "result = [x for data in [1]]",
    "result = ().__class__.__base__.__subclasses__()", "while True: pass",
    "result = [x for x in (1,2)].pop()",
])
def test_python_rejects_unsafe_syntax(context, code):
    result = invoke(context, "run_python", code=code)
    assert not result.success
    assert context.store.con.execute('SELECT SUM(metric) FROM dataset_odd').fetchone()[0] == 39


def test_python_wall_timeout(context):
    context.settings.tool_timeout_seconds = .15
    result = invoke(context, "run_python", code="result = sum(x*y for x in range(50000) for y in range(50000))")
    assert not result.success and "timed out" in result.summary


@pytest.mark.parametrize("code", ["result = 'a' * (1000000 * 1000000)",
                                  "result = list(range(1000000))",
                                  "result = [x for x in range(50000) for y in range(2)]"])
def test_python_bounds_allocated_collections(context, code):
    result = invoke(context, "run_python", code=code)
    assert not result.success and ("exceeds" in result.summary or "limit" in result.summary)


def test_python_output_cap_and_sampling(context):
    context.settings.max_tool_output_bytes = 256
    result = invoke(context, "run_python", code="result = list(range(10000))")
    assert not result.success and "limit" in result.summary
    context.settings.max_tool_output_bytes = 24000
    context.settings.max_python_rows = 2
    result = invoke(context, "run_python", code="result = len(data['metric'])")
    assert result.success and result.truncated and result.data["total_rows"] == 4


def test_sql_output_row_cap_and_external_access(context):
    context.settings.max_sql_result_rows = 2
    result = invoke(context, "run_sql", query="SELECT * FROM dataset_odd")
    assert result.success and result.truncated and len(result.data["rows"]) == 2
    result = invoke(context, "run_sql", query="SELECT * FROM parquet_scan('secret.parquet')")
    assert not result.success
    result = invoke(context, "run_sql", query="SELECT * FROM _dataset_catalog")
    assert not result.success


def test_sql_timeout_and_no_write(context):
    context.settings.tool_timeout_seconds = .3
    result = invoke(context, "run_sql", query="SELECT SUM(a.i * b.i) FROM range(1000000) a(i), range(1000000) b(i)")
    assert not result.success and "timed out" in result.summary
    result = invoke(context, "run_sql", query="DELETE FROM dataset_odd")
    assert not result.success


def test_dataset_scope_and_multi_csv_join(context, tmp_path):
    path = tmp_path / "second.csv"
    path.write_text("segment,label\na,one\nb,two\n", encoding="utf-8")
    context.store.load_csv("second", path)
    result = invoke(context, "run_sql", query="SELECT * FROM dataset_second")
    assert not result.success
    context.allowed_dataset_ids.append("second")
    result = invoke(context, "run_sql", query="SELECT label, AVG(metric) AS mean FROM dataset_odd JOIN dataset_second USING(segment) GROUP BY label")
    assert result.success and len(result.data["rows"]) == 2


def test_catalog_survives_restart(tmp_path):
    path = tmp_path / "warehouse.duckdb"
    source = tmp_path / "source.csv"
    source.write_text("a,b\nx,1.5\ny,2.5\n", encoding="utf-8")
    store = DatasetStore(str(path))
    store.load_csv("persist", source, source_filename="original.csv")
    store.con.close()
    restored = DatasetStore(str(path))
    assert restored.source_filename_for("persist") == "original.csv"
    assert restored.table_for("persist") == "dataset_persist"
    restored.con.close()
