import re

import pytest
from flask.testing import FlaskClient

from tests.rest_api.comment_requests import (
    comment_path,
    comments_path,
    patch_comment,
    post_comment,
    post_comment_and_get_id,
)
from tests.rest_api.document_requests import (
    DOCUMENTS_PATH,
    SignedUpUser,
    delete_with,
    get_with,
    post_share,
    sign_up_user,
    upload_document_and_get_id,
)

TIMESTAMP_PATTERN = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
NOT_AN_EXISTING_DOCUMENT_ID = 999999
NOT_AN_EXISTING_COMMENT_ID = 888888
BEYOND_BIGINT = 2**63


def upload_shared_document(
    client: FlaskClient, content: bytes
) -> tuple[SignedUpUser, SignedUpUser, int]:
    """Alice uploads a document with the given content and shares it with bob."""
    alice = sign_up_user(client, "alice")
    bob = sign_up_user(client, "bob")
    document_id = upload_document_and_get_id(client, alice, "notes.txt", content)
    assert post_share(client, alice, document_id, "bob").status_code == 201
    return alice, bob, document_id


# --- POST /documents/{id}/comments ---


def test_posting_a_comment_returns_201_with_the_comment(api_client: FlaskClient) -> None:
    _, bob, document_id = upload_shared_document(api_client, b"Hello, world!")

    response = post_comment(api_client, bob, document_id, 7, 12, "world", "Which world?")

    assert response.status_code == 201
    body = response.get_json()
    assert set(body) == {
        "comment_id",
        "document_id",
        "author",
        "start_offset",
        "end_offset",
        "selected_text",
        "body",
        "created_at",
        "last_edited_at",
        "last_edited_by",
    }
    assert body["document_id"] == document_id
    assert body["author"] == {"user_id": bob.user_id, "username": "bob", "participant_number": 1}
    assert (body["start_offset"], body["end_offset"]) == (7, 12)
    assert body["selected_text"] == "world"
    assert body["body"] == "Which world?"
    assert TIMESTAMP_PATTERN.fullmatch(body["created_at"])
    assert body["last_edited_at"] is None
    assert body["last_edited_by"] is None


def test_the_owner_can_post_a_comment(api_client: FlaskClient) -> None:
    alice, _, document_id = upload_shared_document(api_client, b"Hello, world!")

    response = post_comment(api_client, alice, document_id, 0, 5, "Hello", "Hi")

    assert response.status_code == 201
    assert response.get_json()["author"]["user_id"] == alice.user_id


def test_a_range_across_lines_with_crlf_normalized_is_accepted(api_client: FlaskClient) -> None:
    # The upload turns CRLF into LF, so the offsets refer to "one\ntwo".
    alice, _, document_id = upload_shared_document(api_client, b"one\r\ntwo")

    response = post_comment(api_client, alice, document_id, 2, 5, "e\nt", "Across the break")

    assert response.status_code == 201


def test_a_selection_containing_emoji_is_anchored_by_code_points(
    api_client: FlaskClient,
) -> None:
    alice, _, document_id = upload_shared_document(api_client, "a😀b😀c".encode())

    response = post_comment(api_client, alice, document_id, 1, 4, "😀b😀", "Emoji")

    assert response.status_code == 201
    body = response.get_json()
    assert (body["start_offset"], body["end_offset"], body["selected_text"]) == (1, 4, "😀b😀")


def test_a_selection_whose_offsets_count_utf16_units_is_rejected(
    api_client: FlaskClient,
) -> None:
    alice, _, document_id = upload_shared_document(api_client, "a😀b😀c".encode())

    wrong_end = post_comment(api_client, alice, document_id, 1, 5, "😀b😀", "Emoji")
    beyond_end = post_comment(api_client, alice, document_id, 3, 7, "😀c", "Emoji")

    assert wrong_end.status_code == 400
    assert wrong_end.get_json()["error"]["code"] == "selection_mismatch"
    assert beyond_end.status_code == 400
    assert beyond_end.get_json()["error"]["code"] == "invalid_range"


@pytest.mark.parametrize(
    ("start_offset", "end_offset"),
    [(-1, 3), (2, 2), (4, 2), (0, 14), (13, 14), (0, 10**30)],
)
def test_an_empty_or_out_of_bounds_range_returns_400_invalid_range(
    api_client: FlaskClient, start_offset: int, end_offset: int
) -> None:
    alice, _, document_id = upload_shared_document(api_client, b"Hello, world!")

    response = post_comment(api_client, alice, document_id, start_offset, end_offset, "He", "Body")

    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "invalid_range"


