
import pytest
from fastapi.testclient import TestClient

from evaluation.run import fixture_pdf
from navigator.admin import copy_corpus
from navigator.api import create_app
from navigator.pdf import parse_pdf
from navigator.reports import ReportDraft, inspect, save
from navigator.store import Corpus, fingerprint


def test_backup_restores_cited_report_without_replacing_existing_files(tmp_path):
    root = tmp_path / "private"
    root.mkdir(mode=0o700)
    source = Corpus(root / "library.sqlite3")
    source.initialize()
    pdf = fixture_pdf("The experiment used 12 calibration samples.")
    paper = fingerprint(pdf)
    source.save(paper, "backup fixture.pdf", pdf, parse_pdf(pdf))
    passage = source.search("calibration", [paper], None, 1)[0]["id"]
    report = save(source, ReportDraft(template="paper", title="Calibration", objective="Record samples", paper_ids=[paper]))
    backup = root / "backup.sqlite3"
    restored = root / "restored.sqlite3"
    with TestClient(create_app(source.path), base_url="http://localhost"):
        with pytest.raises(ValueError, match="Stop"):
            copy_corpus(source.path, backup)
        assert not backup.exists()
    original = source.path.read_bytes()
    copy_corpus(source.path, backup)
    with pytest.raises(FileExistsError):
        copy_corpus(source.path, backup)
    copy_corpus(backup, restored)
    assert source.path.read_bytes() == original
    with TestClient(create_app(restored), base_url="http://localhost") as client:
        assert client.get("/readyz").status_code == 200
        assert client.get(f"/api/evidence/{passage}").json()["paper_id"] == paper
        assert client.get(f"/api/evidence/{passage}/page.png").headers["content-type"] == "image/png"
        result = inspect(Corpus(restored), report["id"], [paper])
        assert result["citations"][0]["id"] == passage
    for path in (backup, restored):
        assert path.stat().st_mode & 0o077 == 0


def test_authenticated_backup_copy_keeps_membership_and_revokes_old_sessions(tmp_path, monkeypatch):
    from navigator import backup as backup_module
    from navigator.admin import provision_workspace
    from navigator.auth import AccountStore
    from navigator.backup import copy_authenticated
    from navigator.workspace_app import create_workspace_app
    from test_workspace_security import ORIGIN, PASSWORD, login

    root = tmp_path / "private"
    root.mkdir(mode=0o700)
    account = AccountStore(root / "auth")
    account.initialize()
    owner = account.create_account("alice", PASSWORD)
    outsider = account.create_account("bob", PASSWORD)
    workspace = provision_workspace(account, "alice", "Research recovery")
    other_workspace = provision_workspace(account, "bob", "Separate research")
    assert account.role(workspace, owner) == "owner"
    assert account.role(workspace, outsider) is None
    token = account.login("alice", PASSWORD, "fixture")
    corpus = Corpus(account.corpus_path(workspace))
    pdf = fixture_pdf("This restoration fixture measured 14 samples.")
    paper = fingerprint(pdf)
    corpus.save(paper, "authenticated fixture.pdf", pdf, parse_pdf(pdf))
    citation = corpus.search("restoration", [paper], None, 1)[0]["id"]
    report = save(corpus, ReportDraft(template="paper", title="Recovery report",
                                     objective="Record sample count", paper_ids=[paper]))
    second = Corpus(account.corpus_path(other_workspace))
    other_pdf = fixture_pdf("The unrelated workspace used optical instruments.")
    other_paper = fingerprint(other_pdf)
    second.save(other_paper, "second workspace.pdf", other_pdf, parse_pdf(other_pdf))
    other_citation = second.search("instruments", [other_paper], None, 1)[0]["id"]

    backup = root / "auth-backup"
    restore = root / "auth-restore"
    copy_authenticated(account.root, backup)
    copied = []

    def interrupted(source, target):
        copied.append(target)
        copy_corpus(source, target)
        if len(copied) == 2:
            raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(backup_module, "copy_corpus", interrupted)
        with pytest.raises(KeyboardInterrupt):
            copy_authenticated(backup, restore)
        assert len(copied) == 2 and not restore.exists()
    copy_authenticated(backup, restore)
    assert account.session(token) is not None
    restored = AccountStore(restore)
    assert restored.session(token) is None
    restored_corpus = Corpus(restored.corpus_path(workspace))
    assert inspect(restored_corpus, report["id"], [paper])["citations"][0]["id"] == citation
    for workspace_id in (workspace, other_workspace):
        with Corpus(restored.corpus_path(workspace_id)).connect() as db:
            assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            assert db.execute("PRAGMA foreign_key_check").fetchall() == []
    with TestClient(create_workspace_app(restore, ORIGIN, create_app), base_url=ORIGIN) as client:
        login(client, "bob")
        assert client.get(f"/w/{workspace}/api/evidence/{citation}").status_code == 404
        assert client.get(f"/w/{other_workspace}/api/evidence/{other_citation}").status_code == 200
        login(client, "alice")
        assert client.get(f"/w/{other_workspace}/api/evidence/{other_citation}").status_code == 404
        evidence = client.get(f"/w/{workspace}/api/evidence/{citation}")
        assert evidence.status_code == 200 and evidence.json()["paper_id"] == paper
