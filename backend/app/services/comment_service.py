from app.domain.authenticated_user import AuthenticatedUser
from app.domain.comment_view import CommentView
from app.domain.constraint_names import (
    COMMENTS_AUTHOR_FOREIGN_KEY,
    DOCUMENT_PARTICIPANTS_USER_FOREIGN_KEY,
)
from app.domain.exceptions import (
    DatabaseConstraintViolationError,
    DocumentNotFoundError,
    UserNotFoundError,
)
from app.repositories.unit_of_work import UnitOfWork, UnitOfWorkFactory
from app.server_events.events import CommentCreated, CommentDeleted, CommentUpdated
from app.services.clock import Clock
from app.services.comment_validator import CommentValidator
from app.services.comment_view_builder import CommentViewBuilder
from app.services.document_access_policy import DocumentAccessPolicy

# PostgreSQL text cannot hold NUL, although it is valid UTF-8.
_NUL = "\x00"


class CommentService:
    """Creating, listing, editing and deleting the comments of a document (FR-C1 to FR-C7).

    Every operation first requires the caller to be a viewer of the document, so a user
    without access learns nothing about its comments. Offsets are Unicode code points, which
    is what Python's `len` and slicing count on a `str`.
    """

    def __init__(
        self,
        unit_of_work_factory: UnitOfWorkFactory,
        access_policy: DocumentAccessPolicy,
        validator: CommentValidator,
        view_builder: CommentViewBuilder,
        clock: Clock,
    ) -> None:
        self._unit_of_work_factory = unit_of_work_factory
        self._access_policy = access_policy
        self._validator = validator
        self._view_builder = view_builder
        self._clock = clock

    def list_comments_of_document(
        self, user: AuthenticatedUser, document_id: int
    ) -> list[CommentView]:
        """Oldest first."""
        with self._unit_of_work_factory.create_unit_of_work() as unit_of_work:
            self._access_policy.require_document_visible_to_user(
                unit_of_work, document_id, user.user_id
            )
            comments = unit_of_work.comments.list_comments_of_document(document_id)
            return self._view_builder.build_comment_views(unit_of_work, document_id, comments)

    def create_comment(
        self,
        author: AuthenticatedUser,
        document_id: int,
        start_offset: int,
        end_offset: int,
        selected_text: str,
        body: str,
    ) -> CommentView:
        with self._unit_of_work_factory.create_unit_of_work() as unit_of_work:
            self._access_policy.require_document_visible_to_user(
                unit_of_work, document_id, author.user_id
            )
            content = unit_of_work.document_contents.find_content(document_id)
            if content is None:
                # The content row is created together with the document, so this means the
                # document was deleted between the two reads.
                raise DocumentNotFoundError("This document doesn't exist or you don't have access.")
            self._validator.require_range_inside_text(start_offset, end_offset, len(content))
            self._validator.require_selection_to_match_text(
                content, start_offset, end_offset, selected_text
            )
            self._validator.require_acceptable_body(body)

            # Holding the document's row lock until the commit makes concurrent comments on
            # one document run one after the other. Without it, two users commenting for the
            # first time could both read the same highest participant number and both take
            # the next one, and one of them would fail on the unique participant number.
            # The lock also keeps the document from being deleted while the comment is added.
            locked_document = unit_of_work.documents.find_document_by_id_and_lock_row(document_id)
            if locked_document is None:
                raise DocumentNotFoundError("This document doesn't exist or you don't have access.")
            try:
                self._register_participant_if_first_comment(
                    unit_of_work, document_id, author.user_id
                )
                comment = unit_of_work.comments.add_comment(
                    document_id=document_id,
                    author_id=author.user_id,
                    start_offset=start_offset,
                    end_offset=end_offset,
                    selected_text=selected_text,
                    body=body,
                    created_at=self._clock.now(),
                )
            except DatabaseConstraintViolationError as error:
                # The transaction is unusable now; leaving the `with` block rolls it back.
                raise _translate_comment_insert_race(error) from error
            view = self._view_builder.build_comment_views(unit_of_work, document_id, [comment])[0]
            unit_of_work.event_publisher.publish(document_id, CommentCreated(view))
            unit_of_work.commit()
            return view

    def edit_comment(
        self, editor: AuthenticatedUser, document_id: int, comment_id: int, body: str
    ) -> CommentView:
        """Only the body can change, never the range. `last_edited_by` records the editor, who
        is the owner when a comment of someone else is moderated."""
        with self._unit_of_work_factory.create_unit_of_work() as unit_of_work:
            document = self._access_policy.require_document_visible_to_user(
                unit_of_work, document_id, editor.user_id
            )
            comment = self._validator.require_comment_of_document(
                unit_of_work, document_id, comment_id
            )
            self._access_policy.require_user_may_change_comment(document, comment, editor.user_id)
            self._validator.require_acceptable_body(body)

            updated_comment = unit_of_work.comments.update_comment_body(
                comment_id, body, self._clock.now(), editor.user_id
            )
            if updated_comment is None:
                raise self._validator.build_comment_not_found_error()
            view = self._view_builder.build_comment_views(
                unit_of_work, document_id, [updated_comment]
            )[0]
            unit_of_work.event_publisher.publish(document_id, CommentUpdated(view))
            unit_of_work.commit()
            return view

    def delete_comment(self, user: AuthenticatedUser, document_id: int, comment_id: int) -> None:
        with self._unit_of_work_factory.create_unit_of_work() as unit_of_work:
            document = self._access_policy.require_document_visible_to_user(
                unit_of_work, document_id, user.user_id
            )
            comment = self._validator.require_comment_of_document(
                unit_of_work, document_id, comment_id
            )
            self._access_policy.require_user_may_change_comment(document, comment, user.user_id)
            # If another request deleted the comment in the meantime the end state is the one
            # asked for, so this is not an error. That request has already published the
            # event, and publishing it again would announce a deletion that did not happen here.
            was_deleted = unit_of_work.comments.delete_comment(comment_id)
            if was_deleted:
                unit_of_work.event_publisher.publish(document_id, CommentDeleted(comment_id))
            unit_of_work.commit()

    def _register_participant_if_first_comment(
        self, unit_of_work: UnitOfWork, document_id: int, user_id: int
    ) -> None:
        """Gives the user the next participant number the first time they comment on the
        document. The number is permanent (FR-C7): nothing here or elsewhere removes it
        before the document itself is deleted."""
        participants = unit_of_work.document_participants
        if participants.find_participant(document_id, user_id) is not None:
            return
        highest_number = participants.find_highest_participant_number(document_id)
        next_number = 1 if highest_number is None else highest_number + 1
        participants.add_participant(document_id, user_id, next_number, self._clock.now())


def _translate_comment_insert_race(error: DatabaseConstraintViolationError) -> Exception:
    if error.constraint_name in (
        COMMENTS_AUTHOR_FOREIGN_KEY,
        DOCUMENT_PARTICIPANTS_USER_FOREIGN_KEY,
    ):
        return UserNotFoundError("The user no longer exists.")
    return error
