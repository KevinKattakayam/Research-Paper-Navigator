"""Versioned literature review records. PDF content remains in the corpus tables."""

SCHEMA = (
    """CREATE TABLE literature_reviews (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        created_at TEXT NOT NULL DEFAULT(strftime('%Y-%m-%dT%H:%M:%fZ','now'))
    )""",
    """CREATE TABLE literature_protocols (
        id INTEGER PRIMARY KEY AUTOINCREMENT, review_id INTEGER NOT NULL REFERENCES literature_reviews(id) ON DELETE CASCADE,
        revision INTEGER NOT NULL, protocol TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT(strftime('%Y-%m-%dT%H:%M:%fZ','now')),
        UNIQUE(review_id,revision)
    )""",
    """CREATE TABLE literature_searches (
        id INTEGER PRIMARY KEY AUTOINCREMENT, review_id INTEGER NOT NULL REFERENCES literature_reviews(id) ON DELETE CASCADE,
        protocol_id INTEGER NOT NULL REFERENCES literature_protocols(id), history_id INTEGER NOT NULL,
        strategy TEXT, filters TEXT NOT NULL, coverage TEXT NOT NULL, found INTEGER NOT NULL, reused INTEGER NOT NULL,
        searched_at TEXT NOT NULL, UNIQUE(review_id,history_id)
    )""",
    """CREATE TABLE literature_candidates (
        id INTEGER PRIMARY KEY AUTOINCREMENT, review_id INTEGER NOT NULL REFERENCES literature_reviews(id) ON DELETE CASCADE,
        sources TEXT NOT NULL DEFAULT '[]', local_ref TEXT, UNIQUE(review_id,local_ref)
    )""",
    "CREATE INDEX literature_candidates_review ON literature_candidates(review_id,id)",
    """CREATE TABLE literature_search_hits (
        search_id INTEGER NOT NULL REFERENCES literature_searches(id) ON DELETE CASCADE,
        candidate_id INTEGER NOT NULL REFERENCES literature_candidates(id) ON DELETE CASCADE,
        PRIMARY KEY(search_id,candidate_id)
    )""",
    """CREATE TABLE literature_texts (
        candidate_id INTEGER PRIMARY KEY REFERENCES literature_candidates(id) ON DELETE CASCADE,
        review_id INTEGER NOT NULL REFERENCES literature_reviews(id) ON DELETE CASCADE,
        paper_id TEXT NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
        basis TEXT NOT NULL CHECK(basis IN ('local_upload','researcher_confirmed','verified_preprint')),
        UNIQUE(review_id,paper_id)
    )""",
    """CREATE TABLE literature_screening (
        id INTEGER PRIMARY KEY AUTOINCREMENT, candidate_id INTEGER NOT NULL REFERENCES literature_candidates(id) ON DELETE CASCADE,
        protocol_id INTEGER NOT NULL REFERENCES literature_protocols(id), stage TEXT NOT NULL,
        decision TEXT NOT NULL, reason TEXT NOT NULL, supporting_information TEXT NOT NULL, source_basis TEXT NOT NULL,
        categories TEXT NOT NULL, reviewer TEXT NOT NULL,
        paper_id TEXT REFERENCES papers(id) ON DELETE SET NULL, passage_id TEXT REFERENCES passages(id) ON DELETE SET NULL,
        duplicate_of INTEGER REFERENCES literature_candidates(id),
        created_at TEXT NOT NULL DEFAULT(strftime('%Y-%m-%dT%H:%M:%fZ','now'))
    )""",
    "CREATE INDEX literature_screening_candidate ON literature_screening(candidate_id,id DESC)",
    """CREATE TABLE literature_extractions (
        id INTEGER PRIMARY KEY AUTOINCREMENT, candidate_id INTEGER NOT NULL REFERENCES literature_candidates(id) ON DELETE CASCADE,
        protocol_id INTEGER NOT NULL REFERENCES literature_protocols(id),
        screening_id INTEGER NOT NULL REFERENCES literature_screening(id) ON DELETE CASCADE,
        field TEXT NOT NULL, state TEXT NOT NULL,
        passage_id TEXT REFERENCES passages(id) ON DELETE CASCADE, quote TEXT,
        created_at TEXT NOT NULL DEFAULT(strftime('%Y-%m-%dT%H:%M:%fZ','now')),
        CHECK((state='reported' AND passage_id IS NOT NULL AND quote IS NOT NULL)
              OR (state='unavailable' AND passage_id IS NULL AND quote IS NULL))
    )""",
    "CREATE INDEX literature_extraction_candidate ON literature_extractions(candidate_id,protocol_id,field,id DESC)",
    """CREATE TABLE literature_syntheses (
        id TEXT PRIMARY KEY, review_id INTEGER NOT NULL REFERENCES literature_reviews(id) ON DELETE CASCADE,
        protocol_id INTEGER NOT NULL REFERENCES literature_protocols(id), manifest_id TEXT NOT NULL REFERENCES impact_matrix_manifests(id),
        created_at TEXT NOT NULL DEFAULT(strftime('%Y-%m-%dT%H:%M:%fZ','now'))
    )""",
    """CREATE TRIGGER literature_evidence_retired BEFORE DELETE ON literature_extractions BEGIN
        INSERT INTO impact_events(node_id,cause) SELECT id,'deleted' FROM impact_nodes
          WHERE kind='literature_extraction' AND native_id=old.id AND retired=0;
        UPDATE impact_nodes SET retired=1 WHERE kind='literature_extraction' AND native_id=old.id AND retired=0;
    END""",
    """CREATE TRIGGER literature_text_removed AFTER DELETE ON literature_texts BEGIN
        INSERT INTO impact_events(node_id,cause) SELECT id,'review_full_text_removed'
          FROM impact_nodes WHERE kind='literature_review' AND retired=0 AND native_id=old.review_id;
        INSERT INTO impact_events(node_id,cause) SELECT n.id,'literature_review_changed'
          FROM impact_nodes n JOIN literature_syntheses s ON s.id=n.native_id
          WHERE n.kind='literature_synthesis' AND n.retired=0 AND s.review_id=old.review_id;
    END""",
)
