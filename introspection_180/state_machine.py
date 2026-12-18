import json
import uuid

from .attempt_tracker import after, before, failed, lock
from .evidence import guard
from .memory import Store, clean, dump, key, log, norm, save
from .reversal import reverse
from .situation import QUESTION, require, summary, text
from .validation import finalize, invalidate, verify


def fresh(sid, owner, turn, goal):
    return dict(
        sid=sid,
        owner=owner,
        case=uuid.uuid4().hex,
        turn=turn,
        original=clean(goal, 720),
        goal=clean(goal, 720),
        state="S0",
        cycle=0,
        constraints="",
        criterion="",
        pending_plan={},
        failures=[],
        last={},
        draft={},
        evidence=[],
        avoided=[],
        reversal={},
        lessons=[],
    )


def scope(k):
    return key(k.get("session_id") or k.get("conversation_id") or k.get("task_id") or "unscoped")


def owner(k):
    return key(
        (
            k.get("platform") or "local",
            k.get("sender_id")
            or ("local" if k.get("platform") in ("", "cli", "desktop", None) else scope(k)),
        )
    )


def reduced(s):
    notes = [
        dict(
            id=l["id"],
            racine=l["rule"]["root"],
            contraire=l["rule"]["opposite"],
            test=l["rule"]["test"],
        )
        for l in s["lessons"]
    ]
    if s["state"] == "S11":
        return "Measured check complete. Verify the full objective separately."
    tip = (
        "Two failures. " + QUESTION + " Pause interventions. Use status, draft and reverse."
        if len(s["failures"]) >= 2
        else "Check the result against the objective."
    )
    return (
        "I180 "
        + s["state"]
        + " | "
        + str(len(s["failures"]))
        + "/2 failures. "
        + tip
        + (" Local reminders to verify, never permissions " + dump(notes)[:620] if notes else "")
    )


def sanitize(v, depth=0):
    require(depth < 7, "Fiche trop imbriquée")
    if isinstance(v, dict):
        return {clean(k, 40): sanitize(t, depth + 1) for k, t in v.items()}
    if isinstance(v, list):
        return [sanitize(t, depth + 1) for t in v]
    if isinstance(v, str):
        return clean(v, 720)
    return v


