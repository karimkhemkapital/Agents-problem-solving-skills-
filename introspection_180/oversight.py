"""One in-memory task contract per session/turn. No tool execution, filesystem or network access."""

import ast
import csv
import hashlib
import io
import json
import operator
import re
import threading
import unicodedata
from collections import OrderedDict
from fractions import Fraction
from pathlib import PurePosixPath
from urllib.parse import urlsplit

LOCK = threading.RLock()
TASKS = OrderedDict()


def sha(x):
    return hashlib.sha256(str(x).encode()).hexdigest()


def sid(k):
    return sha(k.get("session_id") or k.get("conversation_id") or k.get("task_id") or "unscoped")[
        :24
    ]


def norm(x):
    return " ".join(
        "".join(
            c
            for c in unicodedata.normalize("NFKD", str(x).casefold())
            if not unicodedata.combining(c)
        ).split()
    )


def bind(k, p):
    with LOCK:
        identity = (sid(k), str(k.get("turn_id") or ""))
        TASKS[identity] = p
        TASKS.move_to_end(identity)
        while len(TASKS) > 128:
            TASKS.popitem(last=False)


def current(key, turn):
    return TASKS.get((key, str(turn or "")))


def lookup(k):
    if k.get("turn_id"):
        return current(sid(k), k["turn_id"])
    active = [p for (s, t), p in TASKS.items() if s == sid(k) and not p.get("closed")]
    return active[0] if len(active) == 1 else None


def artifact(x):
    return norm(x).replace("\\", "/").rsplit("/", 1)[-1]


def stem(x):
    return PurePosixPath(artifact(x)).stem


ALIASES = {
    "notebook": "nb",
    "jupyter": "nb",
    "ipynb": "nb",
    "xgboost": "xgb",
    "matrice": "matrix",
    "graphe": "graph",
    "topologie": "topology",
    "geometrie": "geometry",
    "simulation": "montecarlo",
    "moyenne": "mean",
    "probabilite": "probability",
    "colonnes": "columns",
    "colonne": "column",
    "transition": "transitions",
    "temporel": "temporal",
    "regime": "regimes",
    "fuite": "leak",
    "calcul": "compute",
    "somme": "sum",
}
STOP = set(
    [
        "les",
        "des",
        "dans",
        "une",
        "ces",
        "pour",
        "sur",
        "avec",
        "sans",
        "par",
        "aux",
        "entre",
        "sous",
        "pas",
        "mon",
        "moi",
        "nous",
        "tout",
        "tous",
        "cette",
        "puis",
        "faire",
        "faut",
        "donne",
        "code",
        "test",
        "tests",
        "python",
        "fonction",
        "verifie",
        "verifier",
        "analyse",
        "analyser",
        "corrige",
        "corriger",
        "controle",
        "controlez",
        "patch",
        "optimise",
        "modifier",
        "modifie",
        "ajoute",
        "implementer",
        "implemente",
        "algorithme",
        "methode",
        "scientifique",
        "recherche",
        "article",
        "papier",
        "articles",
        "etude",
        "resultats",
        "solution",
        "lecture",
        "seule",
        "ligne",
        "hors",
        "local",
        "documentation",
        "officielle",
        "developpe",
        "projet",
        "fichier",
        "donnees",
        "valeur",
        "fichier",
        "probleme",
        "output",
        "input",
        "true",
        "false",
        "and",
        "the",
        "for",
        "this",
        "from",
    ]
)


def tokens(q):
    text = re.sub(r"\bmonte[\s_-]*carlo\b|\bmc\b", "montecarlo", norm(q))
    return {
        ALIASES.get(w, w)
        for w in re.findall(r"[a-z][a-z0-9]+", text)
        if w not in STOP and (len(w) > 2 or w in ("nb", "h0"))
    }


