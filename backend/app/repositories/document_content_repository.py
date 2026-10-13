from abc import ABC, abstractmethod


class DocumentContentRepository(ABC):
    """Simple operations on the stored document text, with no business rules.

    The text is kept apart from document metadata so that large texts can move to object
    storage later by replacing only the implementation (spec section 17).

    Services decide whether a change is allowed before calling. The database constraints are
    only a safety net: a violated one raises DatabaseConstraintViolationError, after which
    the transaction must be rolled back and not reused.
    """

    @abstractmethod
    def add_content(self, document_id: int, content: str) -> None: ...

    @abstractmethod
    def find_content(self, document_id: int) -> str | None: ...
