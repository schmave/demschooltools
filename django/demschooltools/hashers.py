"""
Password hashing compatible with the Play app.

Play stores bare bcrypt hashes such as "$2a$10$..." in users.hashed_password
and checks them at login with jBCrypt's BCrypt.checkpw(). An empty
hashed_password means "password login is not enabled for this account".

Django's own hashers can't be used for this: Django stores hashes as
"<algorithm>$<data>", which Play can't read, and it refuses to register a
hasher for a bare bcrypt hash (whose "algorithm" part would be empty).
"""

import bcrypt
from django.contrib.auth.hashers import mask_hash
from django.utils.crypto import constant_time_compare

# jBCrypt 0.4, used by Play, only accepts the "$2a$" prefix.
BCRYPT_VERSION = "2a"
PLAY_HASH_START = f"${BCRYPT_VERSION}$"
BCRYPT_ROUNDS = 12


def is_play_password_hash(encoded: str | None) -> bool:
    return bool(encoded) and encoded.startswith(PLAY_HASH_START)


def make_play_password(raw_password: str) -> str:
    salt = bcrypt.gensalt(rounds=BCRYPT_ROUNDS, prefix=BCRYPT_VERSION.encode())
    return bcrypt.hashpw(raw_password.encode(), salt).decode("ascii")


def check_play_password(raw_password: str, encoded: str) -> bool:
    if not is_play_password_hash(encoded):
        return False
    try:
        computed = bcrypt.hashpw(raw_password.encode(), encoded.encode("ascii"))
    except ValueError:
        return False
    return constant_time_compare(computed.decode("ascii"), encoded)


def play_password_summary(encoded: str) -> dict[str, str]:
    # "$2a$12$" + 22 characters of salt + 31 characters of checksum
    _empty, version, rounds, data = encoded.split("$", 3)
    return {
        "algorithm": f"Play-style bcrypt {PLAY_HASH_START}",
        "work factor": rounds,
        "salt": mask_hash(data[:22]),
        "hash": mask_hash(data[22:]),
    }