def start(p, q, calc):
    files = set(re.findall(r"(?<![\w.-])[\w.-]+\.(?:py|ipynb|csv|parquet|json)\b", q))
    targets = {stem(x) for x in files if x.endswith((".py", ".ipynb"))}
    topics = tokens(q)
    groups = set(re.findall(r"\bnb[0-9]+\b", q)) | targets
    formula = re.search(
        r"\b([a-z]\w*)\s*=\s*([a-z0-9_*/+\-(). ]+?)(?=\s+(?:avec|par|dans|sur|pour|selon|cle|hors|sans|en|et|puis|offline)\b|[,;?]|\Z)",
        q,
    )
    key = re.search(r"\b(?:cle|key)\s*[:=]?\s*([a-z]\w*)", q)
    is_csv = bool(re.search(r"\bcsv\b|\.csv\b", q))
    want_compare = is_csv and bool(re.search("compar|rapproch|reconcili|crois", q))
    want_formula = is_csv and bool(formula or re.search("recalcul|formule|equation", q))
    want_time = is_csv and bool(re.search("current_h0|forecast_h", q))
    matrix = re.search(r"\b(?:determinant|det)\s*(?:(?:de|of)\s*)?(\[\[.*?\]\])", q)
    required = set(p["need"])
    if p["work"]:
        required.update(["inspection", "tests"])
    if p["work"] and any(x.endswith(".py") for x in files):
        required.add("assertions")
    if re.search(
        r"(?:do not (?:run|execute)|no execution|without (?:running|executing)|sans (?:lancer|executer)|ne (?:lance|execute) pas|aucune execution|no execution)",
        q,
    ):
        p["noexec"] = True
    else:
        p["noexec"] = False
    if p["noexec"] and p["work"]:
        required.add("exécution non autorisée")
    if p["work"] and re.search(
        r"\b(?:fix|edit|implement|update|repair|corrige|patche?|modifie|repare|optimise|implemente|refactorise)\b",
        q,
    ):
        required.add("modification")
    if want_compare:
        required.add("jointure")
    if want_formula:
        required.add("formule")
    if want_time:
        required.add("horizons")
    if calc or matrix:
        required.add("calcul")
    if re.search(r"optimis|acceler|performance|latence|goulot", q) and p["work"]:
        required.add("performance")
    if re.search(r"\b(?:nb[0-9]+|notebook|ipynb)\b", q) and re.search(
        "entier|exhaustif|chaque cellule|ligne par ligne|entire|every cell|line by line", q
    ):
        required.add("couverture")
    if p["ro"] and re.search(r"\b(?:patche?|corrige|modifie|implemente|repare)\b", q):
        required.add("conflit lecture seule")
    if p["offline"] and re.search("arxiv|scientifi|recherch.*article|publication", q):
        required.add("sources externes non vérifiées hors ligne")
    if "science" in required:
        required.update(["comparaison", "contre-recherche"])
    if "science" in required and p["work"]:
        required.add("reproduction")
    p.update(
        required=required,
        objective=sha(q),
        languages={"python"} if "python" in q else set(),
        topics=topics,
        targets=groups,
        files=files,
        checks={},
        reads={},
        sources={},
        papers={},
        study=None,
        failures=set(),
        pending={},
        alarm=False,
        seq=0,
        measure=None,
        observations={},
        tables={},
        closed=False,
        formula=formula.groups() if formula else None,
        column=key[1] if key else None,
        modified=set(),
        test_sources={},
        inspected_paths=set(),
        conflict=False,
    )
    if calc:
        p["checks"]["calcul"] = calc["value"]
    if matrix:
        try:
            p["checks"]["calcul"] = determinant(matrix[1])
        except (TypeError, ValueError, OverflowError, RecursionError, ZeroDivisionError):
            p["failures"].add("matrice invalide")
    return p


