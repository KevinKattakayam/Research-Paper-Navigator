"""Reproducible evidence searches and researcher adjudication for conclusions."""

import json
import re
from contextlib import nullcontext
from time import monotonic
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from navigator.answers import DIRECTIVE
from navigator.claims import get_graph
from navigator.comparisons import compatibility
from navigator.gaps import GapMissing, get_gap
from navigator.impact import current_status
from navigator.orchestration import RetrievalOptions, orchestrate, terms
from navigator.reproducibility import _load as load_reporting
from navigator.store import fingerprint
from navigator.synthesis import MatrixRequest, build_matrix

VERSION = "stress-v1"
MAX_PER_LANE = 5
MAX_PAIRS = 6
LANES = {
    "support": (),
    "conflict": ("decreased", "failed", "contrary", "no effect", "did not", "opposite", "disagreed", "null"),
    "qualification": ("only", "subgroup", "conditional", "except", "depends"),
    "alternative": ("alternative explanation", "confounding", "confounder", "attributed to", "mediated by"),
    "limitations": ("limitation", "uncertainty", "small sample", "limited", "bias"),
}
WORD = re.compile(r"[^\W_]+")
Identity = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
Conclusion = Annotated[str, StringConstraints(strip_whitespace=True, min_length=6, max_length=500)]
Decision = Literal["supported_within_reviewed_evidence", "partially_supported", "requires_qualification",
                   "conflicting_evidence_exists", "not_scientifically_comparable", "insufficient_evidence",
                   "requires_further_investigation"]
SUPPORT_DECISIONS = {"supported_within_reviewed_evidence", "partially_supported"}


class Scope(BaseModel):
    model_config = ConfigDict(extra="forbid")
    paper_ids: list[Identity] = Field(min_length=1, max_length=8)


class MatrixEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    paper_id: Identity
    dimension: str = Field(max_length=48)
    text: Conclusion


class StressRequest(Scope):
    conclusion: Conclusion | None = None
    claim_id: Identity | None = None
    gap_id: Identity | None = None
    matrix: MatrixEntry | None = None
    previous_id: Identity | None = None
    hybrid: bool = False
    decompose: bool = False
    allow_external: bool = False

    @model_validator(mode="after")
    def source_mode(self):
        if sum(value is not None for value in (self.conclusion, self.claim_id, self.gap_id, self.matrix)) != 1:
            raise ValueError("Choose one conclusion or one stored research artifact.")
        if (self.hybrid or self.decompose) and not self.allow_external:
            raise ValueError("Confirm external query processing before enabling provider options.")
        return self


class StressReview(Scope):
    outcome: Decision
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=800)]
    evidence_ids: list[Annotated[str, StringConstraints(max_length=96)]] = Field(default_factory=list, max_length=8)


class StressMissing(LookupError):
    pass


def _source(corpus, request, scope, graph):
    if request.conclusion:
        return request.conclusion, {"kind": "researcher_authored"}, [], None
    if request.claim_id:
        claim = next(iter(get_graph(corpus, scope, None, 1, 0, claim_ids=[request.claim_id])["claims"]), None)
        if not claim or claim["review_status"] == "rejected":
            raise StressMissing("The claim is unavailable in the selected papers.")
        sources = [ref["passage_id"] for ref in claim["evidence"] if ref["role"] == "supporting_candidate"]
        return claim["statement"], {"kind": "scientific_claim", "id": claim["id"]}, sources, claim
    if request.gap_id:
        try:
            gap = get_gap(corpus, request.gap_id, scope)
        except GapMissing as exc:
            raise StressMissing(str(exc)) from exc
        if gap["source_claim_review"] == "rejected" or gap["revision"] == "rejected_by_researcher":
            raise ValueError("Review the source claim or gap before stress testing it.")
        return gap["hypothesis"]["hypothesis"] + " " + gap["hypothesis"]["reported_wording"], {
            "kind": "gap_hypothesis", "id": gap["id"], "claim_id": gap["claim_id"], "gap_revision": gap["revision"],
            "gap_version": _gap_version(gap),
        }, [gap["passage_id"]], None
    choice = request.matrix
    if choice.paper_id not in scope or choice.dimension not in {"claims", "objectives", "methods", "architecture",
                                                               "results", "limitations", "datasets", "conditions", "metrics"}:
        raise StressMissing("Select an evidence-linked matrix entry in the selected papers.")
    if len(scope) < 2 or len(scope) > 5:
        raise ValueError("Matrix conclusions require two to five selected papers.")
    matrix = build_matrix(corpus, MatrixRequest(paper_ids=scope, dimensions=[choice.dimension]))
    for cell in matrix["rows"][0]["cells"]:
        if cell["paper_id"] != choice.paper_id:
            continue
        for item in cell["entries"]:
            if item["text"] == choice.text and item["citations"]:
                claim = next((entry for entry in graph if entry["id"] == item["provenance"].get("claim_id")), None)
                return choice.text, {"kind": "matrix_entry", "paper_id": choice.paper_id, "dimension": choice.dimension,
                                     "claim_id": claim["id"] if claim else None}, [ref["id"] for ref in item["citations"]], claim
    raise StressMissing("The matrix entry has changed or is unavailable in the selected papers.")


