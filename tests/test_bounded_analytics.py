"""Independent numeric expectations and input edge cases for the controlled analyses."""
from pathlib import Path
import csv
import statistics

import pytest

from app.analytics import resolve_columns
from app.config import Settings
from app.data import DatasetStore
from app.tools import ToolContext, build_default_registry


@pytest.fixture
def context(tmp_path):
    store = DatasetStore()
    settings = Settings(_env_file=None, sandbox_dir=tmp_path/"sandbox")
    yield ToolContext(store, settings, allowed_dataset_ids=["d"])
    store.con.close()


def invoke(context, **params):
    return build_default_registry().invoke("bounded_analysis", {"dataset_id":"d", **params}, context=context)


def test_ecommerce_means_and_mix_match_independent_python_calculations(context):
    path = Path("sample_data/ecommerce_orders.csv")
    context.store.load_csv("d", path)
    records = list(csv.DictReader(path.open(encoding="utf-8")))
    result = invoke(context, metric="total_amount", group="region")
    assert result.success, result.summary
    for row in result.data["rows"][1:]:
        values = [float(r["total_amount"]) for r in records if r["region"] == row["segment"]]
        assert row["mean"] == pytest.approx(statistics.mean(values))
        assert row["valid"] == len(values)
    mix = invoke(context, metric="total_amount", group="region", action="mix", column="product_category")
    assert mix.success, mix.summary
    pooled = {c:statistics.mean(float(r["total_amount"]) for r in records if r["product_category"] == c)
              for c in {r["product_category"] for r in records}}
    for row in mix.data["rows"]:
        subset = [r for r in records if r["region"] == row["segment"]]
        assert row["mix_expected_mean"] == pytest.approx(statistics.mean(pooled[r["product_category"]] for r in subset))
    assert mix.data["contrast"]["observed_gap"] == pytest.approx(140.279816, abs=1e-5)


@pytest.mark.parametrize("content,metric,expected", [
    ("metric\n1.5\n2.5\n3.5\n", "metric", 2.5),
    ("metric,group\nNaN,a\nInfinity,a\n2.5,b\n", "metric", 2.5),
    ('"v",g\n1.5,a\n2.5,b\n', "v", 2.0),
    ('"odd""; DROP TABLE x;--",g\n1.5,a\n2.5,b\n', 'odd"; DROP TABLE x;--', 2.0),
])
def test_numeric_only_nonfinite_and_quoted_columns(context, tmp_path, content, metric, expected):
    path = tmp_path/"input.csv"
    path.write_text(content)
    context.store.load_csv("d", path)
    result = invoke(context, metric=metric)
    assert result.success, result.summary
    assert result.data["rows"][0]["mean"] == expected


def test_text_only_csv_returns_quality_overview(context, tmp_path):
    path=tmp_path/"text.csv"
    path.write_text("name,segment\nAlice,A\nBob,B\n")
    context.store.load_csv("d",path)
    profile=context.get_profile("d").to_llm_json()
    scope=resolve_columns(profile,"Summarise this data")
    assert scope["metric"] is None
    result=invoke(context,**{k:v for k,v in scope.items() if k not in {"control","needs_metric_selection","requested_factors"}})
    assert result.success and result.data["row_count"] == 2


def test_large_group_set_is_capped_and_labelled(context, tmp_path):
    path=tmp_path/"groups.csv"
    path.write_text("segment,metric\n"+"".join(f"g{i},{i+.5}\n" for i in range(30)))
    context.store.load_csv("d",path)
    result=invoke(context,metric="metric",group="segment")
    assert result.success and result.truncated
    assert len(result.data["rows"]) == 13 and result.data["rows"][0]["valid"] == 30


def test_plural_question_selects_score_instead_of_identifier(context):
    context.store.load_csv("d",Path("sample_data/student_grades.csv"))
    scope=resolve_columns(context.get_profile("d").to_llm_json(), "What is associated with higher student scores?")
    assert scope["metric"] == "score"


def test_invalid_explicit_selection_is_rejected(context):
    context.store.load_csv("d",Path("sample_data/student_grades.csv"))
    profile=context.get_profile("d").to_llm_json()
    with pytest.raises(ValueError, match="Unknown"):
        resolve_columns(profile,"mean score",{"metric":"invented"})


def test_constant_correlation_is_undefined_without_tool_failure(context, tmp_path):
    path=tmp_path/"constant.csv"
    path.write_text("metric,second\n1.5,2\n1.5,2\n1.5,2\n")
    context.store.load_csv("d",path)
    result=invoke(context,metric="metric",action="correlate",column="second")
    assert result.success and result.data["rows"][0] == {"pairs":3,"pearson_r":None}
