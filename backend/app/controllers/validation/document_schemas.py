from pydantic import BaseModel, ConfigDict

from app.controllers.validation.timestamp_format import ApiTimestamp
from app.controllers.validation.user_schemas import UserSummaryResponse
from app.domain.document_detail import DocumentDetail
from app.domain.document_lists import DocumentLists
from app.domain.document_permissions import DocumentPermissions
from app.domain.document_share_with_user import DocumentShareWithUser
from app.domain.document_summary import DocumentSummary


class DocumentSummaryResponse(BaseModel):
    document_id: int
    title: str
    owner: UserSummaryResponse
    created_at: ApiTimestamp
    comment_count: int

    @classmethod
    def from_document_summary(cls, summary: DocumentSummary) -> "DocumentSummaryResponse":
        return cls(
            document_id=summary.document_id,
            title=summary.title,
            owner=UserSummaryResponse.from_user_summary(summary.owner),
            created_at=summary.created_at,
            comment_count=summary.comment_count,
        )


class DocumentPermissionsResponse(BaseModel):
    can_share: bool
    can_delete_document: bool
    can_moderate_comments: bool

    @classmethod
    def from_document_permissions(
        cls, permissions: DocumentPermissions
    ) -> "DocumentPermissionsResponse":
        return cls(
            can_share=permissions.can_share,
            can_delete_document=permissions.can_delete_document,
            can_moderate_comments=permissions.can_moderate_comments,
        )


class DocumentDetailResponse(DocumentSummaryResponse):
    my_permissions: DocumentPermissionsResponse

    @classmethod
    def from_document_detail(cls, detail: DocumentDetail) -> "DocumentDetailResponse":
        summary = detail.summary
        return cls(
            document_id=summary.document_id,
            title=summary.title,
            owner=UserSummaryResponse.from_user_summary(summary.owner),
            created_at=summary.created_at,
            comment_count=summary.comment_count,
            my_permissions=DocumentPermissionsResponse.from_document_permissions(
                detail.my_permissions
            ),
        )


class DocumentListsResponse(BaseModel):
    owned_documents: list[DocumentSummaryResponse]
    shared_documents: list[DocumentSummaryResponse]

    @classmethod
    def from_document_lists(cls, lists: DocumentLists) -> "DocumentListsResponse":
        return cls(
            owned_documents=[
                DocumentSummaryResponse.from_document_summary(summary)
                for summary in lists.owned_documents
            ],
            shared_documents=[
                DocumentSummaryResponse.from_document_summary(summary)
                for summary in lists.shared_documents
            ],
        )


class ShareDocumentRequest(BaseModel):
    """Body of a share request: one username. Whether it names a user is decided by the service."""

    model_config = ConfigDict(strict=True)

    username: str


class DocumentShareResponse(BaseModel):
    user: UserSummaryResponse
    shared_at: ApiTimestamp

    @classmethod
    def from_document_share(cls, share: DocumentShareWithUser) -> "DocumentShareResponse":
        return cls(
            user=UserSummaryResponse.from_user_summary(share.user), shared_at=share.shared_at
        )


class DocumentSharesResponse(BaseModel):
    shares: list[DocumentShareResponse]
