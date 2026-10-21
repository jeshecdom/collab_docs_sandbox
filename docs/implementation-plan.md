# CommentDocs — Implementation Plan (v1)

Oct 5, 2026 · @Jesús

The implementation is split into twelve milestones, M0 to M11, each ending with working, tested code you review before the next one starts.

## How to use this plan with Claude Code

Give Claude Code both documents and ask it to implement exactly one milestone per session, then stop for your review.

1. Export the requirements specification and this plan as Markdown and save them in the repository as `docs/requirements.md` and `docs/implementation-plan.md`. Add `CLAUDE.md` at the repository root.
2. Start each milestone with a prompt such as: *"Implement milestone M3 from `docs/implementation-plan.md`, following `docs/requirements.md`. Stop when its 'Done when' list is satisfied and summarize what you built."*
3. Claude Code works on a branch named after the milestone (for example `m3-documents-and-sharing`), with focused commits.
4. At the end, it reports: files added or changed, design decisions it made, anything in the spec it found unclear, and the exact commands to run the tests.
5. You review using the milestone's review checklist, ask for changes in the same session if needed, then merge and tag (`m3`).
6. Only then start the next milestone, in a fresh session.

If Claude Code finds that the spec is wrong or incomplete, it should stop and ask rather than invent behavior. Fix the spec first, so the documents stay the source of truth.

Every milestone keeps all earlier tests passing. Backend milestones (M1–M5) are tested through pytest and `curl`; the UI appears from M6 onward.

## Overview

The backend is built first (M0–M5), bottom layer up, so each layer is reviewed before anything depends on it; the frontend follows (M6–M10), and M11 packages everything for production.

| Milestone | Delivers | How you see it working |
| --- | --- | --- |
| M0 Skeleton | Repository layout, tooling, empty apps, test harnesses | `/health` responds; lint and empty test suites pass |
| M1 Data layer | Schema migration, domain objects, repositories | Repository integration tests |
| M2 Auth API | Signup, login, refresh, logout, auth guard, error format | `curl` session; tests |
| M3 Documents API | Upload, list, content, delete, sharing | `curl` upload and share; tests |
| M4 Comments API | Create, edit, delete, participants, moderation | `curl` comments; tests |
| M5 Real-time API | SSE stream, Postgres broadcaster | `curl -N` stream receives events from another terminal |
| M6 Frontend auth | API layer, auth flow, routes, layout | Sign up, log in, reload, log out in the browser |
| M7 Welcome page | Lists, upload, delete, share dialog | Full document management in the browser |
| M8 Viewer | Text, segments, shading, tooltips, side pane | Comments made via `curl` display correctly |
| M9 Commenting UI | Selection, create, edit, delete | Full commenting in the browser |
| M10 Live UI | Event stream, cache updates, status badge | Two browsers update each other live |
| M11 Production | Dockerfiles, nginx, Compose files, README | `docker compose up --build` runs everything |

## M0. Repository skeleton and tooling

M0 creates an empty but runnable project with every tool configured, so later milestones only add features.

**Build.**

- Repository layout from spec section 16, with `docs/` holding the two documents.
- Backend: Flask app factory, typed `Settings` read from environment variables, `GET /api/v1/health`, empty composition root, structure for `controllers/`, `services/`, `repositories/`, `domain/`.
- Backend tooling: dependency file with pinned versions, ruff, mypy, pytest with a fixture that provides a clean test database.
- `docker-compose.yml` with the `db` service only (plus `docker-compose.override.yml` publishing 5432), so tests and local development have PostgreSQL.
- Frontend: Vite + React + TypeScript (strict), React Router with placeholder pages, ESLint, Prettier, Vitest, Vite proxy from `/api` to `http://localhost:8000`.
- `.env.example`, `.gitignore`, README stub with run and test commands.

**Done when.**

- [ ] `docker compose up db` starts PostgreSQL.
- [ ] Flask starts locally and `/api/v1/health` returns `{ "status": "ok" }`.
- [ ] The Vite dev server shows the placeholder app, and `/api/v1/health` works through its proxy.
- [ ] ruff, mypy, ESLint, pytest and Vitest all run and pass.

**Review focus.** Folder names and layering match the spec; configuration comes only from environment variables; no feature code yet.

## M1. Database schema and repositories

M1 builds the bottom layer: all seven tables and the repositories that are the only code allowed to touch them.

**Build.**

