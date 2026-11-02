# CommentDocs — Requirements Specification (v1)

Oct 5, 2026 · @Jesús

## 1. Overview and scope

CommentDocs v1 is a web application where users upload plain-text documents, share them with other users, and attach comments to selected passages, with every comment appearing for all viewers in real time.

This is a portfolio project. Its code will be read and extended by humans, so clarity, clear abstractions and SOLID design matter as much as working features (see section 19).

The system has four parts:

- A **React single-page app** (TypeScript) that users interact with.
- A **REST API backend** (Python, Flask) with a layered architecture, which handles every request except the real-time stream.
- An **events service** (Python, Starlette on uvicorn, asynchronous) that only holds the Server-Sent Events (SSE) streams for real-time updates. It lives in the same codebase as the REST API and shares its domain, services and repositories, but runs as its own process, because a long-lived connection would occupy a whole thread of the REST API's server for as long as it stays open.
- A **PostgreSQL database** holding all data, including document content.

The frontend and backend are separate deployables that communicate only over HTTP, so a different client (for example a mobile app) can replace the frontend later.

Everything runs with Docker Compose, locally and on the production server.

## 2. Glossary

These terms are used with exactly these meanings in this document and in the code.

| Term | Meaning |
| --- | --- |
| Owner | The user who uploaded a document. Ownership never changes. |
| Collaborator | A user a document has been shared with. The owner is not a collaborator. |
| Viewer | Anyone who can open a document: the owner or a collaborator. |
| Comment | A text note attached to a range of characters in a document. |
| Anchor | A comment's range: `start_offset` (inclusive) and `end_offset` (exclusive), measured in Unicode code points. |
| Participant | A user who has posted at least one comment on a document. |
| Participant number | The order (1, 2, 3…) in which a user first commented on a document. Permanent for that user and document. |
| Segment | A maximal run of characters covered by exactly the same set of comments. Computed in the frontend. |
| Access token | A short-lived JWT sent in the `Authorization` header. |
| Refresh token | A long-lived random token in an httpOnly cookie, used to obtain new access tokens. |

## 3. Functional requirements: accounts and authentication

Only logged-in users can use the system; every page except login and signup, and every API endpoint except the auth and health endpoints, requires authentication.

**FR-A1 Sign up.** A user creates an account with a username and password. On success the user is logged in immediately.

**FR-A2 Username rules.**

- 1 to 20 characters, using only `A–Z`, `a–z`, `0–9`, `_` and `-`.
- Unique case-insensitively: if `Alice` exists, `alice` is rejected.
- Stored and displayed exactly as typed.

**FR-A3 Password rules.** Minimum 8 characters, maximum 128. Stored only as an Argon2 hash.

**FR-A4 Log in.** Wrong password and unknown username produce the same error, so login cannot be used to discover which usernames exist.

**FR-A5 Stay logged in.** Reloading the page keeps the user logged in while their refresh token is valid (7 days).

**FR-A6 Log out.** Available from the header of every logged-in page. Logging out revokes the refresh token on the server and clears all cached data in the browser.

**FR-A7 Not in v1.** Password change, password reset and account deletion.

## 4. Functional requirements: documents

Documents are immutable plain-text files: once uploaded, their content never changes, and only comments are added to them.

**FR-D1 Upload.** Any user can upload a `.txt` file from the welcome page. The uploader becomes its owner. The title is the original filename.

**FR-D2 Upload validation.** The server rejects a file, with a specific error, when:

| Rule | Error code |
| --- | --- |
| Extension is not `.txt` | `invalid_file_type` |
| Filename (including the extension) longer than 255 characters | `filename_too_long` (details: length, maximum) |
| Content is not valid UTF-8 | `invalid_encoding` |
| File is empty | `empty_file` |
| More than 1000 lines | `too_many_lines` (details: line count, maximum) |
| Any line longer than 500 characters | `line_too_long` (details: line number, length, maximum) |
| Request body larger than 2 MB | `file_too_large` (HTTP 413) |

Characters are counted as Unicode code points. The frontend file picker accepts only `.txt` but performs no other validation; the server is the single source of truth.

The rules are checked in the order of the table, so a file that breaks several of them is always reported with the first one. Details of each rule:

- **Extension:** `.txt` is matched ignoring letter case, so `NOTES.TXT` is accepted. A filename containing a NUL character also gets `invalid_file_type`, because the database cannot store it.
- **Encoding:** a NUL character (U+0000) in the content gets `invalid_encoding`, because it is valid UTF-8 but the database cannot store it.
- **Empty:** a file is empty when nothing remains of its content after normalization (FR-D3). A file that contains only a line break is not empty.
- **Lines:** lines are separated only by LF (after normalization). A final LF ends the last line and does not start another one, so `a\nb\n` has two lines. Other characters that some tools treat as line breaks (form feed, vertical tab, U+0085, U+2028, U+2029) do not separate lines. A line's length does not include its line break.
- **Error details:** `filename_too_long` has `{ "length": 256, "max_length": 255 }`, `too_many_lines` has `{ "line_count": 1001, "max_lines": 1000 }`, `line_too_long` has `{ "line_number": 214, "length": 612, "max_length": 500 }` (line numbers start at 1), and `file_too_large` has `{ "max_bytes": 2097152 }`.

**FR-D3 Normalization.** Before storing, the server removes a leading byte-order mark (U+FEFF), if there is one, and converts all CRLF and CR line endings to LF. Offsets always refer to this normalized text. The byte-order mark is removed because browsers drop it when they decode the text, so keeping it would shift every offset the client computes by one.

**FR-D4 Welcome page lists.** The welcome page shows two lists: "Your documents" and "Shared with you". Each entry shows the title, owner, upload date and comment count. Clicking an entry opens the document.

**FR-D5 Viewing.** The document content is displayed verbatim, in a monospace font, preserving all whitespace and wrapping long lines (`white-space: pre-wrap`). No formatting of any kind is applied.

**FR-D6 Delete.** Only the owner can delete a document, after confirming in a dialog. Deleting removes its content, shares, participants and all comments, including other users' comments. Viewers who have it open are notified and returned to the welcome page.

**FR-D7 One open document.** A user views one document at a time.

**FR-D8 Not in v1.** Editing content, renaming, transferring ownership, pagination, and formats other than `.txt`.

## 5. Functional requirements: sharing

