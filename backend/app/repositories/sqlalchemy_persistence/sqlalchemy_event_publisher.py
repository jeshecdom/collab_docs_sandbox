from sqlalchemy import text
from sqlalchemy.orm import Session

from app.server_events.event_notification import encode_event_notification
from app.server_events.event_publisher import EventPublisher
from app.server_events.events import DocumentEvent
from app.server_events.notification_channel import DOCUMENT_EVENTS_CHANNEL


class SqlAlchemyEventPublisher(EventPublisher):
    """Sends each event as a PostgreSQL notification through the unit of work's own session.

    PostgreSQL holds a notification back until the transaction that sent it commits and drops
    it if the transaction rolls back, so an event exists exactly when its change does.
    """

    def __init__(self, session: Session) -> None:
        self._session = session

    def publish(self, document_id: int, event: DocumentEvent) -> None:
        # Sends the payload on the document events channel when this transaction commits. It
        # calls pg_notify rather than the NOTIFY command because NOTIFY takes its payload as a
        # literal and cannot be given bound parameters.
        self._session.execute(
            text("SELECT pg_notify(:channel, :payload)"),
            {
                "channel": DOCUMENT_EVENTS_CHANNEL,
                "payload": encode_event_notification(document_id, event),
            },
        )
