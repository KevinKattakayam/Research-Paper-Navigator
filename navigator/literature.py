"""Human-supervised review protocols, collection, screening and exact evidence."""

import csv
import io
import json
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from navigator.answers import DIRECTIVE
from navigator.discovery import PaperRecord, ProviderName, SearchFilters, merge
from navigator.impact import current_status, publish_node, signal
from navigator.store import fingerprint
from navigator.synthesis import MatrixRequest, build_matrix

STAGES = ("title", "abstract", "full_text")
MAX_CANDIDATES = 120
MAX_SEARCHES = 24
MAX_REVISIONS = 20
MAX_LINKED_PAPERS = 20
MAX_SYNTHESES = 60
Key = Annotated[int, Field(ge=1, le=2**53 - 1)]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
Statement = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1200)]
Notes = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1200)]
PaperID = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
PassageID = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}\.[0-9]{1,6}\.[1-9][0-9]{0,5}$")]
Stage = Literal["title", "abstract", "full_text"]
Decision = Literal["included", "excluded", "duplicate", "requires_full_text", "unresolved"]


class Protocol(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Label
    objectives: Statement
    questions: list[Statement] = Field(min_length=1, max_length=5)
    inclusion: list[Statement] = Field(min_length=1, max_length=12)
    exclusion: list[Statement] = Field(min_length=1, max_length=12)
    search_terms: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]] = Field(default_factory=list, max_length=6)
    strategy: Notes = ""
    from_year: int | None = Field(default=None, ge=1600, le=2100)
    to_year: int | None = Field(default=None, ge=1600, le=2100)
    providers: list[ProviderName] = Field(default_factory=lambda: ["crossref", "arxiv"], min_length=1, max_length=2)
    categories: list[Label] = Field(default_factory=list, max_length=12)
    final_stage: Stage = "full_text"
    extraction_fields: list[Label] = Field(default_factory=lambda: ["Methodology", "Dataset", "Numerical outcomes"], min_length=1, max_length=12)
    notes: Notes = ""

    @model_validator(mode="after")
    def validate_scope(self):
        if self.from_year and self.to_year and self.from_year > self.to_year:
            raise ValueError("The publication year range is reversed.")
        if len({name.casefold() for name in self.extraction_fields}) != len(self.extraction_fields):
            raise ValueError("Extraction fields must be distinct.")
        return self


class Revision(Protocol):
    previous_protocol_id: Key


class ProtocolUse(BaseModel):
    protocol_id: Key


class Search(ProtocolUse):
    term: Annotated[int, Field(ge=0, le=5)]
    page: Annotated[int, Field(ge=1, le=5)] = 1
    allow_external: Literal[True]


class Collect(ProtocolUse):
    history_id: Key


class LocalPapers(ProtocolUse):
    paper_ids: list[PaperID] = Field(min_length=1, max_length=10)


class Attach(ProtocolUse):
    paper_id: PaperID
    confirm_match: Literal[True]


class Import(ProtocolUse):
    confirm_authorized_download: Literal[True]


class Screening(ProtocolUse):
    stage: Stage
    decision: Decision
    reason: Statement
    supporting_information: Notes = ""
    categories: list[Label] = Field(default_factory=list, max_length=12)
    passage_id: PassageID | None = None
    duplicate_of: Key | None = None
    confirm: Literal[True]


class Extraction(ProtocolUse):
    field: Label
    state: Literal["reported", "unavailable"]
    passage_id: PassageID | None = None
    quote: Statement | None = None


class Synthesis(ProtocolUse):
    paper_ids: list[PaperID] = Field(min_length=2, max_length=5)


class MissingReview(LookupError):
    pass


class ReviewConflict(RuntimeError):
    pass


def _protocol(db, review_id, expected=None):
    row = db.execute("SELECT * FROM literature_protocols WHERE review_id=? ORDER BY revision DESC LIMIT 1", (review_id,)).fetchone()
    if not row:
        raise MissingReview("Literature review not found.")
    if expected is not None and row["id"] != expected:
        raise ReviewConflict("The review protocol changed. Reload it before recording decisions or searches.")
    return dict(row) | {"protocol": json.loads(row["protocol"])}


