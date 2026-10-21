"""Composition root: the only module that chooses concrete implementations.

Services are added here as later milestones introduce them.
"""

from dataclasses import dataclass
from datetime import timedelta

from app.repositories.sqlalchemy_persistence.database_engine import (
    create_database_engine,
    to_libpq_connection_string,
)
from app.repositories.sqlalchemy_persistence.sqlalchemy_unit_of_work import (
    SqlAlchemyUnitOfWorkFactory,
)
from app.repositories.unit_of_work import UnitOfWorkFactory
from app.server_events.postgres.notification_event_loader import NotificationEventLoader
from app.server_events.postgres.postgres_event_broadcaster import PostgresEventBroadcaster
from app.services.auth_service import AuthService
from app.services.comment_service import CommentService
from app.services.comment_validator import CommentValidator
from app.services.comment_view_builder import CommentViewBuilder
from app.services.document_access_policy import DocumentAccessPolicy
from app.services.document_event_service import DocumentEventService
from app.services.document_service import DocumentService
from app.services.document_sharing_service import DocumentSharingService
from app.services.document_upload_validator import DocumentUploadValidator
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
    document_service: DocumentService
    document_sharing_service: DocumentSharingService
    comment_service: CommentService
    document_event_service: DocumentEventService
    # Kept so that whoever owns the application (a test, a shutdown hook) can stop its thread.
    event_broadcaster: PostgresEventBroadcaster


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
    document_access_policy = DocumentAccessPolicy()
    document_service = DocumentService(
        unit_of_work_factory=unit_of_work_factory,
        upload_validator=DocumentUploadValidator(
            max_document_lines=settings.max_document_lines,
            max_line_length=settings.max_line_length,
        ),
        access_policy=document_access_policy,
        clock=clock,
    )
    document_sharing_service = DocumentSharingService(
        unit_of_work_factory=unit_of_work_factory,
        access_policy=document_access_policy,
        clock=clock,
    )
    comment_view_builder = CommentViewBuilder()
    comment_service = CommentService(
        unit_of_work_factory=unit_of_work_factory,
        access_policy=document_access_policy,
        validator=CommentValidator(),
        view_builder=comment_view_builder,
        clock=clock,
    )
    event_broadcaster = PostgresEventBroadcaster(
        connection_string=to_libpq_connection_string(settings.database_url),
        event_loader=NotificationEventLoader(unit_of_work_factory, comment_view_builder),
    )
    document_event_service = DocumentEventService(
        unit_of_work_factory=unit_of_work_factory,
        access_policy=document_access_policy,
        event_broadcaster=event_broadcaster,
    )
    return ApplicationContainer(
        settings=settings,
        unit_of_work_factory=unit_of_work_factory,
        auth_service=auth_service,
        document_service=document_service,
        document_sharing_service=document_sharing_service,
        comment_service=comment_service,
        document_event_service=document_event_service,
        event_broadcaster=event_broadcaster,
    )
