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


def test_participants_are_found_by_user_id_keyed_by_user_id(unit_of_work: UnitOfWork) -> None:
    alice = add_user(unit_of_work, "alice")
    bob = add_user(unit_of_work, "bob")
    carol = add_user(unit_of_work, "carol")
    document = add_document(unit_of_work, alice)
    participants = unit_of_work.document_participants
    alices_participation = participants.add_participant(
        document.document_id, alice.user_id, 1, FIXED_TIME
    )
    bobs_participation = participants.add_participant(
        document.document_id, bob.user_id, 2, FIXED_TIME
    )

    found = participants.find_participants_by_user_ids(
        document.document_id, [alice.user_id, bob.user_id, carol.user_id]
    )

    # Carol never commented, so she is absent instead of being reported as an error.
    assert found == {alice.user_id: alices_participation, bob.user_id: bobs_participation}


def test_participants_found_by_user_id_are_scoped_to_the_document(
    unit_of_work: UnitOfWork,
) -> None:
    alice = add_user(unit_of_work, "alice")
    document = add_document(unit_of_work, alice)
    other_document = add_document(unit_of_work, alice)
    participants = unit_of_work.document_participants
    participants.add_participant(other_document.document_id, alice.user_id, 1, FIXED_TIME)

    assert participants.find_participants_by_user_ids(document.document_id, [alice.user_id]) == {}


def test_finding_participants_of_no_users_or_impossible_ids_finds_none(
    unit_of_work: UnitOfWork,
) -> None:
    alice = add_user(unit_of_work, "alice")
    document = add_document(unit_of_work, alice)
    participants = unit_of_work.document_participants
    participants.add_participant(document.document_id, alice.user_id, 1, FIXED_TIME)
    beyond_bigint = 2**63

    assert participants.find_participants_by_user_ids(document.document_id, []) == {}
    assert participants.find_participants_by_user_ids(document.document_id, [beyond_bigint]) == {}
    assert participants.find_participants_by_user_ids(beyond_bigint, [alice.user_id]) == {}
