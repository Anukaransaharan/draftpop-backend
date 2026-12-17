# Draftpop backend

Django REST Framework API for Groq content generation, drafts, approvals, and mock publishing. PostgreSQL stores workflow data. A Node.js BullMQ worker processes publishing jobs through Redis.

Use Python 3.12 or later and Node.js 22. Create a virtual environment and install the dependencies. On Windows PowerShell, run:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm ci
Copy-Item .env.example .env
```

Set `GROQ_API_KEY` and a random `PUBLISH_WORKER_TOKEN` in `.env`. Set `DATABASE_URL` for PostgreSQL, or leave it blank to use local SQLite. For a linked Neon project, `neon env pull` can populate the connection URL. Use the direct connection for migrations and the pooled connection for the running app.

```powershell
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py runserver
```

Start Redis and run `npm run worker` in a separate terminal for mock publishing. With Redis installed locally, `npm run redis` starts a loopback-only Redis server. The frontend's Vite server proxies API requests to Django on port 8000.
