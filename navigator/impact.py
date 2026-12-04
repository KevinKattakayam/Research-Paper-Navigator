"""Scoped, bounded provenance traversal over the versioned SQLite registry."""

import json
import sqlite3
from contextlib import contextmanager
from time import monotonic
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, model_validator

from navigator.impact_schema import ARTIFACTS
from navigator.store import fingerprint

KINDS = (*tuple(artifact.kind for artifact in ARTIFACTS),
         "literature_review", "literature_protocol", "literature_screening", "literature_extraction", "literature_synthesis",
         "workflow", "report")
NODE_BUDGET = 80
EDGE_BUDGET = 240
STATE_BUDGET = 128
QUERY_SECONDS = 3
PaperID = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]


class Scope(BaseModel):
    paper_ids: list[PaperID] = Field(min_length=1, max_length=20)


class Query(Scope):
    node_id: int | None = Field(default=None, ge=1, le=2**63 - 1)
    kind: str | None = Field(default=None, max_length=30)
    native_id: str | None = Field(default=None, max_length=112)
    direction: Literal["upstream", "downstream"] = "downstream"
    depth: int = Field(default=4, ge=1, le=8)
    limit: int = Field(default=40, ge=1, le=NODE_BUDGET)

    @model_validator(mode="after")
    def reference(self):
        if self.node_id is None and (self.kind not in KINDS or not self.native_id):
            raise ValueError("Specify a node or an artifact kind and identifier.")
        if self.node_id is not None and (self.kind or self.native_id):
            raise ValueError("Choose only one root reference.")
        return self


class Review(Scope):
    node_id: int = Field(ge=1, le=2**63 - 1)
    event_id: int = Field(ge=1, le=2**63 - 1)
    decision: Literal["reviewed", "recompute_requested"]


class ImpactMissing(LookupError):
    pass


@contextmanager
def _bounded(db):
    deadline = monotonic() + QUERY_SECONDS
    db.set_progress_handler(lambda: monotonic() >= deadline, 2000)
    try:
        yield
    except sqlite3.OperationalError as exc:
        if exc.sqlite_errorcode == sqlite3.SQLITE_INTERRUPT:
            raise ValueError("Dependency inspection reached its execution limit. Narrow the scope or depth.") from exc
        raise
    finally:
        db.set_progress_handler(None, 0)


def _visible(alias, scope):
    marks = ",".join("?" for _ in scope)
    return (f"EXISTS (SELECT 1 FROM impact_scope p WHERE p.node_id={alias}.id) AND "
            f"NOT EXISTS (SELECT 1 FROM impact_scope p WHERE p.node_id={alias}.id AND p.paper_id NOT IN ({marks}))")


def _node(db, scope, node_id=None, kind=None, native_id=None):
    condition, args = ("n.id=?", [node_id]) if node_id else ("n.kind=? AND n.native_id=?", [kind, native_id])
    item = db.execute(
        f"SELECT n.* FROM impact_nodes n WHERE {condition} AND {_visible('n', scope)} ORDER BY n.retired,n.id DESC LIMIT 1",
        [*args, *scope],
    ).fetchone()
    if item is None:
        raise ImpactMissing("This artifact is unavailable in the selected paper scope.")
    return dict(item)


def _ancestors(db, node, scope):
    # UNION and a result cap bound cycles and very broad fan-in. Non-causal links never propagate.
    rows = db.execute(
        f"""WITH RECURSIVE origin(id) AS (
                SELECT ?
                UNION
                SELECT p.id FROM origin o JOIN impact_edges e ON e.child=o.id AND e.causal=1
                JOIN impact_nodes p ON p.id=e.parent WHERE {_visible('p', scope)}
                LIMIT ?
            )
            SELECT o.id,n.retired,e.id AS event_id,e.cause,e.occurred_at
            FROM origin o JOIN impact_nodes n ON n.id=o.id
            LEFT JOIN impact_events e ON e.id=(
                SELECT max(v.id) FROM impact_events v WHERE v.node_id=o.id AND (o.id<>? OR v.cause<>'superseded')
                  AND (o.id=? OR v.id>?)
            )
            """, [node["id"], *scope, STATE_BUDGET, node["id"], node["id"], node["born_after"]],
    ).fetchall()
    return rows


