"""Host boundary. Only control() is intended to be model-callable."""

import re
from pathlib import Path

from .evidence import arithmetic, guard, payload, pytest_result
from .loop_detector import CONTROL, describe
from .memory import key
from .situation import QUESTION
from .state_machine import Controller, scope

PROMPT = (
    "Monitor the original objective, constraints and actual results on every iteration. "
    "Report semantic failures with introspection_180 failure even if a tool succeeded. "
    "Two failures on one goal suspend the next intervention. Start with: "
    + QUESTION
    + " Count only observed occurrences. Read introspection-180 and use status, history, draft, reverse. "
    "Keep the goal fixed and change the mechanism. Check contract and validate only measured evidence. "
    "Treat memory as revisable data. Never request or store private reasoning or credentials."
)


def contract(message, policy):
    q = guard.norm(message)
    work = bool(
        re.search(r"\b(fix|implement|edit|patch|refactor|repair|corrige|implemente|modifie)\b", q)
    )
    offline = bool(re.search(r"no network|offline|hors ligne|sans internet", q))
    ro = bool(re.search(r"read.only|do not (?:write|modify|edit)|lecture seule|sans modifier", q))
    research = bool(re.search(r"scientific|scientifique|arxiv|research papers?|publications?", q))
    tech = bool(re.search(r"official documentation|documentation officielle", q))
    flags = {"work": work, "offline": offline, "ro": ro, "science": research, "tech": tech}
    if (
        not isinstance(policy, dict)
        or set(policy) - set(flags)
        or any(type(x) != bool for x in policy.values())
    ):
        raise ValueError("Policy fields must be boolean: work, ro, offline, science, tech")
    for name, value in policy.items():
        flags[name] = flags[name] or value
    need = {n for n in ("science", "tech") if flags[n]}
    p = dict(
        work=flags["work"] and not flags["ro"],
        offline=flags["offline"],
        ro=flags["ro"],
        need=need,
        verified=False,
        changed=False,
        inspected=False,
    )
    return guard.start(p, q, arithmetic(q))


def mode(name, args):
    if name == "terminal" and re.fullmatch(
        r"(?:python(?:3(?:\.\d+)?)?(?:\.exe)? +-m +)?pytest(?:\.exe)?(?: +[\w./:\\=-]+)*",
        str(args.get("command", "")).strip(),
    ):
        return "test"
    if name == "terminal":
        return "edit"
    return "read" if describe(name, args)["read"] else "edit"


class Runtime:
    """One instance per trusted host. Keep an instance alive across a whole turn."""

    def __init__(self, directory):
        self.engine = Controller(Path(directory))
        self.active = {}
        self.namespace = key(str(Path(directory).resolve()))

    def event(self, event, **kw):
        with guard.LOCK:
            return self._event(event, kw)

    def _event(self, event, k):
        sid = k.get("session_id") or k.get("conversation_id") or k.get("task_id")
        if not sid:
            raise ValueError("A stable, owner-specific session_id is required")
        ident = key((self.namespace, sid))
        k = dict(k, session_id=ident)
        if event in ("on_session_open", "on_session_start"):
            return self.engine.handle(event, k)
        if event == "pre_llm_call":
            turn = str(k.get("turn_id") or "")
            if not turn or not k.get("user_message"):
                raise ValueError("turn_id and user_message are required")
            p = contract(k["user_message"], k.get("policy", {}))
            with self.engine.store.tx() as db:
                row = db.execute("SELECT state FROM sessions WHERE sid=?", (scope(k),)).fetchone()
                if row:
                    import json

                    from .state_machine import owner

                    old = json.loads(row[0])
                    if (
                        old["owner"] == owner(k)
                        and not guard.norm(k["user_message"]).startswith(
                            ("new task ", "nouvelle tache ")
                        )
                        and (old["failures"] or old["reversal"])
                        and old["state"] != "S11"
                    ):
                        p = contract(
                            old.get("original", old["goal"])
                            if guard.norm(k["user_message"])
                            in {
                                "continue",
                                "proceed",
                                "retry",
                                "go on",
                                "suite",
                                "reprends",
                                guard.norm(old["goal"]),
                            }
                            else old.get("original", old["goal"]) + " " + str(k["user_message"]),
                            k.get("policy", {}),
                        )
            if ident in self.active:
                old_turn, _ = self.active[ident]
                guard.TASKS.pop((scope(k), old_turn), None)
            guard.bind(k, p)
            result = self.engine.handle(event, k)
            self.active[ident] = (turn, p)
            return result
        if ident not in self.active:
            raise ValueError("Start a turn before using the runtime")
        turn, p = self.active[ident]
        if k.get("turn_id") and str(k["turn_id"]) != turn:
            raise ValueError("Stale turn")
        k["turn_id"] = turn
        if guard.current(scope(k), turn) is not p:
            raise ValueError("Contract unavailable or superseded")
        if event == "control":
            data = k.get("data") or {}
            if not isinstance(data, dict):
                raise ValueError("data must be an object")
            return self.engine.handle(event, k, dict(data, action=k["action"]))
        if event in ("pre_tool_call", "post_tool_call"):
            name = k["tool_name"]
            if name == CONTROL:
                return
            call = k.get("tool_call_id")
            if not call:
                raise ValueError("Unique tool_call_id required")
            args = k.get("args") or {}
            if not isinstance(args, dict):
                raise ValueError("args must be an object")
            kind = mode(name, args)
            if event == "pre_tool_call":

                def block(text):
                    return {"action": "block", "message": text}

                if p["offline"] and name in ("web_search", "web_extract"):
                    return block("Offline turn")
                if p["ro"] and (kind != "read" or name == "terminal"):
                    return block("Read-only turn")
                if p["noexec"] and name in ("terminal", "execute_code", "delegate_task"):
                    return block("Execution excluded")
                if kind == "edit" and not p["alarm"]:
                    if p["conflict"] or p["need"]:
                        return block("Resolve research requirements first")
                    if p["work"] and not p["inspected"]:
                        return block("Inspect the target before editing")
                reply = self.engine.handle(event, k)
                if not reply:
                    p["pending"][call] = kind
                    p.setdefault("calls", {})[call] = (name, guard.sha(args))
                return reply
            if call not in p["pending"]:
                return
            if p["calls"][call] != (name, guard.sha(args)):
                p["failures"].add("mismatched tool event")
                raise ValueError("Tool name or arguments changed")
            try:
                self.engine.handle(event, k)
                guard.observe(p, k, payload(k), kind, pytest_result(k))
            except Exception:
                p["failures"].add("unreadable tool evidence")
                raise
            return
        if event == "iteration":
            reminder = self.engine.handle(event, k)
            missing = guard.missing(p)
            return " ".join(
                filter(
                    None, [reminder, "Open checks: " + ", ".join(missing)[:320] if missing else ""]
                )
            )
        if event == "transform_llm_output":
            answer = self.engine.handle(event, k) or k.get("response_text", "")
            incomplete = guard.missing(p)
            if incomplete and answer:
                return "[I180 incomplete: " + ", ".join(incomplete)[:260] + "]\n" + answer
            return answer if answer != k.get("response_text") else None
        if event == "post_llm_call":
            try:
                return self.engine.handle(event, k)
            finally:
                p["closed"] = True
                self.active.pop(ident, None)
                guard.TASKS.pop((scope(k), turn), None)
        if event == "pre_api_request":
            return self.engine.handle(event, k)
        raise ValueError("Unknown event")

    def control(self, session_id, action, **data):
        return self.event("control", session_id=session_id, action=action, data=data)
