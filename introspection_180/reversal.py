from .axioms import rebuild
from .causal_graph import graph
from .replanning import replan
from .root_concept import pair
from .situation import reconstruct


def reverse(s, a):
    return dict(
        situation=reconstruct(s, a),
        diagnostic=graph(a),
        **pair(a),
        axioms=rebuild(a),
        **replan(s, a),
    )