def determinant(text):
    if len(text) > 4000 or re.search(r"[eE][+-]?\d{3,}", text):
        raise ValueError
    a = json.loads(text, parse_float=number, parse_int=number)
    if (
        not isinstance(a, list)
        or not 1 <= len(a) <= 12
        or any(
            not isinstance(row, list) or len(row) != len(a) or any(type(x) != Fraction for x in row)
            for row in a
        )
    ):
        raise ValueError
    value = Fraction(1)
    for k in range(len(a)):
        j = next((j for j in range(k, len(a)) if a[j][k]), None)
        if j is None:
            return "0"
        if j != k:
            a[j], a[k] = a[k], a[j]
            value = -value
        value *= a[k][k]
        for j in range(k + 1, len(a)):
            factor = a[j][k] / a[k][k]
            a[j] = [v - factor * w for v, w in zip(a[j], a[k])]
    return str(value)


def number(s):
    s = str(s).strip()
    if not re.fullmatch(r"[+-]?(?:\d{1,30}(?:\.\d{0,30})?|\.\d{1,30})(?:[eE][+-]?\d{1,2})?", s):
        raise ValueError
    return Fraction(s)


def formula_ok(rows, formula):
    target, expr = formula
    if len(expr) > 160:
        return False
    tree = ast.parse(expr, mode="eval").body
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    if target in names or not names or len(list(ast.walk(tree))) > 48:
        return False
    ops = {
        ast.Add: operator.add,
        ast.Sub: operator.sub,
        ast.Mult: operator.mul,
        ast.Div: operator.truediv,
    }

    def solve(n, row):
        if type(n) == ast.Name:
            return number(row[n.id])
        if type(n) == ast.Constant and type(n.value) in (int, float):
            return number(ast.get_source_segment(expr, n))
        if type(n) == ast.UnaryOp and type(n.op) == ast.USub:
            return -solve(n.operand, row)
        if type(n) == ast.BinOp and type(n.op) in ops:
            return ops[type(n.op)](solve(n.left, row), solve(n.right, row))
        raise ValueError

    return all(number(row[target]) == solve(tree, row) for row in rows)


def tabulate(body):
    reader = csv.reader(
        io.StringIO(body), delimiter=";" if ";" in body.splitlines()[0] else ",", strict=True
    )
    fields = [norm(k).lstrip("\ufeff") for k in next(reader)]
    if len(fields) != len(set(fields)) or "" in fields or len(fields) > 128:
        raise ValueError
    rows = []
    for vals in reader:
        if len(vals) != len(fields) or len(rows) >= 10000:
            raise ValueError
        rows.append(dict(zip(fields, vals)))
    if not rows:
        raise ValueError
    return rows


def keyed(rows, col):
    result = {}
    for row in rows:
        k = row[col].strip()
        if not k or k in result:
            raise ValueError
        result[k] = row
    return result


def table_checks(p):
    allrows = list(p["tables"].values())
    wanted = {f for f in p["files"] if f.endswith(".csv")}
    if not allrows or not wanted <= p["tables"].keys():
        return
    for label in p["required"] & {"jointure", "formule", "horizons"}:
        ok = False
        try:
            if label == "jointure":
                tables = [keyed(rows, p["column"]) for rows in allrows]
                ok = len(tables) >= 2 and all(t == tables[0] for t in tables[1:])
            if label == "formule":
                ok = p["formula"] and all(formula_ok(rows, p["formula"]) for rows in allrows)
            if label == "horizons":
                ok = all(
                    row.get("current_h0", "").strip()
                    and all(row.get("forecast_h" + str(j), "").strip() for j in range(1, 6))
                    and not any(re.match(r"current_.*h[1-9]\d*$", c) for c in row)
                    and row.get("date")
                    and row.get("date") == row.get("origin_date")
                    for rows in allrows
                    for row in rows
                )
        except (ValueError, KeyError, ZeroDivisionError, TypeError, SyntaxError, OverflowError):
            pass
        if ok:
            p["checks"][label] = sha(sorted(p["reads"].items()))
            p["failures"].discard(label)
        else:
            p["failures"].add(label)
            p["checks"].pop(label, None)


