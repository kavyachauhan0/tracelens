"""Standalone subprocess entrypoint. No app imports and no provider credentials.

Python is a small, validated calculation language. It deliberately has no
general object access, file/network APIs, functions, classes, or dynamic code.
"""
import ast
import json
import math
import statistics
import sys
from types import MappingProxyType
from collections.abc import Mapping

FUNCTIONS = {
    "abs": abs, "round": round, "sum": sum, "min": min, "max": max,
    "len": len, "sorted": sorted, "range": range, "enumerate": enumerate,
    "zip": zip, "float": float, "int": int, "str": str, "bool": bool,
    "list": list, "tuple": tuple, "dict": dict, "all": all, "any": any,
}
MODULE_FUNCTIONS = {
    "math": {"sqrt", "log", "log10", "exp", "isfinite", "fabs", "floor", "ceil", "fsum"},
    "statistics": {"mean", "median", "stdev", "pstdev", "variance", "pvariance", "correlation"},
}
MAX_COLLECTION_ITEMS = 50000


def bounded_list(values=()):
    result = []
    for value in values:
        if len(result) >= MAX_COLLECTION_ITEMS:
            raise ValueError("Collection exceeds 50000 items.")
        result.append(value)
    return result


def bounded_range(*args):
    values = range(*args)
    if len(values) > MAX_COLLECTION_ITEMS:
        raise ValueError("range exceeds 50000 items.")
    return values


def bounded_dict(values=(), **kwargs):
    if isinstance(values, Mapping):
        if len(values) > MAX_COLLECTION_ITEMS:
            raise ValueError("Collection exceeds 50000 items.")
        return dict(values, **kwargs)
    return dict(bounded_list(values), **kwargs)


def bounded_binary(left, right, operation):
    sequence = (str, bytes, list, tuple)
    if operation == "add" and isinstance(left, sequence) and isinstance(right, sequence):
        if len(left) + len(right) > MAX_COLLECTION_ITEMS:
            raise ValueError("Sequence exceeds 50000 items.")
    if operation == "multiply":
        for value, count in ((left, right), (right, left)):
            if isinstance(value, sequence) and isinstance(count, int) and len(value) * max(0, count) > MAX_COLLECTION_ITEMS:
                raise ValueError("Sequence exceeds 50000 items.")
    result = left + right if operation == "add" else left * right
    if isinstance(result, int) and result.bit_length() > 1024:
        raise ValueError("Integer calculation exceeds size limit.")
    return result


class BoundCollections(ast.NodeTransformer):
    """Insert trusted size checks after validating the user-authored AST."""
    def visit_ListComp(self, node):
        self.generic_visit(node)
        return ast.Call(ast.Name("_bounded_list", ast.Load()), [ast.GeneratorExp(node.elt, node.generators)], [])

    def visit_DictComp(self, node):
        self.generic_visit(node)
        pairs = ast.GeneratorExp(ast.Tuple([node.key, node.value], ast.Load()), node.generators)
        return ast.Call(ast.Name("_bounded_dict", ast.Load()), [pairs], [])

    def visit_BinOp(self, node):
        self.generic_visit(node)
        if isinstance(node.op, (ast.Add, ast.Mult)):
            return ast.Call(ast.Name("_bounded_binary", ast.Load()),
                            [node.left, node.right, ast.Constant("add" if isinstance(node.op, ast.Add) else "multiply")], [])
        return node


FUNCTIONS.update({"range": bounded_range, "list": bounded_list,
                  "tuple": lambda values=(): tuple(bounded_list(values)), "dict": bounded_dict,
                  "sorted": lambda values, **kwargs: sorted(bounded_list(values), **kwargs)})
NODES = {
    ast.Module, ast.Assign, ast.Expr, ast.Name, ast.Load, ast.Store, ast.Constant,
    ast.List, ast.Tuple, ast.Dict, ast.Subscript, ast.Slice, ast.BinOp,
    ast.UnaryOp, ast.BoolOp, ast.Compare, ast.IfExp, ast.Call, ast.keyword,
    ast.ListComp, ast.DictComp, ast.GeneratorExp, ast.comprehension,
    ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod,
    ast.UAdd, ast.USub, ast.Not, ast.And, ast.Or, ast.Eq, ast.NotEq,
    ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.Is, ast.IsNot, ast.In, ast.NotIn,
    ast.Attribute, ast.Import, ast.alias,
}


