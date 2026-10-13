from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Document:
    document_id: int
    owner_id: int
    title: str
    created_at: datetime
