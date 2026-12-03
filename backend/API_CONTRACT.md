# SBS Dashboard API contract

This document defines the API contract for the Synthetic Banking System (SBS) dashboard. Implementations must follow these endpoints and response shapes so the React frontend can be built first (with mock data) and later wired to the service layer.

Contents
- Overview page
- Population page
- Transactions page
- Behavior page
- Concept Drift page
- Scenarios page
- Networks page
- Validation page
- Reports page

---

## Design notes
- All endpoints return JSON with Content-Type: application/json.
- All list endpoints support pagination via query parameters `limit` and `offset` where applicable.
- Dates and timestamps use ISO 8601 (e.g., `2026-07-17T00:00:04Z`).
- Numeric values should use native JSON numbers (no strings) where possible.
- The UI will be built against this contract first using mock responses. The backend service layer should implement these endpoints and return the exact shapes described.

---

# Overview page

Endpoint expected data shape (single object):

GET /api/overview/summary

Response example:

{
  "customers": 100000,
  "accounts": 135000,
  "transactions": 2300000,
  "companies": 8500,
  "devices": 92000,
  "suspicious_ratio": 3.2
}

Notes:
- `suspicious_ratio` is a percent (0–100) or fractional percent depending on product interpretation; agreed format: percent (e.g., 3.2 means 3.2%).

---

# Population page

Required APIs (return JSON):

GET /api/population/customer-types
Response: { "total": 100000, "breakdown": [{"type": "employee", "count": 45000}, ...] }

GET /api/population/income-distribution
Response: { "bins": [ {"min":0, "max":10000, "count": 12000}, ... ] }

GET /api/population/age-distribution
Response: { "buckets": [{"age_range":"18-24","count":20000}, ...] }

GET /api/population/geography
Response: { "countries": [{"country":"IN","count":164,"share":0.164,"transactions_sent":5120,"cross_border_share":0.21}, ...] }

Notes:
- `income-distribution` returns numeric bins; frontend will render histogram.
- `geography` should include ISO country codes and counts.

---

# Transactions page

Required APIs:

GET /api/transactions/summary
Response: { "total": 2300000, "daily_avg": 6300, "median_amount": 7200, "p95_amount": 97000 }

GET /api/transactions/types
Response: { "types": [{"type":"UPI","count":1200000}, {"type":"IMPS","count":600000}, ...] }

GET /api/transactions/channels
Response: { "channels": [{"channel":"Mobile","count":1400000},{"channel":"Internet","count":700000}, ...] }

GET /api/transactions/domestic-vs-international
Response: { "domestic": 78, "international": 22 }

GET /api/transactions/list?limit=100&offset=0
Response: { "count": 100, "rows": [{"transaction_id":"TX_..","sender_account_id":"ACC_..","receiver_account_id":"ACC_..","amount":1234.56,"currency":"INR","transaction_type":"UPI","channel":"Mobile","sender_country":"IN","receiver_country":"SG","timestamp":"2026-07-17T00:00:04Z"}, ...] }

Notes:
- `domestic-vs-international` returns percentages summing to 100.
- `list` endpoint is the canonical transaction listing used by the Transactions table and drawer.

---

# Behavior page

Required APIs:

GET /api/behavior/hourly
Response: { "hours": [{"hour":0, "count": 12000}, ..., {"hour":23, "count":11000}] }

GET /api/behavior/device-distribution
Response: { "distribution": [{"devices":1,"count":85000},{"devices":2,"count":10000}, ...] }

GET /api/behavior/beneficiary-growth
Response: { "weeks": [{"week":1,"start":"2026-11-03","new_beneficiaries":410,"total_beneficiaries":410}, ...] }
(payees used for the first time in each week of the simulation, and the running total)

GET /api/behavior/customer-comparison?groupA=students&groupB=employees
Response: { "groupA": {"avg_tx_per_month": 5.1, ...}, "groupB": {...}, "comparison": {"diff_tx_per_month": -1.3, ...} }

Notes:
- `customer-comparison` should accept query parameters to request specific pair comparisons.

---

# Concept Drift page ⭐

Required APIs:

GET /api/drift/periods
Response: { "periods": [{"id":"baseline","start_day":1,"end_day":90,"label":"Period A"},{"id":"drift_1","start_day":91,"end_day":180,"label":"Period B"}, ...] }

GET /api/drift/amounts?period=drift_1
Response: { "period": "drift_1", "mean_amount": 28000, "median_amount": 12000, "p95_amount": 95000 }

