import base64
from datetime import timedelta

from app.services.infrastructure.argon2_password_hasher import Argon2PasswordHasher
from app.services.infrastructure.secure_refresh_token_generator import SecureRefreshTokenGenerator
from app.services.infrastructure.sha256_refresh_token_hasher import Sha256RefreshTokenHasher
from app.services.infrastructure.system_clock import SystemClock

# Known SHA-256 test vector: the digest of the three letters "abc".
SHA256_OF_ABC = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


def test_password_hash_uses_argon2id() -> None:
    password_hash = Argon2PasswordHasher().hash_password("correct horse battery staple")

    assert password_hash.startswith("$argon2id$")


def test_password_hash_does_not_contain_the_password() -> None:
    password_hash = Argon2PasswordHasher().hash_password("correct horse battery staple")

    assert "correct horse" not in password_hash


def test_hashing_the_same_password_twice_gives_different_hashes() -> None:
    hasher = Argon2PasswordHasher()

    assert hasher.hash_password("same-password") != hasher.hash_password("same-password")


def test_password_verifies_against_its_own_hash_only() -> None:
    hasher = Argon2PasswordHasher()
    password_hash = hasher.hash_password("the-right-password")

    assert hasher.verify_password("the-right-password", password_hash) is True
    assert hasher.verify_password("the-wrong-password", password_hash) is False


def test_verifying_against_something_that_is_not_a_hash_fails_quietly() -> None:
    assert Argon2PasswordHasher().verify_password("any-password", "not-an-argon2-hash") is False


def test_verifying_a_password_with_a_lone_surrogate_fails_quietly() -> None:
    hasher = Argon2PasswordHasher()
    password_hash = hasher.hash_password("some-password")

    assert hasher.verify_password("some-password\ud800", password_hash) is False


def test_refresh_tokens_are_32_random_bytes_in_urlsafe_encoding() -> None:
    token = SecureRefreshTokenGenerator().generate_refresh_token()

    padding = "=" * (-len(token) % 4)
    assert len(base64.urlsafe_b64decode(token + padding)) == 32


def test_two_generated_refresh_tokens_differ() -> None:
    generator = SecureRefreshTokenGenerator()

    assert generator.generate_refresh_token() != generator.generate_refresh_token()


def test_refresh_token_hash_is_the_sha256_hex_digest() -> None:
    assert Sha256RefreshTokenHasher().hash_refresh_token("abc") == SHA256_OF_ABC


def test_system_clock_returns_timezone_aware_utc_time() -> None:
    now = SystemClock().now()

    assert now.utcoffset() == timedelta(0)
