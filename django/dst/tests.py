from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from demschooltools.hashers import check_play_password, play_password_summary
from dst.admin import PlayPasswordHashWidget
from dst.models import Chapter, Entry, ManualChange, Organization, Section, User
from dst.org_config import get_org_config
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


class CreateTestOrgTests(TestCase):
    def test_rejects_name_without_org_config(self):
        with self.assertRaises(ValueError):
            create_test_org(name="Not A Configured School")


def create_entry(org: Organization, title: str = "No running", **fields) -> Entry:
    chapter = Chapter.objects.create(organization=org, num="1", title="Safety")
    section = Section.objects.create(chapter=chapter, num="A", title="Indoors")
    return Entry.objects.create(
        section=section, num="3", title=title, content="Walk inside.", **fields
    )


class EntryHistoryTests(TestCase):
    def setUp(self):
        self.org = create_test_org()
        self.user = create_test_user(self.org, "staff@example.com")
        log_in_as(self.client, self.user)

    def test_shows_changes_in_order_under_current_name(self):
        entry = create_entry(self.org, title="No running")
        ManualChange.objects.create(
            entry=entry,
            was_created=True,
            new_num="1A.3",
            new_title="No sprinting",
            new_content="FIRST VERSION",
            user=self.user,
        )
        ManualChange.objects.create(
            entry=entry,
            old_num="1A.3",
            old_title="No sprinting",
            old_content="FIRST VERSION",
            new_num="1A.3",
            new_title="No running",
            new_content="SECOND VERSION",
        )

        response = self.client.get(f"/viewEntryHistory/{entry.id}")

        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn("Changes to <i>1A.3 No running</i>", content)
        self.assertLess(content.index("No sprinting"), content.index("SECOND VERSION"))
        # The date filter form belongs only to the whole-manual changes page.
        self.assertNotIn('name="begin_date"', content)

    def test_entry_without_changes_says_so(self):
        entry = create_entry(self.org)

        response = self.client.get(f"/viewEntryHistory/{entry.id}")

        self.assertContains(response, "1A.3 No running")
        self.assertContains(response, "No changes to this entry have been recorded.")

    def test_deleted_entry_history_can_be_viewed(self):
        entry = create_entry(self.org, deleted=True)

        response = self.client.get(f"/viewEntryHistory/{entry.id}")

        self.assertContains(response, "1A.3 No running")

    def test_entry_of_another_organization_is_not_found(self):
        other_org = Organization.objects.create(name="Other School")
        entry = create_entry(other_org, title="Secret rule")
        ManualChange.objects.create(
            entry=entry, was_created=True, new_num="1A.3", new_title="Secret rule"
        )

        response = self.client.get(f"/viewEntryHistory/{entry.id}")

        self.assertEqual(response.status_code, 404)
        self.assertNotIn("Secret rule", response.content.decode())

    def test_missing_entry_is_not_found(self):
        response = self.client.get("/viewEntryHistory/999999")

        self.assertEqual(response.status_code, 404)

    def test_logged_out_user_is_sent_to_login(self):
        entry = create_entry(self.org)
        self.client.cookies.clear()

        response = self.client.get(f"/viewEntryHistory/{entry.id}")

        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].startswith("/login"))

    def test_chapter_page_links_to_entry_history(self):
        entry = create_entry(self.org)

        response = self.client.get(f"/viewChapter/{entry.section.chapter_id}")

        self.assertContains(response, f'href="/viewEntryHistory/{entry.id}"')


class RequestOrgTests(TestCase):
    """Templates and views read the organization from request.org/org_config."""

    def setUp(self):
        self.org = create_test_org()
        self.org.short_name = "Sandbox School"
        self.org.show_roles = False
        self.org.save()

    def test_middleware_sets_org_for_logged_in_user(self):
        log_in_as(self.client, create_test_user(self.org, "staff@example.com"))

        request = self.client.get("/viewManual").wsgi_request

        self.assertEqual(request.org, self.org)
        self.assertIs(request.org_config, get_org_config(self.org))

    def test_middleware_sets_org_for_anonymous_user(self):
        response = self.client.get("/viewManual")

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.wsgi_request.org, self.org)
        self.assertIs(response.wsgi_request.org_config, get_org_config(self.org))

    def test_manual_page_uses_org_and_org_config(self):
        log_in_as(self.client, create_test_user(self.org, "staff@example.com"))

        content = self.client.get("/viewManual").content.decode()

        # view_manual_toc.html, rendered with render_to_string
        self.assertIn("<h1>Sandbox School Lawbook</h1>", content)
        # main.html
        self.assertIn('<a href="/viewManual">Lawbook</a>', content)
        self.assertNotIn('href="/roles/index"', content)

    def test_org_flag_changes_take_effect_without_restart(self):
        log_in_as(self.client, create_test_user(self.org, "staff@example.com"))
        self.assertNotIn(
            'href="/roles/index"', self.client.get("/viewManual").content.decode()
        )

        Organization.objects.filter(id=self.org.id).update(show_roles=True)

        self.assertIn(
            'href="/roles/index"', self.client.get("/viewManual").content.decode()
        )
