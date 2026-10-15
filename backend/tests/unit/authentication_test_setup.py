from dataclasses import dataclass
from datetime import timedelta

from app.services.auth_service import AuthService
from app.services.user_service import UserService
from tests.fakes.fake_access_token_issuer import FakeAccessTokenIssuer
from tests.fakes.fake_clock import FakeClock
from tests.fakes.fake_password_hasher import FakePasswordHasher
from tests.fakes.fake_refresh_token_generator import FakeRefreshTokenGenerator
from tests.fakes.fake_refresh_token_hasher import FakeRefreshTokenHasher
from tests.fakes.in_memory_persistence import InMemoryDatabase


@dataclass(frozen=True)
class AuthenticationTestSetup:
    """The authentication services wired to fakes. Every behavior-relevant input is a
    parameter, so a test states the values it asserts on."""

    database: InMemoryDatabase
    clock: FakeClock
    password_hasher: FakePasswordHasher
    access_token_issuer: FakeAccessTokenIssuer
    user_service: UserService
    auth_service: AuthService


def build_authentication_test_setup(
    clock: FakeClock,
    refresh_token_lifetime: timedelta,
    refresh_tokens_to_generate: list[str],
) -> AuthenticationTestSetup:
    database = InMemoryDatabase()
    password_hasher = FakePasswordHasher()
    access_token_issuer = FakeAccessTokenIssuer()
    user_service = UserService(database, password_hasher, clock)
    auth_service = AuthService(
        unit_of_work_factory=database,
        user_service=user_service,
        access_token_issuer=access_token_issuer,
        refresh_token_generator=FakeRefreshTokenGenerator(refresh_tokens_to_generate),
        refresh_token_hasher=FakeRefreshTokenHasher(),
        clock=clock,
        refresh_token_lifetime=refresh_token_lifetime,
    )
    return AuthenticationTestSetup(
        database=database,
        clock=clock,
        password_hasher=password_hasher,
        access_token_issuer=access_token_issuer,
        user_service=user_service,
        auth_service=auth_service,
    )
