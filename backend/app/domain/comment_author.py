from dataclasses import dataclass


@dataclass(frozen=True)
class CommentAuthor:
    """The author of a comment as shown with it: the public part of the user plus the number
    that decides their highlight color in this document (FR-C7)."""

    user_id: int
    username: str
    participant_number: int
