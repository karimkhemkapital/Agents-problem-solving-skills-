from .situation import require, text

CATEGORIES = (
    "perception",
    "interpretation",
    "logique",
    "communication",
    "strategie",
    "execution",
    "validation",
)


def graph(a):
    items = a.get("problems")
    require(
        isinstance(items, list) and 2 <= len(items) <= 32,
        "Entre 2 et 32 problèmes documentés par diagnostic",
    )
    problems = []
    for item in items:
        require(
            isinstance(item, dict)
            and item.get("category") in CATEGORIES
            and item.get("attempt") in (1, 2),
            "Catégorie ou numéro de tentative invalide",
        )
        problems.append(
            dict(
                attempt=item["attempt"],
                category=item["category"],
                **{
                    k: text(item, k)
                    for k in ("problem", "cause", "effect", "evidence", "root_link")
                },
            )
        )
    require({p["attempt"] for p in problems} == {1, 2}, "Confronter les deux échecs")
    n = len(items)
    matrix = [[0] * n for _ in items]
    edges = []
    for e in a.get("links", []):
        i, j, sign = e["from"], e["to"], e["sign"]
        require(
            all(type(x) == int for x in (i, j, sign))
            and 1 <= i <= n
            and 1 <= j <= n
            and sign in (-1, 1),
            "Relation invalide",
        )
        require(matrix[i - 1][j - 1] == 0, "Relation répétée")
        matrix[i - 1][j - 1] = sign
        edges.append(dict(origin=i, target=j, sign=sign, evidence=text(e, "evidence")))
    return dict(
        problems=problems,
        links=edges,
        matrix=matrix,
        reviewed_categories=list(CATEGORIES),
        confrontation=text(a, "confrontation", 12),
    )
