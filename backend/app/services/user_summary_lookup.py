from collections.abc import Collection

from app.domain.exceptions import UserNotFoundError
from app.domain.user_summary import UserSummary
from app.repositories.unit_of_work import UnitOfWork


def require_user_summaries(
    unit_of_work: UnitOfWork, user_ids: Collection[int]
) -> dict[int, UserSummary]:
    """The public part of each user that a view needs to show, such as a document's owners,
    found with a single query and keyed by user id.

    A foreign key guarantees the users exist when a view is built from rows that reference
    them, but a future version may let users be deleted, and then a user could vanish between
    reading those rows and this lookup. That is reported as a missing user, not as a bug.
    """
    users_by_id = unit_of_work.users.find_users_by_ids(user_ids)
    missing_user_ids = sorted(set(user_ids) - users_by_id.keys())
    if missing_user_ids:
        raise UserNotFoundError(
            "These users do not exist: " + ", ".join(str(user_id) for user_id in missing_user_ids),
            {"user_ids": missing_user_ids},
        )
    return {
        user_id: UserSummary(user_id=user.user_id, username=user.username)
        for user_id, user in users_by_id.items()
    }
