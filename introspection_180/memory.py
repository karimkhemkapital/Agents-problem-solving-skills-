import hashlib
import json
import re
import sqlite3
import time
import unicodedata
from contextlib import contextmanager
from pathlib import Path

from .evidence import trusted


def key(x):
    return hashlib.sha256(str(x).encode()).hexdigest()[:24]


def dump(x):
    return json.dumps(x, ensure_ascii=False, separators=(",", ":"), sort_keys=True, default=str)


def norm(x):
    return " ".join(re.findall(r"\w+", unicodedata.normalize("NFKC", str(x)).casefold()))


def words(x):
    return set(norm(x).split()) - set(
        [
            "avec",
            "pour",
            "dans",
            "cette",
            "faire",
            "tu",
            "les",
            "des",
            "une",
            "sur",
            "que",
            "est",
            "un",
            "du",
            "la",
            "the",
            "and",
            "de",
            "mon",
            "qui",
            "je",
            "il",
            "ce",
            "ton",
            "le",
            "au",
        ]
    )


def clean(x, n=360):
    s = " ".join(str(x or "").split())
    s = re.sub(
        r"(?i)\b(?:password|mot de passe|passwd|authorization|bearer|api[_-]?key|secret|token|cookie|clé)\b.*",
        "[masqué]",
        s,
    )
    s = re.sub(
        r"(?i)(?:sk-|ghp_|hf_|github_pat_|AIza|AKIA|https?://)\S+|[\w.+-]+@[\w.-]+\.\w+|[\w+/=-]{36,}",
        "[masqué]",
        s,
    )
    return s[:n]


def now():
    return time.time()


class Store:
    def __init__(self, root):
        self.path = Path(root) / "memory.sqlite"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.tx() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS sessions(sid TEXT PRIMARY KEY, state TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS suspended(sid TEXT,owner TEXT,goal TEXT,state TEXT,PRIMARY KEY(sid,owner,goal));
            CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY,at REAL,sid TEXT,case_id TEXT,kind TEXT,data TEXT);
            CREATE INDEX IF NOT EXISTS history ON events(sid,case_id,id);
            CREATE TABLE IF NOT EXISTS lessons(id INTEGER PRIMARY KEY, owner TEXT,case_id TEXT,at REAL,
                tags TEXT, rule TEXT, proof TEXT, status TEXT, recurrences INTEGER DEFAULT 0);
            CREATE INDEX IF NOT EXISTS lessons_owner ON lessons(owner,status);
            CREATE TABLE IF NOT EXISTS calls(sid TEXT,token TEXT,case_id TEXT,ts REAL,kind TEXT,data TEXT,
                PRIMARY KEY(sid,token));
            CREATE INDEX IF NOT EXISTS calls_active ON calls(sid,case_id,kind);
            """)

    @contextmanager
    def tx(self):
        c = sqlite3.connect(self.path, timeout=1.5, isolation_level=None)
        c.row_factory = sqlite3.Row
        try:
            c.execute("BEGIN IMMEDIATE")
            yield c
            if c.in_transaction:
                c.commit()
        except BaseException:
            if c.in_transaction:
                c.rollback()
            raise
        finally:
            c.close()

    def recall(self, c, s):
        terms = words(s["goal"])
        rows = c.execute(
            "SELECT id,tags,rule,recurrences,proof,case_id FROM lessons WHERE owner=? AND status='valid' ORDER BY id DESC",
            (s["owner"],),
        )
        ranked = []
        for r in rows:
            if r["recurrences"] or not trusted(
                c, r["case_id"], json.loads(r["proof"]), json.loads(r["rule"])
            ):
                continue
            tags = set(json.loads(r["tags"]))
            overlap = terms & tags
            if overlap and (
                len(overlap) >= 2
                or terms == tags
                or any(len(w) >= 8 or re.fullmatch(r"nb\d+", w) for w in overlap)
            ):
                ranked.append((len(overlap), r["id"], r))
        return [
            dict(id=r["id"], rule=json.loads(r["rule"]), recurrences=r["recurrences"])
            for _, _, r in sorted(ranked, reverse=True)[:3]
        ]


def log(c, s, kind, data):
    return c.execute(
        "INSERT INTO events(at,sid,case_id,kind,data) VALUES(?,?,?,?,?)",
        (now(), s["sid"], s["case"], kind, dump(data)),
    ).lastrowid


def save(c, s):
    c.execute("INSERT OR REPLACE INTO sessions VALUES(?,?)", (s["sid"], dump(s)))
