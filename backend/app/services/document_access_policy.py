from app.domain.comment import Comment
from app.domain.document import Document
from app.domain.document_permissions import DocumentPermissions
from app.domain.exceptions import DocumentNotFoundError, PermissionDeniedError
from app.repositories.unit_of_work import UnitOfWork


class DocumentAccessPolicy:
    """Every decision about who may do what with a document.

    The owner and the collaborators are viewers; only the owner may share, delete and moderate
    comments. A user who cannot view a document is told it does not exist, so that its
    existence stays private (spec section 11); a viewer who lacks the right for an action is
    told it is not allowed.

    Compromise: the checks that must read the shares table take the caller's unit of work, so
    the decision and the action that follows it see the same snapshot of the database. The
    rules themselves stay in this class.
    """

    def require_document_visible_to_user(
        self, unit_of_work: UnitOfWork, document_id: int, user_id: int
    ) -> Document:
        document = unit_of_work.documents.find_document_by_id(document_id)
        if document is None or not self._is_viewer(unit_of_work, document, user_id):
            raise DocumentNotFoundError("This document doesn't exist or you don't have access.")
        return document

    def require_document_owned_by_user(
        self, unit_of_work: UnitOfWork, document_id: int, user_id: int
    ) -> Document:
        document = self.require_document_visible_to_user(unit_of_work, document_id, user_id)
        if not self._is_owner(document, user_id):
            raise PermissionDeniedError("Only the owner of the document can do this.")
        return document

    def require_user_may_change_comment(
        self, document: Document, comment: Comment, user_id: int
    ) -> None:
        """Editing and deleting follow one rule: the author, or the owner as moderator (FR-C4,
        FR-C5). The user must already be known to be a viewer of the document."""
        is_author = comment.author_id == user_id
        if (
            not is_author
            and not self.determine_permissions_of_user(document, user_id).can_moderate_comments
        ):
            raise PermissionDeniedError("Only the author or the document's owner can do this.")

    def determine_permissions_of_user(
        self, document: Document, user_id: int
    ) -> DocumentPermissions:
        """The permissions of a user who is already known to be a viewer of the document."""
        is_owner = self._is_owner(document, user_id)
        return DocumentPermissions(
            can_share=is_owner,
            can_delete_document=is_owner,
            can_moderate_comments=is_owner,
        )

    def _is_viewer(self, unit_of_work: UnitOfWork, document: Document, user_id: int) -> bool:
        if self._is_owner(document, user_id):
            return True
        return unit_of_work.document_shares.find_share(document.document_id, user_id) is not None

    @staticmethod
    def _is_owner(document: Document, user_id: int) -> bool:
        return document.owner_id == user_id
