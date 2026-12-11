# Changelog

## Unreleased (2026-12-11)
- **Live Bank Architecture (`feat/live-bank`)**: Replaced single-run batch files on the API/dashboard with a continuously running PostgreSQL-backed bank (`live.*` / `labels.*`), 1x–60x time compression, daily partition archival (`data/archive/`), `POST /api/ingest/transactions`, and a 3-second worker scoring 8 agents + Decision fusion.
- **Interactive Dashboard Sections (all 11 views)**:
  - **Behavior Analytics**: Clickable 24-hour heatmap cells and weekly beneficiary bars, device raw account counts, and interactive two-group customer comparison with `Swap`.
  - **Concept Drift**: Clickable bank-day columns, period selector, `20%+ shifts only` toggle, and period breakdown panel (p95 amount, channel mix, international/device sharing).
  - **Scenarios**: Explicit `Show answer key` toggle, source/typology/prevalence filters, and multi-stage scheme step timeline drilldown.
  - **Network Intelligence**: Focus account search/`Top alert` reset, clickable SVG ego-network & counterparty pivot links, and expandable laundering structures linking to Money Trail.
  - **Agent Intelligence & Notifications**: Added `sort=score` support to `/api/agents/results`, clickable agent summary filter cards, risk/entity/row-limit controls, `View Money Trail` handoff, and controlled evidence notes.
  - **Money Trail & Case Management**: Added case search/sort, clickable SVG node & account timeline filtering, `Open case from un-assigned alert` workflow (`POST /api/cases`), `Clear` filters, and bidirectional Money Trail ↔ Case Management links.
- **Documentation**: Updated `README.md`, `CHANGELOG.md`, `backend/README.md`, `backend/API_CONTRACT.md`, `frontend/README.md`, `docs/SYNOPSIS_STATUS.md`, and `plan.md`.

## Historical V1 Prototype (2026-08-16)
- Expanded `plan.md` with batch data-generation documentation, FastAPI/Neo4j scaffolding, and sample simulation outputs.
