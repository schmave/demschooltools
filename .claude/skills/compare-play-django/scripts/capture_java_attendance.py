"""
Save main's Play output for the attendance test school, for the Java parity
tests in dst/tests.py. Seed the school first with
`uv run manage.py seed_attendance_test_data --replace`.

    cd django && COOKIE_FILE=... uv run python PATH/capture_java_attendance.py

Env: COOKIE_FILE (required), JAVA_URL (default http://localhost:9100).
"""

import json
import os
import sys
import urllib.request
import uuid

import django

sys.path.insert(0, os.getcwd())
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "demschooltools.settings")
django.setup()

from dst.attendance_test_data import (  # noqa: E402
    JAVA_OUTPUT_FILE,
    PAGES,
    SCHOOL_HOST,
    set_variant,
)
from dst.html_tables import csv_files_in_zip, parse_tables  # noqa: E402
from dst.models import OrganizationHost  # noqa: E402

JAVA = os.environ.get("JAVA_URL", "http://localhost:9100")
COOKIE = open(os.environ["COOKIE_FILE"]).read().strip()


def fetch(host, path):
    request = urllib.request.Request(
        JAVA + path, headers={"Host": host, "Cookie": COOKIE}
    )
    with urllib.request.urlopen(request, timeout=900) as response:
        return response.read()


def fresh_host(org):
    """
    Play caches each school by host name for 60 seconds (Utils.getOrg), so
    after a settings change it would keep the old ones. A host Play hasn't
    seen makes it load the school from the database.
    """
    name = f"attendance-test-{uuid.uuid4().hex[:8]}.demschooltools.com"
    return OrganizationHost.objects.create(host=name, organization=org)


org = OrganizationHost.objects.get(host=SCHOOL_HOST).organization
output = {}
current_variant = None
host = None
try:
    for variant, kind, path in sorted(PAGES, key=lambda page: page[0]):
        if variant != current_variant:
            set_variant(org, variant)
            current_variant = variant
            if host:
                host.delete()
            host = fresh_host(org)
        content = fetch(host.host, path)
        if kind == "zip":
            output[f"{variant} {path}"] = {"files": csv_files_in_zip(content)}
        else:
            headings, rows = parse_tables(content.decode("utf-8"))
            output[f"{variant} {path}"] = {"headings": headings, "rows": rows}
        print("captured", variant, path)
finally:
    if host:
        host.delete()
    set_variant(org, "partial-days")

JAVA_OUTPUT_FILE.write_text(json.dumps(output, indent=1, ensure_ascii=False) + "\n")
print("wrote", JAVA_OUTPUT_FILE)
