::: {align="center"}
# PathZeo Learning

### Learn smarter. Understand deeper. Move forward.

**An AI-powered learning and teaching platform**

[![Python](https://img.shields.io/badge/Python-3.x-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/Backend-FastAPI-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![JavaScript](https://img.shields.io/badge/Frontend-JavaScript-F7DF1E?logo=javascript&logoColor=black)](https://developer.mozilla.org/en-US/docs/Web/JavaScript)
[![PostgreSQL](https://img.shields.io/badge/Database-PostgreSQL-4169E1?logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![AI](https://img.shields.io/badge/AI-Google%20Gemini-8E75B2)](https://ai.google.dev/)
:::

------------------------------------------------------------------------

## Table of Contents

-   [About the Project](#about-the-project)
-   [Goals](#goals)
-   [Core Modules](#core-modules)
-   [Technology Stack](#technology-stack)
-   [Architecture](#architecture)
-   [Project Structure](#project-structure)
-   [Getting Started](#getting-started)
-   [Environment Variables](#environment-variables)
-   [Database](#database)
-   [Run Locally](#run-locally)
-   [Deployment](#deployment)
-   [Health Check](#health-check)
-   [Security](#security)
-   [Troubleshooting](#troubleshooting)
-   [Development Guidelines](#development-guidelines)
-   [Roadmap](#roadmap)
-   [Contributing](#contributing)
-   [License](#license)

------------------------------------------------------------------------

## About the Project

**PathZeo Learning** is an AI-powered teaching and learning platform
designed to make digital learning more structured, accessible, and
interactive.

The application combines a web frontend with a Python/FastAPI backend
and a database layer. It is designed to support AI-assisted learning
workflows and organize learning data such as videos, transcripts,
transcript segments, topics, questions, assessments, study assets, and
learner progress.

The backend also contains account-related workflows and records for
authentication, password recovery, email changes, reviews, feedback,
platform messages, and processing jobs.

> **Project status:** Active development. The presence of a backend
> model or database table does not automatically mean that its complete
> user-facing workflow is finished or enabled in production. Verify each
> feature in the running application before advertising it as complete.

## Goals

-   Organize digital learning content in one platform.
-   Support AI-assisted learning experiences.
-   Structure video-related learning data, transcripts, segments, and
    topics.
-   Provide a foundation for questions, assessments, and progress
    tracking.
-   Support secure user-account workflows.
-   Keep the codebase modular and extensible.
-   Support practical deployment using managed hosting and database
    services.

## Core Modules

The known backend data domains include:

  Module                 Purpose
  ---------------------- --------------------------------------------
  User accounts          User records and account workflows
  Authentication         Access and refresh-token related records
  Password recovery      Password-reset token records
  Email changes          Email-change request records
  Videos                 Video records and related learning content
  Transcripts            Transcript records and transcript segments
  Topics                 Topic organization and progress records
  Questions              Questions and answer options
  Assessments            Exam attempts and exam responses
  Study assets           Supporting learning-resource records
  Processing jobs        Background or media-processing job records
  Reviews and feedback   User reviews and feedback submissions
  Platform messages      Platform-level messages

These are data domains represented in the backend, not a guarantee that
every feature is complete.

## Technology Stack

### Frontend

-   HTML5
-   CSS3
-   JavaScript
-   Responsive web UI

### Backend

-   Python
-   FastAPI
-   Uvicorn
-   Pydantic / Pydantic Settings
-   SQLAlchemy with asynchronous database support

### Data and infrastructure

-   PostgreSQL (production database target)
-   Supabase PostgreSQL (managed database option)
-   SQLite (local development or explicitly configured fallback)
-   Redis (only where enabled and configured)

### AI and integrations

-   Google Gemini API (when configured)
-   Video/transcript processing integrations (depending on configured
    providers)

### Hosting

-   Render for application hosting
-   Supabase for managed PostgreSQL

> Keep this list synchronized with the dependencies and integrations
> actually enabled in the current build.

## Architecture

``` text
                    Learner
                       |
                       v
            Web Frontend (HTML/CSS/JS)
                       |
                 HTTP / API calls
                       |
                       v
               FastAPI Application
                       |
        +--------------+---------------+
        |              |               |
        v              v               v
 Authentication   Learning APIs    AI Services
        |              |               |
        +--------------+---------------+
                       |
                       v
              SQLAlchemy Data Layer
                       |
              +--------+--------+
              |                 |
              v                 v
          PostgreSQL          Redis
          (Supabase)      (if configured)
```

The frontend communicates with FastAPI over HTTP. FastAPI validates
requests and coordinates application logic. SQLAlchemy provides database
access. AI and Redis-backed capabilities require their respective
configuration and working integrations.

## Project Structure

The following is a **logical example** based on the known backend entry
point. It is not a verified inventory of every file. Adjust it to match
the actual project folders.

``` text
PathZeo-Learning/
├── frontend/                 # Web interface
│   ├── index.html
│   ├── css/
│   ├── js/
│   └── assets/
├── backend/
│   ├── app/
│   │   ├── main.py           # FastAPI entry point
│   │   ├── core/              # Configuration and database setup
│   │   ├── models/            # SQLAlchemy models
│   │   ├── routes/            # API routes, if separated
│   │   ├── schemas/           # Pydantic schemas, if separated
│   │   └── services/          # Business logic, if separated
│   └── requirements.txt
├── .env.example
├── .gitignore
└── README.md
```

## Getting Started

### Prerequisites

-   Python 3.10+ (use the version supported by the project's pinned
    dependencies and deployment runtime).
-   pip
-   Git
-   PostgreSQL for production-style database testing.
-   Gemini API key if Gemini-powered features are enabled.
-   Redis only if the selected application features require it.

### 1. Clone the project

``` bash
git clone <YOUR_REPOSITORY_URL>
cd <PROJECT_DIRECTORY>
```

Replace the placeholders with your own repository URL and folder name.

### 2. Create a virtual environment

**Windows PowerShell**

``` powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

**macOS / Linux**

``` bash
python3 -m venv .venv

source .venv/bin/activate
```

### 3. Install dependencies

``` bash
pip install -r backend/requirements.txt
```

If the current project uses a different dependency workflow, follow its
actual dependency manifest.

## Environment Variables

These variables have been identified in the application's configuration
history. Confirm exact names, defaults, and required/optional status in
the current settings module and `.env.example`.

  Variable            Description
  ------------------- ------------------------------------------
  `APP_ENV`           Runtime environment
  `APP_NAME`          Application/service name
  `API_V1_PREFIX`     API prefix, if used
  `SECRET_KEY`        Application security/signing secret
  `DATABASE_URL`      Database connection URL
  `AI_PROVIDER`       Selected AI provider
  `GEMINI_API_KEY`    Gemini API key when Gemini is selected
  `GEMINI_MODEL`      Gemini model identifier
  `COOKIE_SECURE`     Secure-cookie setting
  `STORAGE_BACKEND`   Selected storage backend
  `ALLOWED_ORIGINS`   Trusted frontend origins for CORS
  `REDIS_URL`         Redis URL, if Redis services are enabled

Example template --- replace all example values:

``` dotenv
APP_ENV=development
APP_NAME=PathZeo Learning
API_V1_PREFIX=/api/v1

SECRET_KEY=replace-with-a-long-random-secret
DATABASE_URL=postgresql+asyncpg://USER:PASSWORD@HOST:5432/DATABASE

AI_PROVIDER=gemini
GEMINI_API_KEY=your-gemini-api-key
GEMINI_MODEL=your-supported-gemini-model

COOKIE_SECURE=false
STORAGE_BACKEND=local
ALLOWED_ORIGINS=http://127.0.0.1:5500,http://localhost:5500

REDIS_URL=
```

### Configuration rules

1.  Generate a unique, high-entropy `SECRET_KEY` for production.
2.  Use the database URL format expected by the SQLAlchemy engine.
3.  URL-encode special characters in database credentials when required.
4.  Use a valid model identifier supported by the selected Gemini API.
5.  Enable secure cookies in HTTPS production deployments when
    compatible with the authentication setup.
6.  Add only trusted frontend origins to `ALLOWED_ORIGINS`.
7.  Never expose database credentials, signing secrets, Redis
    credentials, or AI keys in browser JavaScript.
8.  Do not assume this example is complete; the current settings code is
    authoritative.

## Database

The backend uses SQLAlchemy models and has a PostgreSQL-oriented
deployment configuration.

### PostgreSQL / Supabase setup

1.  Create a PostgreSQL database with your provider.
2.  Copy the application/server connection string.
3.  Confirm the URL uses the driver expected by the project (for
    example, `postgresql+asyncpg` for asyncpg).
4.  Set it as `DATABASE_URL` in the backend environment.
5.  Deploy and inspect logs for a successful database connection.
6.  Verify that the required schema and migrations are present.

### Schema migration safety

-   `metadata.create_all()` can create missing tables; it is not a
    schema migration system.
-   It does not automatically upgrade existing columns or constraints.
-   Use controlled migrations (such as Alembic, if configured) for
    schema changes.
-   Never drop production tables or user data as a shortcut for
    resolving a migration or foreign-key issue.
-   Foreign-key column types must match their referenced primary-key
    types, including UUID columns.

### SQLite

SQLite can be useful for local development when explicitly supported. Do
not assume an ephemeral local SQLite database is suitable for
production. Production should fail clearly when its required database is
unavailable rather than silently switching to temporary local storage.

## Run Locally

### Start the backend

From the project root:

``` bash
cd backend
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

The known application entry point is `backend/app/main.py`.

### Open API documentation

-   Swagger UI: `http://127.0.0.1:8000/docs`
-   ReDoc: `http://127.0.0.1:8000/redoc`
-   OpenAPI JSON: `http://127.0.0.1:8000/openapi.json`

These endpoints are available when API documentation is enabled.

### Start the frontend

For a plain HTML/CSS/JavaScript frontend, serve its directory using a
local static server. For example, from the frontend directory:

``` bash
python -m http.server 5500
```

Open `http://127.0.0.1:5500` and configure the frontend API base URL to
point to the local backend.

Do not put private API keys or backend secrets in frontend JavaScript.

## Deployment

### Render configuration

The following settings match the known deployment setup. Update them if
the project layout or dependency files change.

**Root Directory**

``` text
.
```

**Build Command**

``` bash
pip install -r backend/requirements.txt
```

**Start Command**

``` bash
cd backend && uvicorn app.main:app --host 0.0.0.0 --port $PORT
```

Add production environment variables through the hosting provider's
environment settings. Do not upload a local `.env` file containing
secrets.

### Production checklist

-   [ ] Build completes successfully.
-   [ ] FastAPI starts without import or configuration errors.
-   [ ] Database connection succeeds.
-   [ ] Required migrations are applied.
-   [ ] `/health` returns HTTP 200.
-   [ ] Frontend origin is configured in CORS.
-   [ ] Authentication and refresh-token flows are tested.
-   [ ] AI provider credentials are set if AI features are enabled.
-   [ ] Redis-backed services are tested if enabled.
-   [ ] Upload and storage behavior is verified in the deployed
    environment.
-   [ ] Logs do not expose secrets or tokens.
-   [ ] No required production service silently falls back to ephemeral
    local storage.

## Health Check

Configure the hosting provider to check:

``` http
GET /health
```

Expected response:

``` json
{
  "status": "healthy",
  "service": "PathZeo Learning"
}
```

Expected status:

``` text
200 OK
```

The liveness endpoint should verify that the web process is responding.
It should not depend on the database being available. If database
readiness is required, implement a separate readiness endpoint that
checks the database and returns an appropriate failure status when the
database is unavailable.

Set the Render health-check path to:

``` text
/health
```

## Security

-   Keep `.env` out of Git.
-   Use strong, unique production secrets.
-   Never commit API keys, access tokens, refresh tokens, or database
    passwords.
-   Validate user input on the backend.
-   Enforce authorization on protected endpoints; frontend visibility is
    not access control.
-   Configure CORS with trusted origins only.
-   Use HTTPS in production.
-   Apply rate limits to login, registration, and password-recovery
    endpoints.
-   Hash passwords with a modern password-hashing algorithm; never store
    plaintext passwords.
-   Avoid logging credentials or personal tokens.
-   Validate uploaded file types, sizes, and content.
-   Use migrations and backups for production database changes.

## Troubleshooting

### `GET /health` returns 404

The route may be missing, registered under another prefix, or not
included in the FastAPI app used by the deployment command. Confirm that
`/health` is registered on the running application and set the hosting
health-check path to `/health`.

### `HEAD /` returns 405

The root route may support GET but not HEAD. This alone does not prove
the service is down. Use the dedicated `/health` endpoint for health
checks.

### Database connection fails

Check `DATABASE_URL`, driver format, credentials, host, port, database
name, provider network access, SSL requirements, and migration state. Do
not delete production tables to bypass the problem.

### Browser reports CORS errors

Check the exact deployed frontend origin, CORS middleware, preflight
`OPTIONS` handling, credential settings, and frontend API base URL. Do
not combine credentialed requests with wildcard origins.

### AI requests fail

Confirm that the selected provider is supported by the current code, the
API key is set, the model identifier is valid, and provider quota/access
is available.

### Redis-backed features fail

Confirm `REDIS_URL` is configured and reachable and that the relevant
Redis service is enabled. An unset Redis URL is not a successful
connection.

### Frontend cannot reach the backend

Verify the API base URL, backend availability, CORS configuration, and
browser network console. Never put private credentials in frontend
configuration.

## Development Guidelines

-   Keep API route handlers focused.
-   Put reusable business logic in service modules where appropriate.
-   Use Pydantic schemas for request and response validation.
-   Keep database models and migrations consistent.
-   Use async database operations consistently with the async SQLAlchemy
    engine.
-   Add tests for authentication, authorization, database behavior,
    CORS, and critical learning workflows.
-   Test locally before deploying.
-   Review deployment logs after every release.
-   Document new environment variables in `.env.example` and this
    README.
-   Do not commit virtual environments, local databases, caches, or
    secrets.

## Roadmap

The following items are suggested development priorities, not claims of
completed functionality.

-   [ ] Verify and complete the learner-facing learning workflow.
-   [ ] Verify video transcript and topic-processing workflows.
-   [ ] Complete and test AI-assisted study workflows.
-   [ ] Complete assessment, scoring, and progress-tracking flows.
-   [ ] Expand automated tests for critical API behavior.
-   [ ] Establish reliable database migration and backup procedures.
-   [ ] Verify production file storage and background processing.
-   [ ] Improve accessibility, responsiveness, and performance.
-   [ ] Add operational monitoring and structured error reporting.

## Contributing

Contributions are welcome.

1.  Fork the project.

2.  Create a feature branch:

    ``` bash
    git checkout -b feature/your-feature-name
    ```

3.  Make focused changes.

4.  Run relevant tests and verify the application locally.

5.  Commit your changes:

    ``` bash
    git add .
    git commit -m "Describe your change"
    ```

6.  Push your branch:

    ``` bash
    git push origin feature/your-feature-name
    ```

7.  Open a Pull Request with a clear description and test results.

## License

A license has not been specified in the project information available
for this README. Add a `LICENSE` file and update this section before
publishing the project as open source. Until a license is added, do not
assume others have permission to copy, modify, distribute, or
commercially use the code.

------------------------------------------------------------------------

::: {align="center"}
**PathZeo Learning**\
*Learn smarter. Build understanding. Keep moving forward.*
:::
