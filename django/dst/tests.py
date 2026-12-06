import io
import json
import zipfile
from datetime import date, time, timedelta

from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from custodia.views import get_start_of_school_year
from demschooltools.hashers import check_play_password, play_password_summary
from dst import attendance_test_data
from dst.admin import PlayPasswordHashWidget
from dst.attendance_views import AttendanceStats, add_years, calculate_hours
from dst.html_tables import (
    columns_by_header,
    csv_files_in_zip,
    drop_csv_rows_for,
    match_java_blank_first_cell,
    match_java_divide_by_zero,
    match_java_widened_floats,
    parse_tables,
)
from dst.models import (
    AttendanceDay,
    AttendanceRule,
    AttendanceWeek,
    Chapter,
    Entry,
    ManualChange,
    Organization,
    Person,
    Section,
    Tag,
    User,
)
from dst.org_config import get_org_config
from dst.templatetags.dst_tags import format_as_percent, format_number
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


class AttendanceHoursTests(SimpleTestCase):
    def make_day(self, **fields):
        fields.setdefault("start_time", time(9, 0))
        fields.setdefault("end_time", time(15, 0))
        return AttendanceDay(person_id=1, day=date(2025, 9, 1), **fields)

    def test_hours_without_off_campus_time(self):
        self.assertEqual(calculate_hours(self.make_day()), 6.0)

    def test_subtracts_off_campus_time_less_exempted_minutes(self):
        day = self.make_day(
            off_campus_departure_time=time(11, 0),
            off_campus_return_time=time(12, 0),
            off_campus_minutes_exempted=30,
        )
        self.assertEqual(calculate_hours(day), 5.5)

    def test_exempted_minutes_never_add_hours(self):
        day = self.make_day(
            off_campus_departure_time=time(11, 0),
            off_campus_return_time=time(11, 15),
            off_campus_minutes_exempted=60,
        )
        self.assertEqual(calculate_hours(day), 6.0)

    def test_missing_or_backwards_times_count_as_zero(self):
        self.assertEqual(calculate_hours(self.make_day(end_time=None)), 0.0)
        self.assertEqual(calculate_hours(self.make_day(end_time=time(8, 0))), 0.0)

    def test_keeps_milliseconds_like_java(self):
        day = self.make_day(
            start_time=time(9, 0, 0, 500000), end_time=time(9, 0, 1, 999999)
        )
        self.assertAlmostEqual(calculate_hours(day), 1.499 / 3600)

    def test_format_number_matches_java(self):
        # Java's String.format("%,.1f") rounds halves up and adds separators.
        self.assertEqual(format_number(35.55), "35.6")
        self.assertEqual(format_number(1127.94), "1,127.9")
        self.assertEqual(format_number(0), "0.0")
        self.assertEqual(format_as_percent(0.8125), "81.3%")
        self.assertEqual(format_number(float("inf")), "0.0")

    def test_add_years_handles_leap_day(self):
        self.assertEqual(add_years(date(2024, 2, 29), 1), date(2025, 3, 1))
        self.assertEqual(add_years(date(2024, 2, 29), -1), date(2023, 3, 1))
        self.assertEqual(add_years(date(2025, 8, 1), 1), date(2026, 8, 1))


class AttendanceStatsTests(SimpleTestCase):
    def make_rule(self, id, person_id, min_hours):
        return AttendanceRule(
            id=id,
            person_id=person_id,
            min_hours=min_hours,
            monday=True,
            tuesday=True,
            wednesday=True,
            thursday=True,
            friday=True,
            exempt_from_fees=False,
        )

    def test_persons_own_rule_overrides_rule_for_everyone(self):
        org = Organization(attendance_enable_partial_days=True)
        # The person's rule has the lower id, so it would come first if the
        # rules were applied in id order alone.
        rules = [self.make_rule(1, 7, 4.0), self.make_rule(2, None, 6.0)]
        stats = AttendanceStats(org, rules)

        # Monday, 5 hours: partial under the general rule, full under the person's.
        day = AttendanceDay(
            person_id=7,
            day=date(2025, 9, 1),
            start_time=time(9, 0),
            end_time=time(14, 0),
        )
        stats.process_day(day, 0, {})

        self.assertEqual(stats.days_present, 1)
        self.assertEqual(stats.partial_days_present, 0)