Only the owner manages access, from a Share dialog opened next to each owned document on the welcome page.

**FR-S1 Share.** The owner enters one username and clicks Share. Errors are shown inline in the dialog:

- `unknown_username`: no such user.
- `cannot_share_with_owner`: the owner entered their own username.
- `already_shared`: that user already has access.

**FR-S2 See access.** The dialog lists every collaborator with the date access was granted.

**FR-S3 Revoke.** The owner can revoke a collaborator's access. That user's existing comments remain on the document. If the user has the document open, they are notified and returned to the welcome page. Revoking is idempotent: if the user has no access, the request still succeeds with 204 and changes nothing, because the end state is what the owner asked for.

**FR-S4 Equal rights.** All collaborators have the same rights: read the document, read all comments, and post comments. Collaborators cannot share or re-share.

**FR-S5 No live welcome page.** A newly shared document appears in the recipient's list the next time the welcome page loads.

## 6. Functional requirements: comments

Any viewer can comment on any range of text; authors manage their own comments, and the owner can moderate all of them.

**FR-C1 Create.** The viewer selects text with the mouse. A floating comment button appears over the selection. Clicking it opens a floating text box with Cancel and Post buttons. Post attaches the comment to the selected range.

**FR-C2 Anchoring.** A comment's range is stored as absolute offsets into the normalized document text:

- `start_offset` is inclusive, `end_offset` is exclusive, both counted in Unicode code points.
- The range must be non-empty and lie inside the document (`invalid_range` otherwise). It may span multiple lines.
- The client also sends the selected text. The server checks it equals the document text at those offsets and rejects mismatches with `selection_mismatch`. This catches offset-conversion bugs in the client.

**FR-C3 Content.** Plain text, 1 to 2000 characters. Comments are flat; there are no replies or threads. A body that breaks a rule gets `invalid_comment_body`. Details:

- **Length:** counted in Unicode code points on the body as typed.
- **Whitespace only:** a body that is empty after trimming whitespace from both ends (for example `"   "` or `"\n\t"`) is rejected. A body that has other characters is stored exactly as typed, including its leading and trailing whitespace.
- **Unstorable characters:** a body containing a NUL character (U+0000), or a lone surrogate (which JSON escapes can produce), is rejected, because the database cannot store them.
- The same rules apply when a comment is edited (FR-C4).

**FR-C4 Edit.** Only the body can be edited, not the range. The author can edit their own comments. The document owner can edit any comment. When the owner edits someone else's comment, the comment displays "edited by \<owner>".

**FR-C5 Delete.** The author can delete their own comments. The document owner can delete any comment.

**FR-C6 Metadata shown.** Each comment shows its author, author's color swatch, body, creation time, and, if edited, when and by whom.

**FR-C7 Participant numbers.** The first time a user comments on a document (owner included), they receive the next participant number for that document. The number never changes, even if the user deletes all their comments or loses access. It is removed only when the document is deleted.

## 7. Functional requirements: highlights and real-time behavior

Commented text is shown as highlighted segments, and every change to comments appears for all viewers of the document within about a second, without reloading.

**FR-H1 Segments.** The text is split into segments at every comment boundary. A segment's comment set is every comment whose range fully contains it. Example with comments 1 (10, 20), 2 (5, 15) and 3 (12, 40):

| Segment (inclusive) | Comments |
| --- | --- |
| 5–9 | 2 |
| 10–11 | 1, 2 |
| 12–14 | 1, 2, 3 |
| 15–19 | 1, 3 |
| 20–39 | 3 |

Segments are never merged, so the comments shown for any click are exactly true for that spot.

**FR-H2 Colors.** A segment covered by one comment uses its author's color: the palette entry for their participant number, wrapping around when the palette runs out. A segment covered by two or more comments uses a neutral shade that darkens as the count grows (depth shading).

**FR-H3 Tooltip.** Hovering a highlighted segment shows a tooltip with the number of comments and the authors' usernames, for example "3 comments: alice, bob, carol". No counts or names are drawn inside the text.

**FR-H4 Side pane.** Clicking a highlighted segment shows, in a side pane, every comment covering that spot, oldest first. When nothing is selected, the pane shows: "Select text to comment, or click a highlight to read comments."

**FR-H5 Pane-to-text linking.** Hovering a comment in the side pane outlines that comment's full range in the text.

**FR-H6 Click versus selection.** A mouse-up counts as a click on a segment only when the browser's text selection is empty. Otherwise it starts a new comment (FR-C1).

**FR-H7 Real-time updates.** New, edited and deleted comments by anyone update the highlights and the side pane for every viewer. The side pane tracks the clicked position, so it updates by itself when comments covering it appear or disappear.

**FR-H8 Forced exit.** When the document is deleted, or the viewer's access is revoked, the viewer sees a short notice and is returned to the welcome page.

**FR-H9 Connection status.** The document page shows "Live" while the event stream is connected and "Reconnecting…" while it is not.

## 8. Architecture overview

The system runs as four containers: nginx serving the React build and proxying the API, the Flask backend, the events service, and PostgreSQL. nginx sends `GET /api/v1/documents/{document_id}/events` to the events service and every other `/api/` request to the Flask backend.

&#91;embedded content: system architecture · browser, nginx, three backend layers, PostgreSQL\]

Each request passes through nginx, then controllers, services and repositories. When a service publishes an event, NOTIFY is sent in the same transaction, and every events-service worker's listener task pushes the event to its open SSE streams.

The embedded diagram predates the events service; it must be redrawn with the fourth container.

## 9. Backend design

The backend is one Python codebase in three layers, where each layer depends only on the one below it and on interfaces, never on concrete implementations of other layers. It runs as two applications: the REST API (Flask, synchronous) and the events service (Starlette, asynchronous). Both use the same services, repositories and domain model; only their controllers and their composition roots differ.

**Stack.** Python 3.12, Flask (app factory pattern, blueprints), Starlette (events service), SQLAlchemy 2.x ORM, Alembic migrations, psycopg 3, PyJWT, argon2-cffi, pydantic for request/response schemas, gunicorn with `gthread` workers (REST API), uvicorn (events service), pytest.

