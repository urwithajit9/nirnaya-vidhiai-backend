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
│   ├── admin.py
│   ├── apps.py
│   ├── authentication.py        # Clerk JWT authentication class
│   ├── models.py                # Database models
│   ├── serializers.py           # DRF serializers
│   ├── tests.py
│   ├── urls.py                  # App-level URL routing
│   │
│   ├── views/                   # API view layer (thin controllers)
│   │   ├── rag_views.py         # RAG endpoints
│   │   └── system_views.py      # Health & status endpoints
│   │
│   ├── services/                # Business logic layer
│   │   ├── llm_service.py       # LLM interaction logic
│   │   └── vector_service.py    # Vector search & embeddings logic
│   │
│   └── migrations/              # Django migrations
│       └── __init__.py
│
├── core/                        # Django project configuration
│   ├── __init__.py
│   ├── settings.py              # Global settings
│   ├── urls.py                  # Root URL configuration
│   ├── asgi.py                  # ASGI entrypoint
│   └── wsgi.py                  # WSGI entrypoint
│
├── manage.py                    # Django CLI entrypoint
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

### 4. Create .env File

Copy `.env.example` to `.env` and fill in the values.

The app needs PostgreSQL with pgvector; SQLite does not work. For a local database, follow
"Local database" in the `vidhi-ai-nirnaya` README, then use:

DATABASE_URL=postgresql://nirnaya:nirnaya@127.0.0.1:5433/nirnaya
DATABASE_SSL_REQUIRE=False

In production, leave DEBUG unset and set `ALLOWED_HOSTS=api.nirnayo.in` and
`CORS_ALLOWED_ORIGINS=https://nirnayo.in`. Without them, only localhost is accepted.

No migrations are needed: the API uses tables created by `vidhi-ai-nirnaya/database/schema.sql`.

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

Other endpoints: `/api/v1/hs/predict/`, `/hs/analyze/`, `/hs/ask/`, `/hs/search/` and `/hs/chapter/<n>/`.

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

## Recommended Production Stack

- Gunicorn, started with `--timeout 180` because the LLM can take over a minute to wake up
- PostgreSQL
- Redis (optional caching)
- Nginx
- Environment-based configuration

---

## Future Improvements

- Role-based permissions
- Multi-tenant org support (Clerk Organizations)
- Redis caching
- Background jobs (Celery/RQ)
- Rate limiting
- Structured logging