class AttendanceViewTests(TestCase):
    def setUp(self):
        self.org = create_test_org()
        self.user = create_admin_user(self.org)
        log_in_as(self.client, self.user)

        tag = Tag.objects.create(
            organization=self.org, title="Students", show_in_attendance=True
        )
        # The trailing space is trimmed in the CSV files, as Java did.
        self.person = Person.objects.create(
            organization=self.org, first_name="Ada", last_name="Lovelace "
        )
        self.person.tags.add(tag)

        self.monday = date(2025, 9, 1)
        AttendanceWeek.objects.create(
            person=self.person, monday=self.monday, extra_hours=1.5
        )
        for offset in range(5):
            AttendanceDay.objects.create(
                person=self.person,
                day=self.monday + timedelta(days=offset),
                start_time=time(9, 0),
                end_time=time(15, 0),
            )

    def test_index_survives_bad_and_leap_day_dates(self):
        for query in [
            "",
            "?start_date=not-a-date",
            "?start_date=2024-02-29",
            "?start_date=2025-08-01&end_date=2026-07-31&is_custom_date=true",
        ]:
            with self.subTest(query=query):
                response = self.client.get("/attendance" + query)
                self.assertEqual(response.status_code, 200)

    def test_next_year_link_follows_java(self):
        year = get_start_of_school_year().year
        for start, shown in [
            (date(year, 8, 1), False),
            # Same calendar year as the school year's start, before August.
            (date(year, 3, 1), False),
            (date(year - 1, 8, 1), True),
        ]:
            with self.subTest(start=start):
                response = self.client.get(f"/attendance?start_date={start}")
                self.assertEqual("Next Year" in response.content.decode(), shown)

    def test_index_shows_stats(self):
        response = self.client.get("/attendance?start_date=2025-08-01")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Lovelace")
        self.assertContains(response, "For one year starting 2025-08-01")
        self.assertContains(response, "/attendance/download?start_of_year=2025-08-01")
        # 5 days of 6 hours plus 1.5 extra hours
        self.assertContains(response, "31.5")

    def test_week_shows_summary(self):
        response = self.client.get("/attendance/viewWeek?date=2025-09-03")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "<td>5.0</td>")
        self.assertContains(response, "<td>31.5</td>")
        self.assertContains(response, "<td>6.3</td>")

    def test_download_uses_org_date_format(self):
        org_config = get_org_config(self.org)
        org_config.euro_dates = True
        self.addCleanup(setattr, org_config, "euro_dates", False)

        response = self.client.get("/attendance/download?start_of_year=2025-08-01")
        self.assertEqual(response.status_code, 200)

        with zipfile.ZipFile(io.BytesIO(response.content)) as zip_file:
            all_data = zip_file.read("attendance/all_data.csv").decode("utf-8-sig")
            daily_hours = zip_file.read("attendance/daily_hours.csv").decode(
                "utf-8-sig"
            )

        self.assertIn("Ada Lovelace,01-09-2025,,09:00:00,15:00:00,", all_data)
        self.assertIn("Ada Lovelace,01-09-2025,,,,1.5", all_data)
        self.assertTrue(daily_hours.startswith("Name,01-09-2025,02-09-2025"))
        self.assertIn("Ada Lovelace,6.00,6.00", daily_hours)
        self.assertNotIn("\r", all_data)

    def test_settings_changes_show_without_restart(self):
        url = "/attendance?start_date=2025-08-01"
        self.assertNotContains(self.client.get(url), "Partial Days")

        # Change the setting the way Play would, through another object.
        Organization.objects.filter(id=self.org.id).update(
            attendance_enable_partial_days=True
        )
        self.assertContains(self.client.get(url), "Partial Days")

    def test_requires_attendance_role(self):
        other = create_test_user(self.org, "nobody@example.com")
        log_in_as(self.client, other)
        for url in ["/attendance", "/attendance/viewWeek", "/attendance/download"]:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 403)