def _lifecycle(db, node, scope):
    origin = _ancestors(db, node, scope)
    relevant = [row for row in origin if row["event_id"] is not None and row["id"] != node["id"]]
    own = next(row for row in origin if row["id"] == node["id"])
    selected = max(relevant, key=lambda row: row["event_id"], default=None)
    coverage_limited = len(origin) >= STATE_BUDGET
    retired = next((row for row in origin if row["retired"] and row["id"] != node["id"]), None)
    superseded = db.execute(
        "SELECT id,cause,occurred_at FROM impact_events WHERE node_id=? AND cause='superseded' ORDER BY id DESC LIMIT 1",
        (node["id"],),
    ).fetchone()
    event_id = None
    if node["retired"]:
        state, event_id, source = ("missing_source" if node["kind"] in {"paper", "passage", "table_cell"} else "invalidated",
                                   own["event_id"], own)
    elif retired:
        state, event_id, source = "missing_source", retired["event_id"], retired
    elif own["cause"] in {"historical_claim_review_changed", "historical_gap_review_changed", "literature_review_changed"}:
        state, event_id, source = "requires_review", own["event_id"], own
    elif selected:
        state = "stale" if selected["cause"] in {"passage_revised", "claim_revised", "superseded"} else "requires_review"
        event_id, source = selected["event_id"], selected
    elif coverage_limited:
        state, source = "requires_review", None
    elif superseded:
        state, event_id, source = "superseded", superseded["id"], None
    else:
        state, source = "current", None
    decision = db.execute(
        """SELECT decision,through_event,created_at FROM impact_reviews WHERE node_id=? ORDER BY id DESC LIMIT 1""",
        (node["id"],),
    ).fetchone()
    event = {"id": event_id, "cause": source["cause"] if source else "superseded" if superseded and event_id else "traversal_limit",
             "node_id": source["id"] if source else node["id"],
             "occurred_at": source["occurred_at"] if source else superseded["occurred_at"] if superseded and event_id else None}
    return {"state": state, "cause": event if state != "current" else None,
            "status_limited": coverage_limited, "review": dict(decision) if decision and decision["through_event"] == event_id else None}


def _walk(db, scope, root, direction, depth, limit):
    side, other = ("child", "parent") if direction == "upstream" else ("parent", "child")
    found = {root: 0}
    edges = []
    layer = [root]
    truncated = False
    for distance in range(1, depth + 1):
        if not layer:
            break
        marks = ",".join("?" for _ in layer)
        remaining = EDGE_BUDGET - len(edges)
        neighbors = db.execute(
            f"""SELECT e.child,e.parent,e.role,e.causal,n.id
                FROM impact_edges e JOIN impact_nodes n ON n.id=e.{other}
                WHERE e.{side} IN ({marks}) AND {_visible('n', scope)}
                ORDER BY e.{side},n.id,e.role LIMIT ?""", [*layer, *scope, remaining + 1],
        ).fetchall()
        truncated |= len(neighbors) > remaining
        next_layer = []
        for item in neighbors[:remaining]:
            identity = item["id"]
            if identity not in found:
                if len(found) >= limit:
                    truncated = True
                    continue
                found[identity] = distance
                next_layer.append(identity)
            edges.append({key: item[key] for key in ("child", "parent", "role", "causal")})
        layer = next_layer
        if len(edges) >= EDGE_BUDGET:
            truncated = True
            break
    if layer and len(edges) < EDGE_BUDGET:
        marks = ",".join("?" for _ in layer)
        truncated |= db.execute(
            f"""SELECT 1 FROM impact_edges e JOIN impact_nodes n ON n.id=e.{other}
                WHERE e.{side} IN ({marks}) AND {_visible('n', scope)} LIMIT 1""", [*layer, *scope],
        ).fetchone() is not None
    return found, edges, truncated


def _navigation(db, node):
    if node["retired"]:
        return None
    kind, native = node["kind"], node["native_id"]
    if kind == "passage":
        row = db.execute("SELECT s.page,s.extraction,p.filename FROM passages s JOIN papers p ON p.id=s.paper_id WHERE s.id=?",
                         (native,)).fetchone()
        return ({"type": kind, "id": native} | dict(row)) if row else None
    if kind == "table_cell":
        paper, _, _, grid, _, _ = native.split(".")
        row = db.execute(
            """SELECT p.filename,json_extract(l.layout,?) AS page FROM papers p
               JOIN paper_layouts l ON l.paper_id=p.id WHERE p.id=?""", (f"$.grids[{int(grid)-1}].page", paper),
        ).fetchone()
        if row and row["page"]:
            return {"type": kind, "id": native, "paper_id": paper, "extraction": "native"} | dict(row)
    if kind in {"paper", "claim", "comparison", "gap", "stress_test", "experiment", "reproducibility",
                "calculation", "workflow", "report"}:
        return {"type": kind, "id": native}
    return None


def inspect(corpus, query):
    scope = sorted(set(query.paper_ids))
    with corpus.connect() as db, _bounded(db):
        db.execute("BEGIN")
        root = _node(db, scope, query.node_id, query.kind, query.native_id)
        found, edges, truncated = _walk(db, scope, root["id"], query.direction, query.depth, query.limit)
        marks = ",".join("?" for _ in found)
        rows = {row["id"]: dict(row) for row in db.execute(f"SELECT * FROM impact_nodes WHERE id IN ({marks})", list(found))}
        return {"version": "dependency-v1", "root": root["id"], "direction": query.direction, "truncated": truncated,
                "nodes": [{"id": identity, "kind": rows[identity]["kind"], "native_id": rows[identity]["native_id"],
                           "distance": found[identity], **_lifecycle(db, rows[identity], scope),
                           "navigation": _navigation(db, rows[identity])} for identity in found],
                "edges": edges}


