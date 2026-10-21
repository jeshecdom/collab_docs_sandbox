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

```powershell
docker compose up db                                  # database
cd backend; .\.venv\Scripts\flask --app app run --port 8000
cd frontend; npm run dev                              # http://localhost:5173
```

`http://localhost:5173/api/v1/health` should answer `{"status": "ok"}` through the Vite proxy.

## Real-time events

`GET /api/v1/documents/{id}/events` streams comment changes as Server-Sent Events. The Flask
development server is enough for one stream at a time; to see events cross worker processes,
run the backend under gunicorn (Linux, macOS or a container; gunicorn does not run on Windows):

```bash
cd backend
gunicorn -c gunicorn.conf.py --bind 127.0.0.1:8000 "app:create_app()"

# Terminal 1: prints every event of document 1 as it happens
curl -N http://localhost:8000/api/v1/documents/1/events -H "Authorization: Bearer $ACCESS_TOKEN"
# Terminal 2: post a comment on document 1 and watch it appear in terminal 1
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