def _gap_version(gap):
    return [gap["runs"][0]["id"] if gap["runs"] else None, gap["reviews"][0]["id"] if gap["reviews"] else None,
            sorted((item["id"], item["latest_screening"]["id"])
                   for item in gap["counterexamples"] if item["latest_screening"])]


def _tokens(conclusion):
    usable = terms(conclusion)
    return list(dict.fromkeys(word for word in WORD.findall(conclusion.casefold())
                              if word in usable and len(word) >= 3 and not word.isdecimal()))[:12]


def _revision(claim):
    return claim["review_history"][0]["id"] if claim["review_history"] else None


def _source_row(db, identity, scope, quote=None):
    row = db.execute(
        """SELECT s.id,s.paper_id,s.page,s.bbox,s.quote,s.extraction,p.filename,s.kind,s.section
           FROM passages s JOIN papers p ON p.id=s.paper_id WHERE s.id=?""", (identity,),
    ).fetchone()
    if not row or row["paper_id"] not in scope or DIRECTIVE.search(row["quote"]):
        return None
    if quote is None:
        quote = row["quote"][:900].rstrip()
    elif quote not in row["quote"]:
        return None
    return dict(row) | {"bbox": json.loads(row["bbox"]), "quote": quote}


def _graph_signals(db, scope, anchor, graph, candidates):
    if not anchor:
        return [], {}, {}
    hits = {item["id"] for values in candidates.values() for item in values}
    peers = {}
    signals = {}
    marks = ",".join("?" for _ in scope)
    rows = db.execute(
        f"""SELECT r.* FROM claim_relationships r JOIN scientific_claims a ON r.source_id=a.id
            JOIN scientific_claims b ON r.target_id=b.id
            WHERE (r.source_id=? OR r.target_id=?) AND a.paper_id IN ({marks}) AND b.paper_id IN ({marks})
            ORDER BY r.id DESC LIMIT 24""", [anchor["id"], anchor["id"], *scope, *scope],
    ).fetchall()
    related = {r["target_id"] if r["source_id"] == anchor["id"] else r["source_id"] for r in rows}
    for row in rows:
        peer_id = row["target_id"] if row["source_id"] == anchor["id"] else row["source_id"]
        if row["relationship"] == "qualifies" and row["target_id"] != anchor["id"]:
            continue
        signals.setdefault(peer_id, dict(row))
    nearby = [item for item in graph if any(ref["passage_id"] in hits for ref in item["evidence"])]
    linked = [item for item in graph if item["id"] in related]
    for peer in [*linked, *nearby]:
        if len(peers) == MAX_PAIRS:
            break
        if peer["id"] == anchor["id"] or peer["review_status"] == "rejected" or peer["id"] in peers:
            continue
        finding = compatibility(anchor, peer)
        valid = [_source_row(db, ref["passage_id"], scope, ref["quotation"]) for ref in peer["evidence"]
                 if ref["role"] == "supporting_candidate"]
        if not any(valid):
            continue
        relation = signals.get(peer["id"])
        peers[peer["id"]] = {"claim_id": peer["id"], "statement": peer["statement"],
                              "paper_id": peer["paper_id"], "citation_ids": [item["id"] for item in valid if item],
                              "compatibility": finding["compatibility_state"], "findings": finding["findings"],
                              "numeric": finding["numeric"], "explanation": finding["explanation"],
                              "missing": finding["required_information"], "reviewed_relationship": relation}
        if relation:
            lane = {"contradicts": "conflict", "qualifies": "qualification", "supports": "support"}.get(relation["relationship"])
            if lane:
                citations = [item | {"selection": [{"stage": "reviewed_claim_relationship", "rank": 1}],
                                     "relationship_id": relation["id"], "peer_id": peer["id"]} for item in valid if item]
                candidates[lane] = citations + candidates[lane]
    return list(peers.values()), {item["id"]: _revision(item) for item in [anchor, *graph] if
                                  item["id"] == anchor["id"] or item["id"] in peers}, {anchor["id"]: max((r["id"] for r in rows), default=None)}


