# AML dashboard API contract (live bank)

The API serves the live bank: a continuously running synthetic bank writing to PostgreSQL schemas
`live` (observable data) and `labels` (the answer key). There are no batch simulations any more: no
generate button, no `sim_id`, no per-simulation files.

## Conventions
- JSON responses (`Content-Type: application/json`) unless noted; timestamps are ISO 8601 bank time; amounts in INR.
- **Window:** every list/aggregate read route accepts `window=1h|24h|7d|all` (default `24h`), measured back from the
  bank clock (`live.bank_control.bank_time`). Any other value is a `422`. Population routes describe the whole bank and
  ignore it. Routes keyed by an id (case detail, narrative, STR draft) take no window: a case is always built over the
  alert's own window (`window_bank_hours`, 72 bank hours back from the alert's `last_seen_bank`).
- **Bounded:** aggregation happens in SQL; no response carries more than 5,000 rows.
- **Empty bank:** on a freshly migrated, empty schema every read route returns `200` with empty lists / zeros.
- **Answer key:** only `/api/scenarios*`, `/api/live/schemes*` (both require `reveal=true`, else `403`) and
  `/api/live/scorecard` read `labels.*`. Every other route reads `live.*` only.
- **State-changing routes** (`POST`, `PUT`, `PATCH`) require `Content-Type: application/json` (`415` otherwise).
- Ids in paths are `[A-Za-z0-9_.-]{1,64}` (`422` otherwise), except agent finding ids
  (`<agent_name>:<entity_id>`), which are matched as bound parameters and give `404` when malformed or unknown.
- Response shapes keep the top-level keys of the former simulation routes so existing pages keep working.

---

## Live bank (`/api/live/*`)

| Method | Path | Response |
|---|---|---|
| `GET` | `/api/live/control` | `{running, level, compression, bank_time, status}` |
| `PUT` | `/api/live/control` | body any of `{running, level, compression}`; returns the control row |
| `GET` | `/api/live/stream` | Server-Sent Events: `tick` `{bank_time, tps, volume_inr, recent, worker_lag_s, bank_status, planner}` and `alert` events |
| `GET` | `/api/live/alerts?status=open&limit=100` | list of alerts (at most one non-closed alert per account; a HIGH on an account whose alert is closed opens a new alert) |
| `GET` | `/api/live/alerts/{alert_id}` | alert + `scores` + latest `investigation` |
| `GET` | `/api/live/scorecard?window=` | detection quality against the answer key: per-agent confusion, `decision_recall_by_reason` (`scheme_account`, `sanctions_exposure`), `schemes {planned, caught}` (caught = a scheme account reached HIGH after the scheme started) |
| `GET` | `/api/live/realism?window=` | realism report against the reference profiles |
| `GET` | `/api/live/schemes?reveal=true` | planted schemes with their `alert_ids` |
| `GET` | `/api/live/schemes/{scheme_id}?reveal=true` | one scheme with its `steps` |
| `POST` | `/api/ingest/transactions` | header `X-Ingest-Key`; body `{"transactions": [...]}` (≤ 5,000) → `{accepted, duplicates}`; any invalid row → `422 {errors: [{index, field, message}], accepted: 0}` (timestamps must lie between the first day inside retention and bank time + 1 day); database unavailable or free disk below `min_free_disk_gb` → `503` with `Retry-After`; key unset → `503`, wrong → `401` |

## Overview

`GET /api/overview/summary` →
`{customers, accounts, companies, merchants, devices, ips, beneficiaries, transactions, scenarios,
suspicious_transaction_pct, international_transaction_pct, night_transaction_pct, average_amount, median_amount,
amount_95th_percentile, avg_transactions_per_account_per_day, avg_devices_per_account,
avg_beneficiaries_per_account, avg_accounts_per_customer, valid_transaction_timestamps_pct, valid_login_timestamps_pct}`

`customers`, `accounts`, `companies`, `devices` and `beneficiaries` count the whole bank; `merchants` and `ips` are
the distinct merchant and IP ids seen in the window's transactions; every traffic figure covers the window.
`scenarios` is the number of alerts seen in the window, and `suspicious_transaction_pct` is the share of window
transactions sent by an account that has an alert (raised at any time). Both are the agents' view, never the answer key.

