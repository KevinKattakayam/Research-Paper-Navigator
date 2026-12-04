"""Local-only browser fixture for routed research desk UI acceptance."""

from datetime import UTC, datetime
from pathlib import Path
from runpy import run_path
from types import SimpleNamespace
from uuid import UUID, uuid4

from navigator.cloud_web import create_cloud_app
from navigator.cloud_workspaces import ResearchPaper, SearchCitation

PNG_FIXTURE = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000d49444154789c63606060f80f00010401005fe5c34b0000000049454e44ae426082"
)


def create_app(origin, png=PNG_FIXTURE):
    fixture = run_path(str(Path(__file__).with_name("test_cloud_web.py")))
    pdfs = fixture["Pdfs"]()
    root = fixture["WORKSPACE"]
    first = fixture["PAPER"]
    second = UUID(int=11)
    workspaces = fixture["Workspaces"]()
    history = []

    def conversation(operation, actor, workspace, **fields):
        assert actor.user == "owner-token" and workspace == root
        if operation == "history":
            return history
        if operation == "delete":
            history[:] = [row for row in history if row["thread_id"] != fields["target"]]
            return True
        thread = fields["parent_thread"] or str(uuid4())
        history.insert(0, {"thread_id": thread, "question": fields["question_text"],
                           "answer": fields["answer_text"], "citation_ids": fields["sources"],
                           "created_at": datetime.now(UTC).isoformat()})
        return thread

    pdfs.research_conversation = conversation
    papers = [
        ResearchPaper(id=digest * 64, document_id=document, title=title, filename="document.pdf",
                      authors=authors, doi=None, page_count=2, provenance="server_verified",
                      created_at=datetime(2026, 12, day, tzinfo=UTC))
        for digest, document, title, authors, day in (
            ("a", first, "Calibration field study", "Rivera and Singh", 3),
            ("b", second, "Independent replication", "Moretti and Tan", 2),
        )
    ]
    sources = [
        SearchCitation(id=f"{paper.id}.100.1", paper_id=paper.id, document_id=paper.document_id,
                       page=1, bbox=(1, 2, 40, 20), section="Methods", kind="text",
                       quote=quote, provenance="server_verified")
        for paper, quote in zip(papers, ("The random seed was 73.", "The results were documented."))
    ]
    pdfs.list_documents = lambda actor, workspace: [first, second] if actor.user == "owner-token" and workspace == root else None
    workspaces.research_papers = lambda token, workspace: papers if token == "owner-token" and workspace == root else []
    workspaces.reporting_sources = lambda token, workspace, identity: [
        row for row in sources if row.paper_id == identity and workspace == root and token == "owner-token"
    ]
    workspaces.search_selected_evidence = lambda token, workspace, query, scope: [
        row for row in sources if row.document_id in scope and workspace == root and token == "owner-token"
    ]
    workspaces.search_evidence = lambda token, workspace, query: sources if workspace == root and token == "owner-token" else []
    workspaces.citation = lambda token, workspace, identity: next(
        (row for row in sources if row.id == identity and workspace == root and token == "owner-token"), None,
    )
    import navigator.cloud_web as cloud_web
    cloud_web.render_stored_citation = lambda *args, **kwargs: png
    def discovery(actor, workspace, filters):
        assert workspace == root and filters.author == "Rivera" and filters.from_year == 2021
        return {"records": [{"primary": {
            "landing_url": "https://doi.org/10.1000/182",
            "title": "Calibration methods fixture",
            "authors": ["A. Rivera"], "publication_year": 2022, "doi": None, "venue": None,
            "abstract": "Authored abstract for browser acceptance.",
        }}], "providers": [{"status": "ok"}]}

    return create_cloud_app(fixture["Auth"](), workspaces, pdfs, origin=origin, lexical_enabled=True,
                            research_desk=True, preview_interpreter=Path("/fixture/python"),
                            discovery=SimpleNamespace(search=discovery), conversations_enabled=True)