**Folder layout.** `backend/app/` holds one shared core and two thin applications. The core is used by both applications: `domain/`, `repositories/` (the only code that uses SQLAlchemy), `services/` (all business rules), `server_events/` (the interfaces and the event types; its `postgres/` subpackage is the implementation that only the events service chooses) and `http_shared/` (what both HTTP interfaces have in common: URL prefixes, the error format, bearer-token parsing and the response models of data that both send). Each application adds only what belongs to its web framework: `rest_api/` (Flask: controllers, request validation, the authentication decorator, the error handler, the composition root and the factory) and `events_service/` (Starlette: the stream endpoint, its authentication decorator, error handlers, composition root and factory). Same-named files in the two applications, such as `container.py` and `require_authentication.py`, do the same job for their framework. `settings.py` stays at the root. Which application uses a service is decided only by that application's composition root: there are no per-application copies of services or repositories. The core never imports an application, the applications never import each other, and a web framework is imported only inside its own application; a test enforces these rules.

**Synchronous and asynchronous code.** Services and repositories stay synchronous. The events service runs everything on one asyncio event loop per process and must never block it, so it calls the synchronous services and repositories (the access check when a stream opens, loading a full comment for an event) in a worker thread with `asyncio.to_thread`. Only the code that waits on connections is asynchronous: the stream endpoint, the event subscriptions, the notification listener and `DocumentEventService`, the one service that awaits a subscription.

**Layers.**

1. **Controllers**: Flask blueprints under `/api/v1` in `rest_api/controllers/`, and the events service's stream endpoint in `events_service/`. They parse and validate requests with pydantic schemas, call one service method, and serialize the result. They contain no business rules and never touch the database.
2. **Services** (`services/`): all business rules and permission checks: `AuthService`, `UserService`, `DocumentService`, `DocumentSharingService`, `CommentService`, `DocumentEventService`, `DocumentAccessPolicy`. Services receive their dependencies (repositories, broadcaster, clock, password hasher, token issuer) through constructor injection.
3. **Repositories** (`repositories/`): the only code that uses SQLAlchemy. Each is defined as an abstract interface plus a SQLAlchemy implementation: `UserRepository`, `DocumentRepository`, `DocumentContentRepository`, `DocumentShareRepository`, `DocumentParticipantRepository`, `CommentRepository`, `RefreshTokenRepository`.

**Domain model** (`domain/`): plain dataclasses (`User`, `Document`, `Comment`, `DocumentShare`, …) that services work with. ORM models are converted to domain objects inside repositories, so services never see ORM classes.

**Domain exceptions.** Services raise exceptions such as `DocumentNotFoundError`, `PermissionDeniedError`, `UsernameTakenError` and `UploadValidationError`. Each carries a stable error code. One framework-neutral table maps each kind of domain error to its HTTP status; each application has one error handler that uses it to produce the JSON error format (section 11), so both applications answer every error identically.

**Key abstractions.**

- `DocumentContentRepository`: stores and fetches content by `document_id`. The v1 implementation uses the `document_contents` table; a future S3 implementation would change only this class.
- `EventPublisher`: `publish(document_id, event)`. Services reach it as a member of the unit of work (`unit_of_work.event_publisher`), because an event must belong to the same database transaction as the change that caused it. The SQLAlchemy implementation sends `NOTIFY` through the unit of work's own session, so SQLAlchemy stays inside the persistence layer. The fake unit of work hands the event to an `InMemoryEventBroadcaster` only when it commits, as the database does. See section 12.
- `EventBroadcaster`: `async subscribe(document_id, user_id) -> EventSubscription`, the receiving side, used only by the events service. It takes the user because `access.revoked` must reach only the revoked user's streams, and a subscription that does not know whose it is cannot be filtered. Implementations: `InMemoryEventBroadcaster` (unit tests) and `PostgresEventBroadcaster` (all running environments, owns the listener task and the subscriber queues). It has no `publish`.
- `EventSubscription`: `async wait_for_next_event(timeout_seconds)` returns the next event, or nothing when the timeout passes first; `close()` releases the subscription. Subscriptions are `asyncio` queues that live on the event loop of their process, so the registry of subscriptions needs no locks.
- The event types, `EventPublisher`, `EventBroadcaster`, `EventSubscription` and the in-memory implementation live in the package `app/server_events/`, which is not a service. Its interfaces import nothing from `services/` or `repositories/`, so services and repositories can depend on them without import cycles. The `PostgresEventBroadcaster` is in a subpackage, may depend on repositories and `CommentViewBuilder` (to load full comments), and is chosen only in the events service's composition root.
- `PasswordHasher` and `AccessTokenIssuer`: wrap Argon2 and JWT so services can be tested with fakes.
- `Clock`: provides the current time, so time-dependent rules are testable.
- `DocumentUploadValidator`: one class owning all upload rules and normalization from FR-D2 and FR-D3. Limits come from configuration.

**Composition roots.** Each application has one module that builds every concrete object it needs and wires them together: `app/rest_api/container.py` for the REST API and `app/events_service/container.py` for the events service. They are the only places that choose implementations. The REST API never builds an `EventBroadcaster`; the events service never builds the services that change data.

**Transactions.** One database transaction per request, opened and committed by a unit-of-work helper used by the services. Event notifications are sent inside that transaction (section 12).

**Configuration.** All settings come from environment variables, read once into a typed `Settings` object: database URL, JWT secret, token lifetimes, upload limits, CORS origins, cookie settings.

## 10. Data model

PostgreSQL 16 holds seven tables; all are created and changed only through Alembic migrations. All primary keys are `BIGINT GENERATED ALWAYS AS IDENTITY` unless stated, all timestamps are `TIMESTAMPTZ` in UTC, and all columns are `NOT NULL` unless marked nullable.

**users**

| Column | Type | Constraints |
| --- | --- | --- |
| user\_id | BIGINT | PK |
| username | VARCHAR(20) | Unique index on `lower(username)`; CHECK `username ~ '^[A-Za-z0-9_-]{1,20}$'` |
| password\_hash | TEXT | Argon2 hash (includes salt and parameters) |
| created\_at | TIMESTAMPTZ |  |

**documents**

| Column | Type | Constraints |
| --- | --- | --- |
| document\_id | BIGINT | PK |
| owner\_id | BIGINT | FK → users; indexed |
| title | VARCHAR(255) | Original filename |
| created\_at | TIMESTAMPTZ |  |

**document\_contents**

