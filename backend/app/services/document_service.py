from collections.abc import Sequence

from app.domain.authenticated_user import AuthenticatedUser
from app.domain.document import Document
from app.domain.document_detail import DocumentDetail
from app.domain.document_lists import DocumentLists
from app.domain.document_summary import DocumentSummary
from app.domain.exceptions import DocumentNotFoundError
from app.domain.user_summary import UserSummary
from app.repositories.unit_of_work import UnitOfWork, UnitOfWorkFactory
from app.server_events.events import DocumentDeleted
from app.services.clock import Clock
from app.services.document_access_policy import DocumentAccessPolicy
from app.services.document_upload_validator import DocumentUploadValidator
from app.services.user_summary_lookup import require_user_summaries


class DocumentService:
    """Uploading, listing, reading and deleting documents."""

    def __init__(
        self,
        unit_of_work_factory: UnitOfWorkFactory,
        upload_validator: DocumentUploadValidator,
        access_policy: DocumentAccessPolicy,
        clock: Clock,
    ) -> None:
        self._unit_of_work_factory = unit_of_work_factory
        self._upload_validator = upload_validator
        self._access_policy = access_policy
        self._clock = clock

    def upload_document(
        self, owner: AuthenticatedUser, filename: str, raw_content: bytes
    ) -> DocumentSummary:
        upload = self._upload_validator.validate_and_normalize(filename, raw_content)
        with self._unit_of_work_factory.create_unit_of_work() as unit_of_work:
            document = unit_of_work.documents.add_document(
                owner_id=owner.user_id, title=upload.title, created_at=self._clock.now()
            )
            unit_of_work.document_contents.add_content(document.document_id, upload.content)
            unit_of_work.commit()
        # A new document has no comments, so there is nothing to look up.
        return DocumentSummary(
            document_id=document.document_id,
            title=document.title,
            owner=UserSummary(user_id=owner.user_id, username=owner.username),
            created_at=document.created_at,
            comment_count=0,
        )

    def list_documents_of_user(self, user: AuthenticatedUser) -> DocumentLists:
        with self._unit_of_work_factory.create_unit_of_work() as unit_of_work:
            owned_documents = unit_of_work.documents.list_documents_owned_by(user.user_id)
            shared_documents = unit_of_work.documents.list_documents_shared_with(user.user_id)
            summaries = self._summarize_documents(
                unit_of_work, [*owned_documents, *shared_documents]
            )
        return DocumentLists(
            owned_documents=summaries[: len(owned_documents)],
            shared_documents=summaries[len(owned_documents) :],
        )

    def get_document_detail(self, user: AuthenticatedUser, document_id: int) -> DocumentDetail:
        with self._unit_of_work_factory.create_unit_of_work() as unit_of_work:
            document = self._access_policy.require_document_visible_to_user(
                unit_of_work, document_id, user.user_id
            )
            summary = self._summarize_documents(unit_of_work, [document])[0]
        return DocumentDetail(
            summary=summary,
            my_permissions=self._access_policy.determine_permissions_of_user(
                document, user.user_id
            ),
        )

    def get_document_content(self, user: AuthenticatedUser, document_id: int) -> str:
        with self._unit_of_work_factory.create_unit_of_work() as unit_of_work:
            document = self._access_policy.require_document_visible_to_user(
                unit_of_work, document_id, user.user_id
            )
            content = unit_of_work.document_contents.find_content(document.document_id)
        if content is None:
            # The content row is created together with the document, so this means the
            # document was deleted between the two reads.
            raise DocumentNotFoundError("This document doesn't exist or you don't have access.")
        return content

    def delete_document(self, user: AuthenticatedUser, document_id: int) -> None:
        with self._unit_of_work_factory.create_unit_of_work() as unit_of_work:
            document = self._access_policy.require_document_owned_by_user(
                unit_of_work, document_id, user.user_id
            )
            # The database removes the content, shares, participants and comments with it.
            was_deleted = unit_of_work.documents.delete_document(document.document_id)
            if was_deleted:
                # Viewers who have the document open are sent back to the welcome page.
                unit_of_work.event_publisher.publish(document.document_id, DocumentDeleted())
            unit_of_work.commit()

    def _summarize_documents(
        self, unit_of_work: UnitOfWork, documents: Sequence[Document]
    ) -> list[DocumentSummary]:
        """Adds each document's owner and comment count, keeping the order of `documents`."""
        unique_owner_ids = {document.owner_id for document in documents}
        owners_by_id = require_user_summaries(unit_of_work, unique_owner_ids)
        comment_counts = unit_of_work.comments.count_comments_by_document(
            [document.document_id for document in documents]
        )
        return [
            DocumentSummary(
                document_id=document.document_id,
                title=document.title,
                owner=owners_by_id[document.owner_id],
                created_at=document.created_at,
                comment_count=comment_counts.get(document.document_id, 0),
            )
            for document in documents
        ]
