import asyncio

from app.domain.authenticated_user import AuthenticatedUser
from app.repositories.unit_of_work import UnitOfWorkFactory
from app.server_events.event_broadcaster import EventBroadcaster
from app.server_events.event_subscription import EventSubscription
from app.services.document_access_policy import DocumentAccessPolicy


class DocumentEventService:
    """Opening the real-time event stream of a document (spec section 12).

    The only asynchronous service: it runs on the event loop of the events service. Compromise:
    the access check uses the synchronous repositories, and calling them on the event loop
    would stop every stream of the process while the query runs, so the check runs in a worker
    thread.
    """

    def __init__(
        self,
        unit_of_work_factory: UnitOfWorkFactory,
        access_policy: DocumentAccessPolicy,
        event_broadcaster: EventBroadcaster,
    ) -> None:
        self._unit_of_work_factory = unit_of_work_factory
        self._access_policy = access_policy
        self._event_broadcaster = event_broadcaster

    async def subscribe_to_events_of_document(
        self, user: AuthenticatedUser, document_id: int
    ) -> EventSubscription:
        """Access is checked only now, when the stream opens; the stream then ends by itself
        through `access.revoked` or `document.deleted`.

        The caller must close the returned subscription.
        """
        # Subscribing before checking access leaves no gap: an event published while the check
        # runs is already queued, whereas subscribing afterwards could miss an `access.revoked`
        # committed in between and leave a revoked user with an open stream.
        subscription = await self._event_broadcaster.subscribe(document_id, user.user_id)
        try:
            await asyncio.to_thread(self._require_document_visible_to_user, document_id, user)
        except BaseException:
            # Also when the request is cancelled because the client went away.
            subscription.close()
            raise
        return subscription

    def _require_document_visible_to_user(self, document_id: int, user: AuthenticatedUser) -> None:
        with self._unit_of_work_factory.create_unit_of_work() as unit_of_work:
            self._access_policy.require_document_visible_to_user(
                unit_of_work, document_id, user.user_id
            )