def test_selected_text_that_differs_returns_400_selection_mismatch(
    api_client: FlaskClient,
) -> None:
    alice, _, document_id = upload_shared_document(api_client, b"Hello, world!")

    response = post_comment(api_client, alice, document_id, 0, 5, "Howdy", "Body")

    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "selection_mismatch"


@pytest.mark.parametrize(
    "invalid_body",
    ["", "   ", " \n\t ", "x" * 2001, "😀" * 2001, "has a nul \x00 inside", "lone \ud800"],
)
def test_a_body_that_is_blank_too_long_or_unstorable_returns_400_invalid_comment_body(
    api_client: FlaskClient, invalid_body: str
) -> None:
    alice, _, document_id = upload_shared_document(api_client, b"Hello, world!")

    response = post_comment(api_client, alice, document_id, 0, 5, "Hello", invalid_body)

    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "invalid_comment_body"


@pytest.mark.parametrize("valid_body", ["x", "x" * 2000, "😀" * 2000, "  padded \n"])
def test_a_body_of_1_to_2000_characters_is_accepted_and_kept_as_typed(
    api_client: FlaskClient, valid_body: str
) -> None:
    alice, _, document_id = upload_shared_document(api_client, b"Hello, world!")

    response = post_comment(api_client, alice, document_id, 0, 5, "Hello", valid_body)

    assert response.status_code == 201
    assert response.get_json()["body"] == valid_body


@pytest.mark.parametrize(
    ("invalid_body", "expected_fields"),
    [
        ({}, ["body", "end_offset", "selected_text", "start_offset"]),
        (
            {"start_offset": 0, "end_offset": 5, "selected_text": "Hello"},
            ["body"],
        ),
        (
            {"start_offset": "0", "end_offset": 5, "selected_text": "Hello", "body": "Hi"},
            ["start_offset"],
        ),
        (
            {"start_offset": 0, "end_offset": 5.0, "selected_text": "Hello", "body": "Hi"},
            ["end_offset"],
        ),
        (
            {"start_offset": True, "end_offset": 5, "selected_text": "Hello", "body": "Hi"},
            ["start_offset"],
        ),
        (
            {"start_offset": 0, "end_offset": 5, "selected_text": None, "body": "Hi"},
            ["selected_text"],
        ),
        (
            {"start_offset": 0, "end_offset": 5, "selected_text": "Hello", "body": 5},
            ["body"],
        ),
    ],
)
def test_a_create_body_of_the_wrong_shape_returns_400_invalid_request_body(
    api_client: FlaskClient, invalid_body: object, expected_fields: list[str]
) -> None:
    alice, _, document_id = upload_shared_document(api_client, b"Hello, world!")

    response = api_client.post(
        comments_path(document_id), json=invalid_body, headers=alice.authorization_headers
    )

    assert response.status_code == 400
    error = response.get_json()["error"]
    assert error["code"] == "invalid_request_body"
    assert error["details"] == {"fields": expected_fields}


@pytest.mark.parametrize("not_an_object", [["list"], "text", 5])
def test_a_create_body_that_is_not_a_json_object_returns_400_with_empty_details(
    api_client: FlaskClient, not_an_object: object
) -> None:
    alice, _, document_id = upload_shared_document(api_client, b"Hello, world!")

    response = api_client.post(
        comments_path(document_id), json=not_an_object, headers=alice.authorization_headers
    )

    assert response.status_code == 400
    error = response.get_json()["error"]
    assert (error["code"], error["details"]) == ("invalid_request_body", {})


def test_unknown_extra_fields_in_a_create_body_are_ignored(api_client: FlaskClient) -> None:
    alice, _, document_id = upload_shared_document(api_client, b"Hello, world!")

    response = api_client.post(
        comments_path(document_id),
        json={
            "start_offset": 0,
            "end_offset": 5,
            "selected_text": "Hello",
            "body": "Hi",
            "author_id": 12345,
        },
        headers=alice.authorization_headers,
    )

    assert response.status_code == 201
    assert response.get_json()["author"]["user_id"] == alice.user_id


