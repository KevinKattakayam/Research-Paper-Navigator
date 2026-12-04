"""Transactional registry for provenance already recorded by the research modules."""

from collections import defaultdict
from dataclasses import dataclass


@dataclass(frozen=True)
class Artifact:
    table: str
    kind: str
    identity: str = "r.id"
    joins: str = ""
    paper: str = ""


@dataclass(frozen=True)
class Dependency:
    table: str
    child: str
    parent: str
    child_ref: str
    parent_ref: str
    role: str
    joins: str = ""
    causal: bool = True


CELL_ID = "r.paper_id || '.layout1.grid.' || (g.key + 1) || '.' || json_extract(c.value,'$.row') || '.' || json_extract(c.value,'$.column')"
CELLS = (
    "JOIN json_each(r.layout,'$.grids') g JOIN json_each(g.value,'$.cells') c "
    "ON json_type(c.value,'$.bbox')='array' AND length(trim(json_extract(c.value,'$.text')))>0"
)
CANDIDATE_SCOPE = "JOIN gap_search_runs s ON s.id=r.run_id JOIN research_gap_scope p ON p.gap_id=s.gap_id"
COUNTER_REVIEW_SCOPE = "JOIN gap_counterexamples c ON c.id=r.candidate_id JOIN gap_search_runs s ON s.id=c.run_id"
ARTIFACTS = (
    Artifact("papers", "paper", paper="r.id"),
    Artifact("passages", "passage", paper="r.paper_id"),
    Artifact("paper_layouts", "table_cell", CELL_ID, CELLS, "r.paper_id"),
    Artifact("scientific_claims", "claim", paper="r.paper_id"),
    Artifact("claim_reviews", "claim_review", joins="JOIN scientific_claims c ON c.id=r.claim_id", paper="c.paper_id"),
    Artifact("claim_relationships", "claim_relationship"),
    Artifact("claim_comparisons", "comparison"),
    Artifact("comparison_reviews", "comparison_review"),
    Artifact("reproducibility_runs", "reproducibility", paper="r.paper_id"),
    Artifact("reproducibility_reviews", "reproducibility_review",
             joins="JOIN reproducibility_runs p ON p.id=r.run_id", paper="p.paper_id"),
    Artifact("numerical_runs", "calculation"),
    Artifact("research_gaps", "gap"),
    Artifact("gap_reviews", "gap_review"),
    Artifact("gap_counterexamples", "counterexample"),
    Artifact("gap_screening_reviews", "counterexample_review"),
    Artifact("stress_runs", "stress_test"),
    Artifact("stress_reviews", "stress_review"),
    Artifact("experiment_plans", "experiment"),
    Artifact("experiment_reviews", "experiment_review"),
    Artifact("impact_matrix_manifests", "synthesis"),
)

