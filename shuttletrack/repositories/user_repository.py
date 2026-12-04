from ..models import User
from ..timeutil import to_db
from .base import BaseRepository


class UserRepository(BaseRepository):
    def find_by_id(self, user_id):
        return self._one("SELECT * FROM app_user WHERE user_id = ?", (user_id,), User)

    def find_by_email(self, email):
        return self._one("SELECT * FROM app_user WHERE email = ? COLLATE NOCASE", (email.strip(),), User)

    def create(self, full_name, email, password_hash, role, created_at):
        new_id = self.db.execute(
            "INSERT INTO app_user (full_name, email, password_hash, role, created_at) VALUES (?, lower(?), ?, ?, ?)",
            (full_name, email, password_hash, role, to_db(created_at)))
        return self.find_by_id(new_id)

    def record_failed_login(self, user_id, max_attempts, lock_until):
        """Increments the counter; at the limit the account is locked and the counter reset (FR-1.6)."""
        self.db.execute(
            """UPDATE app_user SET
                 locked_until    = CASE WHEN failed_attempts + 1 >= ? THEN ? ELSE locked_until END,
                 failed_attempts = CASE WHEN failed_attempts + 1 >= ? THEN 0 ELSE failed_attempts + 1 END
               WHERE user_id = ?""",
            (max_attempts, to_db(lock_until), max_attempts, user_id))
        return self.find_by_id(user_id)

    def record_successful_login(self, user_id, at):
        self.db.execute("UPDATE app_user SET failed_attempts = 0, locked_until = NULL, last_login = ? WHERE user_id = ?",
                        (to_db(at), user_id))

    def count_students(self):
        return self.db.scalar("SELECT count(*) FROM app_user WHERE role = 'STUDENT' AND is_active = 1")
