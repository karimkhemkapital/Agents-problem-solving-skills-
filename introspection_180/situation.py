from .memory import clean, norm

QUESTION = (
    "What has happened more than three times that is disrupting my attempts to solve the problem?"
)


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def text(d, k, minimum=3, limit=480):
    val = d.get(k)
    require(isinstance(val, str) and len(norm(val)) >= minimum, k + " requis")
    return clean(val, limit)


def summary(s):
    return {
        k: s[k]
        for k in (
            "case",
            "state",
            "goal",
            "constraints",
            "criterion",
            "cycle",
            "failures",
            "last",
            "reversal",
            "pending_plan",
            "lessons",
        )
    }


def reconstruct(s, a):
    notes = a.get("attempts")
    require(
        isinstance(notes, list) and len(notes) == 2,
        "Deux bilans de tentative requis, dans leur ordre réel",
    )
    timeline = []
    for record, note in zip(s["failures"], notes):
        require(isinstance(note, dict), "Bilan mal formé")
        timeline.append(
            dict(
                record=record,
                **{
                    k: text(note, k)
                    for k in (
                        "observation",
                        "hypothesis",
                        "basis",
                        "action",
                        "expected",
                        "actual",
                        "gap",
                        "impact",
                        "feedback",
                    )
                },
            )
        )
    return dict(
        initial=text(a, "initial"),
        goal=s["goal"],
        constraints=s["constraints"],
        criterion=s["criterion"],
        recurrence=text(a, "recurrence"),
        timeline=timeline,
    )