def _retrieve(corpus, request, scope, statement, engine, assistant):
    tokens = _tokens(statement)
    trace = {}
    results = {lane: [] for lane in LANES}
    if not tokens:
        return trace, results
    anchor = " ".join(tokens)
    deadline = monotonic() + 25
    for lane, cues in LANES.items():
        if lane == "conflict" and {"decreased", "declined", "reduced"}.intersection(tokens):
            cues = ("increased", "rose", "improved", *cues[1:])
        query = anchor if not cues else " ".join((*tokens[:8], *cues))
        external_lane = lane == "support"
        if monotonic() >= deadline:
            trace[lane] = {"query": query, "state": "deadline_reached", "stages": []}
            continue
        result = orchestrate(corpus, engine, question=query, paper_ids=scope, section=None,
                             mode="hybrid" if request.hybrid and external_lane else "lexical", limit=25,
                             allow_external=request.allow_external and external_lane,
                             options=RetrievalOptions(adaptive=True, section_priority=bool(cues),
                                                      balanced=external_lane, deduplicate=True,
                                                      decompose=request.decompose and external_lane),
                             assistant=assistant)
        for item in result["matches"]:
            if item["kind"] == "heading" or not terms(item["quote"]).intersection(tokens) or DIRECTIVE.search(item["quote"]):
                continue
            if cues and not any(re.search(r"(?<!\w)" + re.escape(cue) + r"(?!\w)", item["quote"], re.I) for cue in cues):
                continue
            results[lane].append(item)
        trace[lane] = {"query": query, "executed_queries": result["queries"], "mode": result["effective_mode"], "stages": result["stages"],
                       "state": "searched", "candidates_before_compatibility": len(results[lane])}
    return trace, results


def _state(db, scope, identity):
    row = db.execute("SELECT * FROM stress_runs WHERE id=?", (identity,)).fetchone()
    if not row:
        raise StressMissing("The assessment is unavailable in the selected papers.")
    snapshot = json.loads(row["snapshot"])
    if not set(snapshot["paper_ids"]).issubset(scope):
        raise StressMissing("The assessment is unavailable in the selected papers.")
    return row, snapshot


def _summary(db, snapshot, row):
    altered = []
    for claim_id, version in snapshot["claim_revisions"].items():
        current = db.execute("SELECT (SELECT max(id) FROM claim_reviews WHERE claim_id=c.id) FROM scientific_claims c WHERE c.id=?",
                             (claim_id,)).fetchone()
        if current is None or version != current[0]:
            altered.append("claim_review_changed")
    for anchor, version in snapshot["relationship_revisions"].items():
        scope = snapshot["paper_ids"]
        marks = ",".join("?" for _ in scope)
        current = db.execute(
            f"""SELECT max(r.id) FROM claim_relationships r JOIN scientific_claims a ON a.id=r.source_id
                JOIN scientific_claims b ON b.id=r.target_id WHERE (r.source_id=? OR r.target_id=?)
                AND a.paper_id IN ({marks}) AND b.paper_id IN ({marks})""", [anchor, anchor, *scope, *scope],
        ).fetchone()[0]
        if current != version:
            altered.append("claim_relationship_changed")
    for report in snapshot["reporting_assessments"]:
        current = db.execute("SELECT id FROM reproducibility_runs WHERE paper_id=? ORDER BY rowid DESC LIMIT 1",
                             (report["paper_id"],)).fetchone()
        review_id = db.execute("SELECT max(id) FROM reproducibility_reviews WHERE run_id=?",
                               (report["assessment_id"],)).fetchone()[0]
        if current is None or report["assessment_id"] != current[0] or review_id != report["review_id"]:
            altered.append("reproducibility_assessment_changed")
    origin = snapshot["origin"]
    if origin["kind"] == "gap_hypothesis":
        gap_id = origin["id"]
        if not db.execute("SELECT 1 FROM research_gaps WHERE id=?", (gap_id,)).fetchone():
            altered.append("gap_removed")
        elif db.execute("SELECT max(id) FROM gap_search_runs WHERE gap_id=?", (gap_id,)).fetchone()[0] != origin["gap_version"][0]:
            altered.append("gap_search_changed")
        elif db.execute("SELECT max(id) FROM gap_reviews WHERE gap_id=?", (gap_id,)).fetchone()[0] != origin["gap_version"][1]:
            altered.append("gap_review_changed")
        screenings = db.execute(
            """SELECT candidate_id,max(v.id) FROM gap_screening_reviews v JOIN gap_counterexamples c ON c.id=v.candidate_id
               JOIN gap_search_runs r ON r.id=c.run_id LEFT JOIN passages p ON p.id=v.passage_id
               WHERE r.gap_id=? GROUP BY candidate_id HAVING v.passage_id IS NULL OR p.paper_id IN
                    (SELECT paper_id FROM stress_papers WHERE run_id=?) ORDER BY candidate_id""", (gap_id, row["id"]),
        ).fetchall()
        if [list(item) for item in screenings] != origin["gap_version"][2]:
            altered.append("gap_screening_changed")
    dependency = current_status(db, snapshot["paper_ids"], "stress_test", row["id"])
    if not altered and dependency and dependency["state"] in {"requires_review", "stale", "missing_source"}:
        altered.append(dependency["cause"]["cause"])
    reviews = [dict(event) | {"evidence_ids": json.loads(event["evidence_ids"])} for event in db.execute(
        "SELECT * FROM stress_reviews WHERE run_id=? ORDER BY id DESC LIMIT 25", (row["id"],),
    )]
    return snapshot | {"id": row["id"], "previous_id": row["previous_id"], "created_at": row["created_at"],
                       "stale_reasons": sorted(set(altered)), "reviews": reviews, "dependency_status": dependency,
                       "review_status": "requires_review" if altered else (reviews[0]["outcome"] if reviews else "unreviewed")}


