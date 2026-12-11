# AML-X Dashboard Frontend

React 19 + Vite + Tailwind CSS v4 dashboard for the live synthetic bank and multi-agent AML platform.

## Commands

```bash
npm ci
npm run dev      # Vite dev server on http://localhost:5173 (proxies /api to API_PORT, default 8000)
npm run lint     # Oxlint check
npm run build    # Production bundle in dist/
npm run preview  # Preview production build on :4173 (proxies /api to API_PORT)
```

## Dashboard Views

Every analytical view reads live data for the header `Window` (`1h`, `24h`, `7d`, `all`) and `Search` bar:

- **Live Bank**: simulation start/pause, speed compression (`1x`–`60x`), suspicious level (`off`, `low`, `normal`, `high`, `crime_wave`), live transfer stream, open alerts, scorecard, and traffic realism check.
- **Overview**: bank population totals, transfer KPIs, and activity breakdown.
- **Population**: customer types, income/age distributions, and country geography.
- **Transaction Intelligence**: transaction feed with search, country/type filters, pagination, and channel mix.
- **Behavior Analytics**: clickable 24h hourly heatmap, device distribution with account counts, clickable weekly beneficiary growth bars, and interactive customer-group metric comparison (`Swap`).
- **Concept Drift**: bank-day comparison table, `20%+ shifts only` toggle, clickable day columns, and period breakdown (p95 amount, channel mix, international/device sharing).
- **Scenarios**: answer-key toggle (`reveal=true`), source/typology/prevalence filters, and multi-stage scheme step timeline (`/api/live/schemes/{id}`).
- **Network Intelligence**: focus account search (`Inspect account`), clickable SVG ego-graph & counterparty pivot links, and expandable laundering structures linking into Money Trail.
- **Agent Intelligence**: score-sorted findings (`sort=score`), clickable agent summary filters, minimum risk & entity search, and Investigation Evidence drawer with editable notes.
- **Money Trail**: searchable/sortable case queue, clickable SVG flow nodes & account roles filtering the timeline, AI narrative generation/verification, STR draft download, and Case Management handoff.
- **Case Management**: open cases from unassigned alerts (`POST /api/cases`), status/priority/disposition workflow, clear filters, and Money Trail link.
