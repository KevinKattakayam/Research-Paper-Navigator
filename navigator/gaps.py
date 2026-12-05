"""Corpus-bounded gap hypotheses and explicit searches for counterexamples."""

import json
import re
import sqlite3
from contextlib import nullcontext
from time import time
from typing import Literal

from navigator.answers import DIRECTIVE
from navigator.claims import get_graph
from navigator.discovery import PaperRecord, SearchFilters, merge
from navigator.store import fingerprint

ALGORITHM = "reported-limitation-challenge-v1"
MAX_RUNS = 6
MAX_GAPS = 20
LIMIT = 5
STOP = frozenset(
    "the a an in on to for of have is was and or are be as not our were only results limitation limitations "
    "future work studies study research available investigation will further can may using use method approach "
    "this these those paper experiment experiments".split()
)
WORD = re.compile(r"[^\W_]+")
GapReview = Literal["approve_within_scope", "reject", "narrow_scope", "needs_review"]
Verdict = Literal["direct_counterexample", "partial_counterexample", "related_but_different",
                  "insufficient_information", "requires_full_text_review", "not_relevant"]


class GapMissing(LookupError):
    pass


class GapConflict(RuntimeError):
    pass


def _terms(text):
    return list(dict.fromkeys(word for word in WORD.findall(text.casefold()) if len(word) > 2 and word not in STOP))


def matching_terms(text, domain_terms):
    """Shared bounded full-text challenge overlap for SQLite and hosted evidence."""
    return sorted(set(_terms(text)) & set(domain_terms))


def _known(claim, kind):
    return [entry["exact_value"] for entry in claim["context"] if entry["kind"] == kind][:2]


def _proposal(claim, value, citation):
    context = {kind: _known(claim, kind) for kind in ("dataset", "method", "metric", "research_question", "setting")}
    topic = context["research_question"] + context["dataset"] + context["method"]
    words = _terms(" ".join(topic + [value["exact_value"], claim["statement"]]))
    leading = " ".join(words[:6])
    if not leading:
        return None
    plan = [
        {"provider": "crossref", "query": f"{leading} external validation"},
        {"provider": "arxiv", "query": f"{' '.join(words[:4])} replication evaluation"},
    ]
    basis = value["kind"]
    return {
        "hypothesis": "The reported limitation may remain open within these selected papers." if basis == "limitation"
                      else "The proposed future work may be an open direction within these selected papers.",
        "basis": basis, "reported_wording": value["exact_value"], "source_quotation": citation["quotation"],
        "domain_terms": words[:10], "dataset_candidates": context["dataset"], "reported_methods": context["method"],
        "candidate_metrics": context["metric"], "reported_settings": context["setting"],
        "research_question": f"Which studies address the reported {basis.replace('_', ' ')} for {leading}?",
        "proposed_methods": ["Compare an existing evaluation with a replication or external validation that addresses the quoted issue."],
        "missing_information": [kind for kind, values in context.items() if not values],
        "feasibility_constraints": ["Check data and protocol availability before proposing new experiments."],
        "uncertainty": "This is a local, evidence-sourced hypothesis. A bounded literature search cannot establish global novelty.",
        "search_plan": plan,
    }


def propose_from_source(claim, value, citation):
    """Build a source-bounded gap proposal independently of Corpus storage.

    Both SQLite and hosted workspace adapters use this deterministic algorithm.
    The caller must verify the claim, exact quotation and source scope first.
    """
    return _proposal(claim, value, citation)


def generate(corpus, scope):
    papers = sorted(set(scope))
    graph = get_graph(corpus, papers, None, 70, 0)
    proposals = []
    for claim in graph["claims"]:
        if claim["review_status"] == "rejected":
            continue
        for item in claim["context"]:
            if item["kind"] not in {"limitation", "future_work"} or DIRECTIVE.search(item["exact_value"]):
                continue
            source = next((evidence for evidence in claim["evidence"] if evidence["passage_id"] == item["passage_id"]
                           and evidence["role"] == "supporting_candidate" and item["exact_value"] in evidence["quotation"]), None)
            if source is None:
                continue
            hypothesis = propose_from_source(claim, item, source)
            if hypothesis is not None:
                identity = fingerprint(json.dumps([ALGORITHM, papers, claim["id"], item["passage_id"], item["kind"],
                                                   item["exact_value"]], ensure_ascii=False).encode())
                proposals.append((identity, claim["id"], item["passage_id"], hypothesis))
    created = []
    with corpus.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        _check_papers(db, papers)
        for identity, claim_id, passage, hypothesis in proposals[:MAX_GAPS]:
            exists = db.execute("SELECT 1 FROM scientific_claims WHERE id = ?", (claim_id,)).fetchone()
            if not exists or not db.execute("SELECT 1 FROM passages WHERE id = ?", (passage,)).fetchone():
                continue
            saved = db.execute("INSERT OR IGNORE INTO research_gaps(id,claim_id,passage_id,algorithm,hypothesis) VALUES(?,?,?,?,?)",
                               (identity, claim_id, passage, ALGORITHM, json.dumps(hypothesis, ensure_ascii=False))).rowcount
            if saved:
                db.executemany("INSERT INTO research_gap_scope VALUES(?,?)", [(identity, paper) for paper in papers])
                created.append(identity)
    return {"created": created, "eligible_proposals": len(proposals), "sample_truncated": graph["has_more"]}