| Column | Type | Constraints |
| --- | --- | --- |
| document\_id | BIGINT | PK and FK → documents, ON DELETE CASCADE |
| content | TEXT | Normalized text (LF line endings) |

**document\_shares**

| Column | Type | Constraints |
| --- | --- | --- |
| document\_id | BIGINT | PK (part 1); FK → documents, ON DELETE CASCADE |
| user\_id | BIGINT | PK (part 2); FK → users; indexed separately |
| shared\_at | TIMESTAMPTZ |  |

**document\_participants**

| Column | Type | Constraints |
| --- | --- | --- |
| document\_id | BIGINT | PK (part 1); FK → documents, ON DELETE CASCADE |
| user\_id | BIGINT | PK (part 2); FK → users |
| participant\_number | INTEGER | UNIQUE (document\_id, participant\_number); starts at 1 |
| first\_participated\_at | TIMESTAMPTZ |  |

**comments**

| Column | Type | Constraints |
| --- | --- | --- |
| comment\_id | BIGINT | PK |
| document\_id | BIGINT | FK → documents, ON DELETE CASCADE; indexed |
| author\_id | BIGINT | FK → users |
| start\_offset | INTEGER | CHECK `0 <= start_offset AND start_offset < end_offset` |
| end\_offset | INTEGER |  |
| selected\_text | TEXT | Snapshot of the anchored text |
| body | TEXT | CHECK length 1–2000 |
| created\_at | TIMESTAMPTZ |  |
| last\_edited\_at | TIMESTAMPTZ | Nullable; NULL = never edited |
| last\_edited\_by | BIGINT | Nullable; FK → users |

**refresh\_tokens**

| Column | Type | Constraints |
| --- | --- | --- |
| refresh\_token\_id | BIGINT | PK |
| user\_id | BIGINT | FK → users, ON DELETE CASCADE; indexed |
| token\_hash | CHAR(64) | UNIQUE; SHA-256 hex of the token |
| created\_at | TIMESTAMPTZ |  |
| expires\_at | TIMESTAMPTZ |  |
| revoked\_at | TIMESTAMPTZ | Nullable; NULL = still valid |

**Rules enforced in services, not the database**, because they span tables:

- A document cannot be shared with its owner.
- `end_offset` must not exceed the document's length in code points.
- Participant numbers are assigned inside the transaction that creates a user's first comment on a document, after locking the document row with `SELECT … FOR UPDATE`, so concurrent first comments cannot get the same number.
- Expired refresh tokens for a user are deleted when that user logs in.

## 11. REST API

All endpoints live under `/api/v1` and exchange JSON with `snake_case` keys, except file upload (multipart) and document content (plain text).

**Conventions.**

- Every endpoint except `/auth/*` and `/health` requires `Authorization: Bearer <access_token>`.
- Timestamps are ISO 8601 in UTC with whole seconds, for example `"2026-10-05T09:30:00Z"`.
- A user who cannot see a document at all gets 404, so its existence is not revealed. A viewer who attempts an action they are not allowed to perform gets 403.
- An id in a path that no row can have, such as `0`, a negative number or a number beyond the range of the database's `BIGINT`, is treated like an id that does not exist: a document id gets 404 `document_not_found`, and revoking the share of such a user id succeeds with 204 (FR-S3).
- `user_not_found` is returned when a user that a request involves, such as a document's owner, is deleted while the request is running. It cannot happen in v1, where accounts are never deleted (FR-A7), and exists so that a later version can delete users without turning that race into a generic server error.
- The web framework's own errors use the same JSON format as every other error, never an HTML page. A path that matches no endpoint, including a path whose id is not a whole number (such as `/documents/abc`), gets 404 `not_found`. A method the endpoint does not accept gets 405 `method_not_allowed`, with an `Allow` header listing the accepted methods.
- A request body must have the shape the endpoint documents. Endpoints with a JSON body require a JSON object in which every documented field is present and has the documented type; the file upload requires the multipart field `file`. Otherwise the server answers 400 `invalid_request_body`, with `details` listing the offending fields, for example `{ "fields": ["password"] }`, or `{}` when the body is not a JSON object at all (including invalid JSON). Unknown extra fields are ignored. A field that is present with the right type is then checked by the endpoint's own rules, so an empty `username` on signup is reported as `invalid_username`, not as `invalid_request_body`. Endpoints that document no body (`/auth/refresh`, `/auth/logout`, and every `GET` and `DELETE`) ignore any body they receive.
- Every error uses one format:

```json
{
  "error": {
    "code": "line_too_long",
    "message": "Line 214 has 612 characters; the maximum is 500.",
    "details": { "line_number": 214, "length": 612, "max_length": 500 }
  }
}
```

| Status | Use |
| --- | --- |
| 200 | Success with body |
| 201 | Created |
| 204 | Success, no body |
| 400 | Invalid input (`code` says which rule), or `invalid_request_body` when the body does not have the documented shape |
| 401 | Not authenticated: `missing_token`, `invalid_token`, `token_expired`, `invalid_credentials`, `invalid_refresh_token` |
| 403 | `not_allowed` |
| 404 | `document_not_found`, `comment_not_found`, `user_not_found`, `not_found` |
| 405 | `method_not_allowed` |
| 409 | `username_taken`, `already_shared` |
| 413 | `file_too_large` |

**Endpoints.**

| Method | Path | Allowed for | Success |
| --- | --- | --- | --- |
| POST | `/auth/signup` | anyone | 201, login body + cookie |
| POST | `/auth/login` | anyone | 200, login body + cookie |
| POST | `/auth/refresh` | refresh cookie | 200, login body + new cookie |
| POST | `/auth/logout` | refresh cookie | 204, cookie cleared |
| GET | `/documents` | any user | 200, both lists |
| POST | `/documents` | any user | 201, document summary |
| GET | `/documents/{document_id}` | viewers | 200, document detail |
| GET | `/documents/{document_id}/content` | viewers | 200, `text/plain; charset=utf-8` |
| DELETE | `/documents/{document_id}` | owner | 204 |
| GET | `/documents/{document_id}/shares` | owner | 200, `{ "shares": [...] }` |
| POST | `/documents/{document_id}/shares` | owner | 201, share |
| DELETE | `/documents/{document_id}/shares/{user_id}` | owner | 204 |
| GET | `/documents/{document_id}/comments` | viewers | 200, `{ "comments": [...] }`, oldest first |
| POST | `/documents/{document_id}/comments` | viewers | 201, comment |
| PATCH | `/documents/{document_id}/comments/{comment_id}` | author, owner | 200, comment |
| DELETE | `/documents/{document_id}/comments/{comment_id}` | author, owner | 204 |
| GET | `/documents/{document_id}/events` | viewers | 200, `text/event-stream`, served by the events service (section 12) |
| GET | `/health` | anyone | 200, `{ "status": "ok" }` |

