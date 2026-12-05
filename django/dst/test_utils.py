import jwt
from django.conf import settings
from django.test import Client

from dst.models import Organization, OrganizationHost, User, UserRole
from dst.org_config import ALL_ORG_CONFIGS, init_org_configs

TEST_ORG_NAME = "DemSchoolTools sandbox area"


def create_test_org(
    host: str = "testserver", name: str = TEST_ORG_NAME
) -> Organization:
    """
    Create an organization reachable at `host`. PlaySessionMiddleware looks up
    the organization for every request by host, so a request to a host with no
    OrganizationHost fails. Django's test client uses "testserver".

    `name` must be one of the schools configured in dst/org_config.py, because
    get_org_config() looks the organization up by name.
    """
    init_org_configs()
    if name not in ALL_ORG_CONFIGS:
        raise ValueError(f"{name!r} has no OrgConfig in dst/org_config.py")

    org = Organization.objects.create(name=name)
    OrganizationHost.objects.create(host=host, organization=org)
    # OrgConfig caches its Organization when the configs first load, which can
    # be before this test's organization exists.
    ALL_ORG_CONFIGS[name].org = org
    return org


def create_test_user(org: Organization, email: str, **fields) -> User:
    fields.setdefault("username", email)
    fields.setdefault("name", email)
    return User.objects.create(organization=org, email=email, **fields)


def log_in_as(client: Client, user: User) -> None:
    """
    Log `client` in the way the Play app does, by setting a signed PLAY_SESSION
    cookie. client.force_login() is not enough: PlaySessionMiddleware logs out
    any user that has no PLAY_SESSION cookie.
    """
    token = jwt.encode(
        {"data": {"pa.u.id": user.email, "pa.p.id": "evan-auth-provider"}},
        settings.APPLICATION_SECRET,
        algorithm="HS256",
    )
    client.cookies["PLAY_SESSION"] = token


def create_admin_user(org: Organization, email: str = "admin@example.com") -> User:
    """A user with every app role who can also use the Django admin."""
    user = create_test_user(org, email, is_staff=True, is_superuser=True)
    UserRole.objects.create(user=user, role=UserRole.ALL_ACCESS)
    return user
