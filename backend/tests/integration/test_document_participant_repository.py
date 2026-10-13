from app.repositories.unit_of_work import UnitOfWork
from tests.integration.builders import FIXED_TIME, add_document, add_user


def test_added_participant_can_be_found(unit_of_work: UnitOfWork) -> None:
    owner = add_user(unit_of_work)
    document = add_document(unit_of_work, owner)

    participant = unit_of_work.document_participants.add_participant(
        document.document_id, owner.user_id, 1, FIXED_TIME
    )

    assert (
        unit_of_work.document_participants.find_participant(document.document_id, owner.user_id)
        == participant
    )
    assert (participant.participant_number, participant.first_participated_at) == (1, FIXED_TIME)


def test_user_who_never_commented_is_not_a_participant(unit_of_work: UnitOfWork) -> None:
    owner = add_user(unit_of_work)
    document = add_document(unit_of_work, owner)

    assert (
        unit_of_work.document_participants.find_participant(document.document_id, owner.user_id)
        is None
    )


def test_highest_participant_number_is_none_before_anyone_comments(
    unit_of_work: UnitOfWork,
) -> None:
    document = add_document(unit_of_work, add_user(unit_of_work))

    assert (
        unit_of_work.document_participants.find_highest_participant_number(document.document_id)
        is None
    )


def test_highest_participant_number_is_scoped_to_the_document(unit_of_work: UnitOfWork) -> None:
    owner = add_user(unit_of_work, "alice")
    other_user = add_user(unit_of_work, "bob")
    document = add_document(unit_of_work, owner)
    other_document = add_document(unit_of_work, owner)
    participants = unit_of_work.document_participants
    participants.add_participant(document.document_id, owner.user_id, 1, FIXED_TIME)
    participants.add_participant(document.document_id, other_user.user_id, 2, FIXED_TIME)
    participants.add_participant(other_document.document_id, owner.user_id, 1, FIXED_TIME)

    assert participants.find_highest_participant_number(document.document_id) == 2
    assert participants.find_highest_participant_number(other_document.document_id) == 1
