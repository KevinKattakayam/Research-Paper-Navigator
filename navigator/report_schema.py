"""Report revisions store scope, attribution, and pointers to native evidence."""

SCHEMA = (
    """CREATE TABLE research_reports (
        id TEXT PRIMARY KEY, family TEXT NOT NULL, revision INTEGER NOT NULL,
        previous_id TEXT REFERENCES research_reports(id) ON DELETE SET NULL,
        title TEXT NOT NULL, objective TEXT NOT NULL, template TEXT NOT NULL,
        sections TEXT NOT NULL, interpretation TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT(strftime('%Y-%m-%dT%H:%M:%fZ','now')),
        UNIQUE(family,revision)
    )""",
    """CREATE TABLE report_papers (
        report_id TEXT NOT NULL REFERENCES research_reports(id) ON DELETE CASCADE,
        paper_id TEXT NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
        PRIMARY KEY(report_id,paper_id)
    ) WITHOUT ROWID""",
    "CREATE INDEX report_papers_erase ON report_papers(paper_id,report_id)",
    """CREATE TABLE report_inputs (
        report_id TEXT NOT NULL REFERENCES research_reports(id) ON DELETE CASCADE,
        node_id INTEGER NOT NULL REFERENCES impact_nodes(id), position INTEGER NOT NULL,
        PRIMARY KEY(report_id,node_id), UNIQUE(report_id,position)
    ) WITHOUT ROWID""",
    """CREATE TABLE report_citations (
        report_id TEXT NOT NULL REFERENCES research_reports(id) ON DELETE CASCADE,
        node_id INTEGER NOT NULL REFERENCES impact_nodes(id), position INTEGER NOT NULL,
        explicit INTEGER NOT NULL CHECK(explicit IN (0,1)),
        PRIMARY KEY(report_id,node_id), UNIQUE(report_id,position)
    ) WITHOUT ROWID""",
    "CREATE INDEX report_citations_by_node ON report_citations(node_id,report_id)",
    """CREATE TABLE report_reviews (
        id INTEGER PRIMARY KEY, report_id TEXT NOT NULL REFERENCES research_reports(id) ON DELETE CASCADE,
        decision TEXT NOT NULL CHECK(decision IN ('reviewed','request_revision')), note TEXT NOT NULL,
        reviewed_at TEXT NOT NULL DEFAULT(strftime('%Y-%m-%dT%H:%M:%fZ','now'))
    )""",
    "CREATE INDEX report_reviews_by_report ON report_reviews(report_id,id DESC)",
    """CREATE TRIGGER erase_reports_before_paper_delete BEFORE DELETE ON papers BEGIN
        DELETE FROM research_reports WHERE family IN (
            SELECT r.family FROM research_reports r JOIN report_papers p ON p.report_id=r.id WHERE p.paper_id=old.id
        );
    END""",
    """CREATE TRIGGER erase_reports_before_passage_delete BEFORE DELETE ON passages BEGIN
        DELETE FROM research_reports WHERE family IN (
            SELECT r.family FROM research_reports r JOIN report_citations c ON c.report_id=r.id
            JOIN impact_nodes n ON n.id=c.node_id WHERE n.kind='passage' AND n.native_id=old.id
        );
    END""",
    """CREATE TRIGGER retire_report_before_delete BEFORE DELETE ON research_reports BEGIN
        INSERT INTO impact_events(node_id,cause) SELECT id,'deleted'
            FROM impact_nodes WHERE kind='report' AND native_id=old.id AND retired=0;
        UPDATE impact_nodes SET retired=1 WHERE kind='report' AND native_id=old.id AND retired=0;
    END""",
)
