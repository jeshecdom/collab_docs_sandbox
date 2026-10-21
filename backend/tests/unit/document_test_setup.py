from dataclasses import dataclass
from datetime import datetime

from app.domain.authenticated_user import AuthenticatedUser
from app.services.comment_service import CommentService
from app.services.comment_validator import CommentValidator
from app.services.comment_view_builder import CommentViewBuilder
from app.services.document_access_policy import DocumentAccessPolicy
from app.services.document_service import DocumentService
from app.services.document_sharing_service import DocumentSharingService
from app.services.document_upload_validator import DocumentUploadValidator
from tests.fakes.fake_clock import FakeClock
from tests.fakes.in_memory_persistence import InMemoryDatabase


@dataclass(frozen=True)
class DocumentTestSetup:
    """The document and comment services wired to fakes, plus methods that put rows straight
    into the in-memory database so a test states exactly the data it starts from. Every value a
    test may assert on is a parameter."""

    database: InMemoryDatabase
    clock: FakeClock
    document_service: DocumentService
    sharing_service: DocumentSharingService
    comment_service: CommentService

    def add_user(self, username: str) -> AuthenticatedUser:
        with self.database.create_unit_of_work() as unit_of_work:
            user = unit_of_work.users.add_user(username, "unused-hash", self.clock.now())
            unit_of_work.commit()
        return AuthenticatedUser(user_id=user.user_id, username=user.username)

    def add_document(
        self, owner: AuthenticatedUser, title: str, content: str, created_at: datetime
    ) -> int:
        with self.database.create_unit_of_work() as unit_of_work:
            document = unit_of_work.documents.add_document(owner.user_id, title, created_at)
            unit_of_work.document_contents.add_content(document.document_id, content)
            unit_of_work.commit()
        return document.document_id

    def add_share(
        self, document_id: int, collaborator: AuthenticatedUser, shared_at: datetime
    ) -> None:
        with self.database.create_unit_of_work() as unit_of_work:
            unit_of_work.document_shares.add_share(document_id, collaborator.user_id, shared_at)
            unit_of_work.commit()

    def add_comment(self, document_id: int, author: AuthenticatedUser) -> None:
        """The comment's range and text are irrelevant to the services under test here."""
        with self.database.create_unit_of_work() as unit_of_work:
            unit_of_work.comments.add_comment(
                document_id, author.user_id, 0, 1, "x", "comment body", self.clock.now()
            )
            unit_of_work.commit()

    def remove_user(self, user: AuthenticatedUser) -> None:
        """Simulates the user being deleted, which v1 does not allow but a later version may."""
        # Straight into the committed tables: repositories have no way to delete users.
        del self.database.tables.users[user.user_id]

    def has_document(self, document_id: int) -> bool:
        with self.database.create_unit_of_work() as unit_of_work:
            return unit_of_work.documents.find_document_by_id(document_id) is not None


def build_document_test_setup(
    clock: FakeClock, max_document_lines: int, max_line_length: int
) -> DocumentTestSetup:
    database = InMemoryDatabase()
    access_policy = DocumentAccessPolicy()
    return DocumentTestSetup(
        database=database,
        clock=clock,
        document_service=DocumentService(
            unit_of_work_factory=database,
            upload_validator=DocumentUploadValidator(max_document_lines, max_line_length),
            access_policy=access_policy,
            clock=clock,
        ),
        sharing_service=DocumentSharingService(
            unit_of_work_factory=database, access_policy=access_policy, clock=clock
        ),
        comment_service=CommentService(
            unit_of_work_factory=database,
            access_policy=access_policy,
            validator=CommentValidator(),
            view_builder=CommentViewBuilder(),
            clock=clock,
        ),
    )