**Request and response bodies.**

Signup and login request: `{ "username": "alice", "password": "…" }`. Login body (signup, login, refresh):

```json
{ "access_token": "eyJhbGciOi...", "user": { "user_id": 42, "username": "alice" } }
```

Document summary (each entry of `owned_documents` and `shared_documents` in `GET /documents`):

```json
{
  "document_id": 7,
  "title": "meeting-notes.txt",
  "owner": { "user_id": 42, "username": "alice" },
  "created_at": "2026-10-05T09:30:00Z",
  "comment_count": 12
}
```

Document detail is the summary plus the viewer's capabilities. The frontend uses these flags only to show or hide controls; the server checks every action itself.

```json
"my_permissions": { "can_share": true, "can_delete_document": true, "can_moderate_comments": true }
```

Upload: `multipart/form-data` with one field, `file`.

Share request: `{ "username": "bob" }`. Share object: `{ "user": { "user_id": 51, "username": "bob" }, "shared_at": "…" }`. One username per request.

Comment create request:

```json
{ "start_offset": 10, "end_offset": 21, "selected_text": "sample text", "body": "Could we use a real example here?" }
```

Comment edit request: `{ "body": "…" }`. Comment object:

```json
{
  "comment_id": 103,
  "document_id": 7,
  "author": { "user_id": 51, "username": "bob", "participant_number": 2 },
  "start_offset": 10,
  "end_offset": 21,
  "selected_text": "sample text",
  "body": "Could we use a real example here?",
  "created_at": "2026-10-05T10:15:00Z",
  "last_edited_at": null,
  "last_edited_by": null
}
```

When edited, `last_edited_by` is `{ "user_id": …, "username": … }`.

**Endpoint-specific errors.**

| Endpoint | Errors |
| --- | --- |
| Signup | 400 `invalid_username`, 400 `invalid_password`, 409 `username_taken` |
| Login | 401 `invalid_credentials` |
| Refresh | 401 `invalid_refresh_token` |
| Upload | 400 `invalid_file_type`, `filename_too_long`, `invalid_encoding`, `empty_file`, `too_many_lines`, `line_too_long`; 413 `file_too_large` |
| Share | 400 `unknown_username`, 400 `cannot_share_with_owner`, 409 `already_shared` |
| Create comment | 400 `invalid_range`, 400 `selection_mismatch`, 400 `invalid_comment_body` |
| Edit comment | 400 `invalid_comment_body`, 403 `not_allowed`, 404 `comment_not_found` |
| Delete comment | 403 `not_allowed`, 404 `comment_not_found` |

**Order of checks on comment endpoints.** When a request breaks several rules, the first one in these lists is reported. The shape of the body (`invalid_request_body`) is always checked first, before the lists below.

- **Create comment:** 404 `document_not_found` (the document does not exist or the user is not a viewer), then `invalid_range`, then `selection_mismatch`, then `invalid_comment_body`.
- **Edit comment:** 404 `document_not_found`, then 404 `comment_not_found`, then 403 `not_allowed`, then `invalid_comment_body`. A permission failure is therefore reported even if the new body is also invalid.
- **Delete comment:** 404 `document_not_found`, then 404 `comment_not_found`, then 403 `not_allowed`.
- A comment id that exists but belongs to another document than the one in the path gets `comment_not_found`, so a path cannot be used to probe for comments of documents the user cannot see.
- `invalid_range`, `selection_mismatch` and `invalid_comment_body` carry no `details`.

## 12. Real-time events

Comment changes reach every viewer through a Server-Sent Events stream per open document. The streams are held by the events service, a separate asynchronous process, and PostgreSQL LISTEN/NOTIFY carries events from the REST API, where the changes happen, to every events-service process.

**Stream endpoint.** `GET /api/v1/documents/{document_id}/events` returns `text/event-stream`. It is served by the events service, which verifies the access token exactly as the REST API does and answers errors in the same JSON format (section 11). Access is checked when the connection opens. The endpoint is a Starlette streaming response whose body is an asynchronous generator that awaits an `EventSubscription` and writes each event as it arrives. A waiting stream occupies no thread, only a little memory and one socket.

**Event types.**

| Event | Data | Sent to |
| --- | --- | --- |
| `comment.created` | full comment object | all viewers of the document |
| `comment.updated` | full comment object | all viewers |
| `comment.deleted` | `{ "comment_id": 103 }` | all viewers |
| `document.deleted` | `{ "document_id": 7 }` | all viewers; then the server closes every stream for that document |
| `access.revoked` | `{ "document_id": 7 }` | only the revoked user's streams; then the server closes them |

**Only real changes are announced.** An event is published only when the operation changed something. Deleting a comment that another request has already deleted, and revoking the access of a user who had none (FR-S3), succeed without publishing, because the request that made the change already published its event and a second one would announce a change that did not happen.

Wire format example:

```
event: comment.deleted
data: {"comment_id": 103}

```

**Stream opened.** As soon as a stream opens, the server writes the SSE comment line `: stream opened`. Servers and proxies may hold the response headers back until the first bytes of the body, so without this line the client might not learn that the stream is open until the first event or heartbeat, up to 20 seconds later, which would delay the "Live" badge (FR-H9) and the refetch of the comments that follows every open.

**Heartbeat.** When no event has been sent for 20 seconds, the server writes an SSE comment line (`: heartbeat`) so proxies do not close an idle connection.

**Cross-process delivery with `PostgresEventBroadcaster`.**

