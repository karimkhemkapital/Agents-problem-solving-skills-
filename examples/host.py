"""Offline host example. No model, external dispatch or personal data."""

from tempfile import TemporaryDirectory

from introspection_180 import Runtime


def main():
    with TemporaryDirectory() as directory:
        rt = Runtime(directory)
        turn = dict(session_id="reports", turn_id="1", sender_id="alice")
        prompt = rt.event("pre_llm_call", **turn, user_message="Cover all 120 rows")
        print(prompt["context"])

        def control(action, **fields):
            return rt.control(turn["session_id"], action, **fields)

        control(
            "focus", goal="Cover all 120 rows", constraints="No edits", criterion="120 unique IDs"
        )
        for index, size in enumerate([120, 500, 1000], 1):
            rt.event("pre_api_request", **turn, api_call_count=index)
            print(rt.event("iteration", **turn))
            call = dict(
                **turn, tool_call_id=str(index), tool_name="request_report", args={"limit": size}
            )
            decision = rt.event("pre_tool_call", **call)
            if decision and decision.get("action") == "block":
                print("Blocked before execution:", decision["message"])
                break
            # The simulated service silently caps the first page at 100.
            result = {"ok": True, "rows": list(range(1, min(size, 100) + 1))}
            rt.event("post_tool_call", **call, status="ok", result=result)
            if len(set(result["rows"])) != 120:
                control(
                    "failure", ref=control("status")["last"]["ref"], gap="Missing the last 20 IDs"
                )
        if control("status")["state"] != "S5":
            raise RuntimeError("Expected S5")
        rt.event(
            "post_llm_call",
            **turn,
            assistant_response="Paused for reconstruction. No verified lesson.",
        )


if __name__ == "__main__":
    main()