def _candidate(db, review_id, candidate_id):
    row = db.execute(
        """SELECT c.*,t.paper_id,t.basis,p.filename,p.title FROM literature_candidates c
           LEFT JOIN literature_texts t ON c.id=t.candidate_id LEFT JOIN papers p ON t.paper_id=p.id
           WHERE c.review_id=? AND c.id=?""", (review_id, candidate_id),
    ).fetchone()
    if not row:
        raise MissingReview("Candidate not found in this review.")
    return dict(row) | {"sources": json.loads(row["sources"])}


def _latest(db, identifier):
    row = db.execute("SELECT * FROM literature_screening WHERE candidate_id=? ORDER BY id DESC LIMIT 1", (identifier,)).fetchone()
    return dict(row) | {"categories": json.loads(row["categories"]), "source_basis": json.loads(row["source_basis"])} if row else None


def _scope(db, review_id):
    return [row[0] for row in db.execute("SELECT paper_id FROM literature_texts WHERE review_id=? ORDER BY paper_id", (review_id,))]


def _changed_review(db, review_id, cause):
    signal(db, "literature_review", review_id, cause)
    db.execute(
        """INSERT INTO impact_events(node_id,cause) SELECT n.id,'literature_review_changed'
           FROM impact_nodes n JOIN literature_syntheses s ON s.id=n.native_id
           WHERE n.kind='literature_synthesis' AND n.retired=0 AND s.review_id=?""", (review_id,),
    )


def _save_protocol(db, review_id, revision, protocol):
    identity = db.execute("INSERT INTO literature_protocols(review_id,revision,protocol) VALUES(?,?,?)",
                         (review_id, revision, protocol.model_dump_json())).lastrowid
    publish_node(db, "literature_protocol", identity, _scope(db, review_id))
    return _protocol(db, review_id)


def create(corpus, protocol):
    with corpus.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        identity = db.execute("INSERT INTO literature_reviews DEFAULT VALUES").lastrowid
        publish_node(db, "literature_review", identity, [])
        return _save_protocol(db, identity, 1, protocol)


def revise(corpus, review_id, request):
    with corpus.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        current = _protocol(db, review_id, request.previous_protocol_id)
        protocol = Protocol.model_validate(request.model_dump(exclude={"previous_protocol_id"}))
        if current["protocol"] == protocol.model_dump():
            return current
        if current["revision"] >= MAX_REVISIONS:
            raise ReviewConflict("This review reached its protocol revision limit.")
        signal(db, "literature_protocol", current["id"], "protocol_revised")
        signal(db, "literature_protocol", current["id"], "superseded")
        _changed_review(db, review_id, "protocol_revised")
        return _save_protocol(db, review_id, current["revision"] + 1, protocol)


def listing(corpus):
    with corpus.connect() as db:
        return [dict(row) for row in db.execute(
            """SELECT r.id,p.revision,json_extract(p.protocol,'$.title') AS title,p.created_at
               FROM literature_reviews r JOIN literature_protocols p
                ON p.id=(SELECT id FROM literature_protocols WHERE review_id=r.id ORDER BY revision DESC LIMIT 1)
               ORDER BY r.id DESC LIMIT 60"""
        )]


def _observations(sources):
    return {(item["provider"], item["identifier"]): item for item in sources}


def _matches(existing, incoming):
    left, right = _observations(existing), _observations(incoming)
    if left.keys() & right.keys():
        return True
    # Reuse discovery's provider/version-aware grouping and require full compatibility across known observations.
    pairs = [merge([PaperRecord.model_validate(a), PaperRecord.model_validate(b)])
             for a in left.values() for b in right.values()]
    if any(a["provider"] == b["provider"] and a["identifier"] != b["identifier"]
           for a in left.values() for b in right.values()):
        return False
    declared = {item["doi"] for item in [*left.values(), *right.values()] if item.get("doi")}
    return bool(pairs) and len(declared) <= 1 and any(len(pair) == 1 for pair in pairs)


def _capacity(db, review_id, table, cap):
    if db.execute(f"SELECT count(*) FROM {table} WHERE review_id=?", (review_id,)).fetchone()[0] >= cap:
        raise ReviewConflict("The review reached its collection limit.")