# Every downstream scope is recorded from its native scope or proof, never inferred from a user's selection.
EXTRA_SCOPES = (
    ("claim_relationships", "claim_relationship", "r.id", "c.paper_id",
     "JOIN scientific_claims c ON c.id IN (r.source_id,r.target_id)"),
    ("claim_comparisons", "comparison", "r.id", "c.paper_id",
     "JOIN scientific_claims c ON c.id IN (r.left_id,r.right_id)"),
    ("comparison_reviews", "comparison_review", "r.id", "c.paper_id",
     "JOIN claim_comparisons a ON a.id=r.comparison_id JOIN scientific_claims c ON c.id IN (a.left_id,a.right_id)"),
    ("reproducibility_reviews", "reproducibility_review", "r.id", "p.paper_id", "JOIN passages p ON p.id=r.passage_id"),
    ("numerical_dependencies", "calculation", "r.run_id", "r.paper_id", ""),
    ("research_gap_scope", "gap", "r.gap_id", "r.paper_id", ""),
    ("gap_reviews", "gap_review", "r.id", "s.paper_id", "JOIN research_gap_scope s ON s.gap_id=r.gap_id"),
    ("gap_counterexamples", "counterexample", "r.id", "p.paper_id", CANDIDATE_SCOPE),
    ("gap_screening_reviews", "counterexample_review", "r.id", "p.paper_id",
     COUNTER_REVIEW_SCOPE + " JOIN research_gap_scope p ON p.gap_id=s.gap_id"),
    ("gap_screening_reviews", "counterexample_review", "r.id", "p.paper_id", "JOIN passages p ON p.id=r.passage_id"),
    ("stress_papers", "stress_test", "r.run_id", "r.paper_id", ""),
    ("stress_reviews", "stress_review", "r.id", "p.paper_id", "JOIN stress_papers p ON p.run_id=r.run_id"),
    ("experiment_papers", "experiment", "r.plan_id", "r.paper_id", ""),
    ("experiment_reviews", "experiment_review", "r.id", "p.paper_id", "JOIN experiment_papers p ON p.plan_id=r.plan_id"),
    ("impact_matrix_manifests", "synthesis", "r.id", "p.value", "JOIN json_each(r.paper_ids) p"),
)
EDGES = (
    Dependency("passages", "passage", "paper", "r.id", "r.paper_id", "source_paper"),
    Dependency("paper_layouts", "table_cell", "paper", CELL_ID, "r.paper_id", "source_paper", CELLS),
    Dependency("scientific_claims", "claim", "paper", "r.id", "r.paper_id", "source_paper"),
    Dependency("claim_evidence", "claim", "passage", "r.claim_id", "r.passage_id", "cited_evidence"),
    Dependency("claim_context", "claim", "passage", "r.claim_id", "r.passage_id", "cited_evidence"),
    Dependency("claim_reviews", "claim_review", "claim", "r.id", "r.claim_id", "review_of", causal=False),
    Dependency("claim_relationships", "claim_relationship", "claim", "r.id", "r.source_id", "left_claim"),
    Dependency("claim_relationships", "claim_relationship", "claim", "r.id", "r.target_id", "right_claim"),
    Dependency("claim_comparisons", "comparison", "claim", "r.id", "r.left_id", "left_claim"),
    Dependency("claim_comparisons", "comparison", "claim", "r.id", "r.right_id", "right_claim"),
    Dependency("claim_comparisons", "comparison", "claim_review", "r.id", "v.value", "used_review",
               "JOIN json_each(r.result,'$.source_review_events') v"),
    Dependency("comparison_reviews", "comparison_review", "comparison", "r.id", "r.comparison_id", "review_of", causal=False),
    Dependency("reproducibility_runs", "reproducibility", "paper", "r.id", "r.paper_id", "source_paper"),
    Dependency("reproducibility_runs", "reproducibility", "claim", "r.id", "json_extract(v.value,'$.evidence.claim_id')",
               "used_claim", "JOIN json_each(r.snapshot,'$.items') v"),
    Dependency("reproducibility_runs", "reproducibility", "claim_review", "r.id",
               "json_extract(v.value,'$.evidence.claim_review_id')", "used_review", "JOIN json_each(r.snapshot,'$.items') v"),
    Dependency("reproducibility_sources", "reproducibility", "passage", "r.run_id", "r.passage_id", "cited_evidence"),
    Dependency("reproducibility_reviews", "reproducibility_review", "reproducibility", "r.id", "r.run_id", "review_of", causal=False),
    Dependency("reproducibility_reviews", "reproducibility_review", "passage", "r.id", "r.passage_id", "review_evidence"),
    Dependency("numerical_dependencies", "calculation", "passage", "r.run_id", "r.source_id", "operand"),
    Dependency("numerical_dependencies", "calculation", "table_cell", "r.run_id", "r.source_id", "operand"),
    Dependency("numerical_runs", "calculation", "claim", "r.id", "v.key", "used_claim",
               "JOIN json_each(r.snapshot,'$.compatibility.claim_revisions') v"),
    Dependency("numerical_runs", "calculation", "claim_review", "r.id", "v.value", "used_review",
               "JOIN json_each(r.snapshot,'$.compatibility.claim_revisions') v"),
    Dependency("research_gaps", "gap", "claim", "r.id", "r.claim_id", "originating_claim"),
    Dependency("research_gaps", "gap", "passage", "r.id", "r.passage_id", "cited_evidence"),
    Dependency("research_gap_scope", "gap", "paper", "r.gap_id", "r.paper_id", "corpus_member"),
    Dependency("gap_reviews", "gap_review", "gap", "r.id", "r.gap_id", "review_of", causal=False),
    Dependency("gap_counterexamples", "counterexample", "gap", "r.id", "s.gap_id", "candidate_for",
               "JOIN gap_search_runs s ON s.id=r.run_id", False),
    Dependency("gap_screening_reviews", "counterexample_review", "counterexample", "r.id", "r.candidate_id", "review_of", causal=False),
    Dependency("gap_screening_reviews", "counterexample_review", "passage", "r.id", "r.passage_id", "review_evidence"),
    Dependency("stress_papers", "stress_test", "paper", "r.run_id", "r.paper_id", "corpus_member"),
    Dependency("stress_sources", "stress_test", "passage", "r.run_id", "r.passage_id", "cited_evidence"),
    Dependency("stress_runs", "stress_test", "claim", "r.id", "v.key", "used_claim",
               "JOIN json_each(r.snapshot,'$.claim_revisions') v"),
    Dependency("stress_runs", "stress_test", "claim_review", "r.id", "v.value", "used_review",
               "JOIN json_each(r.snapshot,'$.claim_revisions') v"),
    Dependency("stress_runs", "stress_test", "gap", "r.id",
               "CASE WHEN json_extract(r.snapshot,'$.origin.kind') = 'gap_hypothesis' THEN json_extract(r.snapshot,'$.origin.id') END",
               "originating_gap"),
    Dependency("stress_runs", "stress_test", "reproducibility", "r.id", "json_extract(v.value,'$.assessment_id')",
               "used_assessment", "JOIN json_each(r.snapshot,'$.reporting_assessments') v"),
    Dependency("stress_runs", "stress_test", "claim_relationship", "r.id",
               "json_extract(v.value,'$.reviewed_relationship.id')", "used_relationship",
               "JOIN json_each(r.snapshot,'$.comparisons') v"),
    Dependency("stress_runs", "stress_test", "stress_test", "r.id", "r.previous_id", "previous_version", causal=False),
    Dependency("stress_reviews", "stress_review", "stress_test", "r.id", "r.run_id", "review_of", causal=False),
    Dependency("experiment_papers", "experiment", "paper", "r.plan_id", "r.paper_id", "corpus_member"),
    Dependency("experiment_sources", "experiment", "passage", "r.plan_id", "r.passage_id", "cited_evidence"),
    Dependency("experiment_plans", "experiment", "gap", "r.id", "r.gap_id", "originating_gap"),
    Dependency("experiment_plans", "experiment", "gap_review", "r.id",
               "json_extract(r.snapshot,'$.origin.stamp.human_review')", "used_review"),
    Dependency("experiment_plans", "experiment", "counterexample_review", "r.id",
               "json_extract(v.value,'$.screening_id')", "used_screening", "JOIN json_each(r.snapshot,'$.related_studies') v"),
    Dependency("experiment_plans", "experiment", "experiment", "r.id", "r.previous_id", "previous_version", causal=False),
    Dependency("experiment_reviews", "experiment_review", "experiment", "r.id", "r.plan_id", "review_of", causal=False),
    Dependency("impact_matrix_manifests", "synthesis", "paper", "r.id", "p.value", "corpus_member", "JOIN json_each(r.paper_ids) p"),
)

