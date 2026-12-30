from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from dst.attendance_test_data import (
    SCHOOL_HOST,
    SCHOOL_NAME,
    build_attendance_test_school,
)
from dst.models import (
    AttendanceCode,
    AttendanceDay,
    AttendanceRule,
    AttendanceWeek,
    Organization,
    OrganizationHost,
    Person,
    Tag,
)


class Command(BaseCommand):
    help = (
        f"Create a made-up school, {SCHOOL_NAME!r} at {SCHOOL_HOST}, with "
        "attendance data for comparing the Django and Play attendance pages. "
        "For development databases only."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--replace",
            action="store_true",
            help="Delete the test school's data first, if it exists.",
        )

    @transaction.atomic
    def handle(self, *args, replace=False, **options):
        host = OrganizationHost.objects.filter(host=SCHOOL_HOST).first()
        if host is None:
            if Organization.objects.filter(name=SCHOOL_NAME).exists():
                raise CommandError(
                    f"A school named {SCHOOL_NAME!r} already exists without the "
                    f"host {SCHOOL_HOST}; it may be real data, so it's left alone."
                )
            org = Organization.objects.create(name=SCHOOL_NAME)
            OrganizationHost.objects.create(host=SCHOOL_HOST, organization=org)
        else:
            org = host.organization
            if org.name != SCHOOL_NAME:
                raise CommandError(
                    f"{SCHOOL_HOST} belongs to {org.name!r}, not the test school."
                )
            if not replace:
                raise CommandError(
                    "The test school exists; pass --replace to rebuild it."
                )
            people = Person.objects.filter(organization=org)
            AttendanceDay.objects.filter(person__in=people).delete()
            AttendanceWeek.objects.filter(person__in=people).delete()
            AttendanceRule.objects.filter(organization=org).delete()
            AttendanceCode.objects.filter(organization=org).delete()
            for person in people:
                person.tags.clear()
            people.delete()
            Tag.objects.filter(organization=org).delete()

        build_attendance_test_school(org)
        self.stdout.write(
            f"Built {SCHOOL_NAME!r} (organization {org.id}) at {SCHOOL_HOST}"
        )
