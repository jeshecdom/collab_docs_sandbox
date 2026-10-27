# CommentDocs — guidance for Claude Code

CommentDocs is a portfolio web app: users upload `.txt` documents, share them,
and comment on selected passages, with comments appearing for all viewers in
real time. Flask + PostgreSQL backend, React + TypeScript frontend, SSE for
real-time events.

## Source of truth

- `docs/requirements.md` is the specification. Follow it exactly.
- `docs/implementation-plan.md` splits the work into milestones M0–M11.
- If the spec is ambiguous, contradictory, or seems wrong, STOP and ask.
  Do not invent behavior, endpoints, fields, or error codes.

## How we work

- Implement exactly ONE milestone per session, on a branch named after it
  (e.g. `m3-documents-and-sharing`). Do not start the next milestone.
- Before writing code, briefly state your plan for the milestone.
- Make small, focused commits with clear messages.
- A milestone is done only when every item in its "Done when" list is met
  and all tests and linters pass, including those from earlier milestones.
- Finish with a summary: files added or changed, design decisions made,
  open questions, and the exact commands to run the tests.

## Architecture rules (do not break these)

Backend layers: controllers → services → repositories.
- Controllers: parse/validate requests (pydantic), call one service, serialize.
  No business rules, no database access.
- Services: all business rules and permission checks, including every check on
  data (uniqueness, existence, ranges, who may do what). Views that combine
  several tables (a comment with its author's name, a document with its owner)
  are built here with extra repository calls. No Flask or SQLAlchemy imports.
  Dependencies injected through constructors.
- Repositories: the only code that uses SQLAlchemy. Return domain dataclasses,
  never ORM objects. They perform simple operations that mirror their table:
  no business rules, no savepoints, no joins that build views. Database
  constraints are only a safety net: a violation raises
  `DatabaseConstraintViolationError` with the constraint name, and the
  transaction is then rolled back, never reused.
- Constraint and index names live in `domain/constraint_names.py`. Every
  constraint and index has an explicit name; compare `constraint_name` with
  those constants, never with string literals.
- Concrete implementations are chosen only in the composition root. Implementations of
  service interfaces that wrap an external library (Argon2, JWT, clock, hashing) live in
  `services/infrastructure/`, next to the interfaces, as repositories do in
  `repositories/sqlalchemy_persistence/`.
- Permission decisions live in `DocumentAccessPolicy`.
- Errors: raise domain exceptions with stable error codes; one handler maps
  them to the JSON error format in the spec.

Backend folders: `app/` is a shared core (`domain/`, `repositories/`, `services/`,
`server_events/`, `http_shared/`) plus two thin applications, `rest_api/` (Flask) and
`events_service/` (Starlette). An application folder holds only what depends on its web
framework: controllers or endpoints, the authentication decorator, error handlers, composition
root and factory. Never copy a service or repository into an application, never import one
application from the other or from the shared core, and never use a web framework outside its
own application. `tests/unit/test_application_boundaries.py` enforces this.

Frontend layers: `api/` → `domain/` → `realtime/` → `pages/` and `components/`.
- Components never call `fetch` and never do offset arithmetic.
- Offset conversion lives only in `domain/textOffsets.ts`.
- Server data lives in TanStack Query; SSE events update its cache by upsert.
- The access token is kept in memory only, never in localStorage/sessionStorage.

## Critical details (easy to get wrong)

- Offsets are Unicode code points, end-exclusive, on LF-normalized text.
  JavaScript strings are UTF-16: always convert.
- Nothing drawn over the document text may add characters to its DOM text.
- NOTIFY must be sent inside the same transaction as the change.
- Concurrent 401s on the frontend must share one in-flight refresh request.
- nginx must use `proxy_buffering off` for the events endpoint.

## Code style

- Code is read and extended by humans: clarity over brevity or cleverness.
- Follow SOLID. Prefer adding a class over modifying an unrelated one.
- Names state intent in full words (`share_document_with_user`, not `share`).
  No abbreviations except `id`, `url`, `http` and similar universal ones.
- Comments explain WHY, not what. Where a clean abstraction is not possible,
  add a comment explaining the compromise and the reason.
- Python: type hints everywhere; ruff and mypy must pass.
- TypeScript: strict mode, no `any`; ESLint and Prettier must pass.
- No magic numbers: use named constants or configuration.
- Constants, by what they express:
  - A business rule (a size limit, a format, anything that restricts what a domain
    object may hold) lives in `backend/app/domain/constants.py`, has no leading
    underscore, and is imported from there by everything that applies the rule: services,
    ORM models, tests. Never write the same rule twice.
  - A technical constant used by one module only (an algorithm name, a cookie name, a
    byte count of a generator) stays in that module and starts with `_`.
  - A technical constant shared by several modules of one layer stays public, in a small
    module of that layer (for example `controllers/url_prefixes.py`).
  - Defaults of environment-configurable values stay in `settings.py`.
  If it is unclear which kind a constant is, ask before moving it.
- Avoid deprecated constructs (language, standard library, third-party). mypy
  runs with the `deprecated` error code and pytest turns `DeprecationWarning`
  into an error; treat a deprecation shown by the editor as a defect too.
- A comment above a database query describes exactly the single statement
  right below it, filters, joins and ordering included. Never build one query
  across several statements.
- When building a dictionary of database entities indexed by their ids, never
  query the database once per iteration of the loop. Add an abstract method to
  the corresponding abstract repository that fetches all of them in a single
  query, takes a `Collection[int]` of ids and returns the domain objects keyed
  by id; ids that match nothing are absent from the result, and the service
  decides whether that is an error. For example, instead of:

  ```python
  users_by_id = {user_id: users.find_user_by_id(user_id) for user_id in user_ids}
  ```

  add `find_users_by_ids(self, user_ids: Collection[int]) -> dict[int, User]` to
  `UserRepository` and call:

  ```python
  users_by_id = users.find_users_by_ids(user_ids)
  ```
- Avoid nested iterators and generators (a comprehension or generator whose
  `for` iterates over another comprehension or generator) whenever possible.
  Name each intermediate result in its own statement instead, for example
  `unique_owner_ids = {document.owner_id for document in documents}` and then
  `{owner_id: ... for owner_id in unique_owner_ids}`. A reader can then see at a
  glance what each step builds, such as a set that removes duplicates.

## Testing

- Every business rule gets a test. Service tests use fakes
  (`InMemoryEventBroadcaster`, fake `Clock`, fake repositories).
- Repository and API tests run against a real PostgreSQL test database.
  Repository tests cover only simple table-level operations and the named
  constraints; business rules are tested in the services.
- Every value an assertion compares against must be set explicitly in that
  test's preparation, never inherited from a helper's default, so a reader does
  not have to look up the helper.
- Frontend domain logic (`domain/`) is unit-tested with Vitest.

## Never

- Never commit secrets or `.env` files; update `.env.example` instead.
- Never put tokens in URLs or logs.
- Never render user content as HTML (no `dangerouslySetInnerHTML`).
- Never change the database schema without an Alembic migration.
- Never weaken or delete a test to make it pass.

## Commands

<!-- Fill in during M0 and keep up to date. -->
- Start database: `docker compose up db`
- Backend tests (from `backend/`, database running): `.\.venv\Scripts\pytest`
- Backend lint/type check (from `backend/`): `.\.venv\Scripts\ruff check .`, `.\.venv\Scripts\ruff format --check .`, `.\.venv\Scripts\mypy`
- Database migrations (from `backend/`): `.\.venv\Scripts\alembic upgrade head` / `alembic downgrade base`
- Backend dev server, REST API (from `backend/`): `.\.venv\Scripts\flask --app app.rest_api run --port 8000`
- Events service dev server (from `backend/`): `.\.venv\Scripts\uvicorn app.events_service:create_events_app --factory --port 8001 --loop asyncio:SelectorEventLoop --env-file ..\.env` (the `--loop` flag is required on Windows)
- Frontend dev server (from `frontend/`): `npm run dev` (http://localhost:5173, proxies the stream path to the events service and the rest of `/api` to the REST API)
- Frontend tests (from `frontend/`): `npm test`
- Frontend lint/type check (from `frontend/`): `npm run lint`, `npm run format:check`, `npm run typecheck`
- On macOS/Linux use `.venv/bin/` instead of `.\.venv\Scripts\`.
