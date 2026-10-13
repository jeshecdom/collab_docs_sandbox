from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class DocumentParticipant:
    document_id: int
    user_id: int
    participant_number: int
    first_participated_at: datetime
