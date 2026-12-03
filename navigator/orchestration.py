"""Bounded evidence retrieval with selection traces and exact source anchors."""

import re
from collections import defaultdict, deque
from typing import Literal

from pydantic import BaseModel, Field

from navigator.providers import ProviderBudgetExceeded, ProviderFailure
from navigator.retrieval import RetrievalEngine
from navigator.store import Corpus, _passage

MAX_CANDIDATES = 25
MAX_EXPANSION_ANCHORS = 6
WORD = re.compile(r"[^\W_]+")
PATTERNS = (
    ("contradiction", r"\b(contradict\w*|conflict\w*|disagree\w*)\b"),
    ("comparison", r"\b(compar\w*|versus|vs|differ\w*)\b"),
    ("gap", r"\b(gap|future work|counterexample\w*|unexplored)\b"),
    ("limitation", r"\b(limitations?|weakness\w*|constraint\w*)\b"),
    ("numerical", r"\b(how many|how much|percentage|accuracy|numerical|results?|table|sample size)\b"),
    ("methodology", r"\b(method\w*|experiment\w*|procedure\w*|trained|setup)\b"),
    ("definition", r"\b(what is|define|definition|meaning)\b"),
    ("locator", r"^\s*(?:where\b|(?:on|in) (?:what|which) (?:page|section)\b)"),
)
SECTION_HINTS = {
    "definition": ("abstract", "introduction", "background"),
    "methodology": ("method", "setup", "experiment", "procedure"),
    "numerical": ("result", "evaluation", "metric"),
    "comparison": ("result", "experiment"),
    "contradiction": ("result", "discussion"),
    "limitation": ("limitation", "discussion", "future"),
    "gap": ("limitation", "discussion", "future"),
}
STOP = frozenset(
    "a an and are as at be been by can could did do does for from had has have how in is it its may of on or paper "
    "papers reported research should study studies that the their there these they this those to use used was were "
    "what when where which who why will with would tell me about please results result compare compared comparison "
    "different difference versus vs disagree disagreement conflict conflicts contradiction contradict accuracy supported "
    "dataset datasets method methods methodology experimental setup sample size percentage figure table limitation limitations "
    "future work gap gaps define definition meaning explain number numerical many much between using across".split()
)


class RetrievalOptions(BaseModel):
    adaptive: bool = False
    section_priority: bool = False
    balanced: bool = False
    deduplicate: bool = False
    neighbors: int = Field(default=0, ge=0, le=2)
    parent: bool = False
    caption_priority: bool = False
    rerank: bool = False
    decompose: bool = False


def classify(question: str) -> str:
    return next((kind for kind, regex in PATTERNS if re.search(regex, question, re.I)), "general")


def terms(text: str) -> set[str]:
    return {word for word in WORD.findall(text.casefold()) if word not in STOP}


def _clean_evidence(item: dict) -> str:
    quote = item["quote"].casefold()
    return " ".join(WORD.findall(quote)) or quote.strip()


def retrieve_base(corpus: Corpus, engine: RetrievalEngine | None, query: str, paper_ids: list[str] | None,
                  section: str | None, limit: int, mode: str, allow_external: bool) -> dict:
    args = (query, paper_ids, section, limit)
    if mode in {"baseline", "lexical"}:
        return {"requested_mode": mode, "effective_mode": mode, "matches": corpus.search(*args)}
    reason = "configuration_required" if engine is None else "external_consent_required"
    if engine is not None and allow_external:
        try:
            return engine.search(*args, mode)
        except ProviderBudgetExceeded:
            reason = "budget_exhausted"
        except ProviderFailure:
            reason = "provider_unavailable"
    return {"requested_mode": mode, "effective_mode": "lexical" if mode == "hybrid" else None,
            "reason": reason, "matches": corpus.search(*args) if mode == "hybrid" else []}


def _family_papers(corpus: Corpus, scope, title, author):
    if not title and not author:
        return scope
    args = []
    where = []
    if scope is not None:
        if not scope:
            return []
        where.append(f"id IN ({','.join('?' for _ in scope)})")
        args.extend(scope)
    if title:
        where.append("instr(lower(coalesce(title, '') || ' ' || filename), lower(?)) > 0")
        args.append(title)
    if author:
        where.append("instr(lower(coalesce(authors, '')), lower(?)) > 0")
        args.append(author)
    with corpus.connect() as db:
        rows = db.execute(f"SELECT id FROM papers WHERE {' AND '.join(where)} ORDER BY id LIMIT 101", args).fetchall()
    if len(rows) > 100:
        raise ValueError("Narrow the metadata filter or select up to 100 papers.")
    return [row["id"] for row in rows]