1. When a service in the REST API changes a comment, it calls `unit_of_work.event_publisher.publish(...)`, which runs `NOTIFY document_events, '<payload>'` through the unit of work's session, **inside the same transaction**. PostgreSQL delivers notifications only on commit, so a rolled-back change produces no event.
2. The payload contains only ids, for example `{"type":"comment.created","document_id":7,"comment_id":42}`, because NOTIFY payloads are limited to about 8000 bytes.
3. Each events-service worker process runs one listener task on its event loop, with its own asynchronous database connection that executes `LISTEN document_events`. The task starts when the application starts and stops when it shuts down.
4. On each notification for a document that has open streams in this process, the listener loads the full comment once (for created and updated events, in a worker thread, through the synchronous repositories) and puts the event into the queue of every local subscription for that document. Notifications are handled one at a time, in order.
5. Each stream's generator wakes up and writes the event to its client. The text of an event is encoded once, by the first stream that writes it; the other streams of the process reuse it.

**Missed events.** Events are not stored or replayed. Clients refetch the full comment list every time the stream opens or reopens, which makes the system correct across disconnects.

The server ends a stream by itself whenever it cannot be sure the stream saw every event, so that the client reconnects and refetches instead of showing stale comments without knowing it:

- When an events-service worker's listener loses its database connection, the worker closes all its open streams. PostgreSQL keeps no notifications for a client that is not connected, so anything published meanwhile is lost to them. The listener reconnects by itself, waiting longer after each failed attempt.
- When a client reads so slowly that its stream has a large backlog of events waiting (1000), the server closes that stream rather than hold an ever-growing backlog in memory.

**Closed connections.** When a client closes its connection, the server stops that stream at once and releases its subscription; it does not wait for the next write to fail.

**Shutdown.** When the events service is stopped, uvicorn stops accepting connections and waits `--timeout-graceful-shutdown` seconds (5) for the streams to end by themselves, which an idle stream never does. It then cancels the streams still open, which breaks their connections in the middle of the response; clients treat that like any lost connection and reconnect to the next process, refetching the comments.

**Server process model.**

- **Events service:** uvicorn, one worker process by default, configurable. A stream occupies no thread, so the number of simultaneous streams is limited by memory and open file descriptors rather than by threads: one process holds thousands to tens of thousands of streams. Each additional worker adds one `LISTEN` connection to the database.
- **REST API:** gunicorn with the `gthread` worker class, 2 workers and 8 threads each. It serves only short requests, so a few threads per worker are enough.

**Authentication.** The browser's `EventSource` cannot send headers, so the frontend uses `@microsoft/fetch-event-source`, which sends `Authorization: Bearer <access_token>`. Tokens must never be placed in the URL. An open stream stays valid after its access token expires; on reconnect the client sends a current token, refreshing first if needed.

## 13. Authentication and security

Authentication uses two tokens: a 15-minute JWT access token kept only in browser memory, and a 7-day rotating refresh token kept in an httpOnly cookie and recorded in the database.

**Access token.**

- JWT signed with HS256 using `JWT_SECRET_KEY`. Claims: `sub` (user id as a string), `username`, `iat`, `exp`.
- Lifetime 15 minutes. Verified on every request without a database query.
- The frontend stores it in a JavaScript variable only, never in localStorage or sessionStorage.

**Refresh token.**

- 32 random bytes from a cryptographically secure generator, URL-safe encoded.
- Stored in the database only as its SHA-256 hash. A fast hash is safe here because the token is random and high-entropy, and it lets the server look the token up.
- Cookie: `refresh_token=<token>; HttpOnly; Secure; SameSite=Strict; Path=/api/v1/auth; Max-Age=604800`. No `Domain` attribute, so the cookie is never sent to other subdomains.
- **Rotation:** every successful refresh revokes the presented token and issues a new one.
- Logout sets `revoked_at` and clears the cookie.

**Passwords.** Hashed with Argon2id using the library's recommended defaults.

**Other measures.**

- All database access through the ORM or bound parameters; no SQL built by string concatenation.
- Upload size limited to 2 MB through Flask's `MAX_CONTENT_LENGTH`.
- The frontend renders comment bodies and document text as text nodes only, never as HTML (no `dangerouslySetInnerHTML`).
- The browser reaches the API through the same origin (nginx proxy), so CORS is not needed. If `CORS_ALLOWED_ORIGINS` is configured, only those origins are allowed.
- Secrets come from environment variables. `.env` files are never committed; `.env.example` documents every variable.
- Rate limiting is out of scope for v1.

## 14. Frontend design

The frontend is a React + TypeScript single-page app organized in four layers, so components never call `fetch` directly or contain offset arithmetic.

**Stack.** React 18+, TypeScript (strict mode), Vite, React Router, TanStack Query, `@microsoft/fetch-event-source`, CSS Modules, Vitest and React Testing Library.

**Layers.**

1. **`api/`**: `httpClient` plus typed modules `authApi`, `documentsApi`, `sharesApi`, `commentsApi`. `httpClient` attaches the access token, and on a 401 with `token_expired` refreshes once and retries. Concurrent 401s share **one** in-flight refresh promise, because refresh tokens rotate and parallel refreshes would log the user out. This layer converts `snake_case` JSON to `camelCase` TypeScript and back, so API naming does not leak further.
2. **`domain/`**: pure functions with no React and no network:
   - `highlightSegments.ts`: computes segments (FR-H1).
   - `textOffsets.ts`: converts a DOM selection into absolute code-point offsets.
   - `commentPermissions.ts`: whether the current user may edit or delete a comment, from the author id and `myPermissions`.
   - `participantColors.ts`: palette color for a participant number, and the shade for an overlap depth.
3. **`realtime/`**: `DocumentEventStream` (connect, reconnect with exponential backoff and jitter, status reporting) and the `useDocumentEvents` hook.
4. **`pages/` and `components/`**: rendering and user interaction only.

**Routes.**

| Route | Page | Access |
| --- | --- | --- |
| `/login` | `LoginPage` | Logged-out only; logged-in users go to `/` |
| `/signup` | `SignupPage` | Logged-out only |
| `/` | `DocumentsPage` (welcome page) | Logged-in |
| `/documents/:documentId` | `DocumentPage` | Logged-in |
| `*` | `NotFoundPage` | Anyone |

Logged-in pages share `AppLayout` with a header: app name, current username, Log out button. On startup the app calls `/auth/refresh` and shows a loading screen until it completes, so a reload never flashes the login page.

**Welcome page components.** `UploadDocumentButton`, `DocumentList`, `DocumentListItem` (Share and Delete buttons on owned documents only), `ShareDocumentDialog` (current access with Revoke buttons, username field, inline errors), `ConfirmDialog`.

**Document page components.**