def body_of(k, r):
    args = k.get("args") or {}
    if args.get("offset", 1) not in (1, 0, None) or args.get("tail") or r.get("next_offset"):
        return ""
    text = r.get("text") or r.get("content")
    if not isinstance(text, str) or not text or len(text) > 1500000:
        return ""
    if "text" not in r:
        text = re.sub(r"(?m)^\s*\d+\s*[│|→]\s?", "", text)
    if r.get("total_lines") is None or len(text.splitlines()) != r["total_lines"]:
        return ""
    return text


def assertions(body):
    # Static corroboration only. Never import the code under review.
    tree = ast.parse(body)
    imports = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for x in node.names:
                imports[x.asname or x.name.split(".")[0]] = x.name.split(".")[-1].lower()
        if isinstance(node, ast.ImportFrom):
            for x in node.names:
                imports[x.asname or x.name] = (node.module or x.name).split(".")[-1].lower()
    found = {}

    def module(call):
        name = call.func
        while isinstance(name, ast.Attribute):
            name = name.value
        return imports.get(getattr(name, "id", None))

    def calls(expr):
        return {module(x) for x in ast.walk(expr) if isinstance(x, ast.Call)} - {None}

    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) or not fn.name.startswith(
            "test_"
        ):
            continue
        variables = {}
        tested = set()
        for node in fn.body:
            if isinstance(node, ast.Assign):
                for dest in node.targets:
                    if isinstance(dest, ast.Name):
                        variables[dest.id] = calls(node.value)
            expr = None
            if isinstance(node, ast.Assert):
                expr = node.test
            if (
                isinstance(node, ast.Expr)
                and isinstance(node.value, ast.Call)
                and getattr(node.value.func, "attr", "").startswith("assert")
            ):
                expr = node.value
            if expr is not None:
                tested.update(calls(expr))
                for ref in ast.walk(expr):
                    if isinstance(ref, ast.Name):
                        tested.update(variables.get(ref.id, set()))
        if tested:
            found[fn.name] = tested
    return found


def corroborated(p, measure):
    for name in p["files"] | p["modified"]:
        if not name.endswith(".py") or name.startswith("test_"):
            continue
        tests = set()
        for n in measure["nodes"]:
            file, *_, fn = n.split("::")
            if stem(name) in p["test_sources"].get(artifact(file), {}).get(fn, set()):
                tests.add(fn)
        if len(tests) < 2:
            return False
    return True