SCHEMA = (
    """CREATE TABLE impact_nodes (
        id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, native_id TEXT NOT NULL,
        born_after INTEGER NOT NULL, retired INTEGER NOT NULL DEFAULT 0 CHECK(retired IN (0,1))
    )""",
    "CREATE UNIQUE INDEX impact_current_key ON impact_nodes(kind,native_id) WHERE retired=0",
    """CREATE TABLE impact_scope (
        node_id INTEGER NOT NULL REFERENCES impact_nodes(id),
        paper_id TEXT NOT NULL, PRIMARY KEY(node_id,paper_id)
    ) WITHOUT ROWID""",
    "CREATE INDEX impact_scope_by_paper ON impact_scope(paper_id,node_id)",
    """CREATE TABLE impact_edges (
        child INTEGER NOT NULL REFERENCES impact_nodes(id), parent INTEGER NOT NULL REFERENCES impact_nodes(id),
        role TEXT NOT NULL, causal INTEGER NOT NULL CHECK(causal IN (0,1)), PRIMARY KEY(child,parent,role),
        CHECK(child<>parent)
    ) WITHOUT ROWID""",
    "CREATE INDEX impact_edges_parent ON impact_edges(parent,child)",
    """CREATE TABLE impact_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT, node_id INTEGER NOT NULL REFERENCES impact_nodes(id),
        cause TEXT NOT NULL, occurred_at TEXT NOT NULL DEFAULT(strftime('%Y-%m-%dT%H:%M:%fZ','now'))
    )""",
    "CREATE INDEX impact_event_node ON impact_events(node_id,id DESC)",
    """CREATE TABLE impact_reviews (
        id INTEGER PRIMARY KEY, node_id INTEGER NOT NULL REFERENCES impact_nodes(id), through_event INTEGER NOT NULL,
        decision TEXT NOT NULL CHECK(decision IN ('reviewed','recompute_requested')),
        created_at TEXT NOT NULL DEFAULT(strftime('%Y-%m-%dT%H:%M:%fZ','now'))
    )""",
    "CREATE INDEX impact_review_node ON impact_reviews(node_id,id DESC)",
    """CREATE TABLE impact_matrix_manifests (
        id TEXT PRIMARY KEY, paper_ids TEXT NOT NULL, inputs TEXT NOT NULL
    )""",
)


