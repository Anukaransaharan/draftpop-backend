# Draftpop backend

Django REST Framework API for Groq content generation, drafts, approvals, and immediate mock publishing. PostgreSQL stores workflow data and publication records.

Use Python 3.12 or later. Create a virtual environment and install the dependencies. On Windows PowerShell, run:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Set `GROQ_API_KEY` in `.env`. Set `DATABASE_URL` for PostgreSQL, or leave it blank to use local SQLite. For a linked Neon project, `neon env pull` can populate the connection URL. Use the direct connection for migrations and the pooled connection for the running app.

```powershell
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py runserver
```

The frontend's Vite server proxies API requests to Django on port 8000. Django mock-publishes approved posts to Facebook or Instagram as soon as it receives the request.
