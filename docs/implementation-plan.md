# CommentDocs — Implementation Plan (v1)

Oct 5, 2026 · @Jesús

The implementation is split into thirteen milestones, M0 to M11 plus M5-A, each ending with working, tested code you review before the next one starts.

## How to use this plan with Claude Code

Give Claude Code both documents and ask it to implement exactly one milestone per session, then stop for your review.

1. Export the requirements specification and this plan as Markdown and save them in the repository as `docs/requirements.md` and `docs/implementation-plan.md`. Add `CLAUDE.md` at the repository root.
2. Start each milestone with a prompt such as: *"Implement milestone M3 from `docs/implementation-plan.md`, following `docs/requirements.md`. Stop when its 'Done when' list is satisfied and summarize what you built."*
3. Claude Code works on a branch named after the milestone (for example `m3-documents-and-sharing`), with focused commits.
4. At the end, it reports: files added or changed, design decisions it made, anything in the spec it found unclear, and the exact commands to run the tests.
5. You review using the milestone's review checklist, ask for changes in the same session if needed, then merge and tag (`m3`).
6. Only then start the next milestone, in a fresh session.

If Claude Code finds that the spec is wrong or incomplete, it should stop and ask rather than invent behavior. Fix the spec first, so the documents stay the source of truth.

Every milestone keeps all earlier tests passing. Backend milestones (M1–M5-A) are tested through pytest and `curl`; the UI appears from M6 onward.

## Overview

The backend is built first (M0–M5-A), bottom layer up, so each layer is reviewed before anything depends on it; the frontend follows (M6–M10), and M11 packages everything for production.

| Milestone | Delivers | How you see it working |
| --- | --- | --- |
| M0 Skeleton | Repository layout, tooling, empty apps, test harnesses | `/health` responds; lint and empty test suites pass |
| M1 Data layer | Schema migration, domain objects, repositories | Repository integration tests |
| M2 Auth API | Signup, login, refresh, logout, auth guard, error format | `curl` session; tests |
| M3 Documents API | Upload, list, content, delete, sharing | `curl` upload and share; tests |
| M4 Comments API | Create, edit, delete, participants, moderation | `curl` comments; tests |
| M5 Real-time API | SSE stream, Postgres broadcaster | `curl -N` stream receives events from another terminal |
| M5-A Events service | Streams move to a separate async service | Thousands of `curl -N` streams on one process all receive an event |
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

M5 makes every comment change, deletion and revocation reach open SSE streams, across gunicorn worker processes. M5-A later moves the streams out of gunicorn into a separate asynchronous service; the publishing side built here stays as it is.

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

## M5-A. Asynchronous events service

M5-A moves the SSE streams out of the Flask backend into a separate asynchronous events service in the same codebase, so that the number of simultaneous streams is no longer limited by threads (spec sections 9, 12 and 16). The publishing side of M5 does not change: services still publish through the unit of work, and PostgreSQL still carries the notifications. Redis comes later, after the frontend.

**Build.**