- `DocumentViewer`: renders `HighlightSegment` spans in a `pre-wrap` monospace container.
- `HighlightSegment`: carries `data-start-offset`, its background (author color or depth shade), the outline when its comment is hovered in the pane, and a custom `SegmentTooltip` (not the native `title` attribute).
- `SelectionCommentButton` and `NewCommentForm`: float above the current selection.
- `CommentsSidePane` with `CommentCard` and inline `EditCommentForm`. Edit and Delete appear only when `commentPermissions` allows.
- `ConnectionStatusBadge`: "Live" or "Reconnecting…".

**Selection to offsets.** Each span's `data-start-offset` plus the offset inside the span's text node gives the absolute UTF-16 position, which `textOffsets.ts` converts to code points. Anything drawn on top of the text must not be part of its DOM text, or offsets would shift.

**State.**

- Server state lives in TanStack Query under `["documents"]`, `["documents", id]`, `["documents", id, "content"]`, `["documents", id, "comments"]` and `["documents", id, "shares"]`.
- SSE events edit the comments cache with `setQueryData`: created and updated events **upsert by `commentId`**, deleted events remove. Responses to the user's own create and edit go through the same upsert, so receiving a comment both from the POST and from SSE is harmless.
- On every stream open or reopen, the comments query is invalidated, triggering a full refetch. The refetch starts only once the stream is confirmed open (its response has arrived), never in parallel with the request that opens it: the server registers the subscription before it answers, so every change after that moment reaches the client as an event, and no change can fall between what the refetch returns and the events that follow.
- **Events and fetches.** An event is applied to the comments in the cache the same way whatever the cache holds: an upsert adds or replaces the comment, and a deletion of a comment the cache does not have changes nothing, which can happen, for example, for a comment that was created and deleted while the client was disconnected. When the comments have not been loaded yet there is nothing to apply the event to, so the cache stays as it is. A successful fetch replaces the whole list in the cache and is never merged with what the cache held, because the cache may hold comments that were deleted while the client was disconnected, which no event will announce.
- **Events that overlap a fetch.** A fetch of the comments returns the state the server read when it started, and its response can arrive after an event that is newer than that state. Applying the response then would undo the event: a comment deleted by a `comment.deleted` that arrived first would reappear, and stay until the next refetch. So when an event arrives while the comments are being fetched, the handler cancels that fetch (`cancelQueries`), applies the event, and starts a new fetch, which reads the state after the event's change was committed. When no fetch is in flight the event is only applied, with no refetch, so a busy document does not make every viewer refetch the whole list for every comment.
- On `document.deleted` or `access.revoked`, the page navigates to `/` with a notice.
- UI state is local to `DocumentPage`: the clicked **offset** (not a segment object, since segments are recomputed whenever comments change), the hovered comment id, and the pending selection or draft.
- Segments are derived with `useMemo` from the comments and the content length, never stored.
- Logout clears the whole query cache.

**Errors.** One module, `errorMessages.ts`, maps API error codes to user-facing text, falling back to the server's message. A failed refresh sends the user to the login page. A 404 on the document page shows "This document doesn't exist or you no longer have access to it" with a link back.

**Folder structure.**

```
src/
  api/          httpClient.ts, authApi.ts, documentsApi.ts, sharesApi.ts,
                commentsApi.ts, apiTypes.ts, caseConversion.ts
  auth/         AuthProvider.tsx, useAuth.ts, ProtectedRoute.tsx, PublicOnlyRoute.tsx
  realtime/     documentEventStream.ts, useDocumentEvents.ts
  domain/       highlightSegments.ts, textOffsets.ts,
                commentPermissions.ts, participantColors.ts
  hooks/        useDocumentComments.ts, useTextSelection.ts
  pages/        LoginPage, SignupPage, DocumentsPage, DocumentPage, NotFoundPage
  components/
    layout/     AppLayout, AppHeader
    documents/  DocumentList, DocumentListItem, UploadDocumentButton, ShareDocumentDialog
    viewer/     DocumentViewer, HighlightSegment, SegmentTooltip,
                SelectionCommentButton, NewCommentForm
    comments/   CommentsSidePane, CommentCard, EditCommentForm
    common/     ConfirmDialog, ErrorMessage, ConnectionStatusBadge
  errorMessages.ts, routes.tsx, App.tsx, main.tsx
```

## 15. Testing

Every milestone ships with tests, and all tests must pass before a milestone is considered done.

| Area | Tool | What is tested |
| --- | --- | --- |
| Backend services | pytest with fake repositories, `InMemoryEventBroadcaster` and a fixed `Clock` | Every business rule and permission in sections 3–7 |
| Backend repositories and API | pytest against a real PostgreSQL (Docker), Flask test client | Each endpoint's success and error responses, constraints, cascades |
| Real-time delivery | pytest with anyio's plugin, two broadcaster instances on one database | An event published by one instance reaches subscribers of the other; rolled-back transactions publish nothing; the listener reconnects after losing its connection |
| Events service API | pytest, the events application served by uvicorn on a local port inside the test run, httpx reading the stream | Opening, authentication and access errors, every event type end to end, streams that end, subscriptions released when the client disconnects |
| Frontend domain logic | Vitest | Segment computation (including the FR-H1 example), offset conversion with emoji and multi-line selections, permissions, colors |
| Frontend components | Vitest + React Testing Library, API mocked | Forms, error display, side pane behavior, cache upserts from events, events that arrive while the comments are being fetched |

The backend integration tests use a separate test database and run migrations before the suite. End-to-end browser tests are out of scope for v1.

Commands to run all tests are documented in the README and work both locally and inside the containers.

## 16. Running locally and deployment

The whole system starts with `docker compose up --build`; the same repository deploys to the production VPS with one extra Compose file, behind a shared Caddy reverse proxy at `commentdocs.<domain>`.

**Repository layout.**

```
/backend                    REST API and events service, Dockerfile, alembic/, tests/
/frontend                   React app, Dockerfile, nginx.conf
docker-compose.yml          base: db, backend, events, frontend
docker-compose.override.yml local only: publishes frontend on port 8080
docker-compose.prod.yml     server only: joins the shared "web" network
.env.example                every variable, with placeholder values
README.md
```

**`docker-compose.yml`** must:

