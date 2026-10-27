# CommentDocs

Upload plain-text documents, share them, and comment on selected passages, with comments
appearing for every viewer in real time. Flask + PostgreSQL backend, React + TypeScript frontend.

> Work in progress: this README is a stub. The full version (architecture, deployment, screenshots)
> is written in milestone M11. The specification is in [docs/requirements.md](docs/requirements.md)
> and the build plan in [docs/implementation-plan.md](docs/implementation-plan.md).

## Prerequisites

Docker (with Compose), Python 3.12 and Node.js 22 or newer.

## First-time setup

```powershell
Copy-Item .env.example .env        # then replace the placeholder secrets
docker compose up db -d --wait     # PostgreSQL on 127.0.0.1:5432

cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-dev.txt

cd ..\frontend
npm install
```

On macOS or Linux use `cp`, `python3.12` and `.venv/bin/` instead.

## Run in development

The backend is two processes: the REST API (Flask) and the events service (Starlette), which only
holds the real-time event streams. Vite sends the stream path to the events service and the rest
of `/api` to the REST API, as nginx does in production.

```powershell
docker compose up db                                  # database
cd backend; .\.venv\Scripts\flask --app app.rest_api run --port 8000      # REST API
cd backend; .\.venv\Scripts\uvicorn app.events_service:create_events_app --factory --port 8001 --loop asyncio:SelectorEventLoop --env-file ..\.env
cd frontend; npm run dev                              # http://localhost:5173
```

`http://localhost:5173/api/v1/health` should answer `{"status": "ok"}` through the Vite proxy.

`--loop asyncio:SelectorEventLoop` is needed on Windows, where asyncio defaults to a loop that
psycopg's asynchronous connections refuse (the service stops at startup and says so). On other
systems it changes nothing, so it is safe to keep in the command.

## Backend layout

`backend/app/` is a shared core plus two thin applications:

- Shared by both: `domain/`, `repositories/`, `services/`, `server_events/` and `http_shared/`.
- `rest_api/`: the Flask application (controllers, authentication, error handling, wiring).
- `events_service/`: the Starlette application that holds the event streams.

`tests/unit/test_application_boundaries.py` fails if the shared core imports an application, if
one application imports the other, or if a web framework is used outside its own application.

## Real-time events

`GET /api/v1/documents/{id}/events` streams comment changes as Server-Sent Events. It is served by
the events service on port 8001, which holds each stream in a few kilobytes of memory instead of a
thread. To watch a stream, with both services running:

```bash
# Terminal 1: prints every event of document 1 as it happens
curl -N http://localhost:8001/api/v1/documents/1/events -H "Authorization: Bearer $ACCESS_TOKEN"
# Terminal 2: post a comment on document 1 through the REST API and watch it appear in terminal 1
```

The REST API runs under gunicorn outside development (Linux or a container; gunicorn does not run
on Windows): `gunicorn -c gunicorn.conf.py --bind 127.0.0.1:8000 "app.rest_api:create_app()"`.

### Load check

`backend/scripts/load_check_event_streams.py` opens many streams against one events worker, posts
one comment through the REST API, and reports how many streams received it and how fast. Run it
on Linux or in a container: on Windows, asyncio's selector loop handles at most about 500
connections. Raise the open-file limit first (`ulimit -n 65536`).

```bash
python scripts/load_check_event_streams.py --streams 2000
```

## Database migrations

Run from `backend/` with the database container running. The schema changes only through
Alembic migrations, never by editing tables by hand.

```powershell
.\.venv\Scripts\alembic upgrade head      # create or update the schema
.\.venv\Scripts\alembic downgrade base    # remove everything
```

## Tests and checks

The database container must be running for the backend tests.

```powershell
# Backend (from backend/)
.\.venv\Scripts\pytest
.\.venv\Scripts\ruff check .
.\.venv\Scripts\ruff format --check .
.\.venv\Scripts\mypy

# Frontend (from frontend/)
npm test
npm run lint
npm run format:check
npm run typecheck
```

## Configuration

Every setting comes from an environment variable; [.env.example](.env.example) lists them all.
Never commit `.env`.