- SQLAlchemy ORM models for the seven tables in spec section 10, with every constraint, index and `ON DELETE CASCADE` listed there.
- One initial Alembic migration creating them.
- Domain dataclasses in `domain/`.
- Repository interfaces and SQLAlchemy implementations for users, documents, document contents, shares, participants, comments and refresh tokens. Repositories return domain objects, never ORM objects.
- A unit-of-work helper managing one transaction per operation.

**Done when.**

- [ ] `alembic upgrade head` creates the schema on an empty database, and `alembic downgrade base` removes it.
- [ ] Integration tests cover each repository's methods.
- [ ] Tests prove the constraints: case-insensitive username uniqueness, username pattern, offset ordering, comment length, unique participant numbers.
- [ ] A test proves deleting a document removes its content, shares, participants and comments.

**Review focus.** The migration matches the spec table by table; no business rules inside repositories; ORM classes never leak out of `repositories/`.

## M2. Authentication backend

M2 delivers the full login lifecycle and the cross-cutting pieces every later endpoint relies on: the auth guard and the error format.

**Build.**

- `PasswordHasher` (Argon2id), `AccessTokenIssuer` (JWT), `Clock`, and fakes of each for tests.
- `AuthService` and `UserService`: signup, login, refresh with rotation, logout, cleanup of expired refresh tokens at login.
- Domain exceptions with error codes, and the single error handler producing the JSON error format (spec section 11).
- A `require_authentication` decorator that verifies the access token and exposes the current user to controllers.
- Endpoints: `POST /auth/signup`, `/auth/login`, `/auth/refresh`, `/auth/logout`, with the refresh cookie exactly as in spec section 13.
- A temporary protected endpoint is not needed: M3's endpoints exercise the guard.

**Done when.**

- [ ] Service unit tests cover every rule in FR-A1 to FR-A6, using fakes only.
- [ ] API tests cover each endpoint's success and error responses.
- [ ] A test proves a rotated refresh token cannot be used twice.
- [ ] A test proves wrong password and unknown username return identical responses.
- [ ] The cookie has `HttpOnly`, `Secure`, `SameSite=Strict` and `Path=/api/v1/auth`.

**Review focus.** Controllers stay thin; secrets come only from configuration; no token or password ever appears in logs.

## M3. Documents and sharing backend

M3 lets users upload, list, read, delete and share documents through the API, with every access rule enforced.

**Build.**

- `DocumentUploadValidator`: all rules of FR-D2 and the normalization of FR-D3, with limits from configuration.
- `DocumentAccessPolicy`: decides whether a user can view, share or delete a document, and produces `my_permissions`.
- `DocumentService` and `DocumentSharingService`.
- Endpoints: `GET/POST /documents`, `GET /documents/{id}`, `GET /documents/{id}/content`, `DELETE /documents/{id}`, `GET/POST /documents/{id}/shares`, `DELETE /documents/{id}/shares/{user_id}`.
- Flask `MAX_CONTENT_LENGTH` of 2 MB, mapped to `413 file_too_large`.

**Done when.**

- [ ] Validator unit tests cover each rejection, CRLF and CR normalization, and counting by code points (a line of 500 emoji is accepted, 501 is rejected).
- [ ] API tests cover every endpoint, including 404 for users without access and 403 for collaborators attempting owner actions.
- [ ] Sharing tests cover unknown username, sharing with the owner, duplicate shares and revocation.
- [ ] Requests without a valid access token get 401 on every endpoint.

**Review focus.** All permission decisions live in `DocumentAccessPolicy`, not scattered in controllers; the validator is one cohesive class.

## M4. Comments backend

M4 adds comments over REST, including anchoring checks, participant numbers and owner moderation, but no real-time delivery yet.

**Build.**

- `CommentService`: create, list, edit, delete, following FR-C1 to FR-C7.
- Anchor validation: non-empty range within the document's length in code points, and `selected_text` equal to the text at those offsets.
- Participant numbering on a user's first comment, inside the same transaction, after `SELECT … FOR UPDATE` on the document row.
- Permission rule (author or owner) inside `DocumentAccessPolicy`.
- Endpoints: `GET/POST /documents/{id}/comments`, `PATCH/DELETE /documents/{id}/comments/{comment_id}`.
- `comment_count` in document summaries now reflects real data.

**Done when.**