def test_a_user_without_access_gets_404_when_posting(api_client: FlaskClient) -> None:
    _, _, document_id = upload_shared_document(api_client, b"Hello, world!")
    carol = sign_up_user(api_client, "carol")

    response = post_comment(api_client, carol, document_id, 0, 5, "Hello", "Let me in")

    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "document_not_found"


@pytest.mark.parametrize("impossible_document_id", [NOT_AN_EXISTING_DOCUMENT_ID, 0, BEYOND_BIGINT])
def test_posting_to_a_document_that_cannot_exist_returns_404(
    api_client: FlaskClient, impossible_document_id: int
) -> None:
    alice = sign_up_user(api_client, "alice")

    response = post_comment(api_client, alice, impossible_document_id, 0, 5, "Hello", "Body")

    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "document_not_found"


def test_the_range_is_checked_before_the_selected_text_and_the_body(
    api_client: FlaskClient,
) -> None:
    alice, _, document_id = upload_shared_document(api_client, b"Hello, world!")

    response = post_comment(api_client, alice, document_id, 5, 5, "wrong", "")

    assert response.get_json()["error"]["code"] == "invalid_range"


# --- participant numbers (FR-C7) ---


def test_participant_numbers_follow_the_order_of_first_comments(api_client: FlaskClient) -> None:
    alice, bob, document_id = upload_shared_document(api_client, b"Hello, world!")

    bobs_first = post_comment(api_client, bob, document_id, 0, 5, "Hello", "Bob first")
    alices = post_comment(api_client, alice, document_id, 0, 5, "Hello", "Alice second")
    bobs_second = post_comment(api_client, bob, document_id, 7, 12, "world", "Bob again")

    assert bobs_first.get_json()["author"]["participant_number"] == 1
    assert alices.get_json()["author"]["participant_number"] == 2
    assert bobs_second.get_json()["author"]["participant_number"] == 1


def test_participant_numbers_survive_deleting_comments_and_losing_access(
    api_client: FlaskClient,
) -> None:
    alice, bob, document_id = upload_shared_document(api_client, b"Hello, world!")
    post_comment(api_client, alice, document_id, 0, 5, "Hello", "Alice is 1")
    bobs_comment_id = post_comment_and_get_id(
        api_client, bob, document_id, 0, 5, "Hello", "Bob is 2"
    )
    assert (
        delete_with(api_client, bob, comment_path(document_id, bobs_comment_id)).status_code == 204
    )
    revoked = delete_with(api_client, alice, f"{DOCUMENTS_PATH}/{document_id}/shares/{bob.user_id}")
    assert revoked.status_code == 204
    carol = sign_up_user(api_client, "carol")
    post_share(api_client, alice, document_id, "carol")
    carols = post_comment(api_client, carol, document_id, 0, 5, "Hello", "Carol is 3")
    post_share(api_client, alice, document_id, "bob")

    bobs_new = post_comment(api_client, bob, document_id, 7, 12, "world", "Bob is still 2")

    assert carols.get_json()["author"]["participant_number"] == 3
    assert bobs_new.get_json()["author"]["participant_number"] == 2


# --- GET /documents/{id}/comments ---


def test_listing_returns_the_comments_oldest_first(api_client: FlaskClient) -> None:
    alice, bob, document_id = upload_shared_document(api_client, b"Hello, world!")
    first_id = post_comment_and_get_id(api_client, bob, document_id, 7, 12, "world", "First")
    second_id = post_comment_and_get_id(api_client, alice, document_id, 0, 5, "Hello", "Second")
    third_id = post_comment_and_get_id(
        api_client, bob, document_id, 0, 13, "Hello, world!", "Third"
    )

    response = get_with(api_client, alice, comments_path(document_id))

    assert response.status_code == 200
    body = response.get_json()
    assert set(body) == {"comments"}
    assert [comment["comment_id"] for comment in body["comments"]] == [
        first_id,
        second_id,
        third_id,
    ]
    assert [comment["author"]["username"] for comment in body["comments"]] == [
        "bob",
        "alice",
        "bob",
    ]


def test_listing_a_document_without_comments_returns_an_empty_list(
    api_client: FlaskClient,
) -> None:
    alice, _, document_id = upload_shared_document(api_client, b"Hello, world!")

    response = get_with(api_client, alice, comments_path(document_id))

    assert response.status_code == 200
    assert response.get_json() == {"comments": []}


