"""Create the initial schema: the seven tables of spec section 10.

Revision ID: 0001
Revises:
Create Date: 2026-10-06
"""

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _timestamp(name: str, *, nullable: bool = False) -> sa.Column[Any]:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def _identity_primary_key(name: str) -> sa.Column[Any]:
    return sa.Column(name, sa.BigInteger(), sa.Identity(always=True), nullable=False)


def upgrade() -> None:
    op.create_table(
        "users",
        _identity_primary_key("user_id"),
        sa.Column("username", sa.String(20), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        _timestamp("created_at"),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_users")),
        sa.CheckConstraint(
            "username ~ '^[A-Za-z0-9_-]{1,20}$'", name=op.f("ck_users_username_pattern")
        ),
    )
    op.create_index("uq_users_username_lower", "users", [sa.text("lower(username)")], unique=True)

    op.create_table(
        "documents",
        _identity_primary_key("document_id"),
        sa.Column("owner_id", sa.BigInteger(), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        _timestamp("created_at"),
        sa.PrimaryKeyConstraint("document_id", name=op.f("pk_documents")),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.user_id"], name=op.f("fk_documents_owner_id_users")
        ),
    )
    op.create_index(op.f("ix_documents_owner_id"), "documents", ["owner_id"])

    op.create_table(
        "document_contents",
        sa.Column("document_id", sa.BigInteger(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("document_id", name=op.f("pk_document_contents")),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.document_id"],
            name=op.f("fk_document_contents_document_id_documents"),
            ondelete="CASCADE",
        ),
    )

    op.create_table(
        "document_shares",
        sa.Column("document_id", sa.BigInteger(), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        _timestamp("shared_at"),
        sa.PrimaryKeyConstraint("document_id", "user_id", name=op.f("pk_document_shares")),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.document_id"],
            name=op.f("fk_document_shares_document_id_documents"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.user_id"], name=op.f("fk_document_shares_user_id_users")
        ),
    )
    op.create_index(op.f("ix_document_shares_user_id"), "document_shares", ["user_id"])

    op.create_table(
        "document_participants",
        sa.Column("document_id", sa.BigInteger(), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("participant_number", sa.Integer(), nullable=False),
        _timestamp("first_participated_at"),
        sa.PrimaryKeyConstraint("document_id", "user_id", name=op.f("pk_document_participants")),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.document_id"],
            name=op.f("fk_document_participants_document_id_documents"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.user_id"], name=op.f("fk_document_participants_user_id_users")
        ),
        sa.UniqueConstraint(
            "document_id",
            "participant_number",
            name=op.f("uq_document_participants_document_id_participant_number"),
        ),
    )

    op.create_table(
        "comments",
        _identity_primary_key("comment_id"),
        sa.Column("document_id", sa.BigInteger(), nullable=False),
        sa.Column("author_id", sa.BigInteger(), nullable=False),
        sa.Column("start_offset", sa.Integer(), nullable=False),
        sa.Column("end_offset", sa.Integer(), nullable=False),
        sa.Column("selected_text", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        _timestamp("created_at"),
        _timestamp("last_edited_at", nullable=True),
        sa.Column("last_edited_by", sa.BigInteger(), nullable=True),
        sa.PrimaryKeyConstraint("comment_id", name=op.f("pk_comments")),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.document_id"],
            name=op.f("fk_comments_document_id_documents"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["author_id"], ["users.user_id"], name=op.f("fk_comments_author_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["last_edited_by"], ["users.user_id"], name=op.f("fk_comments_last_edited_by_users")
        ),
        sa.CheckConstraint(
            "0 <= start_offset AND start_offset < end_offset",
            name=op.f("ck_comments_offsets_ordered"),
        ),
        sa.CheckConstraint(
            "char_length(body) BETWEEN 1 AND 2000", name=op.f("ck_comments_body_length")
        ),
    )
    op.create_index(op.f("ix_comments_document_id"), "comments", ["document_id"])

    op.create_table(
        "refresh_tokens",
        _identity_primary_key("refresh_token_id"),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("token_hash", sa.CHAR(64), nullable=False),
        _timestamp("created_at"),
        _timestamp("expires_at"),
        _timestamp("revoked_at", nullable=True),
        sa.PrimaryKeyConstraint("refresh_token_id", name=op.f("pk_refresh_tokens")),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.user_id"],
            name=op.f("fk_refresh_tokens_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("token_hash", name=op.f("uq_refresh_tokens_token_hash")),
    )
    op.create_index(op.f("ix_refresh_tokens_user_id"), "refresh_tokens", ["user_id"])


def downgrade() -> None:
    # Reverse dependency order; dropping a table also drops its indexes.
    for table_name in (
        "refresh_tokens",
        "comments",
        "document_participants",
        "document_shares",
        "document_contents",
        "documents",
        "users",
    ):
        op.drop_table(table_name)
