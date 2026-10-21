from app.domain.authenticated_user import AuthenticatedUser
from app.repositories.unit_of_work import UnitOfWorkFactory
from app.server_events.event_broadcaster import EventBroadcaster
from app.server_events.event_subscription import EventSubscription
from app.services.document_access_policy import DocumentAccessPolicy


class DocumentEventService:
    """Opening the real-time event stream of a document (spec section 12)."""

    def __init__(
        self,
        unit_of_work_factory: UnitOfWorkFactory,
        access_policy: DocumentAccessPolicy,
        event_broadcaster: EventBroadcaster,
    ) -> None:
        self._unit_of_work_factory = unit_of_work_factory
        self._access_policy = access_policy
        self._event_broadcaster = event_broadcaster

    def subscribe_to_events_of_document(
        self, user: AuthenticatedUser, document_id: int
    ) -> EventSubscription:
        """Access is checked only now, when the stream opens; the stream then ends by itself
        through `access.revoked` or `document.deleted`.

        The caller must close the returned subscription.
        """
        # Subscribing before checking access leaves no gap: an event published while the check
        # runs is already queued, whereas subscribing afterwards could miss an `access.revoked`
        # committed in between and leave a revoked user with an open stream.
        subscription = self._event_broadcaster.subscribe(document_id, user.user_id)
        try:
            with self._unit_of_work_factory.create_unit_of_work() as unit_of_work:
                self._access_policy.require_document_visible_to_user(
                    unit_of_work, document_id, user.user_id
                )
        except BaseException:
            subscription.close()
            raise
        return subscription
