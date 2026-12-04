"""BaseRepository – parent of every data-access object.

Each subclass owns the SQL for one aggregate and returns entity objects, so
the service layer never sees SQL (NFR-QA-6). All SQL uses bound parameters.
"""


class BaseRepository:
    def __init__(self, db):
        self.db = db

    def _many(self, sql, params=(), entity=None):
        rows = self.db.query(sql, params)
        return [entity.from_row(r) for r in rows] if entity else rows

    def _one(self, sql, params=(), entity=None):
        row = self.db.one(sql, params)
        return entity.from_row(row) if (entity and row) else row