def _check_papers(db, papers):
    marks = ",".join("?" for _ in papers)
    count = db.execute(f"SELECT count(*) FROM papers WHERE id IN ({marks})", papers).fetchone()[0]
    if count != len(set(papers)):
        raise GapMissing("A selected paper was not found.")


def _gap(db, identity, scope):
    row = db.execute(
        """SELECT g.*, (SELECT decision FROM claim_reviews WHERE claim_id=g.claim_id ORDER BY id DESC LIMIT 1)
                       AS source_claim_review FROM research_gaps g WHERE g.id=?""", (identity,),
    ).fetchone()
    required = {item["paper_id"] for item in db.execute("SELECT paper_id FROM research_gap_scope WHERE gap_id = ?", (identity,))}
    if row is None or not required or not required.issubset(set(scope)):
        raise GapMissing("The hypothesis is not available in the selected corpus.")
    return dict(row) | {"scope": sorted(required)}


def list_gaps(corpus, scope, limit):
    marks = ",".join("?" for _ in scope)
    with corpus.connect() as db:
        rows = db.execute(
            f"""SELECT g.id, g.algorithm, g.created_at, json_extract(g.hypothesis, '$.hypothesis') AS summary,
                       json_extract(g.hypothesis, '$.reported_wording') AS reported_wording
                FROM research_gaps g WHERE EXISTS (SELECT 1 FROM research_gap_scope s WHERE s.gap_id=g.id)
                AND NOT EXISTS (SELECT 1 FROM research_gap_scope s WHERE s.gap_id=g.id AND s.paper_id NOT IN ({marks}))
                ORDER BY g.created_at DESC, g.id LIMIT ?""", [*scope, limit],
        ).fetchall()
    return [dict(row) for row in rows]


def _revision(runs, reviews, candidates):
    if reviews and reviews[0]["decision"] == "reject":
        return "rejected_by_researcher"
    statuses = [candidate["latest_screening"]["verdict"] for candidate in candidates if candidate["latest_screening"]]
    if "direct_counterexample" in statuses:
        return "contradicted_by_existing_evidence"
    if "partial_counterexample" in statuses:
        return "weakened_by_counterexamples"
    if reviews and reviews[0]["decision"] == "narrow_scope":
        return "requires_narrower_scope"
    if not any(run["status"] == "searched" for run in runs):
        return "insufficient_literature_coverage"
    bounded = [candidate for candidate in candidates if candidate["run_id"] == runs[0]["id"]]
    if (runs[0]["status"] == "searched" and reviews and reviews[0]["decision"] == "approve_within_scope"
            and reviews[0]["run_id"] == runs[0]["id"]
            and bounded and all(item["latest_screening"] and item["latest_screening"]["verdict"] in {
                "related_but_different", "not_relevant"
            } for item in bounded)):
        return "supported_within_searched_corpus"
    return "unresolved"


