from app.server_events.event_publisher import EventPublisher
from app.server_events.events import DocumentEvent


class FakeEventPublisher(EventPublisher):
    """Keeps the events of one unit of work until it commits, as PostgreSQL keeps the
    notifications of a transaction. The fake unit of work hands them on at commit."""

    def __init__(self) -> None:
        self.pending_events: list[tuple[int, DocumentEvent]] = []

    def publish(self, document_id: int, event: DocumentEvent) -> None:
        self.pending_events.append((document_id, event))
