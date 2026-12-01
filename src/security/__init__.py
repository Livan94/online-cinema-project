import re

from pwdlib import PasswordHash

_password_hash = PasswordHash.recommended()

MIN_LENGTH = 8
MAX_LENGTH = 128


def hash_password(password: str) -> str:
    return _password_hash.hash(password)


def verify_password(password: str, hashed_password: str) -> bool:
    return _password_hash.verify(password, hashed_password)


def validate_password_strength(password: str) -> str:
    errors: list[str] = []
    if not MIN_LENGTH <= len(password) <= MAX_LENGTH:
        errors.append(f"must be {MIN_LENGTH}-{MAX_LENGTH} characters long")
    if not re.search(r"[a-z]", password):
        errors.append("must contain a lowercase letter")
    if not re.search(r"[A-Z]", password):
        errors.append("must contain an uppercase letter")
    if not re.search(r"\d", password):
        errors.append("must contain a digit")
    if not re.search(r"[^\w\s]", password):
        errors.append("must contain a special character")
    if errors:
        raise ValueError("Password " + ", ".join(errors))
    return password
