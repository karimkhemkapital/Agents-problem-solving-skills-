import json

from .evidence import arithmetic, digest, guard, make, measurement
from .memory import dump, key, log, now, words
from .situation import require, text


def verify(c, s, a):
    require(s["state"] != "S11" and len(s["failures"]) < 2, "Dossier clos ou retournement requis")
    require(
        not c.execute(
            "SELECT 1 FROM calls WHERE sid=? AND case_id=? AND kind='pending'",
            (s["sid"], s["case"]),
        ).fetchone(),
        "Attendre les résultats en cours",
    )
    actual = arithmetic(s.get("original", s["goal"]))
    if actual:
        require(not s.get("candidate"), "Validation already pending")
        require(
            set(a) <= {"action", "expected"}
            and str(a.get("expected", "")).strip() == actual["value"],
            "Proposer le résultat exact du calcul initial uniquement",
        )
        ref = key((s["case"], s["cycle"], actual))
        entry = dict(ref=ref, status="observed", measure=actual, tool="exact")
        c.execute(
            "INSERT OR REPLACE INTO calls VALUES(?,?,?,?,?,?)",
            (s["sid"], ref, s["case"], now(), "observed", dump(entry)),
        )
    else:
        require(
            set(a) <= {"action", "ref"},
            "Seul ref est admis. Les données de validation sont calculées par Hermes.",
        )
        ref = text(a, "ref", 4)
        require(
            ref in s["evidence"] and s["last"].get("ref") == ref,
            "Dernier contrôle du dossier requis après toute action",
        )
        row = c.execute(
            "SELECT data FROM calls WHERE sid=? AND token=? AND case_id=? AND kind='observed'",
            (s["sid"], ref, s["case"]),
        ).fetchone()
        require(
            row is not None and not any(x["ref"] == ref for x in s["failures"]),
            "Contrôle introuvable ou en échec",
        )
        entry = json.loads(row[0])
        actual = entry.get("measure")
        require(
            actual
            and entry["tool"] == "terminal"
            and actual["kind"] == "pytest"
            and entry["turn"] == key(s["turn"]),
            "Contrôle pytest -v du tour requis, avec au moins deux tests distincts réussis",
        )
    test, value, limits = measurement(actual)
    rule = {}
    if s["reversal"]:
        r = s["reversal"]
        # Preserve the proposed diagnosis in history. Only the measured scope is reusable.
        rule = dict(
            root=r["root"],
            opposite=r["opposite"],
            signatures=r["signatures"],
            axioms={},
            strategy="Recontrôler "
            + test
            + " avant réutilisation. Diagnostic proposé à confirmer.",
            test=test,
        )
    p = guard.current(s["sid"], s["turn"])
    require(p is not None and not p["closed"], "Contrat du tour absent")
    output = actual.get("output") or digest(actual)
    if actual["kind"] == "arithmetic":
        require(p["checks"].get("calcul") == actual["value"], "Calcul hors demande")
        p["measure"] = output
    receipt = guard.seal(p, output)
    require(receipt and not p["ro"], "Contrat incomplet ou lecture seule. Consulter contract.")
    proof = make(ref, actual, s["case"], s.get("original", s["goal"]), rule, receipt)
    s["candidate"] = dict(rule=rule, proof=proof, turn=s["turn"])
    log(c, s, "proposed", dict(ref=ref))
    return dict(ref=ref, observed=value, status="provisional, reviewed at turn close")


def finalize(c, s, k):
    candidate = s.pop("candidate", None)
    if not candidate:
        return
    p = guard.current(s["sid"], s["turn"])
    proof = candidate["proof"]
    actual = arithmetic(s.get("original", s["goal"]))
    if actual:
        import re

        if not re.search(
            r"(?<![\d./+-])" + re.escape(actual["value"]) + r"(?![\d/]|\.\d)",
            str(k.get("assistant_response") or ""),
        ):
            log(c, s, "rejected", dict(reason="reply missing the verified value"))
            return
    rule = candidate["rule"]
    if (
        not p
        or not k.get("assistant_response")
        or str(k.get("turn_id") or "") != s["turn"]
        or candidate["turn"] != s["turn"]
        or len(s["failures"]) >= 2
        or guard.seal(p, proof["contract"]["result"]) != proof["contract"]
        or c.execute(
            "SELECT 1 FROM calls WHERE sid=? AND case_id=? AND kind='pending'",
            (s["sid"], s["case"]),
        ).fetchone()
    ):
        log(c, s, "rejected", dict(reason="contrat modifié ou incomplet"))
        return
    if rule:
        proof["rule_id"] = c.execute(
            "INSERT INTO lessons(owner,case_id,at,tags,rule,proof,status) VALUES(?,?,?,?,?,?,'valid')",
            (s["owner"], s["case"], now(), dump(sorted(words(s["goal"]))), dump(rule), dump(proof)),
        ).lastrowid
    s.update(state="S11", failures=[], avoided=[], pending_plan={}, evidence=[])
    log(c, s, "S11", proof)
    return {k: v for k, v in proof.items() if k not in ("goal", "binding")}


def invalidate(c, s, a):
    why = text(a, "reason", 6)
    num = int(a["id"])
    require(
        c.execute(
            "UPDATE lessons SET status='invalid' WHERE id=? AND owner=? AND status='valid'",
            (num, s["owner"]),
        ).rowcount
        == 1,
        "Règle absente ou déjà invalidée",
    )
    log(c, s, "invalidated", dict(id=num, reason=why))
    return dict(invalidated=num)
