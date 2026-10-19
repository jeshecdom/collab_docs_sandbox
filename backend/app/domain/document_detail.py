from dataclasses import dataclass

from app.domain.document_permissions import DocumentPermissions
from app.domain.document_summary import DocumentSummary


@dataclass(frozen=True)
class DocumentDetail:
    summary: DocumentSummary
    my_permissions: DocumentPermissions
