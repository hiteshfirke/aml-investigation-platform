SBS FastAPI backend

Quickstart (development):

1. Create and activate a Python venv (recommended):
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1  # PowerShell

2. Install dependencies:
   python -m pip install -r requirements.txt

3. Run the app (from project root):
   uvicorn backend.app:app --reload --port 8000

Endpoints:
- GET /api/health
- GET /api/simulations
- GET /api/simulations/{sim_id}/report
- GET /api/simulations/{sim_id}/transactions?limit=100&offset=0
- GET /api/simulations/{sim_id}/transactions/stream?rows=200
- GET /api/simulations/{sim_id}/customers?limit=200

Notes:
- The backend expects the outputs/ folder to contain SIM_<id>/ subfolders produced by the simulator.
- CORS is enabled for localhost:4173 so the React dev server can call the API during development.