- set `name: commentdocs`, and never use `container_name`;
- define `db` (image `postgres:16`, named volume for data, `pg_isready` healthcheck), `backend` (built from `/backend`, waits for a healthy `db`), `events` (the same image as `backend` with a different command, waits for a healthy `db` and for `backend`, which runs the migrations) and `frontend` (built from `/frontend`, depends on `backend` and `events`);
- raise the open-file limit (`ulimits: nofile`) of `events` to 65536, because every stream holds one socket;
- give every service `restart: unless-stopped`;
- read `POSTGRES_PASSWORD` and `JWT_SECRET_KEY` from `.env`;
- publish **no** ports.

**Backend container.** On start it runs `alembic upgrade head`, then `gunicorn --worker-class gthread --workers 2 --threads 8 --bind 0.0.0.0:8000 "app.rest_api:create_app()"`.

**Events container.** Runs `uvicorn app.events_service:create_events_app --factory --host 0.0.0.0 --port 8001 --timeout-graceful-shutdown 5`. It never runs migrations: only the backend container does.

**Frontend container.** Multi-stage build: Node 22 builds the app, then `nginx:1.27-alpine` serves `dist/`. Its `nginx.conf` must:

- proxy `GET /api/v1/documents/{document_id}/events` to `http://events:8001` with `proxy_buffering off` and `proxy_read_timeout 1h`, so SSE events are delivered immediately and long streams are not cut;
- proxy every other path under `/api/` to `http://backend:8000`;
- allow enough connections for the streams: `worker_connections 16384`, since every proxied stream uses two connections (client and upstream);
- serve the app with `try_files $uri /index.html`, so reloading a deep URL such as `/documents/7` works.

**`docker-compose.override.yml`** (loaded automatically when no `-f` is given): publishes `frontend` as `8080:80`. A commented-out block can publish `db` as `5432:5432` for local development with Flask and Vite running outside Docker.

**`docker-compose.prod.yml`**: connects `frontend` to the external network `web` with the alias `commentdocs-frontend`, while keeping it on the `default` network. Example:

```yaml
services:
  frontend:
    networks:
      default:
      web:
        aliases:
          - commentdocs-frontend
networks:
  web:
    external: true
```

**Local development without Docker.** Vite's dev server proxies the events path to the events service at `http://localhost:8001` and the rest of `/api` to the REST API at `http://localhost:8000`, so the browser sees one origin in development too. Both run directly from `backend/`: Flask's development server for the REST API, and uvicorn for the events service (which, unlike gunicorn, also runs on Windows). On Windows the events service must be started with `--loop asyncio:SelectorEventLoop`, because psycopg's asynchronous connections refuse the `ProactorEventLoop` that asyncio uses there by default; the service checks this at startup and stops with a message naming the flag. The flag changes nothing on other systems. A selector loop on Windows handles about 500 connections, so load tests of the events service run on Linux or in a container.

**Server prerequisites (one-time, not part of this repository).**

- Docker Engine and the Compose plugin installed on the VPS.
- A wildcard DNS `A` record `*.<domain>` pointing to the VPS.
- A shared network created with `docker network create web`.
- An edge Caddy container in its own Compose project, publishing ports 80 and 443, on the `web` network, with a Caddyfile block `commentdocs.<domain> { reverse_proxy commentdocs-frontend:80 }`. Caddy obtains HTTPS certificates automatically.
- Firewall allowing only ports 22, 80 and 443. Docker-published ports bypass `ufw`, so no project publishes ports on the server.

**Deploying.** Clone the repository, create `.env` with new strong secrets and `COMPOSE_FILE=docker-compose.yml:docker-compose.prod.yml`, then run `docker compose up -d --build`. Updates: `git pull` followed by the same command; migrations run automatically.

**README contents.** Project purpose and screenshots, architecture summary, how to run with Docker, how to develop without Docker, how to run tests, environment variables, deployment steps, and a link to this specification.

## 17. Scaling considerations

Apart from the events service, nothing in this section is implemented in v1; it records why the abstractions exist and how the system would grow.

- **Connections.** v1 already holds the streams in a separate asynchronous events service, so one process holds thousands to tens of thousands of them. Beyond one process, more events-service workers or containers are added; each one listens on the database by itself.
- **Message bus.** LISTEN/NOTIFY sends every event to every listener through one database, and serializes the commits that notify. With many events-service processes or a high rate of changes, new `EventPublisher` and `EventBroadcaster` implementations would use Redis Pub/Sub or NATS with one topic per document.
- **Routing by document.** Large collaborative tools route all connections for one document to the same server, avoiding cross-server fan-out.
- **Client reconnects.** Exponential backoff with jitter (already required in v1) prevents reconnection storms when a server restarts.
- **Document storage.** Larger documents would move to object storage such as S3 through a new `DocumentContentRepository`, with pagination added to the content endpoint.
- **Image builds.** Building images in CI and pulling them on the server avoids heavy builds on a small VPS.

## 18. Out of scope for v1

- Editing document content, renaming documents, transferring ownership.
- Formats other than `.txt`, pagination, documents beyond the size limits.
- Comment replies or threads; changing a comment's range.
- Live updates on the welcome page.
- Password change or reset, account deletion.
- Rate limiting, email, notifications outside the app.
- End-to-end browser tests.
- Mobile client (the API is designed to allow one later).

## 19. Code quality guidelines

The code will be maintained by humans, so readability and clear extension points take priority over brevity or cleverness.

- **SOLID.** Each class has one responsibility. Depend on interfaces, inject dependencies through constructors, and choose implementations only in the composition root. New behavior should be added by adding classes, not by editing unrelated ones.
- **Naming.** Every identifier states its intent in full words: `DocumentSharingService.share_document_with_user`, not `share` or `handle`. No abbreviations except universally known ones (`id`, `url`, `http`).
- **Explaining compromises.** Where a clean abstraction is not possible, a comment states what the compromise is and why. Comments explain *why*, not *what*.
- **Layer discipline.** Controllers never touch the database; services never import Flask or SQLAlchemy; repositories contain no business rules. Frontend components never call `fetch` and never compute offsets themselves.
- **Types.** Python type hints on every function, checked with mypy. TypeScript in strict mode; no `any`.
- **Formatting and linting.** Python: ruff (lint and format). TypeScript: ESLint and Prettier. Configured in the repository and passing.
- **Small units.** Functions do one thing; files stay focused. Magic numbers become named constants or configuration.
