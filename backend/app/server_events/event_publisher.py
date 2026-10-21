from abc import ABC, abstractmethod

from app.server_events.events import DocumentEvent


class EventPublisher(ABC):
    """The sending side of real-time events.

    Services reach it as a member of the unit of work, because an event belongs to the same
    transaction as the change that caused it: it is delivered if the transaction commits and
    never if it rolls back.
    """

    @abstractmethod
    def publish(self, document_id: int, event: DocumentEvent) -> None: ...
