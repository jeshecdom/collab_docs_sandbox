import logging
from datetime import timedelta

from app.domain.authenticated_user import AuthenticatedUser
from app.domain.authentication_session import AuthenticationSession
from app.domain.exceptions import InvalidRefreshTokenError
from app.domain.user import User
from app.repositories.unit_of_work import UnitOfWork, UnitOfWorkFactory
from app.services.access_token_issuer import AccessTokenIssuer
from app.services.clock import Clock
from app.services.refresh_token_generator import RefreshTokenGenerator
from app.services.refresh_token_hasher import RefreshTokenHasher
from app.services.user_service import UserService

_logger = logging.getLogger(__name__)
_REFRESH_TOKEN_REFUSED_MESSAGE = "The refresh token is missing, expired or revoked."


class AuthService:
    """Login sessions: an access token plus a rotating refresh token recorded in the database."""

    def __init__(
        self,
        unit_of_work_factory: UnitOfWorkFactory,
        user_service: UserService,
        access_token_issuer: AccessTokenIssuer,
        refresh_token_generator: RefreshTokenGenerator,
        refresh_token_hasher: RefreshTokenHasher,
        clock: Clock,
        refresh_token_lifetime: timedelta,
    ) -> None:
        self._unit_of_work_factory = unit_of_work_factory
        self._user_service = user_service
        self._access_token_issuer = access_token_issuer
        self._refresh_token_generator = refresh_token_generator
        self._refresh_token_hasher = refresh_token_hasher
        self._clock = clock
        self._refresh_token_lifetime = refresh_token_lifetime

    def sign_up(self, username: str, password: str) -> AuthenticationSession:
        user = self._user_service.register_user(username, password)
        # A second transaction on purpose: if it fails, the account still exists and the user
        # can log in, which is better than losing a valid signup.
        with self._unit_of_work_factory.create_unit_of_work() as unit_of_work:
            session = self._open_session(unit_of_work, user)
            unit_of_work.commit()
            return session

    def log_in(self, username: str, password: str) -> AuthenticationSession:
        user = self._user_service.authenticate_user(username, password)
        with self._unit_of_work_factory.create_unit_of_work() as unit_of_work:
            session = self._open_session(unit_of_work, user)
            unit_of_work.commit()
        self._delete_expired_refresh_tokens_of_user_if_possible(user)
        return session

    def refresh_session(self, presented_refresh_token: str | None) -> AuthenticationSession:
        """Exchanges a refresh token for a new session. The presented token stops working."""
        if not presented_refresh_token:
            raise InvalidRefreshTokenError(_REFRESH_TOKEN_REFUSED_MESSAGE)
        now = self._clock.now()

        with self._unit_of_work_factory.create_unit_of_work() as unit_of_work:
            stored_token = unit_of_work.refresh_tokens.find_refresh_token_by_hash(
                self._refresh_token_hasher.hash_refresh_token(presented_refresh_token)
            )
            if (
                stored_token is None
                or stored_token.revoked_at is not None
                or stored_token.expires_at <= now
            ):
                raise InvalidRefreshTokenError(_REFRESH_TOKEN_REFUSED_MESSAGE)

            # The conditional revoke decides a race between two requests that present the same
            # token: only the one that actually revoked it may continue.
            if not unit_of_work.refresh_tokens.revoke_refresh_token(
                stored_token.refresh_token_id, now
            ):
                raise InvalidRefreshTokenError(_REFRESH_TOKEN_REFUSED_MESSAGE)

            user = unit_of_work.users.find_user_by_id(stored_token.user_id)
            if user is None:
                # Not reachable while refresh_tokens cascades from users; kept as a refusal
                # rather than a crash in case that ever changes.
                raise InvalidRefreshTokenError(_REFRESH_TOKEN_REFUSED_MESSAGE)

            session = self._open_session(unit_of_work, user)
            unit_of_work.commit()
            return session

    def log_out(self, presented_refresh_token: str | None) -> None:
        """Revokes the token if it is valid and does nothing otherwise, so logging out twice
        is harmless and the client can always clear its cookie."""
        if not presented_refresh_token:
            return
        with self._unit_of_work_factory.create_unit_of_work() as unit_of_work:
            stored_token = unit_of_work.refresh_tokens.find_refresh_token_by_hash(
                self._refresh_token_hasher.hash_refresh_token(presented_refresh_token)
            )
            if stored_token is None or stored_token.revoked_at is not None:
                return
            unit_of_work.refresh_tokens.revoke_refresh_token(
                stored_token.refresh_token_id, self._clock.now()
            )
            unit_of_work.commit()

    def authenticate_access_token(self, access_token: str) -> AuthenticatedUser:
        return self._access_token_issuer.verify_access_token(access_token)

    def _delete_expired_refresh_tokens_of_user_if_possible(self, user: User) -> None:
        """Housekeeping that keeps the table small without needing a scheduler.

        It is an optimization, not part of logging in, so it runs in its own transaction after
        the session is committed and a failure is only logged: whether it exists must never
        change what log_in does. A savepoint inside the login transaction would give the same
        isolation, but savepoints are not allowed in repositories and services have no access
        to them.
        """
        try:
            with self._unit_of_work_factory.create_unit_of_work() as unit_of_work:
                unit_of_work.refresh_tokens.delete_expired_refresh_tokens_of_user(
                    user.user_id, self._clock.now()
                )
                unit_of_work.commit()
        except Exception:
            # Broad on purpose: services cannot import the database library's exception types,
            # and nothing the cleanup raises may fail a login that already succeeded.
            _logger.warning(
                "Could not delete the expired refresh tokens of user %s.",
                user.user_id,
                exc_info=True,
            )

    def _open_session(self, unit_of_work: UnitOfWork, user: User) -> AuthenticationSession:
        now = self._clock.now()
        refresh_token = self._refresh_token_generator.generate_refresh_token()
        unit_of_work.refresh_tokens.add_refresh_token(
            user_id=user.user_id,
            token_hash=self._refresh_token_hasher.hash_refresh_token(refresh_token),
            created_at=now,
            expires_at=now + self._refresh_token_lifetime,
        )
        access_token = self._access_token_issuer.issue_access_token(
            AuthenticatedUser(user_id=user.user_id, username=user.username)
        )
        return AuthenticationSession(
            user=user, access_token=access_token, refresh_token=refresh_token
        )
