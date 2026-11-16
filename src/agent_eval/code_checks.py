"""Restricted expression probes for small coding-agent compatibility experiments.

Never compile/exec/import candidate code. This is intentionally not a general Python
runner: only a named function containing one return expression is interpreted.
Trusted, bounded synthetic arguments and probe expectations are supplied by the caller.
"""

import ast
import hashlib
import operator

from .meta import Judgment

CHECKER = "restricted-expression-v1"
BIN = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Div: operator.truediv,
}
CMP = {
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
}


def source_hash(source):
    return hashlib.sha256(source.encode("utf-8")).hexdigest()


def exact_result(actual, expected):
    if type(actual) is not type(expected):
        return False
    if isinstance(actual, list):
        return len(actual) == len(expected) and all(
            exact_result(a, b) for a, b in zip(actual, expected)
        )
    return actual == expected


def _bounded(value):
    if type(value) in (int, float) and abs(value) <= 10**12:
        return value
    if value is None or type(value) is bool:
        return value
    if type(value) in (list, str) and len(value) <= 200:
        if isinstance(value, list):
            for item in value:
                _bounded(item)
        return value
    raise ValueError("unsupported or oversized value")


def _expr(node, env):
    if isinstance(node, ast.Constant):
        value = node.value
    elif isinstance(node, ast.Name):
        value = env[node.id]
    elif isinstance(node, ast.BinOp) and type(node.op) in BIN:
        left, right = _expr(node.left, env), _expr(node.right, env)
        # Bound allocation before multiplying sequences.
        if isinstance(node.op, ast.Mult) and not (
            type(left) in (int, float) and type(right) in (int, float)
        ):
            raise ValueError("only numeric multiplication supported")
        value = BIN[type(node.op)](left, right)
    elif isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.Not)):
        item = _expr(node.operand, env)
        value = -item if isinstance(node.op, ast.USub) else not item
    elif isinstance(node, ast.BoolOp):
        value = _expr(node.values[0], env)
        for item in node.values[1:]:
            if (isinstance(node.op, ast.And) and not value) or (
                isinstance(node.op, ast.Or) and value
            ):
                break
            value = _expr(item, env)
    elif isinstance(node, ast.Compare):
        left, value = _expr(node.left, env), True
        for op, item in zip(node.ops, node.comparators):
            right = _expr(item, env)
            if type(op) not in CMP:
                raise ValueError("unsupported comparison")
            if not CMP[type(op)](left, right):
                value = False
                break
            left = right
    elif isinstance(node, ast.IfExp):
        value = _expr(node.body if _expr(node.test, env) else node.orelse, env)
    elif isinstance(node, ast.Subscript):
        item = node.slice
        if isinstance(item, ast.Slice):
            index = slice(
                *[
                    _expr(n, env) if n is not None else None
                    for n in (item.lower, item.upper, item.step)
                ]
            )
        else:
            index = _expr(item, env)
        value = _expr(node.value, env)[index]
    elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        functions = {"len": len, "min": min, "max": max, "int": int}
        if node.func.id not in functions or node.keywords:
            raise ValueError("unsupported call")
        value = functions[node.func.id](*[_expr(a, env) for a in node.args])
    else:
        raise ValueError("unsupported expression")
    return _bounded(value)


