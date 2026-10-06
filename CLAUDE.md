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
- Services: all business rules and permission checks. No Flask or SQLAlchemy
  imports. Dependencies injected through constructors.
- Repositories: the only code that uses SQLAlchemy. Return domain dataclasses,
  never ORM objects.
- Concrete implementations are chosen only in the composition root.
- Permission decisions live in `DocumentAccessPolicy`.
- Errors: raise domain exceptions with stable error codes; one handler maps
  them to the JSON error format in the spec.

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

## Testing

- Every business rule gets a test. Service tests use fakes
  (`InMemoryEventBroadcaster`, fake `Clock`, fake repositories).
- Repository and API tests run against a real PostgreSQL test database.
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
- Backend dev server (from `backend/`): `.\.venv\Scripts\flask --app app run --port 8000`
- Frontend dev server (from `frontend/`): `npm run dev` (http://localhost:5173, proxies `/api` to the backend)
- Frontend tests (from `frontend/`): `npm test`
- Frontend lint/type check (from `frontend/`): `npm run lint`, `npm run format:check`, `npm run typecheck`
- On macOS/Linux use `.venv/bin/` instead of `.\.venv\Scripts\`.