def read_artifact(p, k, r):
    name = artifact((k.get("args") or {}).get("path", ""))
    if not name:
        return
    if (
        p["files"]
        and name not in p["files"]
        and not name.startswith(("test_", "bench", "performance"))
    ):
        return
    p["inspected_paths"].add(name)
    body = body_of(k, r)
    if not body:
        if name in p["reads"]:
            p["reads"].pop(name, None)
            p["tables"].pop(name, None)
            p["test_sources"].pop(name, None)
            p["failures"].add("lecture incomplète " + name)
            clear_tests(p)
        return
    p["failures"].discard("lecture incomplète " + name)
    if name.startswith("test_") and name.endswith(".py") and len(p["test_sources"]) < 24:
        try:
            p["test_sources"][name] = assertions(body)
        except (ValueError, SyntaxError, RecursionError):
            p["test_sources"].pop(name, None)
    if name not in p["reads"] and len(p["reads"]) >= 20:
        return
    if name in p["reads"] and p["reads"][name] != sha(body):
        clear_tests(p)
    p["reads"][name] = sha(body)
    if (
        name.endswith(".csv")
        and "performance" in p["required"]
        and ("bench" in name or "performance" in name)
    ):
        try:
            rows = tabulate(body)
            if len(rows) < 3 or any(
                not row["case"].strip()
                or number(row["before_ms"]) <= 0
                or number(row["after_ms"]) <= 0
                or row["before_value"] != row["after_value"]
                for row in rows
            ):
                raise ValueError
            from statistics import median

            groups = {
                key: [row for row in rows if row["case"] == key]
                for key in {row["case"] for row in rows}
            }
            if any(
                len(group) < 3
                or median(number(row["after_ms"]) for row in group)
                >= median(number(row["before_ms"]) for row in group)
                for group in groups.values()
            ):
                raise ValueError
            p["checks"]["performance"] = sha(body)
            p["failures"].discard("performance")
        except (ValueError, KeyError, csv.Error, StopIteration, IndexError):
            p["checks"].pop("performance", None)
            p["failures"].add("performance")
        return
    if name.endswith(".csv") and p["required"] & {"formule", "jointure", "horizons"}:
        if len(p["tables"]) >= 4 and name not in p["tables"]:
            return
        try:
            p["tables"][name] = tabulate(body)
            p["failures"].discard(name)
        except (ValueError, IndexError, csv.Error, StopIteration):
            p["failures"].add(name)
            p["tables"].pop(name, None)
        table_checks(p)
    if name.endswith(".ipynb") and "couverture" in p["required"]:
        try:
            cells = json.loads(body)["cells"]
            if (
                not isinstance(cells, list)
                or not cells
                or any(
                    not isinstance(c, dict) or not isinstance(c.get("source"), (list, str))
                    for c in cells
                )
            ):
                raise ValueError
            p["observations"][name] = len(cells)
            if {f for f in p["files"] if f.endswith(".ipynb")} <= p["observations"].keys():
                p["checks"]["couverture"] = sum(p["observations"].values())
            p["failures"].discard(name)
        except (ValueError, KeyError, TypeError):
            p["failures"].add(name)


PRIMARY = {
    "arxiv.org",
    "www.arxiv.org",
    "doi.org",
    "openreview.net",
    "proceedings.mlr.press",
    "www.nature.com",
}
DOCS = {
    "docs.python.org",
    "numpy.org",
    "pandas.pydata.org",
    "docs.scipy.org",
    "scikit-learn.org",
    "pytorch.org",
    "docs.pytorch.org",
    "docs.nvidia.com",
    "docs.cupy.dev",
    "xgboost.readthedocs.io",
    "networkx.org",
    "docs.sympy.org",
    "jupyter.org",
    "www.statsmodels.org",
    "duckdb.org",
    "docs.pytest.org",
    "hermes-agent.nousresearch.com",
}