def test_a_collaborator_sees_the_comments_of_the_owner(api_client: FlaskClient) -> None:
    alice, bob, document_id = upload_shared_document(api_client, b"Hello, world!")
    comment_id = post_comment_and_get_id(api_client, alice, document_id, 0, 5, "Hello", "Hi")

    response = get_with(api_client, bob, comments_path(document_id))

    assert [comment["comment_id"] for comment in response.get_json()["comments"]] == [comment_id]


def test_a_user_without_access_gets_404_when_listing(api_client: FlaskClient) -> None:
    _, _, document_id = upload_shared_document(api_client, b"Hello, world!")
    carol = sign_up_user(api_client, "carol")

    response = get_with(api_client, carol, comments_path(document_id))

    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "document_not_found"


def test_a_user_who_lost_access_gets_404_but_their_comments_remain(
    api_client: FlaskClient,
) -> None:
    alice, bob, document_id = upload_shared_document(api_client, b"Hello, world!")
    post_comment(api_client, bob, document_id, 0, 5, "Hello", "Bob was here")
    delete_with(api_client, alice, f"{DOCUMENTS_PATH}/{document_id}/shares/{bob.user_id}")

    bobs_view = get_with(api_client, bob, comments_path(document_id))
    owners_view = get_with(api_client, alice, comments_path(document_id))

    assert bobs_view.status_code == 404
    assert [comment["body"] for comment in owners_view.get_json()["comments"]] == ["Bob was here"]


@pytest.mark.parametrize("impossible_document_id", [NOT_AN_EXISTING_DOCUMENT_ID, 0, BEYOND_BIGINT])
def test_listing_comments_of_a_document_that_cannot_exist_returns_404(
    api_client: FlaskClient, impossible_document_id: int
) -> None:
    alice = sign_up_user(api_client, "alice")

    response = get_with(api_client, alice, comments_path(impossible_document_id))

    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "document_not_found"


def test_a_document_id_that_is_not_a_number_returns_404_not_found(
    api_client: FlaskClient,
) -> None:
    alice = sign_up_user(api_client, "alice")

    response = get_with(api_client, alice, "/api/v1/documents/abc/comments")

    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "not_found"


# --- PATCH /documents/{id}/comments/{comment_id} ---


def test_the_author_edits_their_comment(api_client: FlaskClient) -> None:
    _, bob, document_id = upload_shared_document(api_client, b"Hello, world!")
    comment_id = post_comment_and_get_id(api_client, bob, document_id, 7, 12, "world", "Original")

    response = patch_comment(api_client, bob, document_id, comment_id, "Changed")

    assert response.status_code == 200
    body = response.get_json()
    assert body["comment_id"] == comment_id
    assert body["body"] == "Changed"
    assert (body["start_offset"], body["end_offset"], body["selected_text"]) == (7, 12, "world")
    assert TIMESTAMP_PATTERN.fullmatch(body["last_edited_at"])
    assert body["last_edited_by"] == {"user_id": bob.user_id, "username": "bob"}
    assert body["author"] == {"user_id": bob.user_id, "username": "bob", "participant_number": 1}


def test_the_owner_edits_a_comment_of_a_collaborator_and_is_named_as_editor(
    api_client: FlaskClient,
) -> None:
    alice, bob, document_id = upload_shared_document(api_client, b"Hello, world!")
    comment_id = post_comment_and_get_id(api_client, bob, document_id, 7, 12, "world", "Rude")

    response = patch_comment(api_client, alice, document_id, comment_id, "Polite")

    assert response.status_code == 200
    body = response.get_json()
    assert body["body"] == "Polite"
    assert body["author"]["username"] == "bob"
    assert body["last_edited_by"] == {"user_id": alice.user_id, "username": "alice"}
    listed = get_with(api_client, bob, comments_path(document_id)).get_json()["comments"]
    assert listed == [body]


def test_a_collaborator_editing_the_comment_of_someone_else_gets_403(
    api_client: FlaskClient,
) -> None:
    alice, bob, document_id = upload_shared_document(api_client, b"Hello, world!")
    comment_id = post_comment_and_get_id(api_client, alice, document_id, 0, 5, "Hello", "Mine")

    response = patch_comment(api_client, bob, document_id, comment_id, "Hijacked")

    assert response.status_code == 403
    assert response.get_json()["error"]["code"] == "not_allowed"
    listed = get_with(api_client, alice, comments_path(document_id)).get_json()["comments"]
    assert [comment["body"] for comment in listed] == ["Mine"]


