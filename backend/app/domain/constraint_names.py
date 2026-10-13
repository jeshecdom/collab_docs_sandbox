"""Names of the database constraints and indexes.

When the database refuses a change, DatabaseConstraintViolationError carries the name of
the violated constraint. Services compare it with these constants, for example to turn a
race between two signups into "username taken", and tests use them to state which rule
they expect to fire.

Services must not import the ORM models, which is why the names live in `domain/`. The
ORM models use these constants for every name they set explicitly; the other names come
from the naming convention in `orm_models.py`, and a test checks that this module lists
exactly the names present in the migrated database. The Alembic migration keeps literal
names on purpose: a migration is a frozen snapshot and must not change when a constant does.
"""

# --- primary keys ---
USERS_PRIMARY_KEY = "pk_users"
DOCUMENTS_PRIMARY_KEY = "pk_documents"
DOCUMENT_CONTENTS_PRIMARY_KEY = "pk_document_contents"
DOCUMENT_SHARES_PRIMARY_KEY = "pk_document_shares"
DOCUMENT_PARTICIPANTS_PRIMARY_KEY = "pk_document_participants"
COMMENTS_PRIMARY_KEY = "pk_comments"
REFRESH_TOKENS_PRIMARY_KEY = "pk_refresh_tokens"

# --- foreign keys ---
DOCUMENTS_OWNER_FOREIGN_KEY = "fk_documents_owner_id_users"
DOCUMENT_CONTENTS_DOCUMENT_FOREIGN_KEY = "fk_document_contents_document_id_documents"
DOCUMENT_SHARES_DOCUMENT_FOREIGN_KEY = "fk_document_shares_document_id_documents"
DOCUMENT_SHARES_USER_FOREIGN_KEY = "fk_document_shares_user_id_users"
DOCUMENT_PARTICIPANTS_DOCUMENT_FOREIGN_KEY = "fk_document_participants_document_id_documents"
DOCUMENT_PARTICIPANTS_USER_FOREIGN_KEY = "fk_document_participants_user_id_users"
COMMENTS_DOCUMENT_FOREIGN_KEY = "fk_comments_document_id_documents"
COMMENTS_AUTHOR_FOREIGN_KEY = "fk_comments_author_id_users"
COMMENTS_LAST_EDITED_BY_FOREIGN_KEY = "fk_comments_last_edited_by_users"
REFRESH_TOKENS_USER_FOREIGN_KEY = "fk_refresh_tokens_user_id_users"

# --- unique rules ---
# A unique index on lower(username): usernames are unique ignoring letter case (FR-A2).
USERNAME_UNIQUE_IGNORING_CASE_INDEX = "uq_users_username_lower"
DOCUMENT_PARTICIPANTS_NUMBER_UNIQUE = "uq_document_participants_document_id_participant_number"
REFRESH_TOKENS_HASH_UNIQUE = "uq_refresh_tokens_token_hash"

# --- check constraints ---
USERNAME_PATTERN_CHECK = "ck_users_username_pattern"
COMMENT_OFFSETS_ORDERED_CHECK = "ck_comments_offsets_ordered"
COMMENT_BODY_LENGTH_CHECK = "ck_comments_body_length"

# --- plain indexes ---
DOCUMENTS_OWNER_INDEX = "ix_documents_owner_id"
DOCUMENT_SHARES_USER_INDEX = "ix_document_shares_user_id"
COMMENTS_DOCUMENT_INDEX = "ix_comments_document_id"
REFRESH_TOKENS_USER_INDEX = "ix_refresh_tokens_user_id"
