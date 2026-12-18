import io
import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from install import install
from introspection_180 import SCHEMA, Runtime
from introspection_180.__main__ import demo, main
from introspection_180.evidence import pytest_result
from introspection_180.oversight import determinant, formula_ok

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "introspection_180/example.json"


class Protocol(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.path = Path(t.name)
        self.r = Runtime(self.path)
        self.k = dict(session_id="one", turn_id="a")
        self.begin()

    def begin(self, goal="Calculate 7 / 2", **kw):
        self.r.event("pre_llm_call", **dict(self.k, user_message=goal, **kw))

    def control(self, op="status", **data):
        return self.r.control("one", op, **data)

    def call(self, n, name="write_file", **args):
        return dict(
            self.k, tool_name=name, tool_call_id=str(n), args=args or {"path": "p" + str(n)}
        )

    def send(self, c, **kw):
        self.assertIsNone(self.r.event("pre_tool_call", **c))
        self.r.event("post_tool_call", **c, **kw)

    def alarm(self):
        self.control(
            "focus",
            goal="Calculate 7 / 2",
            constraints="Keep exact shares",
            criterion="Double to seven",
        )
        for x in ["floor division", "round to integer"]:
            self.control(
                "failure", strategy=x, actual="3" if x[0] == "f" else "4", gap="Incorrect total"
            )

    def reverse(self):
        self.alarm()
        self.control("draft", fields=json.loads(EXAMPLE.read_text(encoding="utf8")))
        self.control("reverse")

    def test_demo(self):
        out = io.StringIO()
        with redirect_stdout(out):
            demo()
        self.assertIn("Recall verified", out.getvalue())

    def test_gate(self):
        for n in range(2):
            self.send(self.call(n), status="error", result={"error": "failed"})
        self.assertEqual(self.control()["state"], "S4")
        self.assertEqual(self.r.event("pre_tool_call", **self.call(3))["action"], "block")
        self.send(self.call(4, "read_file"), status="ok", result={"content": "partial"})
        self.assertEqual(self.control()["state"], "S5")
        self.assertRaises(ValueError, self.control, "focus", goal="Try again")

    def test_duplicate(self):
        c = self.call(1)
        self.send(c, status="error", result={})
        self.r.event("post_tool_call", **c, status="error", result={})
        self.control("failure", ref=self.control()["last"]["ref"], gap="same issue")
        self.assertEqual(len(self.control()["failures"]), 1)

    def test_denials(self):
        for n, status in enumerate(("blocked", "cancelled", "denied")):
            self.send(self.call(n), status=status, result={})
        self.assertFalse(self.control()["failures"])

    def test_parallel(self):
        with ThreadPoolExecutor(5) as pool:
            outcomes = list(
                pool.map(lambda n: self.r.event("pre_tool_call", **self.call(n)), range(6))
            )
        self.assertEqual(outcomes.count(None), 2)

    def test_restart(self):
        self.alarm()
        self.r = Runtime(self.path)
        self.k["turn_id"] = "b"
        self.begin()
        self.assertEqual(self.r.event("pre_tool_call", **self.call(9))["action"], "block")

    def test_policy(self):
        self.begin("Read only, offline", turn_id="b")
        for name in ("write_file", "web_search", "terminal"):
            self.assertEqual(
                self.r.event("pre_tool_call", **dict(self.call(9, name), turn_id="b"))["action"],
                "block",
            )
        self.assertRaises(ValueError, self.r.event, "pre_tool_call", **self.call(1))

    def test_draft(self):
        self.alarm()
        d = json.loads(EXAMPLE.read_text(encoding="utf8"))
        for bad in (
            dict(axioms={}),
            dict(opposite=d["root"]),
            dict(root="two words"),
            dict(links=d["links"] * 2),
            dict(attempts=[]),
            dict(plan=[]),
        ):
            self.control("draft", fields=dict(d, **bad))
            self.assertRaises(ValueError, self.control, "reverse")

    def test_graph(self):
        self.reverse()
        self.assertEqual(self.control()["cycle"], 1)
        events = []
        offset = 0
        while offset is not None:
            page = self.control("history", offset=offset)
            events += page["rows"]
            offset = page["next"]
        graph = next(x["data"]["diagnostic"] for x in events if x["kind"] == "S7")
        self.assertEqual(graph["matrix"], [[0, 1], [0, 0]])

    def test_untrusted(self):
        self.reverse()
        self.assertRaises(ValueError, self.control, "validate", expected="5")
        self.assertRaises(
            ValueError, self.control, "validate", expected="5", observed="5", passed=True
        )
        self.assertEqual(self.control()["state"], "S10")

    def test_wrong_final_answer(self):
        self.reverse()
        self.control("validate", expected="7/2")
        self.assertIsNone(self.r.event("post_llm_call", **self.k, assistant_response="4"))
        self.begin(session_id="two")
        self.assertFalse(self.r.control("two", "status")["lessons"])

    def test_revoke(self):
        self.reverse()
        self.control("validate", expected="7/2")
        self.assertEqual(self.control()["state"], "S10")
        receipt = self.r.event("post_llm_call", **self.k, assistant_response="7/2")
        self.begin(session_id="two", sender_id="other")
        self.assertFalse(self.r.control("two", "status")["lessons"])
        self.begin(turn_id="b")
        self.assertEqual(len(self.control()["lessons"]), 1)
        self.control("invalidate", id=receipt["rule_id"], reason="Counterexample")
        self.assertFalse(self.control()["lessons"])

    def test_late_change(self):
        self.reverse()
        self.control("validate", expected="7/2")
        self.send(self.call(1), status="ok", result={"success": True})
        self.assertIsNone(self.r.event("post_llm_call", **self.k, assistant_response="done"))
        self.begin(session_id="two")
        self.assertFalse(self.r.control("two", "status")["lessons"])

    def test_unrelated_read(self):
        self.begin("Verify report", turn_id="b")
        c = dict(self.call("r", "read_file"), turn_id="b")
        self.send(c, status="ok", result={"content": "tests passed"})
        self.assertRaises(ValueError, self.control, "validate", ref=self.control()["last"]["ref"])

    def test_math(self):
        self.assertTrue(formula_ok([dict(x="0.1", y="0.3")], ("y", "3*x")))
        self.assertFalse(formula_ok([dict(x="0.1", y="0.31")], ("y", "3*x")))
        self.assertEqual(determinant("[[1,2],[4,5]]"), "-3")

    def test_pytest(self):
        out = "test_cost.py::test_one PASSED [ 50%]\ntest_cost.py::test_two PASSED [100%]\n=== 2 passed in 0.10s ==="
        k = dict(
            tool_name="terminal",
            status="ok",
            args=dict(command="python -m pytest -v"),
            result=dict(output=out, exit_code=0),
        )
        self.assertEqual(pytest_result(k)["count"], 2)
        self.assertFalse(pytest_result(dict(k, args={"command": "echo pytest -v"})))
        self.assertFalse(pytest_result(dict(k, result=dict(output=out, exit_code=1))))

    def test_install(self):
        with redirect_stdout(io.StringIO()):
            install(hermes_home=self.path)
            install(hermes_home=self.path)
        self.assertTrue((self.path / "plugins/introspection-180/plugin.yaml").is_file())
        folder = self.path / "skills/introspection-180"
        self.assertTrue((folder / "references/example.md").exists())
        (folder / "SKILL.md").write_text("local changes")
        self.assertRaises(ValueError, install, skills_dir=self.path / "skills")
        self.assertEqual((folder / "SKILL.md").read_text(), "local changes")

    def test_bridge(self):
        data = [
            dict(event="pre_llm_call", session_id="cli", turn_id="a", user_message="Read rows"),
            dict(event="control", session_id="cli", action="status"),
        ]
        output = io.StringIO()
        with (
            patch("sys.argv", ["i180", "serve", "--state", str(self.path)]),
            patch("sys.stdin", io.StringIO("\n".join(map(json.dumps, data)))),
            redirect_stdout(output),
        ):
            main()
        self.assertEqual(json.loads(output.getvalue().splitlines()[1])["result"]["state"], "S0")
        self.assertEqual(len(SCHEMA["parameters"]["properties"]["action"]["enum"]), 12)


if __name__ == "__main__":
    unittest.main()
