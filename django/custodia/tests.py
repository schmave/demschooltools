from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from custodia.models import Override, Swipe
from dst.models import Person
from dst.test_utils import create_admin_user, create_test_org, log_in_as


class CustodiaApiJsonTests(TestCase):
    def setUp(self):
        self.org = create_test_org()
        log_in_as(self.client, create_admin_user(self.org))
        self.person = Person.objects.create(
            organization=self.org, first_name="Zoë", last_name="Example"
        )
        # Not yesterday: on August 1 that is in the previous school year.
        self.today = timezone.localdate()
        self.tomorrow = self.today + timedelta(days=1)
        in_time = timezone.now()
        for day in (self.today, self.tomorrow):
            Swipe.objects.create(
                person=self.person,
                swipe_day=day,
                in_time=in_time,
                out_time=in_time + timedelta(minutes=5),
            )

    def test_student_data_is_json_with_newest_day_first(self):
        # Browsers ask for HTML, but the API only ever answers with JSON.
        response = self.client.get(
            f"/custodia-api/students/{self.person.id}",
            headers={"accept": "text/html,*/*;q=0.8"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/json")
        self.assertIn("Zoë", response.content.decode())
        days = response.json()["student"]["days"]
        self.assertEqual(
            [day["day"] for day in days],
            [self.tomorrow.isoformat(), self.today.isoformat()],
        )
        self.assertEqual(days[0]["total_mins"], 5)

    def test_json_request_body_is_parsed(self):
        response = self.client.post(
            f"/custodia-api/students/{self.person.id}/override",
            {"day": self.tomorrow.isoformat(), "undo": False},
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["student"]["days"][0]["override"])
        self.assertTrue(
            Override.objects.filter(person=self.person, date=self.tomorrow).exists()
        )

    def test_malformed_json_is_a_bad_request(self):
        response = self.client.post(
            f"/custodia-api/students/{self.person.id}/override",
            "{not json",
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 400)
