"""
Write a PLAY_SESSION cookie for a local user to a file, without printing it.
Same format as dst/test_utils.log_in_as(); both Play and Django accept it.

    cd django && uv run python PATH/make_cookie.py USER_ID OUT_FILE
"""

import os
import sys

import django
import jwt

sys.path.insert(0, os.getcwd())
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "demschooltools.settings")
django.setup()

from django.conf import settings  # noqa: E402

from dst.models import User  # noqa: E402

user = User.objects.get(id=int(sys.argv[1]))
token = jwt.encode(
    {"data": {"pa.u.id": user.email, "pa.p.id": "evan-auth-provider"}},
    settings.APPLICATION_SECRET,
    algorithm="HS256",
)
with open(sys.argv[2], "w") as f:
    f.write(f"PLAY_SESSION={token}")
os.chmod(sys.argv[2], 0o600)
print("cookie written")