@pytest.mark.parametrize("invalid_body", ["", " \n\t ", "x" * 2001, "has a nul \x00 inside"])
def test_editing_with_an_invalid_body_returns_400_invalid_comment_body(
    api_client: FlaskClient, invalid_body: str
) -> None:
    _, bob, document_id = upload_shared_document(api_client, b"Hello, world!")
    comment_id = post_comment_and_get_id(api_client, bob, document_id, 7, 12, "world", "Original")

    response = patch_comment(api_client, bob, document_id, comment_id, invalid_body)

    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "invalid_comment_body"


@pytest.mark.parametrize("invalid_body", [{}, {"body": 5}, {"body": None}, ["Changed"]])
def test_an_edit_body_of_the_wrong_shape_returns_400_invalid_request_body(
    api_client: FlaskClient, invalid_body: object
) -> None:
    _, bob, document_id = upload_shared_document(api_client, b"Hello, world!")
    comment_id = post_comment_and_get_id(api_client, bob, document_id, 7, 12, "world", "Original")

    response = api_client.patch(
        comment_path(document_id, comment_id), json=invalid_body, headers=bob.authorization_headers
    )

    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "invalid_request_body"


@pytest.mark.parametrize("impossible_comment_id", [NOT_AN_EXISTING_COMMENT_ID, 0, BEYOND_BIGINT])
def test_editing_a_comment_that_cannot_exist_returns_404_comment_not_found(
    api_client: FlaskClient, impossible_comment_id: int
) -> None:
    alice, _, document_id = upload_shared_document(api_client, b"Hello, world!")

    response = patch_comment(api_client, alice, document_id, impossible_comment_id, "Body")

    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "comment_not_found"


def test_a_comment_cannot_be_edited_through_another_document(api_client: FlaskClient) -> None:
    alice, _, document_id = upload_shared_document(api_client, b"Hello, world!")
    other_document_id = upload_document_and_get_id(api_client, alice, "other.txt", b"Other text")
    comment_id = post_comment_and_get_id(
        api_client, alice, other_document_id, 0, 5, "Other", "Original"
    )

    response = patch_comment(api_client, alice, document_id, comment_id, "Changed")

    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "comment_not_found"


def test_a_user_without_access_gets_404_document_not_found_when_editing(
    api_client: FlaskClient,
) -> None:
    alice, _, document_id = upload_shared_document(api_client, b"Hello, world!")
    comment_id = post_comment_and_get_id(api_client, alice, document_id, 0, 5, "Hello", "Mine")
    carol = sign_up_user(api_client, "carol")

    response = patch_comment(api_client, carol, document_id, comment_id, "Hijacked")

    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "document_not_found"


# --- DELETE /documents/{id}/comments/{comment_id} ---


def test_the_author_deletes_their_comment(api_client: FlaskClient) -> None:
    alice, bob, document_id = upload_shared_document(api_client, b"Hello, world!")
    comment_id = post_comment_and_get_id(api_client, bob, document_id, 0, 5, "Hello", "Regret")

    response = delete_with(api_client, bob, comment_path(document_id, comment_id))

    assert response.status_code == 204
    assert response.data == b""
    listed = get_with(api_client, alice, comments_path(document_id)).get_json()
    assert listed == {"comments": []}


def test_the_owner_deletes_the_comment_of_a_collaborator(api_client: FlaskClient) -> None:
    alice, bob, document_id = upload_shared_document(api_client, b"Hello, world!")
    comment_id = post_comment_and_get_id(api_client, bob, document_id, 0, 5, "Hello", "Spam")

    response = delete_with(api_client, alice, comment_path(document_id, comment_id))

    assert response.status_code == 204
    listed = get_with(api_client, bob, comments_path(document_id)).get_json()
    assert listed == {"comments": []}


def test_a_collaborator_deleting_the_comment_of_someone_else_gets_403(
    api_client: FlaskClient,
) -> None:
    alice, bob, document_id = upload_shared_document(api_client, b"Hello, world!")
    comment_id = post_comment_and_get_id(api_client, alice, document_id, 0, 5, "Hello", "Mine")

    response = delete_with(api_client, bob, comment_path(document_id, comment_id))

    assert response.status_code == 403
    assert response.get_json()["error"]["code"] == "not_allowed"
    listed = get_with(api_client, alice, comments_path(document_id)).get_json()["comments"]
    assert [comment["comment_id"] for comment in listed] == [comment_id]