def collect(corpus, review_id, request, history_id=None):
    with corpus.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        _protocol(db, review_id)
        protocol_id = request.protocol_id
        # After an external call, archive results against the immutable protocol used for the call.
        if history_id is None:
            _protocol(db, review_id, protocol_id)
        elif not db.execute("SELECT 1 FROM literature_protocols WHERE id=? AND review_id=?",
                            (protocol_id, review_id)).fetchone():
            raise ReviewConflict("The original search protocol is unavailable.")
        history_id = history_id if history_id is not None else request.history_id
        previous = db.execute("SELECT * FROM literature_searches WHERE review_id=? AND history_id=?",
                              (review_id, history_id)).fetchone()
        if previous:
            return dict(previous) | {"already_collected": True}
        source = db.execute("SELECT * FROM discovery_history WHERE id=? AND operation='search'", (history_id,)).fetchone()
        if not source:
            raise MissingReview("Saved discovery search not found.")
        _capacity(db, review_id, "literature_searches", MAX_SEARCHES)
        filters, response = json.loads(source["filters"]), json.loads(source["results"])
        result = db.execute(
            """INSERT INTO literature_searches(review_id,protocol_id,history_id,strategy,filters,coverage,found,reused,searched_at)
               VALUES(?,?,?,?,?,?,?,0,?)""",
            (review_id, protocol_id, history_id, source["strategy"], source["filters"],
             json.dumps({"providers": response["providers"], "has_more": response.get("has_more", False)}),
             len(response["records"]), source["created_at"]),
        ).lastrowid
        known = {row["id"]: json.loads(row["sources"]) for row in db.execute(
            "SELECT id,sources FROM literature_candidates WHERE review_id=? ORDER BY id", (review_id,),
        )}
        reused = 0
        for group in response["records"]:
            observations = group["sources"]
            matches = [identity for identity, records in known.items() if _matches(records, observations)]
            if len(matches) == 1:
                candidate = matches[0]
                reused += 1
                updated = list((_observations(known[candidate]) | _observations(observations)).values())[:12]
                if updated != known[candidate]:
                    db.execute("UPDATE literature_candidates SET sources=? WHERE id=?", (json.dumps(updated), candidate))
                    known[candidate] = updated
            else:
                _capacity(db, review_id, "literature_candidates", MAX_CANDIDATES)
                candidate = db.execute("INSERT INTO literature_candidates(review_id,sources) VALUES(?,?)",
                                       (review_id, json.dumps(observations))).lastrowid
                known[candidate] = observations
            db.execute("INSERT OR IGNORE INTO literature_search_hits VALUES(?,?)", (result, candidate))
        db.execute("UPDATE literature_searches SET reused=? WHERE id=?", (reused, result))
        _changed_review(db, review_id, "review_collection_changed")
        return {"id": result, "history_id": history_id, "found": len(response["records"]), "reused": reused,
                "protocol_id": protocol_id, "filters": filters}


def search(corpus, provider, review_id, request):
    with corpus.connect() as db:
        protocol = _protocol(db, review_id, request.protocol_id)["protocol"]
        _capacity(db, review_id, "literature_searches", MAX_SEARCHES)
    if request.term >= len(protocol["search_terms"]):
        raise ReviewConflict("Choose a search term from this protocol.")
    filters = SearchFilters(query=protocol["search_terms"][request.term], providers=protocol["providers"],
                            from_year=protocol["from_year"], to_year=protocol["to_year"], page=request.page)
    result = provider.search(filters)
    return collect(corpus, review_id, request, result["history_id"])


def _attach(db, review_id, candidate_id, paper_id, basis, protocol_id):
    previous = db.execute("SELECT paper_id FROM literature_texts WHERE candidate_id=?", (candidate_id,)).fetchone()
    if previous:
        if previous[0] != paper_id:
            raise ReviewConflict("This candidate already has a different full-text version.")
        return False
    if not db.execute("SELECT 1 FROM papers WHERE id=?", (paper_id,)).fetchone():
        raise MissingReview("The selected paper is not in the local corpus.")
    if len(_scope(db, review_id)) >= MAX_LINKED_PAPERS:
        raise ReviewConflict("This review reached its linked full-text limit.")
    if db.execute("SELECT 1 FROM literature_texts WHERE review_id=? AND paper_id=?", (review_id, paper_id)).fetchone():
        raise ReviewConflict("This paper already belongs to another candidate in the review.")
    db.execute("INSERT INTO literature_texts VALUES(?,?,?,?)", (candidate_id, review_id, paper_id, basis))
    publish_node(db, "literature_protocol", protocol_id, [paper_id])
    publish_node(db, "literature_review", review_id, [paper_id])
    _changed_review(db, review_id, "review_full_text_linked")
    return True


