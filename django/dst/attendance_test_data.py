"""
A made-up school whose attendance data covers the cases where Django's
attendance code could differ from Java's: partial days, per-person and
school-wide rules, off-campus time, milliseconds, absence codes, "no school"
days, extra hours, odd names and bad times.

The tests in dst/tests.py build it in the test database and compare Django's
pages with Java's output on the same data, saved in JAVA_OUTPUT_FILE. To
capture that output again, see .claude/skills/compare-play-django/SKILL.md.

The school uses the name of a config that exists in both apps
(dst/org_config.py and Play's Utils.java) but has no school in the local
database, since Play can't show a school without a config.
"""

from datetime import date, time, timedelta
from pathlib import Path

from dst.models import (
    AttendanceCode,
    AttendanceDay,
    AttendanceRule,
    AttendanceWeek,
    Organization,
    Person,
    Tag,
)

SCHOOL_NAME = "Makarios Learning Community"
SCHOOL_HOST = "attendance-test.demschooltools.com"
JAVA_OUTPUT_FILE = Path(__file__).parent / "test_data" / "java_attendance.json"

# Pages to compare: (variant, kind, path). The "full-days" variant turns off
# partial days for the school. kind is "index" (tables whose columns are
# matched by header), "week" (tables matched by position) or "zip" (CSVs).
PAGES = [
    ("partial-days", "index", "/attendance?start_date=2024-08-01"),
    ("partial-days", "index", "/attendance?start_date=2023-08-01"),
    ("partial-days", "index", "/attendance?start_date=2024-02-29"),
    (
        "partial-days",
        "index",
        "/attendance?start_date=2024-09-09&end_date=2024-10-04&is_custom_date=true",
    ),
    ("partial-days", "week", "/attendance/viewWeek?date=2024-09-04"),
    ("partial-days", "week", "/attendance/viewWeek?date=2024-09-13"),
    ("partial-days", "week", "/attendance/viewWeek?date=2024-10-14"),
    ("partial-days", "week", "/attendance/viewWeek?date=2024-02-29"),
    ("partial-days", "zip", "/attendance/download?start_of_year=2024-08-01"),
    ("partial-days", "zip", "/attendance/download?start_of_year=2023-08-01"),
    ("full-days", "index", "/attendance?start_date=2024-08-01"),
]

FIRST_WEEK = date(2024, 9, 2)
WEEKS = 8
NO_SCHOOL_DAY = date(2024, 10, 14)  # Every tagged person has _NS_
LAST_YEAR_WEEK = date(2024, 2, 26)  # Includes Feb 29


def set_variant(org: Organization, variant: str):
    org.attendance_enable_partial_days = variant == "partial-days"
    org.save()