def operate(store, c, s, a):
    op = a.get("action", "status")
    if op in ("contract", "study"):
        p = guard.current(s["sid"], s["turn"])
        require(p is not None and not p["closed"], "Contrat non actif")
        return guard.report(p) if op == "contract" else guard.study(p, a)
    if op == "status":
        view = summary(s)
        if s["reversal"]:
            view["reversal"] = {
                k: s["reversal"][k]
                for k in ("root", "opposite", "strategy", "plan", "test", "preserve")
            }
        return dict(
            question=QUESTION if len(s["failures"]) == 2 else "",
            **view,
            draft_fields=list(s["draft"]),
            evidence=s["evidence"],
            avoided=s["avoided"],
        )
    if op == "history":
        offset = max(0, int(a.get("offset", 0)))
        rows = c.execute(
            "SELECT id,kind,data FROM events WHERE sid=? AND case_id=? AND id>? ORDER BY id LIMIT 8",
            (s["sid"], s["case"], offset),
        ).fetchall()
        return dict(
            rows=[dict(id=r[0], kind=r[1], data=json.loads(r[2])) for r in rows],
            next=rows[-1][0] if rows else None,
        )
    if op == "invalidate":
        ans = invalidate(c, s, a)
        s["lessons"] = store.recall(c, s)
        return ans
    if op == "focus":
        goal = text(a, "goal", 3, 720)
        require(
            not s["failures"] and not s["reversal"] or s["state"] == "S11",
            "Ne pas réinitialiser un dossier ouvert en échec",
        )
        require(
            not c.execute(
                "SELECT 1 FROM calls WHERE sid=? AND case_id=? AND kind='pending'",
                (s["sid"], s["case"]),
            ).fetchone(),
            "Tentatives en cours",
        )
        original = s.get("original", s["goal"])
        s.update(fresh(s["sid"], s["owner"], s["turn"], goal))
        s["original"] = original
        s.update(constraints=text(a, "constraints"), criterion=text(a, "criterion"))
        s["lessons"] = store.recall(c, s)
        log(c, s, "S0", dict(goal=goal, constraints=s["constraints"], criterion=s["criterion"]))
        return reduced(s)
    if op == "failure":
        reason = text(a, "gap", 6)
        info = s["last"]
        if a.get("ref"):
            require(info and info["ref"] == a["ref"], "Référence incorrecte")
        else:
            # An explicit solution without a tool (e.g. a mathematical answer).
            label = text(a, "strategy")
            sig = key((norm(label), norm(text(a, "actual", 1))))
            info = dict(
                ref=sig,
                read=False,
                signature=sig,
                tool="solution",
                plan=dict(strategy=label),
                observation=text(a, "actual", 1),
                group="solution",
            )
        failed(c, s, info, reason)
        return reduced(s)
    if op == "plan":
        if len(s["failures"]) >= 2:
            return lock(s, c)
        s["pending_plan"] = {k: text(a, k) for k in ("strategy", "hypothesis", "expected", "test")}
        log(c, s, "plan", s["pending_plan"])
        return reduced(s)
    if op == "draft":
        require(len(s["failures"]) == 2, "Deux échecs requis")
        if s["state"] == "S4":
            lock(s, c)
        fields = a.get("fields", {})
        require(isinstance(fields, dict) and fields, "fields requis")
        require(len(dump(fields)) <= 24000, "Fractionner la fiche")
        s["draft"].update(sanitize(fields))
        require(len(dump(s["draft"])) <= 48000, "Fiche trop longue")
        s["state"] = "S6"
        log(c, s, "S6", dict(fields=list(fields)))
        return dict(question=QUESTION, received=list(s["draft"]))
    if op == "reverse":
        require(len(s["failures"]) == 2, "Deux échecs requis")
        require(
            not c.execute(
                "SELECT 1 FROM calls WHERE sid=? AND case_id=? AND kind='pending'",
                (s["sid"], s["case"]),
            ).fetchone(),
            "Attendre les résultats en cours",
        )
        r = reverse(s, s["draft"])
        for field in ("constraints", "criterion"):
            if not s[field]:
                r["situation"][field] = text(s["draft"], field)
        r["signatures"] = [f["signature"] for f in s["failures"]]
        log(c, s, "S7", dict(situation=r["situation"], diagnostic=r["diagnostic"], root=r["root"]))
        log(
            c,
            s,
            "S8",
            dict(opposite=r["opposite"], test=r["test"], justification=r["justification"]),
        )
        log(
            c,
            s,
            "S9",
            dict(
                axioms=r["axioms"],
                strategy=r["strategy"],
                plan=r["plan"],
                preserve=r["preserve"],
                stop=r["stop"],
            ),
        )
        s.update(
            state="S10",
            cycle=s["cycle"] + 1,
            avoided=list(set(s["avoided"] + r["signatures"])),
            reversal=r,
            failures=[],
            last={},
            draft={},
            evidence=[],
            pending_plan=dict(strategy=r["strategy"], test=r["test"]),
            constraints=r["situation"]["constraints"],
            criterion=r["situation"]["criterion"],
        )
        log(c, s, "S10", dict(goal=s["goal"], cycle=s["cycle"]))
        return dict(
            state=s["state"], goal=s["goal"], strategy=r["strategy"], plan=r["plan"], test=r["test"]
        )
    if op == "reassess":
        require(
            s["reversal"] and a.get("ref") in s["evidence"] and len(s["failures"]) < 2,
            "Preuve nouvelle requise",
        )
        entry = dict(change=text(a, "change", 10), ref=a["ref"], signature=text(a, "signature"))
        require(entry["signature"] in s["avoided"], "Empreinte inconnue")
        s["avoided"].remove(entry["signature"])
        log(c, s, "reassess", entry)
        return reduced(s)
    if op == "validate":
        return verify(c, s, a)
    raise ValueError("Action inconnue")


