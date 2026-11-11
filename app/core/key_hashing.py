import base64
import hashlib
import hmac
import secrets


ALGORITHM = "pbkdf2_sha256"
ITERATIONS = 310_000


def hash_api_key(api_key: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        api_key.encode("utf-8"),
        salt,
        ITERATIONS,
    )
    encode = lambda value: base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")
    return f"{ALGORITHM}${ITERATIONS}${encode(salt)}${encode(digest)}"


def verify_api_key(api_key: str, encoded_hash: str) -> bool:
    try:
        algorithm, iterations, encoded_salt, encoded_digest = encoded_hash.split("$", 3)
        if algorithm != ALGORITHM:
            return False
        padding = "=" * (-len(encoded_salt) % 4)
        salt = base64.urlsafe_b64decode(encoded_salt + padding)
        padding = "=" * (-len(encoded_digest) % 4)
        expected = base64.urlsafe_b64decode(encoded_digest + padding)
        actual = hashlib.pbkdf2_hmac(
            "sha256",
            api_key.encode("utf-8"),
            salt,
            int(iterations),
        )
        return hmac.compare_digest(actual, expected)
    except (TypeError, ValueError):
        return False