GET /api/drift/channels?period=drift_1
Response: { "period": "drift_1", "channel_weights": { "UPI": 0.45, "NEFT": 0.3, "IMPS": 0.2, "RTGS": 0.05 } }

GET /api/drift/international?period=drift_1
Response: { "period": "drift_1", "international_pct": 8.0 }

GET /api/drift/device-sharing?period=drift_1
Response: { "period": "drift_1", "device_shared_fraction": 0.05 }

Notes:
- All drift endpoints accept `period` or `start_day`/`end_day` range filters.
- Channel weights are proportions (sum to 1.0).

---

# Scenarios page

Required APIs:

GET /api/scenarios
Response: { "scenarios": [{"id":"SC_01","type":"Money Mule","participants":10,"transactions":35,"difficulty":"medium"}, ...] }

GET /api/scenarios/prevalence
Response: { "prevalence": [{"scenario":"Money Mule","count": 18}, ...] }

GET /api/scenarios/multi-stage?id=SC_01
Response: { "id":"SC_01","stages": [{"stage":1,"description":"Source→Intermediate","transactions":["TX_..", ...]}, ...], "duration_hours": 24 }

Notes:
- `multi-stage` returns exact transaction IDs that form the scenario for drill-down.

---

# Networks page ⭐

Required APIs:

GET /api/networks/graph?center_account=ACC_...
Response: { "nodes": [{"id":"ACC_..","type":"account"}, {"id":"DEV_..","type":"device"}, ...], "edges": [{"from":"ACC_..","to":"DEV_..","type":"USES"}, ...] }

GET /api/networks/metrics?center_account=ACC_...
Response: { "degree_centrality": 0.87, "betweenness": 0.63, "connected_components": 14, "clustering": 0.41 }

GET /api/networks/suspicious-structures
Response: { "structures": [{"type":"Money Mule","examples":[{"collection_account":"ACC_..","count":100}], ...}] }

Notes:
- Graph endpoints should include paging or size limits when returning large graphs. The UI will request a focused subgraph centered on a selected account/device.

---

# Validation page

Required APIs:

GET /api/validation/summary
Response: { "validation_score": 98.6, "checks_passed": true }

GET /api/validation/checklist
Response: { "checklist": [{"name":"Population","status":"ok"}, {"name":"Transactions","status":"ok"}, ...] }

GET /api/validation/data-quality
Response: { "missing_values_pct": 0.02, "duplicate_rows": 12, "invalid_references": 0 }

Notes:
- `validation_score` is a percentage (0–100).

---

# Reports page

Required APIs:

GET /api/reports/simulation?sim_id=SIM_xxx
Response: { "simulation_id":"SIM_xxx","summary":{...},"export_links":{"csv":"/downloads/SIM_xxx.zip","pdf":"/downloads/SIM_xxx_report.pdf"} }

GET /api/reports/behavior?sim_id=SIM_xxx
Response: { "report_url": "/downloads/behavior_SIM_xxx.pdf" }

GET /api/reports/drift?sim_id=SIM_xxx
Response: { "report_url": "/downloads/drift_SIM_xxx.pdf" }

GET /api/reports/network?sim_id=SIM_xxx
Response: { "report_url": "/downloads/network_SIM_xxx.pdf" }

GET /api/reports/validation?sim_id=SIM_xxx
Response: { "report_url": "/downloads/validation_SIM_xxx.pdf" }

---

# Service layer contract guidance
- Implement a services/ directory under backend where each page/service exposes plain Python functions that return the response shapes described above.
- The FastAPI app should call those service functions and must not read CSV files directly. Services may read CSVs, access Postgres, or perform analytics internally — the API handlers must delegate to services.
- Suggested layout:
  backend/services/
    - population_service.py
    - transaction_service.py
    - behavior_service.py
    - drift_service.py
    - scenario_service.py
    - network_service.py
    - validation_service.py
    - report_service.py

Each service should implement functions with explicit names (e.g., transaction_service.get_transactions(limit, offset), drift_service.get_amounts(period), network_service.get_graph(center_account, limit)).

---

# Development notes & priorities
1. Build the entire React UI first using mock data that matches these shapes.
2. Implement the service layer next (do not expose CSVs directly from API handlers).
3. Wire the FastAPI handlers to the service layer.
4. Swap the analytics backend to PostgreSQL / Neo4j when ready and update service implementations accordingly.

---

# Appendix — example minimal response for concept drift amounts
GET /api/drift/amounts?period=drift_1

{
  "period": "drift_1",
  "mean_amount": 28000.0,
  "median_amount": 12000.0,
  "p95_amount": 95000.0
}


(End of contract.)
