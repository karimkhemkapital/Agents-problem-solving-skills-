from .situation import require, text

AXES = (
    "perception",
    "hypothese",
    "recherche",
    "communication",
    "decision",
    "execution",
    "validation",
)


def rebuild(a):
    axes = a.get("axioms")
    require(isinstance(axes, dict), "Sept axiomes requis")
    return {k: text(axes, k, 5, 220) for k in AXES}
