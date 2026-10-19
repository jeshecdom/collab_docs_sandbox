import re

from app.domain.constants import USERNAME_PATTERN

# Matched with fullmatch instead of anchors because `$` also matches before a trailing newline.
_USERNAME_REGEX = re.compile(USERNAME_PATTERN)


def follows_username_rules(username: str) -> bool:
    """Whether the text could be somebody's username.

    Services use it both to validate new usernames and to skip a database lookup for a name
    that cannot exist, which also keeps characters PostgreSQL refuses, such as NUL, away from
    the database.
    """
    return _USERNAME_REGEX.fullmatch(username) is not None