class JavaAttendanceParityTests(TestCase):
    """
    Compare Django's attendance pages with Java's output on the made-up school
    in dst/attendance_test_data.py. Row order is ignored, since Java's isn't
    stable. A difference that is meant to be there goes in
    EXPECTED_DIFFERENCES, with a "Differs from Java" comment in the code.
    """

    # Java and Django rows for Casey Ng, whose own rule lets them leave at
    # 12:30: Java let the later rule for everyone override it, so it counted
    # their days as partial.
    CASEY_YEAR = (
        ["Casey", "Ng", "39.7%", "4.3", "0", "31", "0", "131.8", "8", "0", "0",
         "39.4%[attendance-weighted-value]"],
        ["Casey", "Ng", "79.5%", "4.3", "31", "0", "0", "131.8", "8", "0", "0",
         "78.8%[attendance-weighted-value]"],
    )  # fmt: skip

    # Drew Patel has a day with departure before arrival, and a day whose
    # off-campus return is before the departure. Java counted negative hours
    # for the first and extra hours for the second; Django counts 0 for both.
    # page -> list of (Java's row or CSV line, Django's)
    EXPECTED_DIFFERENCES: dict[str, list[tuple]] = {
        "partial-days /attendance?start_date=2024-08-01": [
            CASEY_YEAR,
            (
                ["Drew", "Patel", "98.7%", "5.5", "38", "1", "0", "215.6", "0", "0",
                 "0", "99.1%[attendance-weighted-value]"],
                ["Drew", "Patel", "98.7%", "5.7", "38", "1", "0", "221.0", "0", "0",
                 "0", "99.1%[attendance-weighted-value]"],
            ),
        ],
        "partial-days /attendance?start_date=2024-02-29": [
            CASEY_YEAR,
            (
                ["Drew", "Patel", "98.8%", "5.6", "39", "1", "1", "223.6", "0", "0",
                 "0", "99.1%[attendance-weighted-value]"],
                ["Drew", "Patel", "98.8%", "5.7", "39", "1", "1", "229.0", "0", "0",
                 "0", "99.1%[attendance-weighted-value]"],
            ),
        ],
        "partial-days /attendance?start_date=2024-09-09&end_date=2024-10-04"
        "&is_custom_date=true": [
            (
                ["Casey", "Ng", "40.0%", "4.3", "0", "16", "0", "68.0", "4", "0", "0"],
                ["Casey", "Ng", "80.0%", "4.3", "16", "0", "0", "68.0", "4", "0", "0"],
            ),
        ],
        "partial-days /attendance/viewWeek?date=2024-09-04": [
            (
                ["Drew", "Patel", "9:00 AM", "3:00 PM", "9:00 AM", "3:00 PM",
                 "9:00 AM", "3:00 PM", "9:00 AM", "3:00 PM", "9:40 AM", "3:15 AM",
                 "0.0", "5.0", "18.1", "3.6"],
                ["Drew", "Patel", "9:00 AM", "3:00 PM", "9:00 AM", "3:00 PM",
                 "9:00 AM", "3:00 PM", "9:00 AM", "3:00 PM", "9:40 AM", "3:15 AM",
                 "0.0", "5.0", "23.5", "4.7"],
            ),
        ],
        "partial-days /attendance/download?start_of_year=2024-08-01"
        " attendance/daily_hours.csv": [
            (
                "Drew Patel,5.50,6.00,7.00,6.00,-6.42" + ",5.50,6.00,5.50,6.00,6.00" * 5
                + ",_NS_,6.00,5.50,6.00,6.00,5.50,6.00,5.50,6.00,6.00",
                "Drew Patel,5.50,6.00,6.00,6.00,0.00" + ",5.50,6.00,5.50,6.00,6.00" * 5
                + ",_NS_,6.00,5.50,6.00,6.00,5.50,6.00,5.50,6.00,6.00",
            ),
        ],
        "full-days /attendance?start_date=2024-08-01": [
            (
                ["Drew", "Patel", "100.0%", "5.5", "39", "0", "215.6", "0", "0", "0",
                 "100.0%[attendance-weighted-value]"],
                ["Drew", "Patel", "100.0%", "5.7", "39", "0", "221.0", "0", "0", "0",
                 "100.0%[attendance-weighted-value]"],
            ),
        ],
    }  # fmt: skip

    def setUp(self):
        self.org = create_test_org(name=attendance_test_data.SCHOOL_NAME)
        attendance_test_data.build_attendance_test_school(self.org)
        log_in_as(self.client, create_admin_user(self.org))
        self.java_output = json.loads(attendance_test_data.JAVA_OUTPUT_FILE.read_text())

    def test_pages_match_java(self):
        for variant, kind, path in attendance_test_data.PAGES:
            key = f"{variant} {path}"
            with self.subTest(page=key):
                attendance_test_data.set_variant(self.org, variant)
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                java = self.java_output[key]
                if kind == "zip":
                    self.compare_csv_files(key, java["files"], response.content)
                else:
                    self.compare_tables(key, kind, java, response.content)

    def test_java_widened_floats_match(self):
        self.assertEqual(match_java_widened_floats("x,1234.550048828125"), "x,1234.55")
        self.assertEqual(match_java_widened_floats("0.10000000149011612"), "0.1")
        # A double that isn't single precision is left alone.
        self.assertEqual(match_java_widened_floats("0.123456789012"), "0.123456789012")

    def test_same_names_get_their_own_rows(self):
        response = self.client.get("/attendance/download?start_of_year=2024-08-01")
        files = csv_files_in_zip(response.content)
        for name, rows_per_person in [
            ("attendance/daily_hours.csv", 1),
            ("attendance/daily_signins.csv", 2),
        ]:
            lines = files[name].splitlines()
            others = drop_csv_rows_for(lines, "Sam Lee", rows_per_person)
            self.assertEqual(len(lines) - len(others), 2 * rows_per_person, name)

    def apply_expected_differences(self, key, java_items):
        for java_item, django_item in self.EXPECTED_DIFFERENCES.get(key, []):
            self.assertIn(
                java_item, java_items, f"{key}: expected difference not found"
            )
            java_items[java_items.index(java_item)] = django_item

    def compare_tables(self, key, kind, java, content):
        headings, rows = parse_tables(content.decode("utf-8"))
        java_rows = [
            [match_java_widened_floats(cell) for cell in row] for row in java["rows"]
        ]
        if kind == "index":
            java_rows, rows = columns_by_header(java_rows), columns_by_header(rows)
        match_java_divide_by_zero(java_rows, rows)
        self.apply_expected_differences(key, java_rows)
        self.assertEqual(java["headings"], headings)
        self.assertEqual(rows[0], java_rows[0], "header rows differ")
        self.assertEqual(
            sorted_items(java_rows[1:], rows[1:]), sorted_items(rows[1:], java_rows[1:])
        )

    def compare_csv_files(self, key, java_files, content):
        files = csv_files_in_zip(content)
        self.assertEqual(sorted(java_files), sorted(files))
        for name, java_text in java_files.items():
            java_lines = match_java_blank_first_cell(
                match_java_widened_floats(java_text).splitlines()
            )
            lines = files[name].splitlines()
            if name != "attendance/all_data.csv":
                # Java gave the two people named Sam Lee one row, mixing their
                # days in an order that isn't stable. Django gives each their
                # own row; test_same_names_get_their_own_rows checks that.
                rows_per_person = 2 if name.endswith("signins.csv") else 1
                java_lines = drop_csv_rows_for(java_lines, "Sam Lee", rows_per_person)
                lines = drop_csv_rows_for(lines, "Sam Lee", rows_per_person)
            self.apply_expected_differences(f"{key} {name}", java_lines)
            self.assertEqual(lines[0], java_lines[0], f"{name} header differs")
            self.assertEqual(
                sorted_items(java_lines[1:], lines[1:]),
                sorted_items(lines[1:], java_lines[1:]),
                name,
            )


def sorted_items(items, other):
    """The items not in `other` (counting repeats), sorted, for a short diff."""
    remaining = list(other)
    result = []
    for item in items:
        if item in remaining:
            remaining.remove(item)
        else:
            result.append(item)
    return sorted(result)


class SeedAttendanceTestDataTests(TestCase):
    def test_builds_then_replaces_only_with_permission(self):
        call_command("seed_attendance_test_data", stdout=io.StringIO())
        org = Organization.objects.get(name=attendance_test_data.SCHOOL_NAME)
        days = AttendanceDay.objects.filter(person__organization=org).count()
        self.assertGreater(days, 0)

        with self.assertRaises(CommandError):
            call_command("seed_attendance_test_data", stdout=io.StringIO())

        call_command("seed_attendance_test_data", "--replace", stdout=io.StringIO())
        self.assertEqual(
            AttendanceDay.objects.filter(person__organization=org).count(), days
        )

    def test_leaves_a_school_without_the_test_host_alone(self):
        Organization.objects.create(name=attendance_test_data.SCHOOL_NAME)
        with self.assertRaises(CommandError):
            call_command("seed_attendance_test_data", stdout=io.StringIO())
