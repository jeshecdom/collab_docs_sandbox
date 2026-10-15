"""Composition root: the only module that chooses concrete implementations.

Services are added here as later milestones introduce them.
"""

from dataclasses import dataclass
from datetime import timedelta

from app.repositories.sqlalchemy_persistence.database_engine import create_database_engine
from app.repositories.sqlalchemy_persistence.sqlalchemy_unit_of_work import (
    SqlAlchemyUnitOfWorkFactory,
)
from app.repositories.unit_of_work import UnitOfWorkFactory
from app.services.auth_service import AuthService
from app.services.infrastructure.argon2_password_hasher import Argon2PasswordHasher
from app.services.infrastructure.jwt_access_token_issuer import JwtAccessTokenIssuer
from app.services.infrastructure.secure_refresh_token_generator import (
    SecureRefreshTokenGenerator,
)
from app.services.infrastructure.sha256_refresh_token_hasher import Sha256RefreshTokenHasher
from app.services.infrastructure.system_clock import SystemClock
from app.services.user_service import UserService
from app.settings import Settings


@dataclass(frozen=True)
class ApplicationContainer:
    settings: Settings
    unit_of_work_factory: UnitOfWorkFactory
    auth_service: AuthService


def build_application_container(settings: Settings) -> ApplicationContainer:
    database_engine = create_database_engine(settings.database_url)
    unit_of_work_factory = SqlAlchemyUnitOfWorkFactory(database_engine)
    clock = SystemClock()

    user_service = UserService(unit_of_work_factory, Argon2PasswordHasher(), clock)
    auth_service = AuthService(
        unit_of_work_factory=unit_of_work_factory,
        user_service=user_service,
        access_token_issuer=JwtAccessTokenIssuer(
            secret_key=settings.jwt_secret_key,
            token_lifetime=timedelta(minutes=settings.access_token_lifetime_minutes),
            clock=clock,
        ),
        refresh_token_generator=SecureRefreshTokenGenerator(),
        refresh_token_hasher=Sha256RefreshTokenHasher(),
        clock=clock,
        refresh_token_lifetime=timedelta(days=settings.refresh_token_lifetime_days),
    )
    return ApplicationContainer(
        settings=settings,
        unit_of_work_factory=unit_of_work_factory,
        auth_service=auth_service,
    )