def get_gap(corpus, identity, scope, *, connection=None):
    with (corpus.connect() if connection is None else nullcontext(connection)) as db:
        if connection is None:
            db.execute("BEGIN")
        result = _gap(db, identity, scope)
        source = db.execute(
            """SELECT p.id AS passage_id, p.paper_id, p.page, p.bbox, p.extraction, papers.filename
               FROM passages p JOIN papers ON p.paper_id = papers.id WHERE p.id = ?""",
            (result["passage_id"],),
        ).fetchone()
        result["hypothesis"] = json.loads(result["hypothesis"])
        result["source"] = dict(source) | {"bbox": json.loads(source["bbox"])}
        result["runs"] = [dict(run) | {"searches": json.loads(run["searches"])} for run in db.execute(
            "SELECT * FROM gap_search_runs WHERE gap_id = ? ORDER BY id DESC LIMIT ?", (identity, MAX_RUNS),
        )]
        candidates = db.execute(
            """SELECT c.* FROM gap_counterexamples c JOIN gap_search_runs r ON r.id = c.run_id
               WHERE r.gap_id = ? ORDER BY r.id DESC, c.id""", (identity,),
        ).fetchall()
        result["counterexamples"] = []
        for candidate in candidates:
            events = [dict(item) for item in db.execute(
                """SELECT r.*, p.paper_id AS evidence_paper_id, p.page AS evidence_page, papers.filename AS evidence_filename,
                          p.extraction AS evidence_extraction
                   FROM gap_screening_reviews r LEFT JOIN passages p ON r.passage_id=p.id
                   LEFT JOIN papers ON p.paper_id=papers.id WHERE r.candidate_id=? ORDER BY r.id DESC LIMIT 10""",
                (candidate["id"],),
            )]
            visible = [event for event in events if event["evidence_paper_id"] is None or event["evidence_paper_id"] in scope]
            latest = events[0] if events and events[0] in visible else None
            result["counterexamples"].append(dict(candidate) | {
                "discovery_record": json.loads(candidate["discovery_record"]),
                "matched_terms": json.loads(candidate["matched_terms"]),
                "latest_screening": latest, "review_history": visible,
            })
        result["reviews"] = [dict(item) for item in db.execute(
            "SELECT * FROM gap_reviews WHERE gap_id = ? ORDER BY id DESC LIMIT 20", (identity,),
        )]
    result["revision"] = ("source_claim_rejected" if result["source_claim_review"] == "rejected"
                          else _revision(result["runs"], result["reviews"], result["counterexamples"]))
    return result


def _reserve(corpus, identity, scope):
    now = int(time())
    with corpus.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        gap = _gap(db, identity, scope)
        if gap["source_claim_review"] == "rejected":
            raise GapConflict("The source claim has been rejected. Review the original claim before searching.")
        proposal = json.loads(gap["hypothesis"])
        db.execute("UPDATE gap_search_runs SET status='interrupted' WHERE gap_id=? AND status='running' AND started_at < ?",
                   (identity, now - 120))
        if db.execute("SELECT count(*) FROM gap_search_runs WHERE gap_id = ?", (identity,)).fetchone()[0] >= MAX_RUNS:
            raise GapConflict("The hypothesis reached its search-run budget.")
        searches = proposal["search_plan"]
        try:
            run_id = db.execute("INSERT INTO gap_search_runs(gap_id,status,searches,started_at) VALUES(?,'running',?,?)",
                                (identity, json.dumps(searches), now)).lastrowid
        except sqlite3.IntegrityError:
            raise GapConflict("A challenge search is already active for this hypothesis.") from None
    return run_id, proposal


def challenge(corpus, discovery, identity, scope):
    if discovery is None:
        raise GapConflict("Academic discovery is disabled. No counterexample search ran.")
    run_id, proposal = _reserve(corpus, identity, scope)
    records, audit = [], []
    for plan in proposal["search_plan"]:
        response = discovery.search(SearchFilters(query=plan["query"], providers=[plan["provider"]], limit=LIMIT))
        audit.append(plan | {"history_id": response["history_id"], "filters": {"page": 1, "limit": LIMIT},
                             "provider_outcomes": response["providers"], "returned_groups": len(response["records"]),
                             "has_more": response["has_more"]})
        records.extend(PaperRecord.model_validate(item) for group in response["records"] for item in group["sources"])
    groups = merge(records)
    terms = set(proposal["domain_terms"])
    selected = []
    for record in groups:
        paper = record["primary"]
        overlap = matching_terms(paper["title"] + " " + (paper["abstract"] or ""), terms)
        hint = ("requires_full_text_review" if paper["abstract"] and overlap else "insufficient_information")
        selected.append((record, overlap, hint))
    selected.sort(key=lambda item: (-len(item[1]), item[0]["primary"]["identifier"]))
    complete = all(any(result["status"] == "ok" for result in entry["provider_outcomes"]) for entry in audit)
    with corpus.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        _gap(db, identity, scope)
        changed = db.execute("UPDATE gap_search_runs SET status=?,searches=? WHERE id=? AND status='running'",
                             ("searched" if complete else "partial", json.dumps(audit), run_id)).rowcount
        if not changed:
            raise GapConflict("The search run was interrupted.")
        db.executemany(
            """INSERT INTO gap_counterexamples(run_id,discovery_record,matched_terms,screening_hint) VALUES(?,?,?,?)""",
            [(run_id, json.dumps(record), json.dumps(overlap), hint) for record, overlap, hint in selected],
        )
    return get_gap(corpus, identity, scope)