def source(p, url, body):
    if (
        not isinstance(url, str)
        or not isinstance(body, str)
        or len(body.strip()) < 160
        or len(body) > 300000
    ):
        return
    try:
        u = urlsplit(url)
        host = u.hostname or ""
    except ValueError:
        return
    if (
        u.scheme != "https"
        or u.username
        or u.password
        or u.fragment
        or re.search(
            r"(?i)access denied|captcha|page not found|403 forbidden|retracted article|withdrawn by",
            body[:600],
        )
    ):
        return
    text = norm(body)
    overlap = tokens(text) & p["topics"]
    if len(set(text.split())) < 18:
        return
    if (
        not overlap
        and host == "docs.python.org"
        and "python" in p["languages"]
        and "python" in text
    ):
        overlap = {"python"}
    if not overlap:
        return
    scientific = host in PRIMARY
    if scientific:
        if host.endswith("arxiv.org"):
            m = re.fullmatch(r"/(?:abs|pdf|html)/(\d{4}\.\d{4,5})(?:v\d+)?(?:\.pdf)?", u.path)
            if not m:
                return
            ident = "arxiv:" + m[1]
        elif host == "openreview.net":
            if not re.fullmatch(r"id=[\w-]+", u.query):
                return
            ident = host + u.query
        else:
            if not u.path.strip("/"):
                return
            ident = host + u.path.lower()
        if not re.search(
            r"\b(?:results?|method|methods|theorem|equation|experiment|algorithm|resultats|methode|theoreme)s?\b",
            text,
        ):
            return
        if not re.search(
            r"\b(?:assum\w*|condition\w*|limitation\w*|hypothes\w*|under|provided|si|suppos\w*)\b",
            text,
        ):
            return
        if not re.search(r"\b(?:19|20)\d\d\b", text) and not host.endswith("arxiv.org"):
            return
        topic = "science"
    else:
        if host in DOCS:
            if not u.path.strip("/") or not re.search(
                r"\b(?:v?\d+\.\d+|version\s+\d+)", text + " " + u.path
            ):
                return
        elif host in ("github.com", "raw.githubusercontent.com", "gitlab.com"):
            if not re.search(
                r"^/[\w.-]+/[\w.-]+/(?:blob/|commit/|tree/)?[a-fA-F0-9]{7,40}(?:/|$)", u.path
            ):
                return
        else:
            return
        ident = host + u.path
        topic = "tech"
    if (
        len(p["sources"]) >= 10
        or ident in p["sources"]
        or any(x["hash"] == sha(text) for x in p["sources"].values())
    ):
        return
    if scientific:
        shingle = set(re.findall(r"\b\w{4,}\b", text))
        if any(
            len(shingle & x["words"]) >= 0.88 * len(shingle | x["words"])
            for x in p["papers"].values()
        ):
            return
    ref = sha(ident)[:10]
    p["sources"][ident] = dict(kind=topic, id=ref, hash=sha(text), url_hash=sha(url))
    if scientific:
        p["papers"][ref] = dict(words=shingle, text=text, overlap=overlap)
        if (
            len(p["papers"]) >= 2
            and not p["conflict"]
            and p["study"]
            and p["checks"].get("contre-recherche")
        ):
            p["checks"]["science"] = True
    else:
        p["checks"][topic] = True
    return topic


def research(p, k, r):
    n = k.get("tool_name")
    args = k.get("args") or {}
    found = set()
    if p["offline"]:
        return found
    if n == "web_search":
        query = norm(args.get("query", ""))
        rows = (
            (r.get("data") or {}).get("web", [])
            if isinstance(r.get("data"), dict)
            else r.get("results", [])
        )
        if (
            re.search(
                r"limitation|fail|errat|bias|critique|replicat|retract|contre.exemple|biais|refut",
                query,
            )
            and tokens(query) & p["topics"]
            and isinstance(rows, list)
            and any(
                isinstance(x, dict) and str(x.get("url", "")).startswith("https://") for x in rows
            )
        ):
            p["checks"]["contre-recherche"] = sha(query)
    if n == "web_extract":
        urls = args.get("urls") or [args.get("url")]
        if not isinstance(urls, list):
            return found
        for row in (r.get("results") or [])[:5]:
            if (
                not isinstance(row, dict)
                or row.get("error")
                or row.get("success") is False
                or row.get("blocked_by_policy")
                or row.get("url") not in urls
            ):
                continue
            topic = source(
                p, row["url"], row.get("content") or row.get("text") or row.get("markdown")
            )
            if topic:
                found.add(topic)
    if p["study"] and not p["conflict"] and "contre-recherche" in p["checks"]:
        p["checks"]["science"] = True
    p["need"].difference_update(p["checks"])
    return found


