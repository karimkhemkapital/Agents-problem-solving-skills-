from .memory import clean, norm
from .situation import require, text


def replan(s, a):
    seq = a.get("plan")
    require(
        isinstance(seq, list)
        and len(seq) >= 2
        and all(isinstance(x, str) and len(x.strip()) >= 3 for x in seq),
        "Plan en au moins deux étapes",
    )
    strategy = text(a, "strategy", 8)
    require(
        norm(strategy) not in [norm(f["strategy"]) for f in s["failures"]],
        "Stratégie déjà en échec",
    )
    return dict(
        strategy=strategy,
        plan=[clean(x) for x in seq],
        stop=text(a, "stop"),
        test=text(a, "test"),
        preserve=text(a, "preserve"),
    )
