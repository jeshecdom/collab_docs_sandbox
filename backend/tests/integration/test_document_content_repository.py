from app.repositories.unit_of_work import UnitOfWork
from tests.integration.builders import FIXED_TIME, add_user


def test_content_round_trips_unchanged_including_whitespace_and_emoji(
    unit_of_work: UnitOfWork,
) -> None:
    owner = add_user(unit_of_work)
    document = unit_of_work.documents.add_document(owner.user_id, "notes.txt", FIXED_TIME)
    content = "  indented\n\ttabbed \U0001f600\n\ntrailing  \n"

    unit_of_work.document_contents.add_content(document.document_id, content)

    assert unit_of_work.document_contents.find_content(document.document_id) == content


def test_missing_content_finds_nothing(unit_of_work: UnitOfWork) -> None:
    assert unit_of_work.document_contents.find_content(999_999) is None
