"""Run the offline demo or a trusted JSON Lines host bridge."""

import argparse
import json
import sys
import tempfile
from pathlib import Path

from . import Runtime


def demo():
    with tempfile.TemporaryDirectory() as folder:
        rt = Runtime(folder)
        sid = "demo"

        def act(name, **fields):
            return rt.control(sid, name, **fields)

        goal = "Calculate 7 / 2"
        rt.event("pre_llm_call", session_id=sid, turn_id="one", user_message=goal)
        act(
            "focus",
            goal=goal,
            constraints="Use exact arithmetic",
            criterion="The quotient multiplied by two must equal seven",
        )
        for strategy, answer in [
            ("Floor division", 7 // 2),
            ("Round to nearest integer", round(7 / 2)),
        ]:
            act(
                "failure",
                strategy=strategy,
                actual=str(answer),
                gap=f"{answer} multiplied by two gives {answer * 2}, not seven",
            )
        block = rt.event(
            "pre_tool_call",
            session_id=sid,
            tool_name="submit_answer",
            tool_call_id="third",
            args={"answer": 3},
        )
        if not block or block.get("action") != "block":
            raise RuntimeError("Missing intervention gate")
        print("S5 | Third intervention blocked")
        print(act("status")["question"])
        fields = json.loads(Path(__file__).with_name("example.json").read_text(encoding="utf8"))
        act("draft", fields=fields)
        plan = act("reverse")
        print(plan["state"] + " | " + plan["strategy"])
        from fractions import Fraction

        value = Fraction(7, 2)
        if value * 2 != 7 or Fraction(5, 2) * 2 != 5:
            raise RuntimeError("Independent checks failed")
        act("validate", expected=str(value))
        proof = rt.event("post_llm_call", session_id=sid, assistant_response=str(value))
        if not proof or not proof.get("rule_id"):
            raise RuntimeError("No measured lesson")
        print("S11 | Verified 7/2. Lesson saved in disposable memory.")
        rt = Runtime(folder)
        rt.event("pre_llm_call", session_id="replay", turn_id="two", user_message=goal)
        if not rt.control("replay", "status")["lessons"]:
            raise RuntimeError("Recall failed")
        print("Recall verified in a new session.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cmds = parser.add_subparsers(dest="cmd", required=True)
    cmds.add_parser("demo")
    host = cmds.add_parser("serve")
    host.add_argument("--state", required=True)
    args = parser.parse_args()
    if args.cmd == "demo":
        return demo()
    runtime = Runtime(args.state)
    for line in sys.stdin:
        try:
            req = json.loads(line)
            response = {"ok": True, "result": runtime.event(**req)}
        except (TypeError, ValueError, KeyError) as exc:
            response = {"ok": False, "error": str(exc)[:180]}
        except Exception as exc:
            response = {"ok": False, "error": type(exc).__name__}
        print(json.dumps(response, allow_nan=False), flush=True)


if __name__ == "__main__":
    main()