def run(corpus, request, engine=None, assistant=None, *, connection=None):
    scope = sorted(set(request.paper_ids))
    graph = get_graph(corpus, scope, None, 60, 0)["claims"]
    conclusion, origin, anchor_ids, anchor = _source(corpus, request, scope, graph)
    if DIRECTIVE.search(conclusion):
        raise ValueError("The conclusion contains instructions. Use a scientific statement without directives.")
    if request.previous_id:
        with corpus.connect() as db:
            _, previous = _state(db, scope, request.previous_id)
            if previous["paper_ids"] != scope:
                raise ValueError("Conclusion revisions require the same paper scope.")
    trace, candidates = _retrieve(corpus, request, scope, conclusion, engine, assistant)
    with (corpus.connect() if connection is None else nullcontext(connection)) as db:
        if connection is None:
            db.execute("BEGIN IMMEDIATE")
        if request.previous_id:
            _state(db, scope, request.previous_id)
        if any(not db.execute("SELECT 1 FROM papers WHERE id=?", (paper,)).fetchone() for paper in scope):
            raise StressMissing("A selected paper is unavailable.")
        comparisons, revisions, relationship_revisions = _graph_signals(db, scope, anchor, graph, candidates)
        for identity, version in revisions.items():
            current = db.execute("SELECT (SELECT max(id) FROM claim_reviews WHERE claim_id=c.id) FROM scientific_claims c WHERE c.id=?",
                                 (identity,)).fetchone()
            if current is None or current[0] != version:
                raise ValueError("A selected claim changed during retrieval. Run the assessment again.")
        panels = {}
        for lane, rows in candidates.items():
            emitted = {}
            for item in rows:
                if item["id"] in emitted:
                    continue
                source = _source_row(db, item["id"], scope, item["quote"][:900].rstrip())
                if source:
                    emitted[item["id"]] = source | {"selection": item["selection"], "peer_id": item.get("peer_id"),
                                                    "relationship_id": item.get("relationship_id")}
                if len(emitted) == MAX_PER_LANE:
                    break
            panels[lane] = list(emitted.values())
        original_sources = [item for identity in anchor_ids if (item := _source_row(db, identity, scope))]
        if len(original_sources) != len(anchor_ids):
            raise StressMissing("A source for the conclusion was removed or is unavailable.")
        linked_ids = set(anchor_ids)
        for panel in panels.values():
            linked_ids.update(item["id"] for item in panel)
        for pair in comparisons:
            linked_ids.update(pair["citation_ids"])
            linked_ids.update(value["passage_id"] for facet in pair["findings"]
                              for value in [*facet["left"], *facet["right"]])
        reports = []
        for paper in scope:
            report = db.execute("SELECT id FROM reproducibility_runs WHERE paper_id=? ORDER BY rowid DESC LIMIT 1", (paper,)).fetchone()
            if report:
                assessment = load_reporting(db, report[0], scope)
                relevant = {"dataset_access", "dataset_version", "code", "protocol", "statistics", "intervals", "limitations"}
                items = []
                for item in assessment["items"]:
                    if item["key"] not in relevant or item["state"] in {"fully_reported", "not_applicable"}:
                        continue
                    reference = item["evidence"]
                    source = _source_row(db, reference["passage_id"], scope, reference["quote"]) if reference else None
                    if source:
                        linked_ids.add(source["id"])
                    items.append({"label": item["label"], "state": item["state"], "citation": source})
                review_id = db.execute("SELECT max(id) FROM reproducibility_reviews WHERE run_id=?", (report[0],)).fetchone()[0]
                reports.append({"paper_id": paper, "assessment_id": report[0], "review_id": review_id,
                                "filename": assessment["filename"], "limitations": items})
        for identity in linked_ids:
            if not _source_row(db, identity, scope):
                raise StressMissing("A cited comparison source is unavailable.")
        snapshot = {
            "version": VERSION, "conclusion": conclusion, "origin": origin, "original_sources": original_sources,
            "paper_ids": scope, "retrieval_trace": trace, "panels": panels, "comparisons": comparisons,
            "claim_revisions": revisions, "relationship_revisions": relationship_revisions, "reporting_assessments": reports,
            "retrieval_config": {"hybrid": request.hybrid, "decompose": request.decompose,
                                 "max_per_lane": MAX_PER_LANE, "local_deadline_seconds": 25,
                                 "embedding_model": engine.provider.settings.model if request.hybrid and engine else None,
                                 "decomposition_model": assistant.settings.model if request.decompose and assistant else None},
            "automated_status": "requires_review" if any(panels.values()) else "insufficient_evidence",
            "coverage": {"paper_count": len(scope), "retrieved_papers": sorted({item["paper_id"] for values in panels.values()
                                                                              for item in values})},
            "verification_steps": ["Review topical candidates against the exact conclusion.",
                                   "Check methods, dataset versions, population and measurement definitions before comparing studies.",
                                   "Follow reproducibility links and check whether reported resources and evaluations can be verified."],
            "limitations": ["Only the selected local papers were searched.",
                            "Retrieval cues identify candidates. Reviewed relationships still require experimental compatibility.",
                            "Empty counterevidence results leave open the possibility of conflicting studies."],
        }
        payload = json.dumps(snapshot, ensure_ascii=False, sort_keys=True)
        identity = fingerprint(json.dumps([request.previous_id, payload]).encode())
        inserted = db.execute("INSERT OR IGNORE INTO stress_runs(id,previous_id,snapshot) VALUES(?,?,?)",
                              (identity, request.previous_id, payload)).rowcount
        if inserted:
            db.executemany("INSERT INTO stress_papers VALUES(?,?)", [(identity, paper) for paper in scope])
            db.executemany("INSERT INTO stress_sources VALUES(?,?)", [(identity, source) for source in sorted(linked_ids)])
        row, snapshot = _state(db, scope, identity)
        return _summary(db, snapshot, row)


