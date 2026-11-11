from cryptography.fernet import Fernet, InvalidToken

from app.core.config import settings


def _fernet() -> Fernet:
    if not settings.field_encryption_key:
        raise RuntimeError("FIELD_ENCRYPTION_KEY is required for field encryption")
    try:
        return Fernet(settings.field_encryption_key.encode("ascii"))
    except (ValueError, TypeError) as error:
        raise RuntimeError("FIELD_ENCRYPTION_KEY must be a valid Fernet key") from error


def encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode("utf-8")).decode("ascii")


def decrypt(value: str) -> str:
    try:
        return _fernet().decrypt(value.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError, TypeError) as error:
        raise ValueError("Encrypted field could not be decrypted") from error
