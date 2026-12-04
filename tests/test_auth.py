"""Acceptance tests UC-01 Register Account and UC-02 Log In (SRS §4.4.1 – 4.4.2)."""
import unittest

from tests.helpers import AppTestCase, Browser


def reg(b, email, password="Shuttle2026", confirm=None, name="Test Student"):
    b.get("/register")
    return b.post("/register", {"full_name": name, "email": email, "password": password,
                                "confirm_password": password if confirm is None else confirm})


class RegisterTest(AppTestCase):
    def test_tc_01_1_valid_registration(self):
        b = self.browser()
        r = reg(b, "ada@uncp.edu", name="Ada Lovelace")
        self.assertEqual(r.status_code, 302)
        self.assertIn("/login?email=ada@uncp.edu", r.headers["Location"])
        self.assertIn("Account created", Browser.text(b.get(r.headers["Location"])))
        row = self.db.one("SELECT role, password_hash FROM app_user WHERE email = 'ada@uncp.edu'")
        self.assertEqual(row["role"], "STUDENT")
        self.assertTrue(row["password_hash"].startswith("scrypt$"), "stored only as a salted hash")
        self.assertNotIn("Shuttle2026", row["password_hash"])
        self.assertEqual(b.login("ada@uncp.edu", "Shuttle2026").headers["Location"], "/")

    def test_tc_01_2_existing_email_rejected(self):
        r = reg(self.browser(), "STUDENT@uncp.edu")
        self.assertEqual(r.status_code, 400)
        self.assertIn("An account already exists for this e-mail", Browser.text(r))
        self.assertEqual(self.db.scalar("SELECT count(*) FROM app_user WHERE email = 'student@uncp.edu'"), 1)

    def test_tc_01_3_non_university_email(self):
        r = reg(self.browser(), "someone@gmail.com")
        self.assertEqual(r.status_code, 400)
        self.assertIn("Please use your university e-mail address.", Browser.text(r))
        self.assertIn('value="someone@gmail.com"', Browser.text(r), "4a keeps entered values")

    def test_uc01_4c_password_rules(self):
        self.assertIn("at least one digit", Browser.text(reg(self.browser(), "w@uncp.edu", "abcdefgh")))
        self.assertIn("at least 8 characters", Browser.text(reg(self.browser(), "s@uncp.edu", "ab1")))
        self.assertIn("Passwords do not match", Browser.text(reg(self.browser(), "m@uncp.edu", "Shuttle2026", "Shuttle2027")))

    def test_admin_accounts_cannot_be_registered(self):
        """BR-2: registration always creates students."""
        reg(self.browser(), "boss@uncp.edu")
        self.assertEqual(self.db.scalar("SELECT role FROM app_user WHERE email = 'boss@uncp.edu'"), "STUDENT")


class LoginTest(AppTestCase):
    def test_tc_02_1_role_home_pages(self):
        self.assertEqual(self.browser().login("student@uncp.edu", "Shuttle2026").headers["Location"], "/")
        r = self.browser().login("admin@uncp.edu", "Admin2026!")
        self.assertEqual(r.headers["Location"], "/admin/")
        cookie = r.headers.get("Set-Cookie")
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Strict", cookie)

    def test_uc02_4a_generic_message(self):
        wrong = self.browser().login("student@uncp.edu", "nope12345")
        ghost = self.browser().login("ghost@uncp.edu", "nope12345")
        self.assertEqual(wrong.status_code, 400)
        self.assertIn("Invalid e-mail or password.", Browser.text(wrong))
        self.assertIn("Invalid e-mail or password.", Browser.text(ghost))

    def test_tc_02_2_lockout_after_five_failures(self):
        b = self.browser()
        reg(b, "lock@uncp.edu")
        for _ in range(4):
            self.assertIn("Invalid e-mail or password", Browser.text(b.login("lock@uncp.edu", "wrong-pass1")))
        self.assertIn("Try again in 15 minutes", Browser.text(b.login("lock@uncp.edu", "wrong-pass1")))
        self.assertIn("Too many failed attempts", Browser.text(b.login("lock@uncp.edu", "Shuttle2026")),
                      "correct password refused during the lock")
        self.clock.advance(16)
        self.assertEqual(b.login("lock@uncp.edu", "Shuttle2026").status_code, 302, "lock expires")

    def test_tc_02_3_student_cannot_use_admin_functions(self):
        s = self.student()
        self.assertEqual(s.get("/admin/routes").status_code, 403)
        self.assertEqual(s.post("/admin/stops/new", {"name": "Hack"}).status_code, 403)
        self.assertEqual(s.post(f"/admin/routes/{self.route_id('A')}/disable", {"reason": "x"}).status_code, 403)

    def test_pages_and_api_require_login(self):
        b = self.browser()
        self.assertEqual(b.get("/").status_code, 302)
        self.assertEqual(b.get("/api/routes").status_code, 401)

    def test_fr_1_5_inactivity_timeout_slides(self):
        s = self.student()
        self.clock.advance(20)
        self.assertEqual(s.get("/").status_code, 200)
        self.clock.advance(25)
        self.assertEqual(s.get("/").status_code, 200, "25 min after the last request is fine")
        self.clock.advance(31)
        r = s.get("/")
        self.assertEqual(r.status_code, 302, "31 min of inactivity ends the session")
        self.assertIn("30 minutes of inactivity", Browser.text(s.get(r.headers["Location"])))

    def test_logout(self):
        s = self.student()
        s.post("/logout")
        self.assertEqual(s.get("/").status_code, 302)

    def test_login_form_carries_csrf_token_like_a_browser(self):
        import re
        b = self.browser()
        html = b.get("/login").get_data(as_text=True)
        token = re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)
        r = b.client.post("/login", data={"csrf_token": token, "email": "student@uncp.edu", "password": "Shuttle2026"})
        self.assertEqual(r.status_code, 302)
        html = b.get(f"/stops/{self.stop_id('Main Gate')}").get_data(as_text=True)
        self.assertRegex(html, r'name="csrf_token" value="[^"]+"', "forms in macros (log-out) carry the token")

    def test_csrf_token_required(self):
        s = self.student()
        r = s.client.post("/admin/stops/new", data={"name": "No token"})
        self.assertIn(r.status_code, (400, 403))


if __name__ == "__main__":
    unittest.main()
