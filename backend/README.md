SBS FastAPI backend

Quickstart (development):

1. Create and activate a Python venv (recommended):
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1  # PowerShell

2. Install dependencies:
   python -m pip install -r requirements.txt

3. Run the app (from project root):
   uvicorn backend.app:app --reload --port 8000

Endpoints: see backend/API_CONTRACT.md. Every read route serves a rolling bank-time window
(`?window=1h|24h|7d|all`, default 24h) over the live bank's PostgreSQL schema (`live.*`).

Notes:
- Start the bank (`python -m live.bank`) and the worker (`python -m live.worker`) to fill the live schema.
- CORS is enabled for localhost:4173 so the React dev server can call the API during development.