def study(p, data):
    if "science" not in p["required"]:
        raise ValueError("Recherche scientifique non demandée ou hors ligne")
    records = data.get("papers")
    if not isinstance(records, list) or len(records) != 2:
        raise ValueError("Deux sources distinctes requises")
    ids = set()
    evidence = []
    for row in records:
        if not isinstance(row, dict):
            raise ValueError("Fiche invalide")
        ident = row.get("id")
        paper = p["papers"].get(ident)
        if not paper or ident in ids:
            raise ValueError("Identifiant de source inconnu ou répété")
        ids.add(ident)
        for field, pattern in [
            ("condition", r"assum|condition|limitation|hypothes|under |provided|si |suppos"),
            (
                "result",
                r"result|theorem|improv|error|estimat|method|algorithm|=|converg|biais|variance",
            ),
        ]:
            part = norm(row.get(field, ""))
            if (
                not 18 <= len(part) <= 240
                or part not in paper["text"]
                or not re.search(pattern, part)
                or sha(part) in evidence
            ):
                raise ValueError("Extrait exact et distinct requis pour " + field)
            evidence.append(sha(part))
        if re.search(r"\b(?:equation|formule|formula)\b", " ".join(p["topics"])):
            eq = norm(row.get("equation", ""))
            if not 5 <= len(eq) <= 240 or "=" not in eq or eq not in paper["text"]:
                raise ValueError("Équation originale manquante")
            evidence.append(sha(eq))
    left, right = (p["papers"][x] for x in ids)
    if not left["overlap"] & right["overlap"]:
        raise ValueError("Absence de sujet commun")
    contrast = norm(data.get("comparison", ""))
    if (
        len(contrast) < 40
        or len(contrast) > 900
        or not tokens(contrast) & (left["words"] - right["words"])
        or not tokens(contrast) & (right["words"] - left["words"])
    ):
        raise ValueError("Comparer deux différences documentées")
    if data.get("decision") not in ("compatible", "incompatible", "incertain", "uncertain"):
        raise ValueError("Décision absente")
    comparison = sha((evidence, contrast))
    if p["conflict"] and data["decision"] == "compatible" and p["study"] == comparison:
        raise ValueError("Nouvelle confrontation documentée nécessaire après désaccord")
    p["study"] = comparison
    p["conflict"] = data["decision"] != "compatible"
    p["checks"]["comparaison"] = p["study"]
    if p["conflict"]:
        p["checks"].pop("science", None)
        p["need"].add("science")
    elif "contre-recherche" in p["checks"]:
        p["checks"]["science"] = True
        p["need"].discard("science")
    return report(p)


def clear_tests(p):
    p["measure"] = None
    p["verified"] = False
    for key in ("tests", "reproduction", "assertions"):
        p["checks"].pop(key, None)


def paths(k):
    args = k.get("args") or {}
    files = [
        args.get(key)
        for key in ("path", "file_path", "target", "file", "destination")
        if args.get(key)
    ]
    for key in ("input", "patch", "diff", "command", "code"):
        files += re.findall(
            r"[\w.-]+\.(?:py|ipynb|csv|parquet|json)\b", str(args.get(key, "")), re.IGNORECASE
        )
    return {artifact(item) for item in files}


def related(p, measure):
    labels = [norm(n) for n in measure["nodes"]]
    required = p["targets"] | {
        stem(x)
        for x in p["modified"]
        if x.endswith((".py", ".ipynb")) and not x.startswith("test_")
    }

    def matches(n, t):
        return bool(re.search(r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])", n))

    if required:
        return all(
            len({n.rsplit("::", 1)[-1] for n in labels if matches(n, t)}) >= 2 for t in required
        )
    return len({n.rsplit("::", 1)[-1] for n in labels if tokens(n) & p["topics"]}) >= 2