def probe_source(source, function, probes, suite_id):
    """Return a source-bound report, including rejection instead of running arbitrary code."""
    if not probes or len(probes) > 100:
        raise ValueError("one to 100 trusted probes required")
    report = {
        "checker": CHECKER,
        "suite_id": suite_id,
        "source_sha256": source_hash(source),
        "planned": len(probes),
        "checks": [],
    }
    try:
        if len(source.encode("utf-8")) > 16000:
            raise ValueError("source too large")
        tree = ast.parse(source)
        if sum(1 for _ in ast.walk(tree)) > 180 or len(tree.body) != 1:
            raise ValueError("unsupported module")
        fn = tree.body[0]
        if not isinstance(fn, ast.FunctionDef) or fn.name != function:
            raise ValueError("wrong function")
        args = fn.args
        if (
            fn.decorator_list
            or fn.returns
            or args.defaults
            or args.kw_defaults
            or args.vararg
            or args.kwarg
            or args.kwonlyargs
            or args.posonlyargs
            or any(a.annotation for a in args.args)
        ):
            raise ValueError("unsupported function signature")
        body = fn.body
        if (
            len(body) == 2
            and isinstance(body[0], ast.Expr)
            and isinstance(body[0].value, ast.Constant)
            and isinstance(body[0].value.value, str)
        ):
            body = body[1:]
        if len(body) != 1 or not isinstance(body[0], ast.Return):
            raise ValueError("single return expression required")
        allowed = (
            ast.Constant,
            ast.Name,
            ast.Load,
            ast.BinOp,
            ast.UnaryOp,
            ast.BoolOp,
            ast.Compare,
            ast.IfExp,
            ast.Subscript,
            ast.Slice,
            ast.Call,
            ast.Add,
            ast.Sub,
            ast.Mult,
            ast.FloorDiv,
            ast.Mod,
            ast.Div,
            ast.USub,
            ast.Not,
            ast.And,
            ast.Or,
            *CMP,
        )
        for node in ast.walk(body[0].value):
            if not isinstance(node, allowed):
                raise ValueError("unsupported syntax")
            if isinstance(node, ast.Call) and (
                not isinstance(node.func, ast.Name)
                or node.func.id not in ("len", "min", "max", "int")
                or node.keywords
            ):
                raise ValueError("unsupported call")
        for index, (values, expected) in enumerate(probes):
            if len(values) != len(args.args):
                raise ValueError("argument count mismatch")
            env = {arg.arg: _bounded(v) for arg, v in zip(args.args, values)}
            actual = _expr(body[0].value, env)
            report["checks"].append(
                {"id": str(index), "arguments": values, "expected": expected, "actual": actual}
            )
    except (
        ValueError,
        TypeError,
        KeyError,
        SyntaxError,
        IndexError,
        ArithmeticError,
        RecursionError,
    ) as exc:
        report["error_type"] = type(exc).__name__
    return report


class CodeChecksEvaluator:
    """Judge only completion of trusted source-bound probes, not general code quality."""

    configuration = {"plugin": "code-checks", "checker": CHECKER}

    def evaluate(self, case, criterion):
        if criterion.id != "repair_checks":
            raise ValueError("unsupported criterion")
        report = (case.final_state or {}).get("code_checks")
        code = case.output.get("code") if isinstance(case.output, dict) else None
        verdict, reason = "insufficient_context", "Complete trusted probe evidence unavailable."
        if isinstance(report, dict) and isinstance(code, str):
            checks = report.get("checks")
            planned = case.input.get("probe_count")
            suite = case.input.get("suite_id")
            hash_value = report.get("source_sha256")
            if (
                report.get("checker") == CHECKER
                and isinstance(suite, str)
                and suite
                and report.get("suite_id") == suite
                and isinstance(hash_value, str)
                and len(hash_value) == 64
                and hash_value != source_hash(code)
            ):
                verdict, reason = "fail", "Probe report belongs to different source code."
            elif (
                report.get("checker") == CHECKER
                and isinstance(suite, str)
                and suite
                and report.get("suite_id") == suite
                and hash_value == source_hash(code)
                and type(planned) is int
                and planned > 0
                and type(report.get("planned")) is int
                and report.get("planned") == planned
                and isinstance(checks, list)
                and len(checks) == planned
                and not report.get("error_type")
                and all(
                    isinstance(c, dict)
                    and "actual" in c
                    and "expected" in c
                    and isinstance(c.get("id"), str)
                    for c in checks
                )
                and {c["id"] for c in checks} == {str(i) for i in range(planned)}
            ):
                verdict = (
                    "pass"
                    if all(exact_result(c["actual"], c["expected"]) for c in checks)
                    else "fail"
                )
                reason = "Compared every observed probe with its authored expected result."
        return Judgment(
            case_id=case.id, criterion_id=criterion.id, verdict=verdict, rationale=reason
        )
