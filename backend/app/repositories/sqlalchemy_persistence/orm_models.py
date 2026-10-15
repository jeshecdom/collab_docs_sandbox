"""SQLAlchemy table definitions, mirroring spec section 10 table by table.

These classes must never be imported outside `repositories/`: callers work with the
dataclasses in `domain/`. The initial Alembic migration is written by hand against the
same spec, and a test verifies that migration and these models describe the same schema.
"""

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import CHAR
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.domain.constants import (
    COMMENT_BODY_MAX_LENGTH,
    COMMENT_BODY_MIN_LENGTH,
    DOCUMENT_TITLE_MAX_LENGTH,
    TOKEN_HASH_LENGTH,
    USERNAME_MAX_LENGTH,
    USERNAME_PATTERN,
)
from app.domain.constraint_names import (
    COMMENT_BODY_LENGTH_CHECK,
    COMMENT_OFFSETS_ORDERED_CHECK,
    DOCUMENT_PARTICIPANTS_NUMBER_UNIQUE,
    USERNAME_PATTERN_CHECK,
    USERNAME_UNIQUE_IGNORING_CASE_INDEX,
)

# Names make database errors readable. Primary keys, foreign keys, plain indexes and the
# refresh token hash uniqueness get theirs from this convention; every other name is set
# explicitly from app/domain/constraint_names.py, so there is no "ck" entry here.
_NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_name)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=_NAMING_CONVENTION)


def _identity_primary_key() -> Mapped[int]:
    return mapped_column(BigInteger, Identity(always=True), primary_key=True)


def _timestamp_column(*, nullable: bool = False) -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), nullable=nullable)


class UserRecord(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(f"username ~ '^{USERNAME_PATTERN}$'", name=USERNAME_PATTERN_CHECK),
    )

    user_id: Mapped[int] = _identity_primary_key()
    username: Mapped[str] = mapped_column(String(USERNAME_MAX_LENGTH))
    password_hash: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = _timestamp_column()


# Case-insensitive uniqueness while keeping the username exactly as typed (FR-A2).
# Declared after the class because the expression needs the mapped column.
Index(USERNAME_UNIQUE_IGNORING_CASE_INDEX, func.lower(UserRecord.username), unique=True)


class DocumentRecord(Base):
    __tablename__ = "documents"

    document_id: Mapped[int] = _identity_primary_key()
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.user_id"), index=True)
    title: Mapped[str] = mapped_column(String(DOCUMENT_TITLE_MAX_LENGTH))
    created_at: Mapped[datetime] = _timestamp_column()


class DocumentContentRecord(Base):
    __tablename__ = "document_contents"

    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.document_id", ondelete="CASCADE"), primary_key=True
    )
    content: Mapped[str] = mapped_column(Text)


class DocumentShareRecord(Base):
    __tablename__ = "document_shares"

    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.document_id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[int] = mapped_column(ForeignKey("users.user_id"), primary_key=True, index=True)
    shared_at: Mapped[datetime] = _timestamp_column()


class DocumentParticipantRecord(Base):
    __tablename__ = "document_participants"
    __table_args__ = (
        # Named explicitly because the default convention would name it after one column only.
        UniqueConstraint(
            "document_id",
            "participant_number",
            name=DOCUMENT_PARTICIPANTS_NUMBER_UNIQUE,
        ),
    )

    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.document_id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[int] = mapped_column(ForeignKey("users.user_id"), primary_key=True)
    participant_number: Mapped[int] = mapped_column(Integer)
    first_participated_at: Mapped[datetime] = _timestamp_column()


class CommentRecord(Base):
    __tablename__ = "comments"
    __table_args__ = (
        CheckConstraint(
            "0 <= start_offset AND start_offset < end_offset", name=COMMENT_OFFSETS_ORDERED_CHECK
        ),
        # char_length counts characters (code points), matching the 2000-character rule (FR-C3).
        CheckConstraint(
            f"char_length(body) BETWEEN {COMMENT_BODY_MIN_LENGTH} AND {COMMENT_BODY_MAX_LENGTH}",
            name=COMMENT_BODY_LENGTH_CHECK,
        ),
    )

    comment_id: Mapped[int] = _identity_primary_key()
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.document_id", ondelete="CASCADE"), index=True
    )
    author_id: Mapped[int] = mapped_column(ForeignKey("users.user_id"))
    start_offset: Mapped[int] = mapped_column(Integer)
    end_offset: Mapped[int] = mapped_column(Integer)
    selected_text: Mapped[str] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = _timestamp_column()
    last_edited_at: Mapped[datetime | None] = _timestamp_column(nullable=True)
    last_edited_by: Mapped[int | None] = mapped_column(ForeignKey("users.user_id"), nullable=True)


class RefreshTokenRecord(Base):
    __tablename__ = "refresh_tokens"

    refresh_token_id: Mapped[int] = _identity_primary_key()
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.user_id", ondelete="CASCADE"), index=True
    )
    token_hash: Mapped[str] = mapped_column(CHAR(TOKEN_HASH_LENGTH), unique=True)
    created_at: Mapped[datetime] = _timestamp_column()
    expires_at: Mapped[datetime] = _timestamp_column()
    revoked_at: Mapped[datetime | None] = _timestamp_column(nullable=True)
