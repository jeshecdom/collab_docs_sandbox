"""Composition root of the events service: the only module that chooses its implementations.

It builds only what streams need. The services that change data stay in the REST API's
container (`app/rest_api/container.py`), so this process never publishes an event or writes a row.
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
from app.server_events.postgres.notification_event_loader import NotificationEventLoader
from app.server_events.postgres.postgres_event_broadcaster import PostgresEventBroadcaster
from app.services.access_token_authenticator import AccessTokenAuthenticator
from app.services.comment_view_builder import CommentViewBuilder
from app.services.document_access_policy import DocumentAccessPolicy
from app.services.document_event_service import DocumentEventService
from app.services.infrastructure.jwt_access_token_issuer import JwtAccessTokenIssuer
from app.services.infrastructure.system_clock import SystemClock
from app.settings import Settings


@dataclass(frozen=True)
class EventsContainer:
    access_token_authenticator: AccessTokenAuthenticator
    document_event_service: DocumentEventService
    # Kept so that the application's lifespan can start and stop its listener task.
    event_broadcaster: PostgresEventBroadcaster


def build_events_container(settings: Settings) -> EventsContainer:
    unit_of_work_factory = SqlAlchemyUnitOfWorkFactory(
        create_database_engine(settings.database_url)
    )
    event_broadcaster = PostgresEventBroadcaster(
        connection_string=to_libpq_connection_string(settings.database_url),
        event_loader=NotificationEventLoader(unit_of_work_factory, CommentViewBuilder()),
    )
    return EventsContainer(
        # Only verifies tokens, which needs the signing key; the lifetime applies to issuing.
        access_token_authenticator=AccessTokenAuthenticator(
            JwtAccessTokenIssuer(
                secret_key=settings.jwt_secret_key,
                token_lifetime=timedelta(minutes=settings.access_token_lifetime_minutes),
                clock=SystemClock(),
            )
        ),
        document_event_service=DocumentEventService(
            unit_of_work_factory=unit_of_work_factory,
            access_policy=DocumentAccessPolicy(),
            event_broadcaster=event_broadcaster,
        ),
        event_broadcaster=event_broadcaster,
    )
