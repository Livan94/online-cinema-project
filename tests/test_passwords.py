import pytest

from src.security.passwords import hash_password, validate_password_strength, verify_password


def test_hash_and_verify_password():
    hashed = hash_password("Str0ng!Pass")
    assert hashed != "Str0ng!Pass"
    assert verify_password("Str0ng!Pass", hashed)
    assert not verify_password("Wrong!Pass1", hashed)


def test_strong_password_is_accepted():
    assert validate_password_strength("Str0ng!Pass") == "Str0ng!Pass"


@pytest.mark.parametrize(
    "password",
    ["Sh0rt!A", "alllowercase1!", "ALLUPPERCASE1!", "NoDigits!!Aa", "NoSpecial123Aa"],
)
def test_weak_password_is_rejected(password):
    with pytest.raises(ValueError):
        validate_password_strength(password)