def _nodes(artifact):
    return (f"INSERT OR IGNORE INTO impact_nodes(kind,native_id,born_after) "
            f"SELECT '{artifact.kind}',{artifact.identity},(SELECT coalesce(max(id),0) FROM impact_events) "
            f"FROM {artifact.table} r {artifact.joins}")


def _scope(table, kind, ref, paper, joins):
    return (f"INSERT OR IGNORE INTO impact_scope(node_id,paper_id) SELECT n.id,{paper} "
            f"FROM {table} r {joins} JOIN impact_nodes n ON n.kind='{kind}' AND n.native_id={ref} AND n.retired=0")


def _edge(edge):
    return (f"INSERT OR IGNORE INTO impact_edges(child,parent,role,causal) "
            f"SELECT dst.id,src.id,'{edge.role}',{int(edge.causal)} FROM {edge.table} r {edge.joins} "
            f"JOIN impact_nodes dst ON dst.kind='{edge.child}' AND dst.native_id={edge.child_ref} AND dst.retired=0 "
            f"JOIN impact_nodes src ON src.kind='{edge.parent}' AND src.native_id={edge.parent_ref} AND src.retired=0")


def _event(kind, ref, reason):
    return (f"INSERT INTO impact_events(node_id,cause) SELECT id,'{reason}' FROM impact_nodes "
            f"WHERE kind='{kind}' AND native_id={ref} AND retired=0")


def _retire(artifact):
    # Existing content tables retain authority over privacy erasure. Tombstones hold identifiers only.
    match = (f"kind='{artifact.kind}' AND retired=0 AND native_id IN "
             f"(SELECT {artifact.identity} FROM {artifact.table} r {artifact.joins} WHERE r.rowid=old.rowid)")
    return (f"INSERT INTO impact_events(node_id,cause) SELECT id,'deleted' FROM impact_nodes WHERE {match}",
            f"UPDATE impact_nodes SET retired=1 WHERE {match}")


