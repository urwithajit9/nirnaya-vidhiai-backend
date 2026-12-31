# Nirnayo – Backend

Django + DRF backend for Nirnayo.

This backend provides:
- Clerk-based JWT authentication
- RAG (Retrieval-Augmented Generation) endpoints
- LLM integration layer
- Vector search services
- System health/status endpoints
- Modular service architecture

---

## Architecture Overview

Frontend (React + Vite + Clerk)
        ↓
Clerk issues JWT
        ↓
Django REST API (Verifies Clerk JWT)
        ↓
RAG Services → LLM Service → Vector Service
        ↓
Database / Vector Store

Authentication is fully handled by Clerk.
Django only verifies Clerk-issued JWT tokens.

---

## Project Structure
```txt
nirnaya-vidhiai-backend/
│
├── api/                         # Main Django app (business logic layer)
│   │
│   ├── __init__.py
│   ├── apps.py
│   ├── authentication.py        # Clerk JWT authentication class
│   ├── models.py                # Database models
│   ├── serializers.py           # DRF serializers
│   ├── tests.py, test_user_data.py
│   ├── urls.py                  # App-level URL routing
│   │
│   ├── views/                   # API view layer (thin controllers)
│   │   ├── rag_views.py         # Policy chat
│   │   ├── history_views.py     # Saved results
│   │   ├── document_views.py    # Private PDFs
│   │   ├── clerk_webhook.py     # Deletes the data of deleted accounts
│   │   └── system_views.py      # Health & status endpoints
│   │
│   ├── services/                # Business logic layer
│   │   ├── document_service.py  # Private PDF upload
│   │   ├── history_service.py   # Saved results
│   │   ├── llm_service.py       # Calls the AI, and splits off the next questions
│   │   ├── prompt_service.py    # Rules that the AI must follow
│   │   ├── usage_service.py     # Daily limit of AI requests
│   │   └── vector_service.py    # Vector search & embeddings logic
│   │
│   └── migrations/              # Tables for user data
│
├── hs/                          # HS codes: search, prediction, questions and reports
│   ├── views/
│   └── services/
│
├── core/                        # Django project configuration
│   ├── __init__.py
│   ├── settings.py              # Global settings
│   ├── urls.py                  # Root URL configuration
│   ├── asgi.py                  # ASGI entrypoint
│   └── wsgi.py                  # WSGI entrypoint
│
├── manage.py                    # Django CLI entrypoint
├── modal_app.py                 # Runs the backend on Modal
├── requirements.txt             # Python dependencies
├── test_db.py                   # Manual DB test script
├── test_llm.py                  # Manual LLM test script
├── .env                         # Environment variables (not committed)
├── .gitignore
└── venv/                        # Virtual environment (not committed)
```

---

## Authentication Design

1. User logs in via Clerk (frontend).
2. Clerk issues JWT.
3. Frontend sends:

   Authorization: Bearer <clerk_token>

4. Django verifies token using Clerk JWKS.
5. If valid → request proceeds.

Django:
- Does NOT manage passwords
- Does NOT issue JWT
- Does NOT manage sessions

---

## Setup Instructions

### 1. Clone Repository

git clone https://github.com/urwithajit9/nirnaya-vidhiai-backend.git
cd nirnaya-vidhiai-backend

### 2. Create Virtual Environment

python -m venv venv
source venv/bin/activate

### 3. Install Dependencies

pip install -r requirements.txt

With `uv`, add `--index-strategy unsafe-best-match`, because the packages come from two places.

### 4. Create .env File

Copy `.env.example` to `.env` and fill in the values.

Or download the shared one from the evnx vault. The vault name is in `.evnx.toml`:

export EVNX_CONFIG_DIR=~/.config/evnx-nirnayo   # keeps this login apart from other evnx accounts
evnx auth login --email YOUR-EVNX-EMAIL
evnx cloud pull      # after changing .env, use: evnx cloud push

The app needs PostgreSQL with pgvector; SQLite does not work. For a local database, follow
"Local database" in the `vidhi-ai-nirnaya` README, then use:

DATABASE_URL=postgresql://nirnaya:nirnaya@127.0.0.1:5433/nirnaya
DATABASE_SSL_REQUIRE=False

For production settings, see "Deploy to Modal" below.

The trade data tables come from `vidhi-ai-nirnaya/database/schema.sql`. Create the tables for
user history and private documents with:

python manage.py migrate api

### 5. Run the Tests

python manage.py test api hs

### 6. Run Server

python manage.py runserver

Server runs at:

http://127.0.0.1:8000/

---

## Testing Endpoints

### Public Endpoints

GET /api/v1/system/status
GET /api/v1/system/health-check

Example:

curl http://127.0.0.1:8000/api/v1/system/status

### Protected Endpoints

Require Clerk JWT:

curl http://127.0.0.1:8000/api/v1/ask \
  -H "Authorization: Bearer YOUR_CLERK_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"query": "What is an Advance Authorisation?"}'

Other endpoints: `/api/v1/history`, `/documents`, `/hs/predict/`, `/hs/compliance/`, `/hs/analyze/`, `/hs/ask/`, `/hs/search/` and `/hs/chapter/<n>/`.

---

## Services Layer

llm_service.py
- Prompt construction
- LLM calls
- Response formatting

vector_service.py
- Embeddings
- Vector similarity search
- Retrieval logic

Views remain thin.
Business logic lives in services.

---

## Deploy to Modal

`modal_app.py` runs the backend on Modal, in the same account as the AI service. It switches off
after 5 minutes without requests, so the first request after a quiet period is slow.

1. Sign in with `modal token new --profile vidhiai --no-activate`, then run `export MODAL_PROFILE=vidhiai`.
   Set a spending limit in the Modal dashboard. If Modal was installed with pipx, also run
   `pipx inject modal python-dotenv`, which step 3 needs.
2. Create `.env.production` (Git ignores it):

```
SECRET_KEY=                 # python -c "import secrets; print(secrets.token_urlsafe(50))"
DATABASE_URL=               # Supabase > Connect > Session pooler
ALLOWED_HOSTS=vidhiai-in--nirnayo-api.modal.run
CORS_ALLOWED_ORIGINS=https://nirnayo.in   # separate several sites with commas, no slash at the end
CLERK_ISSUER=               # production Clerk instance
MODAL_LLM_URL=              # address of the AI service, ending in /v1/generate
API_KEY=                    # same value as in the arthasetu-api secret
LLM_MAX_CONTEXT_CHARS=12000
CLERK_WEBHOOK_SECRET=       # see "Deleted accounts" below
DAILY_AI_LIMIT=50           # AI requests for each user in a day, reset at midnight Indian time
```

3. Upload the settings and deploy:

```bash
modal secret create nirnayo-backend --from-dotenv .env.production   # add --force to replace it
modal run modal_app.py::migrate      # creates or updates the user tables
modal deploy modal_app.py
```

4. Check that the address it prints works:

```bash
curl https://vidhiai-in--nirnayo-api.modal.run/api/v1/system/health-check
```

A 400 response means `ALLOWED_HOSTS` does not match the address. 
After changing the secret, stop the running container, because it keeps the old settings and `modal deploy`
skips a deploy when the code has not changed:

```bash
modal container list
modal container stop CONTAINER_ID
```

**Deleted accounts.** When an account is deleted, Clerk tells the backend, which then deletes that user's history and
documents. Set it up once in the Clerk dashboard (Production): **Webhooks** > **Add Endpoint**, with the address
`https://vidhiai-in--nirnayo-api.modal.run/api/v1/webhooks/clerk` and the event `user.deleted`. Copy its signing secret
to `CLERK_WEBHOOK_SECRET`. Failed messages are listed there, and can be sent again.

Use the Session pooler address because the direct Supabase address is IPv6 only.
Modal's free plan has no custom domains, so `api.nirnayo.in` needs a paid plan.

---

## Future Improvements

- Role-based permissions
- Multi-tenant org support (Clerk Organizations)
- Shared cache for the limit per minute, needed for more than one container
- Background jobs for large PDFs
- Structured logging
