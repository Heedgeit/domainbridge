"""Small shared SQL adapter for SQLite and hosted PostgreSQL (Neon/Supabase).

SQLite remains the local default. PostgreSQL uses psycopg 3 plus a bounded pool;
queries in the existing storage layer keep qmark placeholders and are translated.
"""
from __future__ import annotations

import sqlite3
import threading
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


def normalize_postgres_url(url: str) -> str:
    """Normalize common provider URLs and require TLS for non-local PostgreSQL."""
    value = (url or "").strip()
    if value.startswith("postgres://"):
        value = "postgresql://" + value[len("postgres://"):]
    parts = urlsplit(value)
    if parts.scheme not in {"postgresql", "postgresql+psycopg"} or not parts.hostname:
        raise ValueError("DATABASE_URL must be a PostgreSQL connection URL (postgresql://...).")
    if parts.scheme == "postgresql+psycopg":
        parts = parts._replace(scheme="postgresql")
    host = parts.hostname.lower()
    local = host in {"localhost", "127.0.0.1", "::1"}
    query = parse_qsl(parts.query, keep_blank_values=True)
    if not local:
        current = next((v.lower() for k, v in query if k.lower() == "sslmode"), None)
        if current not in {"require", "verify-ca", "verify-full"}:
            query = [(k, v) for k, v in query if k.lower() != "sslmode"]
            query.append(("sslmode", "require"))
    return urlunsplit(parts._replace(query=urlencode(query)))


def qmark_to_format(sql: str) -> str:
    """Translate the project's simple `?` placeholders to psycopg `%s` placeholders."""
    # Project SQL contains no question marks inside SQL literals; keep this deliberately
    # tiny and auditable instead of pretending to be a general SQL parser.
    return sql.replace("?", "%s")


class _Rows:
    def __init__(self, rows, rowcount):
        self._rows = list(rows)
        self.rowcount = rowcount

    def fetchone(self):
        return self._rows.pop(0) if self._rows else None

    def fetchall(self):
        rows, self._rows = self._rows, []
        return rows

    def __iter__(self):
        return iter(self.fetchall())


class PostgresDatabase:
    """Thread-local checked-out connections from a small psycopg pool."""
    backend = "postgresql"

    def __init__(self, url, *, thread_local=True, max_size=8):
        try:
            import psycopg
            from psycopg.rows import dict_row
            from psycopg_pool import ConnectionPool
        except ImportError as exc:
            raise RuntimeError(
                "PostgreSQL storage needs psycopg with its pool extra. Install project requirements."
            ) from exc
        self._psycopg = psycopg
        self._local = threading.local()
        self._thread_local = thread_local
        conninfo = normalize_postgres_url(url)
        self._pool = ConnectionPool(
            conninfo=conninfo, min_size=1, max_size=max_size, timeout=10,
            kwargs={"row_factory": dict_row, "prepare_threshold": 0, "connect_timeout": 10},
            open=True,
        )

    def _connection(self):
        if not self._thread_local:
            conn = getattr(self, "_connection_instance", None)
            if conn is None or conn.closed:
                conn = self._pool.getconn()
                self._connection_instance = conn
            return conn
        conn = getattr(self._local, "connection", None)
        if conn is None or conn.closed:
            self._local.connection = self._pool.getconn()
            conn = self._local.connection
        return conn

    def execute(self, sql, params=()):
        conn = self._connection()
        try:
            cur = conn.execute(qmark_to_format(sql), params or ())
            if cur.description is not None:
                rows = cur.fetchall()
                # Release read-only transactions immediately. This keeps hosted poolers
                # from holding an idle transaction while the app is waiting for a learner.
                conn.commit()
                return _Rows(rows, cur.rowcount)
            return cur
        except Exception:
            conn.rollback()
            raise

    def executemany(self, sql, rows):
        conn = self._connection()
        try:
            return conn.cursor().executemany(qmark_to_format(sql), rows)
        except Exception:
            conn.rollback()
            raise

    def executescript(self, script):
        for statement in script.split(";"):
            if statement.strip():
                self.execute(statement)

    def commit(self):
        conn = self._connection()
        if not conn.closed:
            conn.commit()

    def rollback(self):
        conn = self._connection()
        if not conn.closed:
            conn.rollback()

    def release_current(self):
        conn = getattr(self._local, "connection", None) if self._thread_local else getattr(self, "_connection_instance", None)
        if conn is not None and not conn.closed:
            try:
                conn.commit()
            finally:
                self._pool.putconn(conn)
                if self._thread_local:
                    self._local.connection = None
                else:
                    self._connection_instance = None

    def close(self):
        self.release_current()
        self._pool.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        try:
            self.rollback() if exc_type else self.commit()
        finally:
            self.release_current()


def connect_sqlite(path, *, check_same_thread=False):
    conn = sqlite3.connect(path, check_same_thread=check_same_thread, timeout=30)
    conn.row_factory = sqlite3.Row
    return conn
