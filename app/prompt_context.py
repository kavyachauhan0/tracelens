"""Lossless evidence compaction and smaller schema/profile views for free APIs.

Full profiles, queries, and results remain in the trace. Every analytical
result row and numeric value is preserved in the model's evidence view.
"""
import json


def dumps(value):
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def compact_schema(value):
    if isinstance(value, list):
        return [compact_schema(item) for item in value]
    if not isinstance(value, dict):
        return value
    result = {}
    for key, item in value.items():
        if key in {"title", "description", "default", "examples"}:
            continue
        if key in {"properties", "$defs"}:
            result[key] = {name: compact_schema(schema) for name, schema in item.items()}
        else:
            result[key] = compact_schema(item)
    return result


def compact_profile(profile):
    if not profile:
        return profile
    columns = []
    for column in profile.get("columns", []):
        item = {key: column[key] for key in ("name", "duckdb_type", "role", "null_percentage", "unique_count") if key in column}
        if column.get("numeric_stats"):
            item["numeric_stats"] = column["numeric_stats"]
        if column.get("datetime_stats"):
            item["datetime_stats"] = column["datetime_stats"]
        if column.get("nonfinite_count"):
            item["nonfinite_count"] = column["nonfinite_count"]
        if column.get("top_values"):
            item["example_values"] = [v["value"] for v in column["top_values"][:3]]
        columns.append(item)
    return {"dataset_id": profile["dataset_id"], "row_count": profile.get("row_count"),
            "sampled": profile.get("sampled", False), "columns": columns}


def compact_result(data):
    if not isinstance(data, dict):
        return data
    # SQL already supplies a column list; send names once instead of once per row.
    if isinstance(data.get("rows"), list) and data["rows"]:
        columns = data.get("columns") or list(dict.fromkeys(k for row in data["rows"] if isinstance(row,dict) for k in row))
        rows = data["rows"]
        if all(isinstance(row, dict) for row in rows):
            return {**data, "columns":columns,"rows": [[row.get(c) for c in columns] for row in rows],
                    "row_format": "arrays aligned with columns"}
    return data


def compact_observation(observation):
    result = {"step_id": observation.step_id, "tool": observation.tool,
              "parameters": observation.parameters, "success": observation.success,
              "data": compact_result(observation.data)}
    if not observation.success:
        result["result_summary"] = observation.result_summary
    if observation.truncated:
        result["truncated"] = True
    return result


def compact_tools(tools):
    return {name: {"description": tool["description"],
                   "parameters": compact_schema(tool["parameters_schema"])}
            for name, tool in tools.items() if name != "inspect_dataset" or "describe_data" not in tools}
