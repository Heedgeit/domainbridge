import pytest
from core import knowledge
from core.knowledge import KnowledgeBase, _public_url


def test_retrieval_only_returns_approved_documents(tmp_path):
    kb = KnowledgeBase(tmp_path / "knowledge.sqlite3")
    # Seed through the documented storage schema without making a network request.
    with kb._connect() as db:
        db.execute("""INSERT INTO documents(url,title,publisher,source_type,published_at,fetched_at,text,status)
            VALUES(?,?,?,?,?,?,?,?)""", ("https://example.org/guide", "A guide", "Example Institute", "research", "2026",
            "2026-12-19T00:00:00Z", "Accessible data analysis uses careful charts and clear explanations for learners.", "pending"))
    assert kb.retrieve("accessible data analysis") == []
    kb.set_status(1, "approved", "Checked against the publisher's source and corroborating material.")
    hits = kb.retrieve("accessible data analysis")
    assert len(hits) == 1
    assert hits[0]["publisher"] == "Example Institute"
    assert hits[0]["source_type"] == "research"
    assert hits[0]["url"] == "https://example.org/guide"
    assert "charts" in hits[0]["excerpt"]


def test_public_url_rejects_private_and_non_http_targets():
    for url in ("file:///etc/passwd", "http://127.0.0.1/", "http://10.0.0.2/", "https://user:pass@example.org/"):
        with pytest.raises(ValueError):
            _public_url(url)


def test_review_status_validation(tmp_path):
    kb = KnowledgeBase(tmp_path / "knowledge.sqlite3")
    with pytest.raises(ValueError):
        kb.set_status(3, "trusted")
    with pytest.raises(ValueError, match="review note"):
        kb.set_status(3, "approved")