- [ ] Tests cover `invalid_range`, `selection_mismatch` and `invalid_comment_body`, including a selection containing emoji.
- [ ] Tests cover author edits, owner edits of others' comments (setting `last_edited_by`), and 403 for collaborators editing others' comments.
- [ ] A test proves participant numbers are kept after a user deletes all their comments or loses access.
- [ ] A concurrency test starts two first comments at the same moment and gets two different participant numbers.

**Review focus.** Offsets are code points everywhere in Python; the locking is explained in a comment; services contain no Flask imports.

## M5. Real-time backend

M5 makes every comment change, deletion and revocation reach open SSE streams, across gunicorn worker processes.

**Build.**

- Package `app/server_events/` with the `EventPublisher` and `EventBroadcaster` interfaces, `EventSubscription`, and the event types of spec section 12.
- `EventPublisher` as a member of the unit of work (`unit_of_work.event_publisher`), with a SQLAlchemy implementation that sends NOTIFY through the unit of work's session, and a fake that delivers to the broadcaster only on commit.
- `InMemoryEventBroadcaster` for unit tests.
- `PostgresEventBroadcaster`: one listener thread per process with its own connection; per-document subscriber queues; loading full comments for created and updated events.
- Services publish events for comment create, edit and delete, document deletion and access revocation.
- `GET /documents/{id}/events` streaming endpoint with the 20-second heartbeat; streams close after `document.deleted`, and the revoked user's streams close after `access.revoked`.
- gunicorn configuration: `gthread`, 2 workers, 50 threads.

**Done when.**

- [ ] Service tests check which events each operation publishes.
- [ ] An integration test with two `PostgresEventBroadcaster` instances proves an event published by one reaches subscribers of the other.
- [ ] A test proves a rolled-back transaction publishes nothing.
- [ ] Manual check: under gunicorn, `curl -N` on the events endpoint in one terminal shows a comment posted with `curl` from another terminal.
- [ ] Closing the client connection releases its subscription.

**Review focus.** The listener thread's lifecycle and error handling (reconnecting if its database connection drops); thread safety of the subscriber registry; clear comments where threading forces compromises.

## M6. Frontend foundation and authentication

M6 builds the frontend's plumbing and makes the whole login lifecycle work in the browser.

**Build.**

- `api/httpClient` with token attachment, refresh-and-retry on `token_expired`, and one shared in-flight refresh promise.
- `caseConversion`, `apiTypes`, and `authApi`.
- `AuthProvider`, `useAuth`, startup refresh with a loading screen, `ProtectedRoute` and `PublicOnlyRoute`.
- TanStack Query client; logout clears its cache.
- `LoginPage`, `SignupPage`, `AppLayout`, `AppHeader` with username and Log out, `NotFoundPage`.
- `errorMessages.ts` mapping auth error codes.

**Done when.**

- [ ] In the browser: sign up, log out, log in, reload while logged in (no login flash), and visit `/` while logged out (redirected to `/login`).
- [ ] Unit tests prove three simultaneous 401 responses trigger exactly one refresh call.
- [ ] Unit tests cover case conversion in both directions.
- [ ] Form errors appear inline, using `errorMessages.ts`.

**Review focus.** The access token is never stored in localStorage or sessionStorage; components never call `fetch` directly.

## M7. Welcome page

M7 delivers complete document management in the browser: lists, upload, delete and sharing.

**Build.**

- `documentsApi` and `sharesApi`, with TanStack Query hooks.
- `DocumentsPage` with "Your documents" and "Shared with you", `DocumentList`, `DocumentListItem`.
- `UploadDocumentButton` (accepts `.txt`, shows server validation errors).
- Delete with `ConfirmDialog`.
- `ShareDocumentDialog` with current access, Share, Revoke and inline errors.
- Upload, delete, share and revoke invalidate the affected queries.

**Done when.**

- [ ] Uploading a valid file adds it to the list without a page reload; each upload error shows its message.
- [ ] Sharing with a second account makes the document appear in that account's "Shared with you" list.
- [ ] Share buttons and delete buttons appear only on owned documents.
- [ ] Component tests cover the share dialog's error states and the delete confirmation.

**Review focus.** Components stay presentational where possible, with data loading in hooks; dialogs are reusable and accessible (focus moves into them and Escape closes them).

## M8. Read-only document viewer

M8 displays a document with all its existing comments as highlights, tooltips and a side pane; creating comments in the UI comes in M9.

**Build.**