1. **Dependencies.** Add Starlette and uvicorn to `requirements.txt`, and httpx and anyio to `requirements-dev.txt`, with pinned versions. Async tests use the pytest plugin that ships with anyio, so no other test plugin is added; the tests run on a selector-based event loop, which psycopg's asynchronous connections need on Windows.
2. **Async `server_events/` interfaces.** `EventBroadcaster.subscribe` and `EventSubscription.wait_for_next_event` become `async`; `close()` stays synchronous. The event types, `EventPublisher`, the notification payload codec and `SqlAlchemyEventPublisher` stay as they are.
3. **Subscriptions on the event loop.** `QueueEventSubscription` and `SubscriberRegistry` move from `queue.Queue` and `threading.Lock` to `asyncio.Queue` on the single event loop of the process, which removes the locks. The rules stay: the closing marker wakes a waiting reader, a full queue (1000 events) closes the subscription, `access.revoked` reaches only its user. `InMemoryEventBroadcaster` follows the same interface, and the fake unit of work still delivers to it only on commit.
4. **`PostgresEventBroadcaster` with a listener task.** Replace the listener thread with one asyncio task that uses psycopg's asynchronous connection and `notifies()`. Keep the M5 behaviour: TCP keepalives, reconnecting with a growing delay, closing every subscription when the connection is lost and again after `LISTEN` is active, and `subscribe` waiting until the listener is listening. Load full comments through the existing `NotificationEventLoader` inside `asyncio.to_thread`, skip notifications for documents with no local subscriptions, and handle notifications one at a time, in order. Each event is encoded once, by the first stream that writes it, and cached for the others.
5. **`DocumentEventService` becomes async.** It still subscribes first and then checks access, now with the synchronous access check run in `asyncio.to_thread`, and closes the subscription if the check fails.
6. **Shared error format.** Move the table that maps domain error categories to HTTP statuses, and the builder of the JSON error body, out of the Flask error handler into a framework-neutral module, so both applications produce identical errors.
7. **The events application** (`app/events_service/`):
   - an app factory `create_events_app()` for uvicorn's `--factory` mode;
   - its own composition root (`container.py`) building only what it needs: settings, the unit-of-work factory, `DocumentAccessPolicy`, the access-token verification, `CommentViewBuilder`, the `PostgresEventBroadcaster` and `DocumentEventService`;
   - a lifespan handler that checks the event loop (on Windows it must be a selector loop), starts the listener task on startup, and stops it, closing every stream, on shutdown;
   - the stream endpoint `GET /api/v1/documents/{document_id}/events`: bearer-token check with the same error codes as the REST API, then a streaming response whose async generator writes `: stream opened`, each event, and `: heartbeat` after 20 seconds without one, ends after `document.deleted` or the user's `access.revoked`, and closes its subscription in a `finally` block that also runs when the client disconnects and the generator is cancelled;
   - JSON 404 `not_found` and 405 `method_not_allowed` for any other path or method, as in spec section 11.
8. **Remove streaming from the REST API.** Delete the Flask events blueprint and `ServerSentEventStream`, drop the broadcaster from `app/rest_api/container.py`, and change `gunicorn.conf.py` to 2 workers of 8 threads, updating its comment.
9. **Development setup.** Vite's proxy sends the events path to `http://localhost:8001` and the rest of `/api` to `http://localhost:8000`. The README and the commands in `CLAUDE.md` gain the command that runs the events service: `uvicorn app.events_service:create_events_app --factory --port 8001 --loop asyncio:SelectorEventLoop --env-file ..\.env` (the `--loop` flag is needed on Windows only). No new setting was needed.
10. **Tests.**
    - Port the M5 unit tests of the registry, subscriptions, stream encoding and `DocumentEventService` to async tests.
    - Port the integration tests of the two broadcasters, the rollback and the reconnection.
    - Replace the Flask API tests of the events endpoint with tests that start the events application under uvicorn on a free local port inside the test run and read the stream with httpx. A real server is used because in-process ASGI transports may buffer a whole response, which an endless stream never finishes.
    - Keep the service tests of M5 that check which events each operation publishes.
11. **Load check.** A small script in `backend/scripts/` opens a given number of streams against one events worker, posts one comment through the REST API, and reports how many streams received it and how long it took. It reads the streams with plain sockets, because an HTTP client written in Python spends more time parsing thousands of responses than the server spends sending them, and the latency it reported would measure the script.
12. **Folder layout.** Once both applications existed, the backend was reorganized into a shared core (`domain/`, `repositories/`, `services/`, `server_events/`, `http_shared/`) and two thin applications, `rest_api/` (Flask) and `events_service/` (Starlette), as described in spec section 9. It is a pure refactor with no change in behavior. The tests mirror it (`tests/rest_api/`, `tests/events_service/`), and `tests/unit/test_application_boundaries.py` keeps the layout from drifting. Each application also has its own `require_authentication.py`, with `read_bearer_token` shared in `http_shared/`.

**Done when.**

