from dataclasses import dataclass

from app.domain.document_summary import DocumentSummary


@dataclass(frozen=True)
class DocumentLists:
    owned_documents: list[DocumentSummary]
    shared_documents: list[DocumentSummary]