def install(db):
    for statement in SCHEMA:
        db.execute(statement)

    insert = defaultdict(list)
    for artifact in ARTIFACTS:
        insert[artifact.table].append(_nodes(artifact))
    for artifact in ARTIFACTS:
        if artifact.paper:
            insert[artifact.table].append(_scope(artifact.table, artifact.kind, artifact.identity, artifact.paper, artifact.joins))
    for table, kind, ref, paper, joins in EXTRA_SCOPES:
        insert[table].append(_scope(table, kind, ref, paper, joins))
    # The registry does not store semantic text, or materialize rows for missing historical references.
    for edge in EDGES:
        insert[edge.table].append(_edge(edge))
    insert["impact_matrix_manifests"].append(
        """INSERT OR IGNORE INTO impact_edges(child,parent,role,causal)
           SELECT d.id,s.id,'used_in_matrix',1 FROM impact_matrix_manifests r JOIN json_each(r.inputs) v
           JOIN impact_nodes d ON d.kind='synthesis' AND d.native_id=r.id AND d.retired=0
           JOIN impact_nodes s ON s.kind=json_extract(v.value,'$[0]') AND s.native_id=json_extract(v.value,'$[1]') AND s.retired=0"""
    )
    # Backfill all nodes before scope and edges, in the same transaction as the version change.
    for group in ("impact_nodes", "impact_scope", "impact_edges"):
        for statements in insert.values():
            for statement in statements:
                if statement.startswith(f"INSERT OR IGNORE INTO {group}("):
                    db.execute(statement)

    changed = (
        ("claim_reviews", "claim", "new.claim_id", "claim_review_changed"),
        ("claim_relationships", "claim", "new.source_id", "claim_relationship_changed"),
        ("claim_relationships", "claim", "new.target_id", "claim_relationship_changed"),
        ("comparison_reviews", "comparison", "new.comparison_id", "comparison_review_changed"),
        ("reproducibility_reviews", "reproducibility", "new.run_id", "reproducibility_review_changed"),
        ("gap_reviews", "gap", "new.gap_id", "gap_review_changed"),
        ("gap_screening_reviews", "gap", "(SELECT s.gap_id FROM gap_counterexamples c "
         "JOIN gap_search_runs s ON s.id=c.run_id WHERE c.id=new.candidate_id)", "counterexample_review_changed"),
        ("stress_reviews", "stress_test", "new.run_id", "conclusion_review_changed"),
        ("experiment_reviews", "experiment", "new.plan_id", "experiment_review_changed"),
        ("stress_runs", "stress_test", "new.previous_id", "superseded"),
        ("experiment_plans", "experiment", "new.previous_id", "superseded"),
    )
    insert_events = defaultdict(list)
    for table, kind, ref, reason in changed:
        insert_events[table].append(_event(kind, ref, reason))

    for table, statements in insert.items():
        body = [statement + " WHERE r.rowid=new.rowid" for statement in statements] + insert_events[table]
        db.execute(f"CREATE TRIGGER impact_add_{table} AFTER INSERT ON {table} BEGIN {'; '.join(body)}; END")
    for artifact in ARTIFACTS:
        db.execute(f"CREATE TRIGGER impact_remove_{artifact.table} BEFORE DELETE ON {artifact.table} "
                   + "BEGIN " + "; ".join(_retire(artifact)) + "; END")
    layout = next(artifact for artifact in ARTIFACTS if artifact.kind == "table_cell")
    replace_cells = [statement + " WHERE r.rowid=new.rowid" for statement in insert["paper_layouts"]]
    db.execute("CREATE TRIGGER impact_remove_replaced_cells BEFORE UPDATE OF layout ON paper_layouts "
               "WHEN old.layout <> new.layout BEGIN " + "; ".join(_retire(layout)) + "; END")
    db.execute("CREATE TRIGGER impact_add_replaced_cells AFTER UPDATE OF layout ON paper_layouts "
               "WHEN old.layout <> new.layout BEGIN " + "; ".join(replace_cells) + "; END")
    db.execute("CREATE TRIGGER impact_gap_search AFTER UPDATE OF status ON gap_search_runs "
               "WHEN old.status<>new.status BEGIN " + _event("gap", "new.gap_id", "counterexample_search_changed") + "; END")
    db.execute("CREATE TRIGGER impact_passage_revision AFTER UPDATE OF quote,bbox,page,extraction ON passages "
               "WHEN old.quote<>new.quote OR old.bbox<>new.bbox OR old.page<>new.page OR old.extraction<>new.extraction "
               "BEGIN " + _event("passage", "new.id", "passage_revised") + "; END")
    db.execute("""CREATE TRIGGER impact_fts_passage_revision AFTER UPDATE OF quote ON passages
                  WHEN old.quote<>new.quote BEGIN
                    INSERT INTO passage_fts(passage_fts,rowid,quote) VALUES('delete',old.rowid,old.quote);
                    INSERT INTO passage_fts(rowid,quote) VALUES(new.rowid,new.quote);
                  END""")
    db.execute("CREATE TRIGGER impact_claim_revision AFTER UPDATE OF statement ON scientific_claims "
               "WHEN old.statement<>new.statement BEGIN " + _event("claim", "new.id", "claim_revised") + "; END")
    db.execute("""CREATE TRIGGER impact_erase_claim_source BEFORE DELETE ON passages BEGIN
                  DELETE FROM scientific_claims WHERE id IN (
                       SELECT claim_id FROM claim_evidence WHERE passage_id=old.id
                       UNION SELECT claim_id FROM claim_context WHERE passage_id=old.id
                  );
              END""")
    # A review with a deleted proof can change the interpretation of the surviving hypothesis.
    db.execute("CREATE TRIGGER impact_counterexample_review_removed BEFORE DELETE ON gap_screening_reviews "
               "BEGIN " + _event("gap", "(SELECT s.gap_id FROM gap_counterexamples c JOIN gap_search_runs s ON s.id=c.run_id "
                                "WHERE c.id=old.candidate_id)", "counterexample_review_removed") + "; END")
    db.execute("CREATE TRIGGER impact_reporting_review_removed BEFORE DELETE ON reproducibility_reviews "
               "BEGIN " + _event("reproducibility", "old.run_id", "reproducibility_review_removed") + "; END")

    _backfill_changes(db)