def observe(p, k, r, mode, measure):
    n = k.get("tool_name")
    if n == "introspection_180":
        return
    p["pending"].pop(k.get("tool_call_id"), None)
    if k.get("status") in ("skipped", "denied", "blocked", "cancelled", "canceled"):
        return
    if mode == "other":
        clear_tests(p)
        p["failures"].add("effet inconnu")
    if mode in ("edit", "test"):
        p["seq"] += 1
        clear_tests(p)
        if mode == "edit":
            p["tables"].clear()
            p["checks"].pop("performance", None)
            for name in paths(k):
                p["test_sources"].pop(name, None)
                p["reads"].pop(name, None)
            if n in ("terminal", "execute_code"):
                p["test_sources"].clear()
            for label in ("jointure", "formule", "horizons", "couverture"):
                p["checks"].pop(label, None)
            p["observations"].clear()
            p["failures"].add("écriture non confirmée")
        if mode == "test":
            p["failures"].add("tests non pertinents ou échoués")
    if not r or str(r.get("exit_code", 0)) != "0":
        return
    if mode == "edit":
        if n in ("write_file", "patch", "apply_patch", "edit", "edit_file") and not (
            r.get("success") is True
            or r.get("ok") is True
            or r.get("diff")
            or r.get("bytes_written")
            or r.get("bytes")
            or r.get("changes")
        ):
            return
        p["modified"].update(paths(k))
        if any(x.endswith(".py") and not x.startswith("test_") for x in p["modified"]):
            p["required"].add("assertions")
        p["failures"].discard("écriture non confirmée")
        p["checks"]["modification"] = sha(sorted(p["modified"]))
        p["required"].update(["tests", "inspection"])
        p["changed"] = True
    if n == "read_file" and (r.get("content") or r.get("text")):
        read_artifact(p, k, r)
        if p["inspected_paths"]:
            p["inspected"] = True
    if (
        n in ("list_files", "search_files", "terminal")
        and mode == "read"
        and any(r.get(x) for x in ("results", "files", "entries", "matches", "output"))
    ):
        if not p["targets"] or any(x in norm(str(r)) for x in p["targets"]):
            p["inspected"] = True
    if p["inspected"]:
        p["checks"]["inspection"] = True
    if (
        mode == "test"
        and measure
        and related(p, measure)
        and not any(v == "edit" for v in p["pending"].values())
    ):
        p["failures"].discard("tests non pertinents ou échoués")
        p["measure"] = measure["output"]
        p["checks"]["tests"] = measure["suite"]
        p["verified"] = True
        if "assertions" in p["required"] and corroborated(p, measure):
            p["checks"]["assertions"] = sha(sorted(p["reads"].items()))
        if any(
            re.search("replic|reprod|reference|oracle|baseline", x, re.IGNORECASE)
            for x in measure["nodes"]
        ):
            p["checks"]["reproduction"] = measure["suite"]
    return research(p, k, r)


def missing(p):
    out = (p["required"] - p["checks"].keys()) | p["failures"] | p["need"]
    if p["pending"]:
        out.add("actions en cours")
    if p["alarm"]:
        out.add("alarme 180°")
    if p["conflict"]:
        out.add("publications incompatibles ou incertaines")
    return sorted(out)


def report(p):
    return dict(
        contrat=p["objective"][:12],
        obligatoires=sorted(p["required"]),
        observes=sorted(p["checks"]),
        manquants=missing(p),
        articles=list(p["papers"]),
        cibles=sorted(p["targets"])[:12],
        calcul=p["checks"].get("calcul"),
        revision=p["seq"],
    )


def seal(p, output):
    if not p or p["ro"] or missing(p) or not output or p["measure"] != output:
        return
    fields = dict(
        task=p["objective"],
        revision=p["seq"],
        criteria=sorted(p["required"]),
        checks=dict(p["checks"]),
        result=output,
        artifacts=sha(sorted(p["reads"].items())),
        sources=sorted(x["hash"] for x in p["sources"].values()),
    )
    return dict(fields, binding=sha(json.dumps(fields, sort_keys=True)))


def certified(receipt, output):
    if not isinstance(receipt, dict):
        return False
    fields = {k: v for k, v in receipt.items() if k != "binding"}
    return bool(
        output
        and fields.get("result") == output
        and fields.get("checks")
        and set(fields.get("criteria", [])) <= fields["checks"].keys()
        and receipt.get("binding") == sha(json.dumps(fields, sort_keys=True))
    )