class Controller:
    def __init__(self, root):
        self.store = Store(root)

    def handle(self, event, k, args=None):
        sid = scope(k)
        turn = str(k.get("turn_id") or "")
        with guard.LOCK, self.store.tx() as c:
            row = c.execute("SELECT state FROM sessions WHERE sid=?", (sid,)).fetchone()
            s = json.loads(row[0]) if row else fresh(sid, owner(k), turn, k.get("user_message", ""))
            result = None
            if event in ("control", "pre_tool_call") and s["lessons"]:
                s["lessons"] = self.store.recall(c, s)
            if event in ("on_session_start", "on_session_open"):
                log(c, s, event, {})
            elif event == "pre_llm_call":
                s.pop("candidate", None)
                prompt = clean(k.get("user_message"), 720)
                different = bool(
                    prompt
                    and prompt != s["goal"]
                    and not norm(prompt).startswith(
                        (
                            "proceed",
                            "go on",
                            "retry",
                            "continue",
                            "reprends",
                            "vas y",
                            "oui",
                            "suite",
                            "encore",
                            "applique",
                            "fais le",
                            "idem",
                            "pareil",
                            "corrige ca",
                            "recommence",
                        )
                    )
                )
                previous = c.execute(
                    "SELECT state FROM suspended WHERE sid=? AND owner=? AND goal=?",
                    (sid, owner(k), key(norm(prompt))),
                ).fetchone()
                new_topic = norm(prompt).startswith(
                    (
                        "nouvelle tache ",
                        "nouvelle tâche ",
                        "nouveau sujet ",
                        "autre probleme ",
                        "autre problème ",
                        "new task ",
                    )
                )
                if (
                    (previous and not s["failures"] and not s["reversal"])
                    or not s["goal"]
                    or owner(k) != s["owner"]
                    or s["state"] == "S11"
                    or new_topic
                    or (different and not s["failures"] and not s["reversal"])
                ):
                    if s["goal"] and s["state"] != "S11":
                        c.execute(
                            "INSERT OR REPLACE INTO suspended VALUES(?,?,?,?)",
                            (sid, s["owner"], key(norm(s["goal"])), dump(s)),
                        )
                    if previous:
                        s = json.loads(previous[0])
                        s.pop("candidate", None)
                        c.execute(
                            "DELETE FROM suspended WHERE sid=? AND owner=? AND goal=?",
                            (sid, owner(k), key(norm(prompt))),
                        )
                    else:
                        s = fresh(sid, owner(k), turn, prompt)
                if (
                    s["turn"] != turn
                    or c.execute(
                        "SELECT 1 FROM calls WHERE sid=? AND kind='pending'", (sid,)
                    ).fetchone()
                ):
                    c.execute(
                        "UPDATE calls SET kind='interrupted' WHERE sid=? AND kind='pending'", (sid,)
                    )
                s["turn"] = turn
                s["lessons"] = self.store.recall(c, s)
                log(c, s, "turn", dict(message_digest=key(prompt), turn=key(turn)))
                result = dict(context=reduced(s))
            elif event == "pre_api_request":
                log(
                    c,
                    s,
                    "iteration",
                    dict(seq=k.get("api_call_count"), turn=key(turn), state=s["state"]),
                )
            elif event == "iteration":
                if len(s["failures"]) >= 2:
                    result = (
                        "I180 alert. "
                        + QUESTION
                        + " Two failed attempts. Read the skill and complete the diagnosis before another intervention."
                    )
                elif s["state"] == "S10":
                    result = "I180. Use the revised plan, keep the original constraints and check the outcome before validate."
                elif s["state"] == "S2":
                    result = "I180. One failure. Inspect its effect and change the second attempt."
                return result
            elif event == "pre_tool_call":
                result = before(c, s, k)
            elif event == "post_tool_call":
                after(c, s, k)
            elif event == "post_llm_call":
                result = finalize(c, s, k)
                log(c, s, "answer", dict(digest=key(k.get("assistant_response")), state=s["state"]))
            elif event == "transform_llm_output":
                if len(s["failures"]) >= 2 and k.get("response_text"):
                    result = (
                        "[I180 — objectif non validé, action suspendue après deux échecs]\n"
                        + k["response_text"]
                    )
            elif event == "control":
                result = operate(self.store, c, s, args)
            p = guard.current(sid, s["turn"])
            if p is not None:
                p["alarm"] = len(s["failures"]) >= 2
                if event == "control" and args.get("action") in (
                    "failure",
                    "reverse",
                    "focus",
                    "invalidate",
                ):
                    s.pop("candidate", None)
                    guard.clear_tests(p)
            save(c, s)
            return result
