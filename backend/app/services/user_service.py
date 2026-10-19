from app.domain.constants import (
    PASSWORD_MAX_LENGTH,
    PASSWORD_MIN_LENGTH,
    USERNAME_MAX_LENGTH,
)
from app.domain.constraint_names import USERNAME_UNIQUE_IGNORING_CASE_INDEX
from app.domain.exceptions import (
    DatabaseConstraintViolationError,
    InvalidCredentialsError,
    InvalidPasswordError,
    InvalidUsernameError,
    UsernameTakenError,
)
from app.domain.user import User
from app.repositories.unit_of_work import UnitOfWorkFactory
from app.services.clock import Clock
from app.services.password_hasher import PasswordHasher
from app.services.username_format import follows_username_rules

# Verified against when a login names an unknown user, so that case takes as long as a wrong
# password and response time does not reveal which usernames exist (FR-A4).
_UNKNOWN_USER_PLACEHOLDER_PASSWORD = "placeholder-for-unknown-users"


class UserService:
    """Account rules: who may register, and whether a username and password belong together."""

    def __init__(
        self,
        unit_of_work_factory: UnitOfWorkFactory,
        password_hasher: PasswordHasher,
        clock: Clock,
    ) -> None:
        self._unit_of_work_factory = unit_of_work_factory
        self._password_hasher = password_hasher
        self._clock = clock
        self._unknown_user_password_hash = password_hasher.hash_password(
            _UNKNOWN_USER_PLACEHOLDER_PASSWORD
        )

    def register_user(self, username: str, password: str) -> User:
        if not follows_username_rules(username):
            raise InvalidUsernameError(
                f"The username must be 1 to {USERNAME_MAX_LENGTH} characters, using only "
                "letters, digits, underscores and hyphens.",
                {"max_length": USERNAME_MAX_LENGTH},
            )
        if not _is_acceptable_password(password):
            raise InvalidPasswordError(
                f"The password must be {PASSWORD_MIN_LENGTH} to {PASSWORD_MAX_LENGTH} characters.",
                {"min_length": PASSWORD_MIN_LENGTH, "max_length": PASSWORD_MAX_LENGTH},
            )

        with self._unit_of_work_factory.create_unit_of_work() as unit_of_work:
            if unit_of_work.users.find_user_by_username(username) is not None:
                raise UsernameTakenError("That username is already taken.")
            try:
                user = unit_of_work.users.add_user(
                    username=username,
                    password_hash=self._password_hasher.hash_password(password),
                    created_at=self._clock.now(),
                )
            except DatabaseConstraintViolationError as error:
                # Another signup took the name between the check above and the insert. The
                # transaction is unusable now; leaving the `with` block rolls it back.
                if error.constraint_name == USERNAME_UNIQUE_IGNORING_CASE_INDEX:
                    raise UsernameTakenError("That username is already taken.") from error
                raise
            unit_of_work.commit()
            return user

    def authenticate_user(self, username: str, password: str) -> User:
        """Wrong password and unknown username raise the same error (FR-A4)."""
        user = self._find_user_by_username_if_it_can_exist(username)
        if user is None:
            # Not dead code: the result is ignored on purpose. The verification takes as long as
            # one for an existing user, so response time does not reveal which usernames have an
            # account. Names that break the username rules take this path too, only to keep a
            # single branch; their format is public, so it protects nothing for them.
            self._password_hasher.verify_password(password, self._unknown_user_password_hash)
            raise InvalidCredentialsError("The username or password is incorrect.")
        if not self._password_hasher.verify_password(password, user.password_hash):
            raise InvalidCredentialsError("The username or password is incorrect.")
        return user

    def _find_user_by_username_if_it_can_exist(self, username: str) -> User | None:
        # A name that breaks the username rules cannot belong to any user, and skipping the
        # query also keeps characters PostgreSQL refuses, such as NUL, away from the database.
        if not follows_username_rules(username):
            return None
        with self._unit_of_work_factory.create_unit_of_work() as unit_of_work:
            return unit_of_work.users.find_user_by_username(username)


def _is_acceptable_password(password: str) -> bool:
    # len() counts Unicode code points, which is how the spec counts characters.
    if not PASSWORD_MIN_LENGTH <= len(password) <= PASSWORD_MAX_LENGTH:
        return False
    try:
        password.encode("utf-8")
    except UnicodeEncodeError:
        # Lone surrogates (possible through JSON escapes) cannot be hashed.
        return False
    return True