- `commentsApi` and the document, content and comments queries.
- `domain/highlightSegments.ts` and `domain/participantColors.ts`.
- `DocumentPage`, `DocumentViewer`, `HighlightSegment` (with `data-start-offset`), `SegmentTooltip`.
- `CommentsSidePane` and `CommentCard` (read-only for now), driven by the clicked offset.
- Pane-to-text linking: hovering a card outlines its comment's range.
- 404 handling: "This document doesn't exist or you no longer have access to it".

**Done when.**

- [ ] Unit tests for `highlightSegments` include the FR-H1 example exactly, adjacent comments, identical ranges, nested ranges and a document with no comments.
- [ ] Comments created with `curl` appear with author colors, depth shading for overlaps, and tooltips showing count and names.
- [ ] Clicking a segment lists exactly the comments covering it.
- [ ] Whitespace, tabs and long lines display verbatim, wrapped.

**Review focus.** Segment computation is a pure, well-tested function; segments are derived with `useMemo`, never stored; the pane state is an offset, not a segment object.

## M9. Commenting in the UI

M9 lets users create comments by selecting text, and edit or delete comments according to the permission rules.

**Build.**

- `domain/textOffsets.ts`: DOM selection to absolute UTF-16 offsets via `data-start-offset`, then to code points.
- `useTextSelection`, `SelectionCommentButton` and `NewCommentForm`, floating above the selection.
- Click versus selection rule from FR-H6.
- `domain/commentPermissions.ts`; Edit and Delete in `CommentCard`; `EditCommentForm`; "edited by" display.
- Create and edit responses **upsert** into the comments cache by `commentId`; delete removes.

**Done when.**

- [ ] Unit tests for `textOffsets` cover selections inside one segment, across several segments, across line breaks, and around emoji.
- [ ] Posting a comment shows it immediately with the right highlight; the server never returns `selection_mismatch` for real selections.
- [ ] A collaborator sees Edit and Delete only on their own comments; the owner sees them on all comments.
- [ ] An owner's edit of another user's comment shows "edited by \<owner>".

**Review focus.** No offset arithmetic outside `textOffsets.ts`; nothing drawn over the text adds characters to its DOM text.

## M10. Real-time frontend

M10 connects the document page to the event stream, so every viewer sees changes as they happen.

**Build.**

- `realtime/documentEventStream.ts` using `@microsoft/fetch-event-source` with the `Authorization` header, refresh on 401, and reconnection with exponential backoff and jitter.
- `useDocumentEvents`: upsert or remove comments in the cache per event; invalidate the comments query on every open and reopen.
- Forced exit on `document.deleted` and `access.revoked`, with a notice on the welcome page.
- `ConnectionStatusBadge`.

**Done when.**

- [ ] With two browsers (one in a private window) on the same document, a comment posted, edited or deleted in one appears in the other within about a second.
- [ ] The open side pane updates by itself when a comment covering the clicked spot arrives.
- [ ] Stopping the backend shows "Reconnecting…"; restarting it returns to "Live" and refetches comments.
- [ ] Deleting the document, or revoking access, sends the other viewer back to the welcome page with a notice.
- [ ] Unit tests cover the cache reducer for each event type, including a duplicate `comment.created`.

## M11. Production packaging and documentation

M11 makes the whole system start with one command and deploy to the VPS exactly as spec section 16 describes.

**Build.**

- Backend `Dockerfile` that runs `alembic upgrade head`, then gunicorn.
- Frontend multi-stage `Dockerfile` and `nginx.conf` with `proxy_buffering off`, `proxy_read_timeout 1h` and `try_files $uri /index.html`.
- Final `docker-compose.yml` (named `commentdocs`, `restart: unless-stopped`, healthcheck, no ports), `docker-compose.override.yml` and `docker-compose.prod.yml`.
- Complete `.env.example`.
- Complete README as listed in spec section 16, including the server prerequisites and deployment steps.

**Done when.**

- [ ] On a clean machine, copying `.env.example` to `.env` and running `docker compose up --build` gives a working app at `http://localhost:8080`.
- [ ] Real-time updates work through nginx (events arrive immediately, not in bursts).
- [ ] Reloading `/documents/<id>` in the browser works.
- [ ] `docker compose -f docker-compose.yml -f docker-compose.prod.yml config` shows no published ports and the frontend on the `web` network with alias `commentdocs-frontend`.
- [ ] All backend and frontend tests pass.

**Review focus.** No secrets in images or the repository; images are small (no Node.js in the final frontend image); the README lets a stranger run the project without asking you anything.