def _context(corpus: Corpus, anchors: list[dict], radius: int, parent: bool, section: str | None):
    if not anchors:
        return
    values = ",".join("(?, ?)" for _ in anchors)
    params = [value for anchor in anchors for value in (anchor["id"], anchor["paper_id"])]
    with corpus.connect() as db:
        rows = db.execute(
            f"""WITH requested(id, paper_id) AS (VALUES {values}),
                anchors AS MATERIALIZED (
                  SELECT p.id, p.paper_id, p.ordinal, p.section, p.page,
                    (SELECT ordinal FROM passages WHERE paper_id=p.paper_id AND ordinal<=p.ordinal
                      AND kind='heading' ORDER BY ordinal DESC LIMIT 1) AS heading,
                    (SELECT ordinal FROM passages WHERE paper_id=p.paper_id AND ordinal>p.ordinal
                      AND kind='heading' ORDER BY ordinal LIMIT 1) AS next_heading
                  FROM requested r JOIN passages p ON p.id=r.id AND p.paper_id=r.paper_id
                ),
                nearby AS MATERIALIZED (
                  SELECT a.id AS anchor_id, p.ordinal AS ordinal, p.id AS passage_id,
                         abs(p.ordinal-a.ordinal) AS distance, 0 AS extra, p.ordinal=a.heading AS is_parent
                  FROM anchors a JOIN passages p ON p.paper_id=a.paper_id
                  WHERE p.ordinal BETWEEN max(coalesce(a.heading, 1), a.ordinal-?)
                                      AND min(coalesce(a.next_heading-1, a.ordinal+?), a.ordinal+?)
                    AND p.ordinal<>a.ordinal AND p.section IS a.section
                    AND abs(p.page-a.page)<=(a.heading IS NOT NULL)
                ),
                expanded AS (
                  SELECT * FROM nearby
                  UNION ALL
                  SELECT a.id, p.ordinal, p.id, 0, 1, 1
                  FROM anchors a JOIN passages p ON p.paper_id=a.paper_id AND p.ordinal=a.heading
                  WHERE ? AND a.heading<>a.ordinal
                    AND NOT EXISTS (SELECT 1 FROM nearby n WHERE n.anchor_id=a.id AND n.ordinal=a.heading)
                )
                SELECT e.anchor_id, e.is_parent, e.extra, p.*, papers.filename
                FROM expanded e JOIN passages p ON p.id=e.passage_id
                  JOIN papers ON papers.id=p.paper_id
                ORDER BY e.extra, e.distance, e.ordinal""",
            [*params, radius, radius, radius, int(parent)],
        ).fetchall()
    by_anchor = defaultdict(list)
    for row in rows:
        if row["extra"] and section is not None and (
                row["section"] is None or row["section"].casefold() != section.casefold()):
            continue
        item = _passage(row)
        anchor_id = item.pop("anchor_id")
        relation = "section_parent" if item.pop("is_parent") else "neighbor"
        del item["extra"]
        by_anchor[anchor_id].append((item, relation))
    for anchor in anchors:
        for item, relation in by_anchor[anchor["id"]]:
            yield anchor["id"], item, relation


def _round_robin(items: list[dict]) -> list[dict]:
    groups = defaultdict(deque)
    for row in items:
        groups[row["paper_id"]].append(row)
    result = []
    while groups:
        for key in list(groups):
            result.append(groups[key].popleft())
            if not groups[key]:
                del groups[key]
    return result