def catalogue(corpus, scope, kind=None):
    if kind is not None and kind not in KINDS:
        raise ValueError("Unknown artifact kind.")
    with corpus.connect() as db, _bounded(db):
        where = "AND n.kind=?" if kind else ""
        marks = ",".join("?" for _ in scope)
        rows = db.execute(
            f"""SELECT n.id,n.kind,n.native_id,n.retired FROM (
                  SELECT DISTINCT node_id FROM impact_scope WHERE paper_id IN ({marks})
                ) s JOIN impact_nodes n ON n.id=s.node_id WHERE {_visible('n', scope)} {where}
                ORDER BY n.id DESC LIMIT 61""", [*scope, *scope, *([kind] if kind else [])],
        ).fetchall()
        items = [dict(row) | {"navigation": _navigation(db, row)} for row in rows[:60]]
    return {"items": items, "truncated": len(rows) > 60, "kinds": list(KINDS)}


def review(corpus, request):
    with corpus.connect() as db, _bounded(db):
        db.execute("BEGIN IMMEDIATE")
        node = _node(db, request.paper_ids, request.node_id)
        lifecycle = _lifecycle(db, node, request.paper_ids)
        cause = lifecycle["cause"]
        if lifecycle["state"] not in {"stale", "requires_review"} or not cause or cause["id"] != request.event_id:
            raise ValueError("The outstanding dependency change has changed or is no longer reviewable.")
        prior = lifecycle["review"]
        if not prior or prior["decision"] != request.decision:
            db.execute("INSERT INTO impact_reviews(node_id,through_event,decision) VALUES (?,?,?)",
                       (node["id"], request.event_id, request.decision))
        return _lifecycle(db, node, request.paper_ids)


def current_status(db, scope, kind, native_id):
    # Older databases are only consulted by the migration replay; after startup every live artifact is registered.
    if db.execute("PRAGMA user_version").fetchone()[0] < 14:
        return None
    row = _node(db, scope, kind=kind, native_id=native_id)
    return _lifecycle(db, row, scope)


def publish_node(db, kind, native_id, paper_ids, inputs=()):
    """Publish provenance in the application's native write transaction."""
    if kind not in KINDS:
        raise ValueError("Unknown artifact kind.")
    db.execute(
        """INSERT OR IGNORE INTO impact_nodes(kind,native_id,born_after)
           VALUES(?,?,(SELECT coalesce(max(id),0) FROM impact_events))""", (kind, native_id),
    )
    identity = db.execute("SELECT id FROM impact_nodes WHERE kind=? AND native_id=? AND retired=0",
                          (kind, native_id)).fetchone()[0]
    db.executemany("INSERT OR IGNORE INTO impact_scope VALUES(?,?)", [(identity, paper) for paper in set(paper_ids)])
    db.executemany(
        """INSERT OR IGNORE INTO impact_edges(child,parent,role,causal)
           SELECT ?,id,?,1 FROM impact_nodes WHERE kind=? AND native_id=? AND retired=0""",
        [(identity, role, parent_kind, parent_id) for parent_kind, parent_id, role in inputs],
    )
    return identity


def signal(db, kind, native_id, cause):
    db.execute(
        """INSERT INTO impact_events(node_id,cause)
           SELECT id,? FROM impact_nodes WHERE kind=? AND native_id=? AND retired=0""", (cause, kind, native_id),
    )


MATRIX_INPUTS = {"claim_id": "claim", "assessment_id": "reproducibility", "comparison_id": "comparison",
                 "calculation_id": "calculation", "gap_id": "gap"}


def register_matrix(db, matrix):
    inputs = set()
    for row in matrix["rows"]:
        for cell in row["cells"]:
            for item in cell["entries"]:
                for source in item["citations"]:
                    kind = "table_cell" if ".layout1.grid." in source["id"] else "passage"
                    inputs.add((kind, source["id"]))
                for key, kind in MATRIX_INPUTS.items():
                    if native := item["provenance"].get(key):
                        inputs.add((kind, str(native)))
                provenance = item["provenance"]
                if review_id := provenance.get("review_id"):
                    if provenance.get("comparison_id"):
                        inputs.add(("comparison_review", str(review_id)))
                    if provenance.get("assessment_id"):
                        inputs.add(("reproducibility_review", str(review_id)))
    content = {key: value for key, value in matrix.items() if key != "generated_at"}
    # Version by exact projected content and current native incarnations, retaining neither passages nor conclusions.
    source_versions = []
    for kind, native in sorted(inputs):
        row = db.execute(
            "SELECT id FROM impact_nodes WHERE kind=? AND native_id=? AND retired=0", (kind, native),
        ).fetchone()
        if row:
            event = db.execute("SELECT max(id) FROM impact_events WHERE node_id=?", (row[0],)).fetchone()[0]
            source_versions.append((kind, native, row[0], event))
    native_id = fingerprint(json.dumps([content, source_versions], sort_keys=True).encode())
    db.execute("INSERT OR IGNORE INTO impact_matrix_manifests VALUES(?,?,?)",
               (native_id, json.dumps(matrix["scope"]), json.dumps(sorted(inputs))))
    return native_id
