from app.domain.authenticated_user import AuthenticatedUser
from app.domain.constraint_names import (
    DOCUMENT_SHARES_DOCUMENT_FOREIGN_KEY,
    DOCUMENT_SHARES_PRIMARY_KEY,
    DOCUMENT_SHARES_USER_FOREIGN_KEY,
)
from app.domain.document_share_with_user import DocumentShareWithUser
from app.domain.exceptions import (
    AlreadySharedError,
    CannotShareWithOwnerError,
    DatabaseConstraintViolationError,
    DocumentNotFoundError,
    UnknownUsernameError,
    UserNotFoundError,
)
from app.domain.user_summary import UserSummary
from app.repositories.unit_of_work import UnitOfWorkFactory
from app.server_events.events import AccessRevoked
from app.services.clock import Clock
from app.services.document_access_policy import DocumentAccessPolicy
from app.services.user_summary_lookup import require_user_summaries
from app.services.username_format import follows_username_rules


class DocumentSharingService:
    """Who has access to a document. Only the owner may look at or change it."""

    def __init__(
        self,
        unit_of_work_factory: UnitOfWorkFactory,
        access_policy: DocumentAccessPolicy,
        clock: Clock,
    ) -> None:
        self._unit_of_work_factory = unit_of_work_factory
        self._access_policy = access_policy
        self._clock = clock

    def list_shares_of_document(
        self, owner: AuthenticatedUser, document_id: int
    ) -> list[DocumentShareWithUser]:
        with self._unit_of_work_factory.create_unit_of_work() as unit_of_work:
            self._access_policy.require_document_owned_by_user(
                unit_of_work, document_id, owner.user_id
            )
            shares = unit_of_work.document_shares.list_shares_of_document(document_id)
            collaborators_by_id = require_user_summaries(
                unit_of_work, [share.user_id for share in shares]
            )
            return [
                DocumentShareWithUser(
                    user=collaborators_by_id[share.user_id], shared_at=share.shared_at
                )
                for share in shares
            ]

    def share_document_with_user(
        self, owner: AuthenticatedUser, document_id: int, username: str
    ) -> DocumentShareWithUser:
        with self._unit_of_work_factory.create_unit_of_work() as unit_of_work:
            document = self._access_policy.require_document_owned_by_user(
                unit_of_work, document_id, owner.user_id
            )
            collaborator = (
                unit_of_work.users.find_user_by_username(username)
                if follows_username_rules(username)
                else None
            )
            if collaborator is None:
                raise UnknownUsernameError("No user has that username.")
            if collaborator.user_id == document.owner_id:
                raise CannotShareWithOwnerError("The owner already has access to the document.")
            if (
                unit_of_work.document_shares.find_share(document_id, collaborator.user_id)
                is not None
            ):
                raise AlreadySharedError("The document is already shared with that user.")

            try:
                share = unit_of_work.document_shares.add_share(
                    document_id, collaborator.user_id, self._clock.now()
                )
            except DatabaseConstraintViolationError as error:
                # Another request changed things between the checks above and the insert. The
                # transaction is unusable now; leaving the `with` block rolls it back.
                raise _translate_share_insert_race(error) from error
            unit_of_work.commit()
            return DocumentShareWithUser(
                user=UserSummary(user_id=collaborator.user_id, username=collaborator.username),
                shared_at=share.shared_at,
            )

    def revoke_access_of_user(
        self, owner: AuthenticatedUser, document_id: int, user_id: int
    ) -> None:
        """Removes the user's access; does nothing if they had none, so revoking twice is
        harmless. The user's comments stay on the document (FR-S3)."""
        with self._unit_of_work_factory.create_unit_of_work() as unit_of_work:
            self._access_policy.require_document_owned_by_user(
                unit_of_work, document_id, owner.user_id
            )
            was_removed = unit_of_work.document_shares.remove_share(document_id, user_id)
            if was_removed:
                # Only a revocation that changed something is news: if the user had no access
                # there is no stream of theirs to close.
                unit_of_work.event_publisher.publish(document_id, AccessRevoked(user_id))
            unit_of_work.commit()


def _translate_share_insert_race(error: DatabaseConstraintViolationError) -> Exception:
    if error.constraint_name == DOCUMENT_SHARES_PRIMARY_KEY:
        return AlreadySharedError("The document is already shared with that user.")
    if error.constraint_name == DOCUMENT_SHARES_DOCUMENT_FOREIGN_KEY:
        return DocumentNotFoundError("This document doesn't exist or you don't have access.")
    if error.constraint_name == DOCUMENT_SHARES_USER_FOREIGN_KEY:
        return UserNotFoundError("The user no longer exists.")
    return error