def attach(corpus, review_id, candidate_id, request):
    with corpus.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        _protocol(db, review_id, request.protocol_id)
        candidate = _candidate(db, review_id, candidate_id)
        if candidate["local_ref"] and candidate["local_ref"] != request.paper_id:
            raise ReviewConflict("An uploaded candidate keeps its original paper fingerprint.")
        _attach(db, review_id, candidate_id, request.paper_id, "researcher_confirmed", request.protocol_id)


def add_local(corpus, review_id, request):
    with corpus.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        _protocol(db, review_id, request.protocol_id)
        for identity in dict.fromkeys(request.paper_ids):
            if db.execute("SELECT 1 FROM literature_texts WHERE review_id=? AND paper_id=?", (review_id, identity)).fetchone():
                continue
            candidate = db.execute("SELECT id FROM literature_candidates WHERE review_id=? AND local_ref=?",
                                   (review_id, identity)).fetchone()
            if candidate:
                identity_candidate = candidate[0]
            else:
                _capacity(db, review_id, "literature_candidates", MAX_CANDIDATES)
                identity_candidate = db.execute(
                    "INSERT INTO literature_candidates(review_id,local_ref) VALUES(?,?)", (review_id, identity),
                ).lastrowid
            _attach(db, review_id, identity_candidate, identity, "local_upload", request.protocol_id)


def _preprint(candidate):
    return next((source["pdf_id"] for source in candidate["sources"] if source["provider"] == "arxiv" and source["pdf_id"]), None)


def queue_import(corpus, provider, review_id, candidate_id, request):
    with corpus.connect() as db:
        _protocol(db, review_id, request.protocol_id)
        candidate = _candidate(db, review_id, candidate_id)
        if candidate["paper_id"]:
            raise ReviewConflict("The candidate already has an attached full-text paper.")
        pdf = _preprint(candidate)
    if pdf is None:
        raise ReviewConflict("This candidate has no supported open-access preprint to import.")
    return provider.queue_preprint(pdf)


def link_import(corpus, review_id, candidate_id, request):
    with corpus.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        _protocol(db, review_id, request.protocol_id)
        candidate = _candidate(db, review_id, candidate_id)
        pdf = _preprint(candidate)
        row = db.execute(
            """SELECT j.paper_id FROM discovery_imports i JOIN ingestion_jobs j ON j.id=i.job_id
               JOIN papers p ON p.id=j.paper_id WHERE i.arxiv_id=? AND j.status IN ('completed','partially_completed')
               ORDER BY j.rowid DESC LIMIT 1""", (pdf,),
        ).fetchone()
        if not row:
            raise ReviewConflict("No completed authorized import for this preprint. Check the ingestion queue.")
        return _attach(db, review_id, candidate_id, row[0], "verified_preprint", request.protocol_id)


def _citation(db, paper, identity):
    return db.execute(
        """SELECT s.id,s.paper_id,s.page,s.quote,s.extraction,p.filename FROM passages s
           JOIN papers p ON p.id=s.paper_id WHERE s.id=? AND s.paper_id=?""", (identity, paper),
    ).fetchone()


def _duplicate_target(db, review_id, candidate_id, target, protocol_id):
    seen = {candidate_id}
    while target is not None:
        if target in seen:
            raise ReviewConflict("The duplicate link would create a cycle.")
        seen.add(target)
        _candidate(db, review_id, target)
        latest = _latest(db, target)
        target = latest["duplicate_of"] if latest and latest["protocol_id"] == protocol_id else None


