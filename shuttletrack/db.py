"""Database access wrapper around sqlite3.

Every statement uses bound parameters ("?") – values are never formatted into
SQL text (NFR-SE-4). One connection per thread; `transaction()` groups
several statements so they commit or roll back together.
"""
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

SCHEMA_FILE = Path(__file__).with_name("schema.sql")


class Database:
    def __init__(self, path):
        self.path = path
        self._local = threading.local()
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)

    def connection(self):
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(self.path, isolation_level=None, check_same_thread=False, timeout=10)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            if self.path != ":memory:":
                conn.execute("PRAGMA journal_mode = WAL")
            self._local.conn = conn
            self._local.depth = 0
        return conn

    # ---- queries
    def query(self, sql, params=()):
        return [dict(r) for r in self.connection().execute(sql, params).fetchall()]

    def one(self, sql, params=()):
        row = self.connection().execute(sql, params).fetchone()
        return dict(row) if row else None

    def scalar(self, sql, params=()):
        row = self.connection().execute(sql, params).fetchone()
        return row[0] if row else None

    def execute(self, sql, params=()):
        """Runs INSERT/UPDATE/DELETE; returns lastrowid for inserts, rowcount otherwise."""
        cur = self.connection().execute(sql, params)
        return cur.lastrowid if sql.lstrip().upper().startswith("INSERT") else cur.rowcount

    @contextmanager
    def transaction(self):
        conn = self.connection()
        outer = self._local.depth == 0
        if outer:
            conn.execute("BEGIN IMMEDIATE")
        self._local.depth += 1
        try:
            yield self
            self._local.depth -= 1
            if outer:
                conn.execute("COMMIT")
        except BaseException:
            self._local.depth -= 1
            if outer:
                conn.execute("ROLLBACK")
            raise

    def create_schema(self):
        self.connection().executescript(SCHEMA_FILE.read_text())

    def close(self):
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            conn.close()
            self._local.conn = None