def test_deleting_a_comment_twice_returns_404_the_second_time(api_client: FlaskClient) -> None:
    alice, _, document_id = upload_shared_document(api_client, b"Hello, world!")
    comment_id = post_comment_and_get_id(api_client, alice, document_id, 0, 5, "Hello", "Mine")
    delete_with(api_client, alice, comment_path(document_id, comment_id))

    response = delete_with(api_client, alice, comment_path(document_id, comment_id))

    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "comment_not_found"


@pytest.mark.parametrize("impossible_comment_id", [NOT_AN_EXISTING_COMMENT_ID, 0, BEYOND_BIGINT])
def test_deleting_a_comment_that_cannot_exist_returns_404_comment_not_found(
    api_client: FlaskClient, impossible_comment_id: int
) -> None:
    alice, _, document_id = upload_shared_document(api_client, b"Hello, world!")

    response = delete_with(api_client, alice, comment_path(document_id, impossible_comment_id))

    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "comment_not_found"


def test_a_comment_cannot_be_deleted_through_another_document(api_client: FlaskClient) -> None:
    alice, _, document_id = upload_shared_document(api_client, b"Hello, world!")
    other_document_id = upload_document_and_get_id(api_client, alice, "other.txt", b"Other text")
    comment_id = post_comment_and_get_id(
        api_client, alice, other_document_id, 0, 5, "Other", "Keep me"
    )

    response = delete_with(api_client, alice, comment_path(document_id, comment_id))

    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "comment_not_found"
    listed = get_with(api_client, alice, comments_path(other_document_id)).get_json()["comments"]
    assert [comment["comment_id"] for comment in listed] == [comment_id]


def test_a_user_without_access_gets_404_document_not_found_when_deleting(
    api_client: FlaskClient,
) -> None:
    alice, _, document_id = upload_shared_document(api_client, b"Hello, world!")
    comment_id = post_comment_and_get_id(api_client, alice, document_id, 0, 5, "Hello", "Mine")
    carol = sign_up_user(api_client, "carol")

    response = delete_with(api_client, carol, comment_path(document_id, comment_id))

    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "document_not_found"


# --- comment_count in document summaries ---


def test_document_summaries_count_the_comments(api_client: FlaskClient) -> None:
    alice, bob, document_id = upload_shared_document(api_client, b"Hello, world!")
    other_document_id = upload_document_and_get_id(api_client, alice, "other.txt", b"Other text")
    post_comment(api_client, alice, document_id, 0, 5, "Hello", "One")
    post_comment(api_client, bob, document_id, 7, 12, "world", "Two")
    deleted_comment_id = post_comment_and_get_id(
        api_client, bob, document_id, 0, 13, "Hello, world!", "Three"
    )
    delete_with(api_client, bob, comment_path(document_id, deleted_comment_id))

    owned = get_with(api_client, alice, DOCUMENTS_PATH).get_json()["owned_documents"]
    shared = get_with(api_client, bob, DOCUMENTS_PATH).get_json()["shared_documents"]
    detail = get_with(api_client, bob, f"{DOCUMENTS_PATH}/{document_id}").get_json()

    counts_by_document_id = {summary["document_id"]: summary["comment_count"] for summary in owned}
    assert counts_by_document_id == {document_id: 2, other_document_id: 0}
    assert [summary["comment_count"] for summary in shared] == [2]
    assert detail["comment_count"] == 2


def test_deleting_a_document_removes_its_comments_and_participants(
    api_client: FlaskClient,
) -> None:
    alice, bob, document_id = upload_shared_document(api_client, b"Hello, world!")
    post_comment(api_client, alice, document_id, 0, 5, "Hello", "Gone soon")
    post_comment(api_client, bob, document_id, 0, 5, "Hello", "Gone too")

    assert delete_with(api_client, alice, f"{DOCUMENTS_PATH}/{document_id}").status_code == 204

    for user in (alice, bob):
        response = get_with(api_client, user, comments_path(document_id))
        assert response.status_code == 404
        assert response.get_json()["error"]["code"] == "document_not_found"