def challenge_samples(corpus, identity, scope):
    """Search other selected full-text samples and record their exact candidate passages."""
    with corpus.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        gap = _gap(db, identity, scope)
        if gap["source_claim_review"] == "rejected":
            raise GapConflict("The source claim has been rejected.")
        if db.execute("SELECT count(*) FROM gap_search_runs WHERE gap_id=?", (identity,)).fetchone()[0] >= MAX_RUNS:
            raise GapConflict("The hypothesis reached its search-run budget.")
        source_paper = gap["passage_id"].partition(".")[0]
        proposal = json.loads(gap["hypothesis"])
        query = " ".join(proposal["domain_terms"])
        matches = corpus.search(query, sorted(set(scope) - {source_paper}), None, LIMIT, connection=db)
        candidates = {}
        for passage in matches:
            paper_id = passage["paper_id"]
            title, = db.execute("SELECT title FROM papers WHERE id=?", (paper_id,)).fetchone()
            record = {"primary": {"title": title, "provider": "Selected sample corpus", "access": "local_full_text",
                                  "sample_evidence": passage}, "sources": []}
            overlap = sorted(set(_terms(passage["quote"])) & set(proposal["domain_terms"]))
            candidates.setdefault(paper_id, (json.dumps(record), json.dumps(overlap)))
        audit = [{"provider": "Selected sample corpus", "query": query, "provider_outcomes": [{"status": "ok"}],
                  "returned_groups": len(candidates), "has_more": False}]
        run_id = db.execute("INSERT INTO gap_search_runs(gap_id,status,searches,started_at) VALUES(?,'searched',?,?)",
                            (identity, json.dumps(audit), int(time()))).lastrowid
        db.executemany(
            """INSERT INTO gap_counterexamples(run_id,discovery_record,matched_terms,screening_hint)
               VALUES(?,?,?,'requires_full_text_review')""",
            [(run_id, record, terms) for record, terms in candidates.values()],
        )
    return get_gap(corpus, identity, scope)


def review_candidate(corpus, gap_id, scope, candidate_id, verdict, note, passage_id=None):
    requires_proof = verdict in {"direct_counterexample", "partial_counterexample"}
    with corpus.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        _gap(db, gap_id, scope)
        candidate = db.execute(
            """SELECT c.discovery_record FROM gap_counterexamples c JOIN gap_search_runs r ON r.id=c.run_id
               WHERE c.id=? AND r.gap_id=?""", (candidate_id, gap_id),
        ).fetchone()
        if not candidate:
            raise GapMissing("The candidate was not found in this hypothesis.")
        if requires_proof:
            record = json.loads(candidate["discovery_record"])
            sample = record["primary"].get("sample_evidence")
            if sample:
                evidence = db.execute("SELECT paper_id FROM passages WHERE id=?", (passage_id,)).fetchone()
                if not evidence or evidence["paper_id"] != sample["paper_id"] or evidence["paper_id"] not in scope:
                    raise ValueError("Select an exact passage from the candidate sample paper.")
            else:
                arxiv = {item["pdf_id"] for item in record["sources"] if item["pdf_id"]}
                evidence = db.execute(
                    """SELECT d.arxiv_id, p.paper_id FROM passages p JOIN ingestion_jobs j ON p.paper_id=j.paper_id
                       JOIN discovery_imports d ON d.job_id=j.id WHERE p.id=?
                       AND j.status IN ('completed','partially_completed')""", (passage_id,),
                ).fetchall()
                if not any(row["arxiv_id"] in arxiv and row["paper_id"] in scope for row in evidence):
                    raise ValueError("Direct and partial counterexamples require selected evidence from that candidate's verified preprint import.")
        elif passage_id:
            raise ValueError("Set a full-text passage only for a direct or partial counterexample.")
        db.execute("INSERT INTO gap_screening_reviews(candidate_id,verdict,note,passage_id) VALUES(?,?,?,?)",
                   (candidate_id, verdict, note, passage_id))
    return get_gap(corpus, gap_id, scope)


def review_gap(corpus, identity, scope, decision, note):
    with corpus.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        _gap(db, identity, scope)
        run = db.execute("SELECT id,status FROM gap_search_runs WHERE gap_id=? ORDER BY id DESC LIMIT 1", (identity,)).fetchone()
        if decision == "approve_within_scope" and (not run or run["status"] != "searched"):
            raise ValueError("A completed challenge search is required to review a gap as supported within scope.")
        db.execute("INSERT INTO gap_reviews(gap_id,decision,note,run_id) VALUES(?,?,?,?)",
                   (identity, decision, note, run["id"] if run else None))
    return get_gap(corpus, identity, scope)