- [ ] The events service serves `GET /api/v1/documents/{id}/events` with the same responses, events and errors as M5; the Flask backend no longer has that endpoint.
- [ ] Every M5 test still passes in its async form, including two broadcaster instances, the rolled-back transaction, and the listener reconnecting after `pg_terminate_backend`.
- [ ] A test proves that closing the client connection releases the subscription at once, without waiting for a heartbeat.
- [ ] A test proves that database access does not block the event loop: while one stream's access check is held up on purpose, an event still reaches another open stream.
- [ ] Load check: one events worker holds 2,000 simultaneous streams, and a comment posted through the REST API reaches all of them within a few seconds.
- [ ] Manual check: with the REST API and the events service both running locally (the events service also on Windows), `curl -N` on the events endpoint shows a comment posted with `curl` from another terminal.
- [ ] All tests and linters pass, including those of earlier milestones.

**Review focus.** No synchronous database call on the event loop; the listener task's lifecycle (start, reconnect, cancellation on shutdown); the two composition roots each choose only what their application needs; one error-format table shared by both applications; nothing left of thread-per-stream code in the REST API.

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
- `useDocumentEvents`: upsert or remove comments in the cache per event; invalidate the comments query on every open and reopen, starting the refetch only once the stream is confirmed open.
- Events and fetches (spec section 14): every event is applied to the cache the same way, whatever the cache holds; a successful fetch replaces the whole list; an event that arrives while the comments are being fetched cancels that fetch, is applied, and starts a new fetch; an event with no fetch in flight is only applied.
- Forced exit on `document.deleted` and `access.revoked`, with a notice on the welcome page.
- `ConnectionStatusBadge`.

**Done when.**

- [ ] With two browsers (one in a private window) on the same document, a comment posted, edited or deleted in one appears in the other within about a second.
- [ ] The open side pane updates by itself when a comment covering the clicked spot arrives.
- [ ] Stopping the events service shows "Reconnecting…"; restarting it returns to "Live" and refetches comments.
- [ ] Deleting the document, or revoking access, sends the other viewer back to the welcome page with a notice.
- [ ] Unit tests cover the cache reducer for each event type, including a duplicate `comment.created`.
- [ ] Unit tests prove that an event is not undone by an older fetch: a `comment.deleted` that arrives while a fetch whose snapshot still contains the comment is in flight leaves the comment deleted once the fetch has been replaced.
- [ ] Unit tests prove that an event with no fetch in flight causes no refetch; that a `comment.deleted` for a comment the cache does not have changes nothing, while a `comment.updated` for one adds it; and that an event changes nothing while the comments have not been loaded yet.
- [ ] A unit test proves that a successful fetch replaces the whole list: a comment that the cache holds but the response lacks is gone afterwards.
- [ ] A test proves the refetch after a stream opens starts only after the stream is confirmed open.

## M11. Production packaging and documentation

M11 makes the whole system start with one command and deploy to the VPS exactly as spec section 16 describes.

**Build.**

- Backend `Dockerfile` that runs `alembic upgrade head`, then gunicorn; the `events` service uses the same image with the uvicorn command of spec section 16.
- Frontend multi-stage `Dockerfile` and `nginx.conf` that sends the events path to `events:8001` with `proxy_buffering off` and `proxy_read_timeout 1h`, the rest of `/api/` to `backend:8000`, sets `worker_connections 16384`, and serves the app with `try_files $uri /index.html`.
- Final `docker-compose.yml` (named `commentdocs`, services `db`, `backend`, `events` and `frontend`, `restart: unless-stopped`, healthcheck, `nofile` limit for `events`, no ports), `docker-compose.override.yml` and `docker-compose.prod.yml`.
- Complete `.env.example`.
- Complete README as listed in spec section 16, including the server prerequisites and deployment steps.

**Done when.**

- [ ] On a clean machine, copying `.env.example` to `.env` and running `docker compose up --build` gives a working app at `http://localhost:8080`.
- [ ] Real-time updates work through nginx and the events container (events arrive immediately, not in bursts).
- [ ] Reloading `/documents/<id>` in the browser works.
- [ ] `docker compose -f docker-compose.yml -f docker-compose.prod.yml config` shows no published ports and the frontend on the `web` network with alias `commentdocs-frontend`.
- [ ] All backend and frontend tests pass.

**Review focus.** No secrets in images or the repository; images are small (no Node.js in the final frontend image); the README lets a stranger run the project without asking you anything.