def screen(corpus, review_id, candidate_id, request, *, reviewer="local_researcher"):
    with corpus.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        current = _protocol(db, review_id, request.protocol_id)
        candidate = _candidate(db, review_id, candidate_id)
        if STAGES.index(request.stage) > STAGES.index(current["protocol"]["final_stage"]):
            raise ReviewConflict("This stage is outside the current protocol.")
        if request.decision == "included" and request.stage != current["protocol"]["final_stage"]:
            raise ReviewConflict("Final inclusion requires the last screening stage specified in the protocol.")
        if request.stage == "abstract" and not any(item["abstract"] for item in candidate["sources"]):
            raise ReviewConflict("No abstract is available. Use title screening or attach verified full text.")
        paper = candidate["paper_id"] if request.stage == "full_text" else None
        if request.stage == "full_text" and not paper:
            raise ReviewConflict("Attach the candidate's full text before full-text screening.")
        if request.passage_id and (not paper or not _citation(db, paper, request.passage_id)):
            raise MissingReview("The cited passage is outside the candidate's attached full text.")
        if (request.decision == "duplicate") != (request.duplicate_of is not None):
            raise ReviewConflict("Select the matching candidate only for a duplicate decision.")
        if request.duplicate_of:
            _duplicate_target(db, review_id, candidate_id, request.duplicate_of, request.protocol_id)
        if not set(request.categories).issubset(current["protocol"]["categories"]):
            raise ReviewConflict("Choose categories defined in this protocol.")
        basis = [{"provider": item["provider"], "identifier": item["identifier"], "title": item["title"],
                  "abstract": item["abstract"] if request.stage == "abstract" else None}
                 for item in candidate["sources"]] if request.stage != "full_text" else []
        identity = db.execute(
            """INSERT INTO literature_screening(candidate_id,protocol_id,stage,decision,reason,supporting_information,
               source_basis,categories,reviewer,paper_id,passage_id,duplicate_of) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            (candidate_id, request.protocol_id, request.stage, request.decision, request.reason,
             request.supporting_information, json.dumps(basis), json.dumps(list(dict.fromkeys(request.categories))),
             reviewer, paper, request.passage_id, request.duplicate_of),
        ).lastrowid
        _changed_review(db, review_id, "review_screening_changed")
        refs = [("literature_protocol", request.protocol_id, "applied_protocol")]
        if paper:
            refs.append(("paper", paper, "screened_full_text"))
        if request.passage_id:
            refs.append(("passage", request.passage_id, "screening_evidence"))
        publish_node(db, "literature_screening", identity, [candidate["paper_id"]] if candidate["paper_id"] else [], refs)
        return _latest(db, candidate_id)


def _status(db, candidate, latest, protocol_id):
    if latest is None:
        return "unscreened", False
    if latest["protocol_id"] != protocol_id:
        return "unresolved", True
    if latest["stage"] == "full_text" and (not latest["paper_id"] or latest["paper_id"] != candidate["paper_id"]):
        return "requires_full_text", True
    if latest["stage"] == "full_text":
        dependency = current_status(db, [candidate["paper_id"]], "literature_screening", latest["id"])
        if dependency and dependency["state"] in {"stale", "missing_source", "requires_review"}:
            return "unresolved", True
    return latest["decision"], False


def extract(corpus, review_id, candidate_id, request):
    with corpus.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        current = _protocol(db, review_id, request.protocol_id)
        candidate = _candidate(db, review_id, candidate_id)
        latest = _latest(db, candidate_id)
        if _status(db, candidate, latest, request.protocol_id)[0] != "included" or not candidate["paper_id"]:
            raise ReviewConflict("Include the candidate under the current protocol and attach its full text before extracting findings.")
        if request.field not in current["protocol"]["extraction_fields"]:
            raise ReviewConflict("This field is not in the current extraction protocol.")
        if request.state == "reported":
            source = _citation(db, candidate["paper_id"], request.passage_id)
            if not source or not request.quote or request.quote not in source["quote"] or DIRECTIVE.search(source["quote"]):
                raise ReviewConflict("Select an exact quote from this candidate's attached paper.")
        elif request.passage_id or request.quote:
            raise ReviewConflict("An unavailable field cannot assert or cite a finding.")
        identity = db.execute(
            "INSERT INTO literature_extractions(candidate_id,protocol_id,screening_id,field,state,passage_id,quote) VALUES(?,?,?,?,?,?,?)",
            (candidate_id, request.protocol_id, latest["id"], request.field, request.state, request.passage_id, request.quote),
        ).lastrowid
        _changed_review(db, review_id, "review_extraction_changed")
        refs = [("literature_screening", latest["id"], "inclusion_decision")]
        if request.passage_id:
            refs.append(("passage", request.passage_id, "cited_evidence"))
        publish_node(db, "literature_extraction", identity, [candidate["paper_id"]], refs)
        return {"id": identity, "state": request.state}


def _current_evidence(db, candidate, protocol, screening):
    if screening is None or not candidate["paper_id"]:
        return []
    rows = db.execute(
        """SELECT e.*,s.paper_id,s.page,s.extraction,s.quote AS stored_quote,p.filename
           FROM literature_extractions e
           LEFT JOIN passages s ON s.id=e.passage_id LEFT JOIN papers p ON p.id=s.paper_id
           WHERE e.candidate_id=? AND e.protocol_id=? AND e.screening_id=?
             AND e.id=(SELECT max(x.id) FROM literature_extractions x
                       WHERE x.candidate_id=e.candidate_id AND x.protocol_id=e.protocol_id
                         AND x.screening_id=e.screening_id AND x.field=e.field)
           ORDER BY e.field""", (candidate["id"], protocol, screening["id"]),
    ).fetchall()
    result = []
    for row in rows:
        item = {key: row[key] for key in ("id", "field", "state", "created_at")} | {"citation": None}
        if row["state"] == "reported":
            dependency = current_status(db, [candidate["paper_id"]], "literature_extraction", row["id"])
            if (row["paper_id"] == candidate["paper_id"] and row["quote"] in row["stored_quote"]
                    and (not dependency or dependency["state"] == "current")):
                item["citation"] = {key: row[key] for key in ("paper_id", "page", "filename", "quote", "extraction")}
                item["citation"]["id"] = row["passage_id"]
            else:
                item["state"] = "requires_reassessment"
        result.append(item)
    return result


def _views(db, review_id, current):
    rows = db.execute(
        """SELECT c.*,t.paper_id,t.basis,p.filename,p.title FROM literature_candidates c
           LEFT JOIN literature_texts t ON c.id=t.candidate_id LEFT JOIN papers p ON t.paper_id=p.id
           WHERE c.review_id=? ORDER BY c.id""", (review_id,),
    )
    result = []
    for row in rows:
        candidate = dict(row) | {"sources": json.loads(row["sources"])}
        metadata = max(candidate["sources"], key=lambda source: (bool(source["abstract"]), bool(source["pdf_id"])), default=None)
        local_title = candidate["title"]
        candidate["title"] = (metadata["title"] if metadata else
                              f"{local_title} ({candidate['filename']})" if local_title and candidate["filename"] else
                              candidate["filename"] or "Removed uploaded paper")
        candidate["abstract"] = metadata["abstract"] if metadata else None
        candidate["doi"] = metadata["doi"] if metadata else None
        candidate["has_import"] = bool(_preprint(candidate))
        candidate["access"] = ("linked_full_text" if candidate["paper_id"] else
                               "abstract_only" if candidate["abstract"] else "metadata_only")
        latest = _latest(db, candidate["id"])
        status, reassess = _status(db, candidate, latest, current["id"])
        result.append(candidate | {"screening": latest, "status": status, "needs_reassessment": reassess,
                                   "evidence": _current_evidence(db, candidate, current["id"], latest) if status == "included" else []})
    return result


def detail(corpus, review_id):
    with corpus.connect() as db:
        db.execute("BEGIN")
        current = _protocol(db, review_id)
        candidates = _views(db, review_id, current)
        searches = [dict(row) | {"filters": json.loads(row["filters"]), "coverage": json.loads(row["coverage"])}
                    for row in db.execute("SELECT * FROM literature_searches WHERE review_id=? ORDER BY id", (review_id,))]
        revisions = [dict(row) | {"protocol": json.loads(row["protocol"])} for row in db.execute(
            "SELECT * FROM literature_protocols WHERE review_id=? ORDER BY revision DESC", (review_id,),
        )]
        syntheses = [dict(row) | {"state": view["state"] if view else "unavailable"}
                     for row in db.execute(
                         """SELECT s.* FROM literature_syntheses s WHERE s.review_id=? ORDER BY s.rowid DESC LIMIT 20""",
                         (review_id,),
                     ) if (view := _synthesis_status(db, row))]
    counts = {value: sum(item["status"] == value for item in candidates)
              for value in ("unscreened", "included", "excluded", "duplicate", "requires_full_text", "unresolved")}
    reasons = {}
    categories = {}
    for item in candidates:
        if item["status"] == "excluded":
            reason = item["screening"]["reason"]
            reasons[reason] = reasons.get(reason, 0) + 1
        if item["status"] == "included":
            for category in item["screening"]["categories"]:
                categories[category] = categories.get(category, 0) + 1
    return {
        "current": current, "candidates": candidates, "revisions": revisions, "searches": searches,
        "syntheses": syntheses, "flow": counts | {"candidates": len(candidates), "collected_records": sum(r["found"] for r in searches),
                  "deduplicated_at_collection": sum(r["reused"] for r in searches),
                  "ever_screened": sum(bool(item["screening"]) for item in candidates),
                  "linked_full_text": sum(bool(item["paper_id"]) for item in candidates),
                  "abstract_only": sum(item["access"] == "abstract_only" for item in candidates)},
        "exclusion_reasons": reasons, "included_categories": categories,
        "limitations": ["Counts reflect the saved review and its current protocol.",
                        "External searches cover the recorded providers, pages and dates.",
                        "Inclusion is a researcher judgment. This review does not assert formal PRISMA compliance."],
    }


def _synthesis_status(db, row):
    scopes = [item[0] for item in db.execute(
        """SELECT s.paper_id FROM impact_scope s JOIN impact_nodes n ON n.id=s.node_id
           WHERE n.kind='literature_synthesis' AND n.native_id=? AND n.retired=0""", (row["id"],),
    )]
    return current_status(db, scopes, "literature_synthesis", row["id"]) if scopes else None


def history(corpus, review_id, candidate_id):
    with corpus.connect() as db:
        _candidate(db, review_id, candidate_id)
        return [dict(row) | {"source_basis": json.loads(row["source_basis"]), "categories": json.loads(row["categories"])}
                for row in db.execute(
            "SELECT * FROM literature_screening WHERE candidate_id=? ORDER BY id DESC LIMIT 60", (candidate_id,),
        )]


def synthesize(corpus, review_id, request):
    with corpus.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        current = _protocol(db, review_id, request.protocol_id)
        selected = sorted(set(request.paper_ids))
        candidates = [item for item in _views(db, review_id, current) if item["paper_id"] in selected and item["status"] == "included"]
        if len(selected) < 2 or len(candidates) != len(selected):
            raise ReviewConflict("Select two to five attached papers included under the current protocol.")
        matrix = build_matrix(corpus, MatrixRequest(paper_ids=selected), publish=True, connection=db)
        screening = [item["screening"]["id"] for item in candidates]
        extracted = [value["id"] for item in candidates for value in item["evidence"]]
        current_event = db.execute(
            """SELECT coalesce(max(e.id),0) FROM impact_events e JOIN impact_nodes n ON n.id=e.node_id
               WHERE n.kind='literature_review' AND n.native_id=?""", (review_id,),
        ).fetchone()[0]
        identifier = fingerprint(json.dumps([review_id, current["id"], matrix["id"], screening, extracted, current_event]).encode())
        if not db.execute("SELECT 1 FROM literature_syntheses WHERE id=?", (identifier,)).fetchone():
            _capacity(db, review_id, "literature_syntheses", MAX_SYNTHESES)
        db.execute("INSERT OR IGNORE INTO literature_syntheses(id,review_id,protocol_id,manifest_id) VALUES(?,?,?,?)",
                   (identifier, review_id, current["id"], matrix["id"]))
        refs = [("literature_review", review_id, "review_collection"), ("literature_protocol", current["id"], "applied_protocol"),
                ("synthesis", matrix["id"], "included_papers")]
        refs.extend(("literature_screening", value, "inclusion_decision") for value in screening)
        refs.extend(("literature_extraction", value, "reviewed_evidence") for value in extracted)
        publish_node(db, "literature_synthesis", identifier, selected, refs)
        return {"id": identifier, "matrix": matrix}


def csv_export(review):
    def safe(value):
        if isinstance(value, str) and (value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\r", "\n"))):
            return "'" + value
        return value

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Candidate", "Title", "DOI", "Access", "Review status", "Protocol version ID", "Stage", "Reason", "Categories",
                     "Extraction field", "Extraction state", "Paper ID", "Passage ID", "Page", "Quote"])
    for item in review["candidates"]:
        screening = item["screening"] or {}
        for evidence in item["evidence"] or [{}]:
            source = evidence.get("citation") or {}
            writer.writerow(map(safe, [item["id"], item["title"], item["doi"], item["access"], item["status"],
                                      screening.get("protocol_id"), screening.get("stage"), screening.get("reason"),
                                      " · ".join(screening.get("categories", [])),
                                      evidence.get("field"), evidence.get("state"), source.get("paper_id"), source.get("id"),
                                      source.get("page"), source.get("quote")]))
    return output.getvalue()