## Population (not windowed)

| Path | Response |
|---|---|
| `GET /api/population/customer-types` | `{total, breakdown: [{type, count}]}` |
| `GET /api/population/income-distribution` | `{bins: [{min, max, count}]}` |
| `GET /api/population/age-distribution` | `{buckets: [{age_range, count}]}` |
| `GET /api/population/geography` | `{countries: [{country, count, share, transactions_sent, cross_border_share}]}` (top 10; sent counts use the window) |
| `GET /api/customers?limit=200&offset=0` | `{count, rows}` (`limit` ≤ 2,000) |

## Transactions

| Path | Response |
|---|---|
| `GET /api/transactions/summary` | `{total, total_transactions, average_amount, average, international, international_ratio, suspicious, suspicious_ratio}`; `suspicious` = share sent by accounts with an alert (any time) |
| `GET /api/transactions/activity` | `{daily: [{day, count}]}` per bank day |
| `GET /api/transactions/types` | `{types: [{type, count}]}` (top 10) |
| `GET /api/transactions/channels` | `{channels: [{channel, count}]}` (top 10) |
| `GET /api/transactions/domestic-vs-international` | `{domestic, international}` (fractions) |
| `GET /api/transactions/list?limit=&offset=&search=&country=&transaction_type=` | `{simulation_id: "live", count, total, offset, limit, has_more, rows}` newest first; `limit` ≤ 5,000 |
| `GET /api/transactions?limit=&offset=` | `{count, total, offset, limit, has_more, rows}` |
| `GET /api/transactions/filters` | `{countries, transaction_types}` occurring in the window |

## Behaviour

| Path | Response |
|---|---|
| `GET /api/behavior/hourly` | `{hours: [{hour, count}]}` (24 entries) |
| `GET /api/behavior/device-distribution` | `{distribution: [{devices: "1"|"2"|"3"|"4+", count}]}` |
| `GET /api/behavior/beneficiary-growth` | `{weeks: [{week, start, new_beneficiaries, total_beneficiaries}]}` |
| `GET /api/behavior/customer-comparison?groupA=students&groupB=employees` | `{groupA, groupB, comparison}` |

## Concept drift

Every bank day from the window's first day (for `all`, the first transaction's day) to today is a period
(`id` = `YYYY-MM-DD`, `start_day` = `end_day` = its position, 1-based), including days without traffic, which carry
zero metrics (`top_channel: null`). The default `24h` window spans two partial calendar days. `period=` selects one
day; an unknown day is a `404`.

| Path | Response |
|---|---|
| `GET /api/drift/periods` | `{periods: [{id, label, start_day, end_day, profile, transactions, transactions_per_day, mean_amount, median_amount, night_share, top_channel, top_channel_share, cross_border_share, device_sharing_fraction}]}` |
| `GET /api/drift/amounts?period=` | `{amounts: [{period, count, mean, median, p95}]}` |
| `GET /api/drift/channels?period=` | `{channels: [{period, <channel>: share, ...}]}` |
| `GET /api/drift/international?period=` | `{international: [{period, international_ratio}], international_ratio}` |
| `GET /api/drift/device-sharing?period=` | `{device_sharing: [{period, device_sharing_fraction}], device_sharing_fraction}` |

## Scenarios (answer key: `reveal=true` required)

| Path | Response |
|---|---|
| `GET /api/scenarios?reveal=true` | `{scenarios: [{id, type, participants, transactions, difficulty, source, start_time}]}` from `labels.schemes` |
| `GET /api/scenarios/prevalence?reveal=true` | `{prevalence: [{scenario, count}]}` |
| `GET /api/scenarios/multi-stage?id=S1&reveal=true` | `{id, stages: [{stage, id, due_bank, from_account, to_account, amount, channel, emitted, transaction_id}]}` |

## Networks

