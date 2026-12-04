"""Persistent workflow definitions, checkpoints, approvals and provider reservations."""

SCHEMA = (
    """CREATE TABLE research_workflows (
        id TEXT PRIMARY KEY, request_key TEXT UNIQUE, definition TEXT NOT NULL,
        status TEXT NOT NULL CHECK(status IN ('draft','awaiting_approval','queued','running','paused',
            'partially_completed','completed','failed','cancelled','blocked_configuration','blocked_budget')),
        deadline REAL, reason TEXT,
        created_at TEXT NOT NULL DEFAULT(strftime('%Y-%m-%dT%H:%M:%fZ','now')),
        updated_at TEXT NOT NULL DEFAULT(strftime('%Y-%m-%dT%H:%M:%fZ','now'))
    )""",
    "CREATE INDEX workflow_queue ON research_workflows(status,created_at,id)",
    """CREATE TABLE workflow_papers (
        workflow_id TEXT NOT NULL REFERENCES research_workflows(id) ON DELETE CASCADE,
        paper_id TEXT NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
        PRIMARY KEY(workflow_id,paper_id)
    ) WITHOUT ROWID""",
    "CREATE INDEX workflow_papers_by_paper ON workflow_papers(paper_id,workflow_id)",
    """CREATE TABLE workflow_passages (
        workflow_id TEXT NOT NULL REFERENCES research_workflows(id) ON DELETE CASCADE,
        passage_id TEXT NOT NULL REFERENCES passages(id) ON DELETE CASCADE,
        PRIMARY KEY(workflow_id,passage_id)
    ) WITHOUT ROWID""",
    "CREATE INDEX workflow_passages_by_source ON workflow_passages(passage_id,workflow_id)",
    """CREATE TABLE workflow_steps (
        workflow_id TEXT NOT NULL REFERENCES research_workflows(id) ON DELETE CASCADE,
        seq INTEGER NOT NULL, operation TEXT NOT NULL,
        state TEXT NOT NULL CHECK(state IN ('pending','running','completed','failed','cancelled')),
        attempts INTEGER NOT NULL DEFAULT 0, result TEXT, finished_at TEXT,
        PRIMARY KEY(workflow_id,seq)
    ) WITHOUT ROWID""",
    """CREATE TABLE workflow_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        workflow_id TEXT NOT NULL REFERENCES research_workflows(id) ON DELETE CASCADE,
        seq INTEGER, event TEXT NOT NULL, detail TEXT,
        created_at TEXT NOT NULL DEFAULT(strftime('%Y-%m-%dT%H:%M:%fZ','now'))
    )""",
    "CREATE INDEX workflow_history ON workflow_events(workflow_id,id DESC)",
    """CREATE TABLE workflow_approvals (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        workflow_id TEXT NOT NULL REFERENCES research_workflows(id) ON DELETE CASCADE,
        approved_profile TEXT NOT NULL, model TEXT NOT NULL, decision TEXT NOT NULL CHECK(decision='approved'),
        approved_at TEXT NOT NULL DEFAULT(strftime('%Y-%m-%dT%H:%M:%fZ','now'))
    )""",
    "CREATE INDEX workflow_approval_lookup ON workflow_approvals(workflow_id,id DESC)",
    """CREATE TABLE workflow_calls (
        workflow_id TEXT NOT NULL REFERENCES research_workflows(id) ON DELETE CASCADE,
        seq INTEGER NOT NULL, usage_id INTEGER NOT NULL UNIQUE REFERENCES provider_usage(id),
        approval_id INTEGER NOT NULL REFERENCES workflow_approvals(id) ON DELETE CASCADE,
        input_bound INTEGER NOT NULL, output_bound INTEGER NOT NULL, output_tokens INTEGER,
        PRIMARY KEY(workflow_id,seq)
    ) WITHOUT ROWID""",
    """CREATE TRIGGER erase_workflows_before_paper_delete BEFORE DELETE ON papers BEGIN
        DELETE FROM research_workflows WHERE id IN (
            SELECT workflow_id FROM workflow_papers WHERE paper_id=old.id
        );
    END""",
    """CREATE TRIGGER erase_workflows_before_passage_delete BEFORE DELETE ON passages BEGIN
        DELETE FROM research_workflows WHERE id IN (
            SELECT workflow_id FROM workflow_passages WHERE passage_id=old.id
        );
    END""",
    """CREATE TRIGGER retire_workflow_before_delete BEFORE DELETE ON research_workflows BEGIN
        INSERT INTO impact_events(node_id,cause) SELECT id,'deleted'
            FROM impact_nodes WHERE kind='workflow' AND native_id=old.id AND retired=0;
        UPDATE impact_nodes SET retired=1 WHERE kind='workflow' AND native_id=old.id AND retired=0;
    END""",
)
