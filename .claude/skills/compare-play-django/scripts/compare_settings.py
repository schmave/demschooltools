# Django settings for a throwaway comparison server: settings.py only allows
# the "localhost" host, which maps to a single school.
from demschooltools.settings import *  # noqa: F401,F403

ALLOWED_HOSTS = ["*"]
