import pytest

from core.database import normalize_postgres_url, qmark_to_format
from core.storage import Storage


def test_normalize_postgres_urls_adds_tls_for_remote_hosts():
    assert normalize_postgres_url("postgres://user:secret@db.example.org/app") == (
        "postgresql://user:secret@db.example.org/app?sslmode=require"
    )
    assert normalize_postgres_url("postgresql://u:p@db.example.org/app?sslmode=verify-full") == (
        "postgresql://u:p@db.example.org/app?sslmode=verify-full"
    )


def test_normalize_postgres_url_keeps_local_connection_plain():
    assert normalize_postgres_url("postgresql://user:secret@localhost/app") == (
        "postgresql://user:secret@localhost/app"
    )


@pytest.mark.parametrize("url", ["", "sqlite:///tmp/app.db", "postgresql:///missing-host"])
def test_reject_non_postgresql_or_incomplete_url(url):
    with pytest.raises(ValueError, match="DATABASE_URL"):
        normalize_postgres_url(url)


def test_qmark_translation_and_sqlite_storage_stay_compatible():
    assert qmark_to_format("SELECT * FROM members WHERE key=? AND domain_id=?") == (
        "SELECT * FROM members WHERE key=%s AND domain_id=%s"
    )
    storage = Storage(":memory:")
    assert storage.backend == "sqlite"
    storage.add_member({"key":"member", "alias":"Learner", "domain_id":"design", "role_id":"ux", "family":"", "tz":"Africa/Lagos", "time_of_day":"evening", "hours":4, "buddy_opt":True, "secret":"hash"})
    storage.complete_skill("member", "research")
    storage.complete_skill("member", "research")
    assert storage.completed_skills("member") == {"research"}
    invite_id = storage.add_invite("member", "other")
    assert invite_id and storage.get_invite(invite_id)["status"] == "pending"