def _backfill_changes(db):
    for table, kind, snapshot, path in (
        ("claim_comparisons", "comparison", "result", "$.source_review_events"),
        ("numerical_runs", "calculation", "snapshot", "$.compatibility.claim_revisions"),
        ("stress_runs", "stress_test", "snapshot", "$.claim_revisions"),
    ):
        db.execute(
            f"""INSERT INTO impact_events(node_id,cause)
                SELECT n.id,'historical_claim_review_changed' FROM {table} r
                JOIN impact_nodes n ON n.kind=? AND n.native_id=r.id
                WHERE EXISTS (
                    SELECT 1 FROM json_each(r.{snapshot},?) v
                    WHERE v.value IS NOT (SELECT max(id) FROM claim_reviews WHERE claim_id=v.key)
                )""", (kind, path),
        )
    for table, kind in (("stress_runs", "stress_test"), ("experiment_plans", "experiment")):
        db.execute(
            f"""INSERT INTO impact_events(node_id,cause)
                SELECT n.id,'superseded' FROM impact_nodes n
                WHERE n.kind=? AND EXISTS (SELECT 1 FROM {table} r WHERE r.previous_id=n.native_id)""", (kind,),
        )
    db.execute(
        """INSERT INTO impact_events(node_id,cause)
           SELECT n.id,'historical_gap_review_changed' FROM experiment_plans p
           JOIN impact_nodes n ON n.kind='experiment' AND n.native_id=p.id
           WHERE p.gap_id IS NOT NULL AND json_extract(p.snapshot,'$.origin.stamp.human_review')
                IS NOT (SELECT max(id) FROM gap_reviews WHERE gap_id=p.gap_id)"""
    )