def validate_python(code):
    if len(code) > 6000:
        raise ValueError("Python source exceeds 6000 characters.")
    tree = ast.parse(code)
    nodes = list(ast.walk(tree))
    if len(nodes) > 600:
        raise ValueError("Python source is too complex.")
    protected = set(FUNCTIONS) | {"data", "math", "statistics"}
    for node in nodes:
        if type(node) not in NODES:
            raise ValueError(f"Unsupported Python syntax: {type(node).__name__}")
        if isinstance(node, ast.Name):
            if node.id.startswith("_"):
                raise ValueError("Private names are not allowed.")
            if isinstance(node.ctx, ast.Store) and node.id in protected:
                raise ValueError(f"Cannot overwrite {node.id}.")
        if isinstance(node, ast.Assign) and any(not isinstance(t, ast.Name) for t in node.targets):
            raise ValueError("Only assignments to local variable names are allowed; data is read-only.")
        if isinstance(node, ast.comprehension) and node.is_async:
            raise ValueError("Async expressions are unavailable.")
        if isinstance(node, ast.Import):
            if any(a.name not in MODULE_FUNCTIONS or a.asname is not None for a in node.names):
                raise ValueError("Only 'import math' and 'import statistics' are allowed.")
        if isinstance(node, ast.Attribute):
            if not isinstance(node.value, ast.Name) or node.attr not in MODULE_FUNCTIONS.get(node.value.id, set()):
                raise ValueError("Only approved math/statistics functions can be accessed.")
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                if node.func.id not in FUNCTIONS:
                    raise ValueError(f"Call to {node.func.id!r} is not allowed.")
            elif not isinstance(node.func, ast.Attribute):
                raise ValueError("Dynamic function calls are not allowed.")
        if isinstance(node, ast.Constant):
            if isinstance(node.value, (str, bytes)) and len(node.value) > 1000:
                raise ValueError("Literal is too large.")
            if isinstance(node.value, int) and abs(node.value) > 1000000:
                raise ValueError("Integer literal is too large.")
    return tree


def restricted_import(name, *args, **kwargs):
    if name == "math":
        return math
    if name == "statistics":
        return statistics
    raise ValueError("Import is not allowed.")


def run_python(payload):
    tree = validate_python(payload["code"])
    tree = ast.fix_missing_locations(BoundCollections().visit(tree))
    data = MappingProxyType({k: tuple(v) for k, v in payload["data"].items()})
    namespace = {"__builtins__": {**FUNCTIONS, "__import__": restricted_import}, "data": data,
                 "_bounded_list": bounded_list, "_bounded_dict": bounded_dict, "_bounded_binary": bounded_binary}
    exec(compile(tree, "<restricted-analysis>", "exec"), namespace, namespace)
    if "result" not in namespace:
        raise ValueError("Assign the final JSON-compatible value to 'result'.")
    return {"result": namespace["result"], "sample_size": payload["sample_size"],
            "total_rows": payload["total_rows"], "sampled": payload["sample_size"] < payload["total_rows"]}


def run_sql(payload):
    import duckdb
    con = duckdb.connect(":memory:", config={"threads": "1", "memory_limit": "96MB",
                                            "autoload_known_extensions": "false",
                                            "autoinstall_known_extensions": "false"})
    for snapshot in payload["snapshots"]:
        name = '"' + snapshot["table"].replace('"', '""') + '"'
        con.execute(f"CREATE TABLE {name} AS SELECT * FROM read_parquet(?)", [snapshot["path"]])
    con.execute("SET enable_external_access = false")
    con.execute("SET lock_configuration = true")
    statements = con.extract_statements(payload["query"])
    if len(statements) != 1 or statements[0].type != duckdb.StatementType.SELECT:
        raise ValueError("Only a single SELECT query is allowed.")
    limit = payload["max_rows"]
    sql = payload["query"].strip().rstrip(";")
    cursor = con.execute(f"SELECT * FROM ({sql}) AS bounded_result LIMIT {limit + 1}")
    columns = [d[0] for d in cursor.description]
    rows = cursor.fetchmany(limit + 1)
    return {"columns": columns, "rows": [dict(zip(columns, r)) for r in rows[:limit]],
            "truncated": len(rows) > limit}


def main():
    payload = json.load(sys.stdin)
    try:
        # Linux deployment has address-space and CPU limits in addition to the
        # parent-enforced wall timeout. Windows uses the latter and the AST boundary.
        try:
            import resource
            memory = (1024 if payload["mode"] == "sql" else 256) * 1024 * 1024
            resource.setrlimit(resource.RLIMIT_AS, (memory, memory))
            seconds = max(1, int(payload["timeout"]) + 1)
            resource.setrlimit(resource.RLIMIT_CPU, (seconds, seconds))
            resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
        except ImportError:
            pass
        value = run_sql(payload) if payload["mode"] == "sql" else run_python(payload)
        response = {"success": True, "data": value}
        encoded, size = [], 0
        for chunk in json.JSONEncoder(default=str, allow_nan=False).iterencode(response):
            size += len(chunk.encode("utf-8"))
            if size > payload["output_limit"]:
                raise ValueError("Tool output exceeds the byte limit; aggregate or return fewer values.")
            encoded.append(chunk)
        sys.stdout.write("".join(encoded))
    except BaseException as exc:
        sys.stdout.write(json.dumps({"success": False, "error": f"{type(exc).__name__}: {str(exc)[:500]}"}))


if __name__ == "__main__":
    main()
