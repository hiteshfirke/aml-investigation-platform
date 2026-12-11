# SBS FastAPI Backend

Live API for the Synthetic Banking System (`live.*` operational schema and `labels.*` answer-key schema in PostgreSQL).

## Running

From the project root:

```bash
# Full live stack (Postgres check + live bank + worker + API :8000 + Vite UI :5173)
./scripts/start_live.sh

# Or API standalone (expects PostgreSQL on AML_POSTGRES_URI)
uvicorn backend.app:app --reload --port 8000
```

## Notes

- Endpoints: see [API_CONTRACT.md](API_CONTRACT.md). List/aggregate routes accept rolling bank-time `?window=1h|24h|7d|all` (default `24h`), except population routes (whole bank) and id-keyed investigation/case routes.
- Configuration uses `AML_POSTGRES_URI` (falls back to `config/live.yaml`), `AML_INGEST_KEY` (required for `POST /api/ingest/transactions`), and `AML_OLLAMA_URL` / `AML_LLM_PROVIDER` (narratives).
- CORS allows `http://localhost:5173`, `http://127.0.0.1:5173`, `http://localhost:4173`, and `http://127.0.0.1:4173` by default; override with `AML_CORS_ORIGINS`.
