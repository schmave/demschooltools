from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from demschooltools.hashers import check_play_password, play_password_summary
from dst.admin import PlayPasswordHashWidget
from dst.models import User
from dst.test_utils import (
    create_admin_user,
    create_test_org,
    create_test_user,
    log_in_as,
)


class PlayPasswordTests(SimpleTestCase):
    def test_set_password_writes_hash_play_can_read(self):
        user = User()
        user.set_password("correct horse battery")

        # jBCrypt 0.4 (used by Play) only accepts bare "$2a$" hashes.
        self.assertTrue(user.password.startswith("$2a$"))
        self.assertTrue(user.has_usable_password())
        self.assertTrue(user.check_password("correct horse battery"))
        self.assertFalse(user.check_password("wrong"))

    def test_checks_hashes_made_by_jbcrypt(self):
        # Test vectors from jBCrypt's own test suite.
        self.assertTrue(
            check_play_password(
                "abc", "$2a$06$If6bvum7DFjUnE9p2uDeDu0YHzrHM6tf.iqN8.yx.jNN1ILEf7h0i"
            )
        )
        self.assertTrue(
            check_play_password(
                "", "$2a$06$DCq7YPn5Rq63x1Lad4cll.TV4S6ytwfsfvkgY8jIucDrjc8deX1s."
            )
        )
        self.assertFalse(
            check_play_password(
                "abd", "$2a$06$If6bvum7DFjUnE9p2uDeDu0YHzrHM6tf.iqN8.yx.jNN1ILEf7h0i"
            )
        )
        self.assertFalse(check_play_password("abc", "$2a$garbage"))

    def test_rejects_hashes_play_cannot_check(self):
        # Valid bcrypt for "abc", but with the "$2b$" prefix jBCrypt 0.4 rejects.
        self.assertFalse(
            check_play_password(
                "abc", "$2b$06$If6bvum7DFjUnE9p2uDeDu0YHzrHM6tf.iqN8.yx.jNN1ILEf7h0i"
            )
        )
        user = User(password="bcrypt$$2b$06$If6bvum7DFjUnE9p2uDeDu0YHzrHM6tf.iqN8")
        self.assertFalse(user.check_password("abc"))

    def test_unusable_password_is_empty_string(self):
        # Play treats an empty hashed_password as "password login not enabled".
        user = User()
        user.set_password("something long")
        user.set_unusable_password()
        self.assertEqual(user.password, "")
        self.assertFalse(user.has_usable_password())
        self.assertFalse(user.check_password(""))

        user.set_password(None)
        self.assertEqual(user.password, "")

    def test_admin_widget_summarizes_play_hash(self):
        encoded = "$2a$06$If6bvum7DFjUnE9p2uDeDu0YHzrHM6tf.iqN8.yx.jNN1ILEf7h0i"
        summary = play_password_summary(encoded)
        self.assertEqual(summary["algorithm"], "bcrypt $2a$")
        self.assertEqual(summary["work factor"], "06")

        context = PlayPasswordHashWidget().get_context("password", encoded, {})
        labels = [item["label"] for item in context["summary"]]
        self.assertEqual(labels, ["algorithm", "work factor", "salt", "hash"])
        self.assertNotIn(encoded[7:], str(context["summary"]))

        context = PlayPasswordHashWidget().get_context("password", "", {})
        self.assertEqual(context["summary"][0]["label"], "No password set.")


class AdminLoginTests(TestCase):
    def setUp(self):
        create_test_org()

    def test_admin_login_redirects_to_play_login(self):
        for method in (self.client.get, self.client.post):
            response = method("/admin/login/?next=/admin/")
            self.assertRedirects(response, "/login", fetch_redirect_response=False)

    def test_admin_sends_logged_out_users_to_play_login(self):
        response = self.client.get("/admin/", follow=True)
        self.assertEqual(response.redirect_chain[-1], ("/login", 302))


class AdminLogoutTests(TestCase):
    def test_admin_logout_logs_out_of_django_and_play(self):
        org = create_test_org()
        log_in_as(self.client, create_admin_user(org))
        self.assertEqual(self.client.get("/admin/").status_code, 200)
        self.assertIn("_auth_user_id", self.client.session)

        response = self.client.post("/admin/logout/")

        # Play's /logout clears PLAY_SESSION; without that the middleware
        # would log the user straight back in.
        self.assertRedirects(response, "/logout", fetch_redirect_response=False)
        self.assertNotIn("_auth_user_id", self.client.session)


class AdminSetPasswordTests(TestCase):
    def setUp(self):
        org = create_test_org()
        log_in_as(self.client, create_admin_user(org))
        self.target = create_test_user(org, "teacher@example.com", password="")

    def password_url(self):
        return reverse("admin:auth_user_password_change", args=[self.target.pk])

    def test_change_page_links_to_password_form(self):
        response = self.client.get(
            reverse("admin:dst_user_change", args=[self.target.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Set password")

    def test_set_password(self):
        response = self.client.get(self.password_url())
        self.assertEqual(response.status_code, 200)

        new_password = "a-much-better-password-42"
        response = self.client.post(
            self.password_url(),
            {"password1": new_password, "password2": new_password},
        )
        self.assertEqual(response.status_code, 302)

        self.target.refresh_from_db()
        self.assertTrue(self.target.password.startswith("$2a$"))
        self.assertTrue(check_play_password(new_password, self.target.password))

    def test_disable_password_login(self):
        self.target.set_password("a-much-better-password-42")
        self.target.save()

        response = self.client.post(
            self.password_url(),
            {"usable_password": "false", "unset-password": "1"},
        )
        self.assertEqual(response.status_code, 302)

        self.target.refresh_from_db()
        self.assertEqual(self.target.password, "")