| Path | Response |
|---|---|
| `GET /api/networks/graph?center_account=` | `{center_account, nodes, edges}`: the account's 20 largest counterparties and its devices; default centre is the highest-probability alert in the window; `404` if the account has no transfers in the window |
| `GET /api/networks/metrics` | `{accounts, transfer_links, average_counterparties, density, connected_components, largest_component}` |
| `GET /api/networks/suspicious-structures` | `{structures: [{type, count, amount_at_risk, examples}]}`: alert cases grouped by typology |

## Investigation cases (`case_id` = the alert id of the case's leading alert)

The list and the detail come from one source, the case the live investigator builds for an alert
(`live.worker.alert_case`), so a case's figures are identical in both. Alerts seen in the window are taken by
descending probability (at most 500); each one's case claims every other alerted account that has a role in it, so
the accounts of one scheme form one case (`alert_ids`) rather than one case per mule.

| Method | Path | Response |
|---|---|---|
| `GET` | `/api/investigation-cases` | `{simulation_id: "live", total_amount_at_risk, cases: [{case_id, alert_ids, typology, typology_label, risk_score, amount_entered, amount_at_risk, account_count, transfer_count, start_time, end_time}]}` ordered by amount at risk |
| `GET` | `/api/investigation-cases/{case_id}` | the case as the investigator sees it: `{case_id, typology, typology_label, signals, risk_score, amount_entered, amount_at_risk, roles, origins, holdings, holders, companies, shared_devices, start_time, end_time, trail, accounts, simulation_id}` |
| `GET` | `/api/investigation-cases/{case_id}/narrative` | latest narrative from `live.investigations` (`404` if none), with `verification` recomputed against the current case and `stale: true` when it no longer holds; a stale LLM narrative is left out of the STR draft |
| `POST` | `/api/investigation-cases/{case_id}/narrative` | generate and store a narrative (`409` while one is running) |
| `GET` | `/api/investigation-cases/{case_id}/str` | STR draft, `text/markdown`, attachment `STR_draft_<case_id>.md` |

## Analyst cases (`live.cases`, one per alert)

| Method | Path | Body / response |
|---|---|---|
| `GET` | `/api/cases?status=` | `{cases: [...]}` for alerts seen in the window; unknown status → `400` |
| `POST` | `/api/cases` | `{alert_id, priority?, assignee?, notes?}` → `201` with the case (the existing one if the alert already has a case); missing or non-string `alert_id`, or non-string `notes`/`assignee` → `422`; unknown alert → `404`; unknown priority → `400` |
| `PATCH` | `/api/cases/{case_id}` | any of `{status, priority, assignee, disposition, notes}` → the case; non-string values (null ignored) → `422`; unknown status/priority/disposition → `400`; unknown case → `404`. `status: CLOSED` also closes the case's alert (one-way) |

## Agent findings (`live.agent_scores`)

A finding's id is `<agent_name>:<entity_id>` (the worker keeps the latest score per entity and agent).

| Path | Response |
|---|---|
| `GET /api/agents/results?agent=&limit=100&sort=recent` | `{count, results: [{result_id, run_id, entity_id, agent_name, entity_type, score, result_data, created_at}]}` (`limit` ≤ 1,000; `sort=recent` orders newest first, `sort=score` orders by `score DESC, bank_time DESC, entity_id`; invalid `sort` → `422`) |
| `GET /api/agents/runs` | `{runs: [{run_id: "live", created_at, finding_count}]}` (the worker is one continuous run) |
| `GET /api/agents/investigations/{result_id}` | `{finding, evidence: {transactions, logins, graph_neighbors, osint?}}` from the window |

## Health

`GET /api/health` → `{status: "ok", available_simulations: []}` (the key stays for old clients; always empty)

## Removed

`POST /api/simulations/generate`, `POST /api/simulations/{sim_id}/agents/run`, `GET /api/simulations`,
`/api/simulations/{sim_id}/report`, `/api/simulations/{sim_id}/files/{name}`,
`/api/simulations/{sim_id}/transactions/stream` (use `/api/live/stream`), `/api/validation/*` (use `/api/live/realism`),
`/api/reports/*` (use `/api/live/scorecard`), and the `{sim_id}` path forms (now `/api/transactions`, `/api/customers`,
`/api/investigation-cases/...`); `/api/agents/cases` moved to `/api/cases`.
