from .memory import norm
from .situation import require, text


def pair(a):
    r = text(a, "root", 2, 48)
    opp = text(a, "opposite", 2, 48)
    require(
        r.isalpha() and opp.isalpha() and norm(r) != norm(opp),
        "Un seul mot racine et un seul mot contraire distinct",
    )
    return dict(root=r, opposite=opp, justification=text(a, "opposition", 12))