def inspect(corpus, scope, identity):
    with corpus.connect() as db:
        db.execute("BEGIN")
        row, snapshot = _state(db, scope, identity)
        return _summary(db, snapshot, row)


def history(corpus, scope):
    marks = ",".join("?" for _ in scope)
    with corpus.connect() as db:
        return [dict(row) for row in db.execute(
            f"""SELECT id,previous_id,created_at,json_extract(snapshot,'$.conclusion') AS conclusion
                FROM stress_runs r WHERE NOT EXISTS
                (SELECT 1 FROM stress_papers p WHERE p.run_id=r.id AND p.paper_id NOT IN ({marks}))
                ORDER BY r.rowid DESC LIMIT 25""", scope,
        )]


def review(corpus, identity, request):
    with corpus.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row, snapshot = _state(db, request.paper_ids, identity)
        current = _summary(db, snapshot, row)
        if current["stale_reasons"]:
            raise ValueError("Source information changed. Rerun the stress test before reviewing.")
        citations = set(request.evidence_ids)
        lanes = {key: {item["id"] for item in items} for key, items in snapshot["panels"].items()}
        available = set().union(*lanes.values(), {item["id"] for item in snapshot["original_sources"]})
        if not citations.issubset(available):
            raise ValueError("Review citations must come from the saved assessment.")
        if request.outcome in SUPPORT_DECISIONS and not citations & lanes["support"]:
            raise ValueError("Select supporting evidence for this review outcome.")
        if request.outcome == "conflicting_evidence_exists" and not citations & lanes["conflict"]:
            raise ValueError("Select potential counterevidence and explain why it conflicts.")
        db.execute("INSERT INTO stress_reviews(run_id,outcome,note,evidence_ids) VALUES(?,?,?,?)",
                   (identity, request.outcome, request.note, json.dumps(sorted(citations))))
        return _summary(db, snapshot, row)
