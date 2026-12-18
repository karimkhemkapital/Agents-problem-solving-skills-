import json

from .evidence import pytest_result
from .loop_detector import CONTROL, describe, outcome
from .memory import clean, dump, key, log, now
from .situation import QUESTION


def identifier(kw):
    return key(
        (
            kw.get("turn_id"),
            kw.get("tool_call_id")
            or (kw.get("api_request_id"), kw.get("tool_name"), dump(kw.get("args"))),
        )
    )


def block(msg):
    return {"action": "block", "message": msg}


def lock(s, c):
    if s["state"] == "S4":
        s["state"] = "S5"
        log(c, s, "S5", dict(question=QUESTION))
    return block(
        QUESTION
        + " Loop detected. Intervention blocked. Use status, draft and reverse. Observations remain available."
    )


def before(c, s, kw):
    name = kw["tool_name"]
    if name == CONTROL:
        return
    tok = identifier(kw)
    sid = s["sid"]
    info = describe(name, kw.get("args") or {})
    if c.execute("SELECT 1 FROM calls WHERE sid=? AND token=?", (sid, tok)).fetchone():
        return block("Identifiant déjà traité. Vérifier le résultat avant toute nouvelle action.")
    rows = c.execute(
        "SELECT data FROM calls WHERE sid=? AND case_id=? AND kind='pending'", (sid, s["case"])
    ).fetchall()
    pending = [json.loads(row[0]) for row in rows]
    failures = s["failures"]
    same_read = info["read"] and any(r["signature"] == info["signature"] for r in failures)
    if len(failures) >= 2 and (not info["read"] or same_read):
        return lock(s, c)
    if (
        info["read"]
        and len(failures) >= 2
        and info["tool"] == "terminal"
        and any(f["read"] and f["group"] == info["group"] for f in failures)
    ):
        return lock(s, c)
    if info["signature"] in s["avoided"]:
        return block(
            "Action déjà en échec dans ce cycle. Vérifie le nouvel état, puis adapte réellement la méthode. Si le contexte a changé, documente ce changement avec reassess."
        )
    if not info["read"]:
        slots = sum(not x["read"] for x in pending)
        if slots + len(failures) >= 2 or any(x["signature"] == info["signature"] for x in pending):
            return block(
                "Attendre le résultat des actions en cours avant une nouvelle tentative sur cet objectif."
            )
        info["plan"] = s["pending_plan"]
        s["pending_plan"] = {}
        if not failures and not s["reversal"]:
            s["state"] = "S1"
        elif failures:
            s["state"] = "S3"
    else:
        related = sum(x["group"] == info["group"] for x in pending)
        if related >= 2:
            return block("Deux lectures en cours pour cette cible. Attendre leurs résultats.")
    info["turn"] = key(kw.get("turn_id") or s["turn"])
    c.execute(
        "INSERT INTO calls VALUES(?,?,?,?,?,?)", (sid, tok, s["case"], now(), "pending", dump(info))
    )
    log(c, s, "before", dict(ref=tok, **info))


def failed(c, s, info, reason):
    if len(s["failures"]) >= 2:
        return
    if any(f["ref"] == info["ref"] for f in s["failures"]):
        return
    if not s["failures"]:
        log(
            c,
            s,
            "situation",
            dict(goal=s["goal"], constraints=s["constraints"], criterion=s["criterion"]),
        )
    if info["read"] and s["failures"] and s["failures"][0]["group"] != info["group"]:
        log(c, s, "other_read_error", info)
        return
    if not info["read"] and s["failures"] and s["failures"][0]["read"]:
        log(c, s, "end_read_issue", s["failures"])
        s["failures"] = []
    entry = dict(
        info, problem=clean(reason), strategy=info.get("plan", {}).get("strategy") or info["tool"]
    )
    s["failures"].append(entry)
    s["state"] = "S2" if len(s["failures"]) == 1 else "S4"
    log(c, s, s["state"], entry)
    if len(s["failures"]) == 2:
        for lesson in s["lessons"]:
            if info["signature"] in lesson["rule"].get("signatures", []):
                c.execute(
                    "UPDATE lessons SET recurrences=recurrences+1 WHERE id=? AND status='valid'",
                    (lesson["id"],),
                )
        log(c, s, "alarm", dict(question=QUESTION))


def after(c, s, kw):
    if kw["tool_name"] == CONTROL:
        return
    tok = identifier(kw)
    row = c.execute(
        "SELECT data,case_id FROM calls WHERE sid=? AND token=? AND kind='pending'", (s["sid"], tok)
    ).fetchone()
    if not row:
        return
    result = kw.get("result")
    status, why = outcome(result, kw.get("status"), kw.get("error_type"))
    info = dict(
        json.loads(row[0]), ref=tok, result_hash=key(dump(result)), status=status, observation=why
    )
    if status == "observed":
        measure = pytest_result(kw)
        if measure:
            info["measure"] = {k: v for k, v in measure.items() if k != "nodes"}
    c.execute(
        "UPDATE calls SET kind=?,data=? WHERE sid=? AND token=?",
        (status, dump(info), s["sid"], tok),
    )
    if row[1] != s["case"]:
        return
    log(c, s, "outcome", info)
    if status == "ignored":
        return
    if not info["read"]:
        s["evidence"] = []
    s["last"] = info
    if status == "failed":
        failed(c, s, info, why)
    elif status == "observed":
        s["evidence"] = (s["evidence"] + [tok])[-16:]
        if (
            info["read"]
            and len(s["failures"]) == 1
            and s["failures"][0]["read"]
            and info["group"] == s["failures"][0]["group"]
        ):
            log(c, s, "reading_resumed", dict(ref=tok))
            s["failures"] = []
            s["state"] = "S10" if s["reversal"] else "S0"