def orchestrate(corpus: Corpus, engine: RetrievalEngine | None, *, question: str,
                paper_ids: list[str] | None, section: str | None, title: str | None = None,
                author: str | None = None, mode: Literal["baseline", "lexical", "dense", "hybrid"] = "lexical",
                limit: int = 10, allow_external: bool = False, options: RetrievalOptions,
                assistant=None) -> dict:
    scope = _family_papers(corpus, paper_ids, title, author)
    intent = classify(question)
    anchors = terms(question)
    reference_terms = " ".join(dict.fromkeys(word for word in WORD.findall(question.casefold()) if word in anchors))
    # Source-location questions value literal references and their local context.
    locate = options.adaptive and intent == "locator"
    query = reference_terms if options.adaptive and reference_terms and not locate else question
    depth = max(MAX_CANDIDATES, limit)
    base = retrieve_base(corpus, engine, query, scope, section, depth, mode, allow_external)
    found = {item["id"]: item for item in base["matches"]}
    trace = defaultdict(list, base.get("sources", {}))
    stages = [{"stage": base["effective_mode"] or mode, "state": base.get("reason") or "applied"}]
    for rank, item in enumerate(base["matches"], 1):
        stage = "rrf" if base["effective_mode"] == "hybrid" else "bm25"
        if stage == "rrf" or item["id"] not in trace:
            selection = {"stage": stage, "rank": rank}
            if stage == "bm25" and item.get("anchor_id"):
                selection.update(stage="explicit_callout", anchor_id=item["anchor_id"])
            trace[item["id"]].append(selection)

    refinements = []
    if options.decompose or options.rerank:
        if assistant is None:
            stages.append({"stage": "external_assistant", "state": "configuration_required"})
        elif not allow_external or not scope or not paper_ids:
            stages.append({"stage": "external_assistant", "state": "explicit_papers_and_consent_required"})
    can_use_assistant = assistant is not None and allow_external and bool(scope) and bool(paper_ids)
    budget = assistant.budget() if can_use_assistant and (options.decompose or options.rerank) else None
    if options.decompose and can_use_assistant:
        try:
            refinements = assistant.decompose(question, budget)
            stages.append({"stage": "decomposition", "state": "applied"})
        except ProviderFailure:
            stages.append({"stage": "decomposition", "state": "unavailable"})
    if options.adaptive and options.section_priority and anchors:
        hints = SECTION_HINTS.get(intent, ())
        if hints:
            refinements.append(f"{reference_terms} {hints[0]}")
    applied_refinements = list(dict.fromkeys(refinements))[:2]
    for refinement in applied_refinements:
        for rank, item in enumerate(corpus.search(refinement, scope, section, depth), 1):
            found.setdefault(item["id"], item)
            trace[item["id"]].append({"stage": "lexical_refinement", "rank": rank})

    candidates = list(found.values())
    if options.adaptive:
        candidates = [item for item in candidates if anchors.intersection(terms(item["quote"]))]
        stages.append({"stage": "topic_anchor", "state": "applied"})
    if options.section_priority or options.caption_priority:
        hints = SECTION_HINTS.get(intent, ())
        caption_kind = "table_caption" if intent == "numerical" else "figure_caption" if "figure" in question.casefold() else ""
        def priority(item):
            marks = []
            if options.section_priority and any(hint in (item["section"] or "").casefold() for hint in hints):
                marks.append("preferred_section")
            if options.caption_priority and item["kind"] == caption_kind:
                marks.append("source_caption")
            trace[item["id"]].extend({"stage": mark} for mark in marks)
            return -len(marks)
        candidates.sort(key=priority)
    if options.deduplicate:
        seen = set()
        unique = []
        for item in candidates:
            key = _clean_evidence(item)
            if key not in seen:
                seen.add(key)
                unique.append(item)
        candidates = unique
    if options.rerank and can_use_assistant and candidates:
        batch = candidates[:min(10, len(candidates))]
        try:
            order = assistant.rerank(question, batch, budget)
            candidates = [batch[index] for index in order] + candidates[len(batch):]
            for rank, index in enumerate(order, 1):
                trace[batch[index]["id"]].append({"stage": "external_rerank", "rank": rank})
            stages.append({"stage": "external_rerank", "state": "applied"})
        except ProviderFailure:
            stages.append({"stage": "external_rerank", "state": "unavailable"})
    if options.balanced and not locate:
        candidates = _round_robin(candidates)
        stages.append({"stage": "paper_round_robin", "state": "applied"})

    selected = candidates[:limit]
    domains = {item["paper_id"] for item in selected if item["kind"] != "heading"}
    sufficiency = "candidate" if domains else "insufficient"
    if domains and intent in {"comparison", "contradiction"} and len(domains) < 2:
        sufficiency = "partial"
    context = []
    if options.parent or options.neighbors:
        emitted = {item["id"] for item in selected}
        for anchor_id, item, relation in _context(
                corpus, selected[:MAX_EXPANSION_ANCHORS], options.neighbors, options.parent, section):
            if item["id"] in emitted:
                continue
            trace[item["id"]].append({"stage": relation, "anchor_id": anchor_id})
            context.append(item)
            emitted.add(item["id"])
        stages.append({"stage": "section_expansion", "state": "applied"})
    return {"mode": mode, "effective_mode": base["effective_mode"], "reason": base.get("reason"),
            "queries": [query, *applied_refinements],
            "intent": intent, "sufficiency": sufficiency,
            "matches": [item | {"selection": trace[item["id"]]} for item in selected],
            "context": [item | {"selection": trace[item["id"]]} for item in context], "stages": stages}
