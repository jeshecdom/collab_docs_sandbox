from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class DocumentShare:
    document_id: int
    user_id: int
    shared_at: datetime