def build_attendance_test_school(org: Organization):
    """Fill `org`, which must have no people yet, with the test data."""
    org.attendance_enable_partial_days = True
    org.attendance_partial_day_value = 0.5
    org.attendance_day_min_hours = 5.0
    org.attendance_day_latest_start_time = time(10, 0)
    org.attendance_day_earliest_departure_time = time(14, 0)
    org.attendance_show_percent = True
    org.attendance_show_weighted_percent = True
    org.attendance_enable_off_campus = True
    org.save()

    tag = Tag.objects.create(
        organization=org, title="Students", show_in_attendance=True
    )

    for code, description, color, counts, not_counted in [
        ("S", "Sick", "#ffcc00", True, False),
        ("U", "Unexcused", "#ff0000", False, False),
        ("V", "Vacation", "#00ccff", False, True),
    ]:
        AttendanceCode.objects.create(
            organization=org,
            code=code,
            description=description,
            color=color,
            counts_toward_attendance=counts,
            not_counted=not_counted,
        )

    def person(first, last, tagged=True):
        p = Person.objects.create(organization=org, first_name=first, last_name=last)
        if tagged:
            p.tags.add(tag)
        return p

    avery = person("Avery", "Stone")
    blake = person("Blake", "Rivera")
    casey = person("Casey", "Ng")
    drew = person("Drew", "Patel")
    sam_1 = person("Sam", "Lee")  # Two people with the same name
    sam_2 = person("Sam", "Lee")
    finley = person("finley", "Brooks ")  # Lower case; trailing space
    emery = person("Emery", "Lopez", tagged=False)  # Not current
    gray = person("Gray", "Kim")  # Only extra hours, no days

    # Casey is part time: their own rule lets them leave at 12:30. The rule
    # for everyone is created later, so Java (which applied rules in
    # database order) let it override Casey's rule.
    AttendanceRule.objects.create(
        organization=org,
        category="Part time",
        person=casey,
        start_date=date(2024, 9, 1),
        end_date=date(2025, 6, 30),
        monday=True,
        tuesday=True,
        wednesday=True,
        thursday=True,
        friday=True,
        min_hours=4.0,
        earliest_departure_time=time(12, 30),
        exempt_from_fees=False,
    )
    AttendanceRule.objects.create(
        organization=org,
        category="Everyone",
        monday=True,
        tuesday=True,
        wednesday=True,
        thursday=True,
        friday=False,
        earliest_departure_time=time(13, 55),
        exempt_from_fees=False,
    )

    def day(p, d, start=None, end=None, code=None, **fields):
        AttendanceDay.objects.create(
            person=p, day=d, start_time=start, end_time=end, code=code, **fields
        )

    def school_days(monday):
        return [monday + timedelta(days=i) for i in range(5)]

    mondays = [FIRST_WEEK + timedelta(weeks=w) for w in range(WEEKS)]
    tagged = [avery, blake, casey, drew, sam_1, sam_2, finley]

    for monday in mondays:
        first_week = monday == FIRST_WEEK
        for p in tagged + ([emery] if first_week else []):
            AttendanceWeek.objects.create(
                person=p,
                monday=monday,
                extra_hours=2.5 if p is avery and first_week else 0,
            )

        for d in school_days(monday):
            weekday = d.weekday()
            if d == NO_SCHOOL_DAY:
                for p in tagged:
                    day(p, d, code="_NS_")
                continue

            day(avery, d, time(9, 0), time(15, 0))

            if d == date(2024, 9, 20):
                day(blake, d, code="_NS_")  # No school for Blake alone
            elif weekday == 0:
                day(blake, d, time(10, 30), time(15, 0))  # Late arrival
            elif weekday == 1:
                day(blake, d, time(9, 0), time(13, 30))  # Early departure
            elif weekday == 2:
                day(blake, d, time(9, 0), time(13, 0))  # Short day
            elif weekday == 3:
                day(blake, d, time(9, 0), time(15, 0))
            else:
                day(blake, d, code="S")

            if weekday < 4:
                day(casey, d, time(8, 30), time(12, 45))
            else:
                day(casey, d, code="U")

            off_campus = {
                "off_campus_departure_time": time(11, 0),
                "off_campus_return_time": time(12, 0),
                "off_campus_minutes_exempted": 30,
            }
            if weekday == 1:
                # More minutes exempted than were off campus
                off_campus["off_campus_return_time"] = time(11, 15)
                off_campus["off_campus_minutes_exempted"] = 60
            elif weekday == 2 and first_week:
                # Returned before leaving, with nothing exempted
                off_campus = {
                    "off_campus_departure_time": time(12, 0),
                    "off_campus_return_time": time(11, 0),
                }
            elif weekday >= 3:
                off_campus = {}

            if weekday == 3:
                # Sign-in times with milliseconds
                day(drew, d, time(9, 0, 0, 500000), time(15, 0, 1, 999000))
            elif weekday == 4 and first_week:
                day(drew, d, time(9, 40), time(3, 15))  # Departure before arrival
            else:
                day(drew, d, time(9, 0), time(15, 0), **off_campus)

            day(sam_1, d, time(9, 15), time(15, 15))
            if weekday < 3:
                day(sam_2, d, time(9, 0), time(15, 0))
            else:
                day(sam_2, d, code="U")

            if weekday == 0:
                day(finley, d, start=time(9, 0))  # Never signed out
            elif weekday == 1:
                day(finley, d, code="V")  # Not counted
            elif weekday == 2:
                day(finley, d, code="ZZ")  # Not a code the school has
            elif weekday == 3:
                day(finley, d, time(9, 0), time(15, 0))
            # No record at all on Fridays

            if first_week:
                day(emery, d, time(9, 0), time(15, 0))

    # Over 1,000 hours, and a half to round: Java shows "1,234.6".
    AttendanceWeek.objects.create(person=gray, monday=mondays[1], extra_hours=1234.55)

    # A week of the previous school year, including Feb 29.
    for p in (avery, blake, drew):
        AttendanceWeek.objects.create(person=p, monday=LAST_YEAR_WEEK, extra_hours=0)
    for d in school_days(LAST_YEAR_WEEK):
        day(avery, d, time(9, 0), time(15, 0))
        day(blake, d, time(9, 30), time(14, 30))
        # On Friday Drew has a code and times; the code wins.
        code = "S" if d.weekday() == 4 else None
        day(drew, d, time(8, 0), time(16, 0), code=code)
