"""Accept structured observations, never a model-supplied verdict."""

import ast
import hashlib
import json
import operator
import re
from fractions import Fraction

VERSION = "hermes-proof-3"
from . import oversight as guard


def digest(x):
    return hashlib.sha256(
        json.dumps(
            x, ensure_ascii=False, separators=(",", ":"), sort_keys=True, default=str
        ).encode()
    ).hexdigest()


def payload(k):
    if k.get("status") not in ("ok", "success", "completed", None) or k.get("error_type"):
        return {}
    r = k.get("result")
    if isinstance(r, str):
        try:
            r = json.loads(r)
        except ValueError:
            return {}
    if (
        not isinstance(r, dict)
        or r.get("error")
        or r.get("ok") is False
        or r.get("success") is False
        or r.get("truncated")
        or r.get("status") in ("failed", "timeout", "error", "blocked")
    ):
        return {}
    return r


def pytest_result(k):
    if k.get("tool_name") != "terminal":
        return
    args = k.get("args") or {}
    if not isinstance(args, dict) or args.get("background") or args.get("env"):
        return
    cmd = str(args.get("command", "")).strip()
    if not re.search(r"(?:^| )(-v{1,2}|--verbose)(?: |$)", cmd):
        return
    if not re.fullmatch(
        r"(?:python(?:3(?:\.\d+)?)?(?:\.exe)? +-m +)?pytest(?:\.exe)?(?: +(?:-v{1,2}|--verbose|--color=no|--tb=short|-x|[\w./:\\-]+))*",
        cmd,
    ):
        return
    r = payload(k)
    if (
        str(r.get("exit_code", r.get("returncode", ""))) != "0"
        or r.get("stderr")
        or any(str(r[k]) != "0" for k in ("exit_code", "return_code", "returncode") if k in r)
    ):
        return
    out = str(r.get("output") or r.get("stdout") or "")
    if len(out) > 200000 or re.search(
        r"(?im)\b(?:failed|error|exception|skipped|xfailed|xpassed|traceback|assertionerror|deselected|rerun)\b",
        out,
    ):
        return
    match = re.search(
        r"(?:^|\n)=*\s*(\d+) passed(?:, \d+ warnings?)? in [\d.]+s(?: \([\d:]+\))?\s*=*\s*\Z", out
    )
    if not match:
        return
    nodes = re.findall(
        r"(?m)^([\w./\\-]+\.py::(?:\w+::)*\w+)(?:\[[^]\r\n]*\])? +PASSED(?: +\[ *\d+%\])?[ \t\r]*$",
        out,
    )
    unique = sorted(set(nodes))
    if (
        len({v.rsplit("::", 1)[-1] for v in unique}) < 2
        or not 2 <= len(unique) <= 500
        or int(match[1]) != len(nodes)
    ):
        return
    sample = [
        unique[0],
        next(v for v in unique[1:] if v.rsplit("::", 1)[-1] != unique[0].rsplit("::", 1)[-1]),
    ]
    if any(
        len(n) > 180
        or ":" in n.replace("::", "")
        or re.search(r"(?i)password|api_key|token=|secret|/users/", n)
        for n in sample
    ):
        return
    return dict(
        kind="pytest",
        count=len(nodes),
        sample=sample,
        nodes=unique,
        suite=digest(nodes),
        output=digest(out),
        summary=match[0].strip(" =\r\n"),
    )


def arithmetic(goal):
    # Only a single small expression explicitly supplied by the user.
    m = re.fullmatch(
        r"(?i)\s*(?:calcule(?:r)?|compute|combien (?:font|fait|vaut)|calculate)?\s*([0-9()+*/ \-]{3,90})\s*[?=.]?\s*",
        goal,
    )
    if not m:
        return
    expr = m[1].strip()
    ops = {
        ast.Add: operator.add,
        ast.Sub: operator.sub,
        ast.Mult: operator.mul,
        ast.Div: operator.truediv,
    }

    def calculate(n):
        if type(n) == ast.Constant and type(n.value) == int:
            return Fraction(n.value)
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
            return -calculate(n.operand)
        if isinstance(n, ast.BinOp) and type(n.op) in ops:
            return ops[type(n.op)](calculate(n.left), calculate(n.right))
        raise ValueError

    try:
        node = ast.parse(expr, mode="eval").body
        if not isinstance(node, ast.BinOp):
            return
        return dict(kind="arithmetic", expression=expr, value=str(calculate(node)))
    except (SyntaxError, ValueError, ZeroDivisionError):
        return


def measurement(m):
    if m["kind"] == "arithmetic":
        return m["expression"], m["value"], "Calcul rationnel exact sur la demande initiale"
    return (
        " et ".join(m["sample"]),
        m["summary"],
        "Deux tests distincts ou plus, aucun échec, code retour nul",
    )


def make(ref, m, case, goal, rule, receipt):
    test, value, limits = measurement(m)
    return dict(
        version=VERSION,
        ref=ref,
        test=test,
        expected=value,
        observed=value,
        invariants=limits,
        binding=digest([case, goal, rule, ref, m, receipt]),
        goal=goal,
        contract=receipt,
    )


def trusted(db, case, proof, rule):
    try:
        if proof.get("version") != VERSION:
            return False
        row = db.execute(
            "SELECT data FROM calls WHERE token=? AND case_id=? AND kind='observed'",
            (proof["ref"], case),
        ).fetchone()
        if not row:
            return False
        obj = json.loads(row[0])
        m = obj["measure"]
        if obj.get("ref") != proof["ref"] or obj.get("status") != "observed":
            return False
        if m["kind"] == "arithmetic":
            if obj["tool"] != "exact" or arithmetic(proof["goal"]) != m:
                return False
        elif (
            m["kind"] != "pytest"
            or obj["tool"] != "terminal"
            or len(set(m["sample"])) != 2
            or m["count"] < 2
        ):
            return False
        output = m.get("output") or digest(m)
        return (
            guard.certified(proof.get("contract"), output)
            and make(proof["ref"], m, case, proof["goal"], rule, proof["contract"]) == proof
        )
    except (KeyError, ValueError, TypeError, AttributeError):
        return False
