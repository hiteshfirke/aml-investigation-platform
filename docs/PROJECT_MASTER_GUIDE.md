# AML Investigation Platform — Project Master Guide

This guide explains how the project works from a fresh checkout through live transaction generation, AML scoring, investigation, and the dashboard. It is written for developers and reviewers who need a working mental model before changing a component.

The current product path is **live mode**: a continuous synthetic bank and optional external transaction feed write to PostgreSQL, a worker scores the observable data, and the React dashboard reads the same live database through FastAPI. The repository also contains an **offline batch simulator** for training and historical evaluation. The live dashboard does not read batch output folders.

Related references: [live architecture diagram](architecture.svg), [interactive architecture diagram](architecture.html), [API contract](../backend/API_CONTRACT.md), [root README](../README.md), [proof and evaluation notes](../PROOF.md), [dataset contract](../DATASET_CONTRACT.md).

## 1. The system in one picture

```mermaid
flowchart LR
  DATA[Reference datasets and watchlists] --> PROFILE[Profile builder]
  PROFILE --> BANK[Live bank process]
  LLM[Optional Ollama planner] --> BANK
  BANK --> WRITER[Atomic batch writer]
  BANK -. scheme labels and steps .-> LABELS[(PostgreSQL labels.* answer key)]
  EXT[External bank feed] --> API[FastAPI]
  API --> WRITER
  WRITER --> LIVE[(PostgreSQL live.*)]
  LIVE --> WORKER[AML worker]
  GRAPH[(Optional Neo4j)] <--> WORKER
  BANK -. derived transfer links .-> GRAPH
  WORKER --> SCORES[Agent scores and alerts]
  SCORES --> LIVE
  LIVE --> INVESTIGATOR[Investigator thread]
  INVESTIGATOR --> MODEL[Ollama or optional Anthropic]
  INVESTIGATOR --> LIVE
  LIVE --> API
  LABELS --> API
  API --> UI[React dashboard]
```

`live.*` is the operational record used by the scoring path. `labels.*` holds planted scheme and exposure labels for evaluation. The worker and detector agents do not query `labels.*`; the scorecard does, and API routes that return scheme/scenario details require `reveal=true`. External ingested transactions have no labels, so they are scored but excluded from answer-key metrics.

## 2. Two execution paths

| Path | Purpose | Main entry points | Data and models |
|---|---|---|---|
| Live platform | Continuous generation/ingest, online scoring, investigations, UI | `scripts/start_live.sh`, `live.bank`, `live.worker`, `backend.app:app` | PostgreSQL `live` and `labels` schemas; `models/live_*.json` |
| Offline batch simulator | Reproducible finite simulations, model training and evaluation | `python -m aml_simulator.main`; individual agent train/evaluate modules | `outputs/<simulation_id>/` CSV files; optional legacy `public` schema; non-live `models/*.json` |

The paths share some agent logic and a transaction schema contract, but they have different lifecycles, data stores, model artifacts, and metrics. A batch PR-AUC or F1 result is not a measurement of the running live worker. Start with the live path unless you are specifically reproducing offline experiments.

## 3. Repository map

| Area | Responsibility |
|---|---|
| `live/` | Live configuration, bank clock, population bootstrap, normal traffic, scheme planner/scheduler, PostgreSQL schema/writer, worker, scorecard, profiles, retention, optional Neo4j integration |
| `backend/app.py` | FastAPI application, CORS, dashboard read routes, service dispatch |
| `backend/live_api.py` | Live control and alert APIs, streaming events, answer-key routes, and external transaction ingest |
| `backend/services/` | SQL-backed implementations for overview, population, transactions, behavior, drift, scenarios, networks, cases, and investigation endpoints |
| `backend/agents/` | Transaction model, behavior/anomaly/typology/graph/similarity/OSINT detectors, decision fusion, money-trail construction, grounded narrative generation |
| `frontend/src/` | React application, navigation, API helpers, and the 11 dashboard views |
| `models/` | Shipped live and batch model/reference JSON files |
| `config/live.yaml` | Live population, traffic, retention, worker, and scheme-level settings |
| `data/` | Locally supplied datasets and generated archives; not committed |
| `aml_simulator/` | Finite batch simulator and batch data/schema utilities |
| `tests/` | Agent, API, live-process, database, and simulator tests |
| `scripts/start_live.sh` | Local orchestration for migrations/profile creation and the four live processes |

Useful implementation entry points: [bank tick](../live/bank.py#L227), [worker cycle](../live/worker.py#L230), [worker startup](../live/worker.py#L371), [live API](../backend/live_api.py), [FastAPI routes](../backend/app.py), [frontend navigation](../frontend/src/App.jsx), [frontend API helper](../frontend/src/api.js).

## 4. First run and process startup

### Prerequisites

- Python 3.11 or newer.
- PostgreSQL reachable on `localhost:5432` with a database the configured user can create/use.
- Node.js and npm for the Vite dashboard.
- IBM AML `HI-Small` files for profile generation. SAML-D, PaySim, OpenSanctions, ICIJ, Neo4j, and Ollama are optional inputs/services.

### Install and start

From the repository root:

```bash
python -m venv .venv
source .venv/bin/activate                 # Windows: .venv\Scripts\activate
pip install -r requirements.txt
(cd frontend && npm ci)
./scripts/start_live.sh
```

The launcher checks PostgreSQL, warns if Neo4j or Ollama are unavailable, migrates the `live` and `labels` schemas, builds `models/live_profiles.json` if absent, then starts `live.bank`, `live.worker`, Uvicorn/FastAPI, and Vite. The dashboard is normally at `http://localhost:5173`; the API is at `http://127.0.0.1:8000` and its interactive API docs are at `/docs`. The first start creates the configured population and can take about a minute. The bank starts paused; press **Start** in the Live Bank view. Ctrl-C shuts down all child processes.

The database URI comes from `AML_POSTGRES_URI`, falling back to `config/live.yaml`. The example YAML contains development credentials; use a local environment override for real deployments. `API_PORT` and `UI_PORT` can change the launcher ports, and the Vite `/api` proxy follows `API_PORT`.

For debugging, the launcher steps can be run separately after configuring the same database URI:

```bash
python -m live.db
python -m live.profiles                 # only if the live profile artifact is missing or should be rebuilt
```

Then run these long-lived processes in separate terminals:

```bash
python -m live.bank
python -m live.worker                   # exactly one worker per database
uvicorn backend.app:app --reload --port 8000
(cd frontend && npm run dev -- --port 5173)
```

The launcher is generally simpler because it handles migrations/profile creation, ports, environment inheritance, and coordinated shutdown.

## 5. Runtime sequence: transaction to investigation

### 5.1 Profiles and population

`live.profiles` reads IBM transaction data to derive amount distributions, payment-channel mix, account-degree patterns, and activity rates. Optional SAML-D data can supply hourly/weekday rhythm and more examples; PaySim can influence mobile-money mix. Where optional rhythm data is absent, the project uses its built-in hourly/weekday curve. Profile output is stored at `models/live_profiles.json` and consumed by traffic generation.

At startup, `live.bank` bootstraps customers, accounts, devices, relationships, and related operational entities in `live.*`. If local OpenSanctions or ICIJ data is present, real names are used as counterparties/shell-company references, while source attribution is held in `labels.real_entities` so detector inputs do not expose which names came from those sources. The population and rates are configurable; defaults are 150,000 customers and 200,000 accounts.

### 5.2 Bank clock and normal traffic

The bank process ticks once per real second. Its bank clock advances according to the compression value (default `10×`; adjustable from `1×` to `60×`). `live.traffic` samples a burst count from the profile-based expected rate and emits transactions and login events. A configured TPS ceiling bounds each tick. Transaction amounts, channels, countries, counterparties, and timing are sampled from the synthetic bank population and profile.

The control row in `live.bank_control` contains `running`, suspicious-scheme level, compression, bank time, and status. When stopped or below the disk-space threshold, the bank pauses and bank time stops advancing. The maintenance thread creates upcoming daily partitions and archives expired transaction/login partitions according to retention settings.

### 5.3 Scheme planning and answer-key writes

At configured intervals, a background planner asks Ollama for a multi-step laundering plan using a controlled pool of account IDs and example patterns from IBM/SAML-D. Plans are validated for account membership, amount/channel rules, step count, and the allowed time horizon. If the model is missing or produces an invalid plan, a deterministic pattern template is used. Planning is off the bank's transaction-write hot path.

The scheduler persists scheme metadata and future steps under `labels.*`. When a step becomes due, it is emitted as a regular transaction and its label/step-emitted marker is committed in the same batch transaction. This is how planted behavior enters the same observable transaction stream as ordinary traffic without exposing a scheme marker in `live.transactions`.

Levels are `off`, `low`, `normal`, `high`, and `crime_wave`. They control planner frequency and the share of accounts eligible for schemes; schemes are bounded to a maximum bank-time horizon. These controls change the experiment's injected suspicious activity, not the detector's access to ground truth.

### 5.4 External feed ingestion

Banks or replay tools can send `POST /api/ingest/transactions` with JSON `{ "transactions": [...] }` and the `X-Ingest-Key` header. The route is disabled with `503` until `AML_INGEST_KEY` is set; a missing or incorrect key gets `401`. The request can contain at most 5,000 rows. Validation checks fields, timestamps against bank time/retention, currencies, and the row contract; one invalid row rejects the batch with `422`. Accepted rows are inserted into the same `live.transactions` table and then follow the ordinary worker path. Idempotent conflicts are counted as duplicates. No answer-key labels are created for this feed.

`python scripts/replay_csv.py ...` replays supported CSV data through this API. Old-dated IBM records need `--shift-to-now` to fit the live retention window; the script shifts the time range while preserving spacing.

### 5.5 PostgreSQL write and cursor contract

`live.writer.write_batch` uses PostgreSQL COPY into temporary staging tables and writes a batch in one transaction. Transactions, logins, labels, and emitted-step flags commit or roll back together. Writers serialize transaction inserts with a PostgreSQL advisory lock: since `ingest_seq` is allocated as rows are inserted, this keeps visible sequence order aligned with commit order so the worker cursor cannot skip a row.

`live.transactions` and `live.login_events` are partitioned by day. Transaction rows include a monotonically allocated `ingest_seq` and a source (`generator` or `ingest_api`). A bounded retention process archives old partitions to Parquet (or compressed CSV when needed), detaches them without holding live readers behind the detach operation, and drops the detached partition.

### 5.6 Worker scoring cycle

The worker acquires a session-level advisory lock for the life of the process; a second worker connected to the same database exits. On startup it loads the live transaction model, decision weights, anomaly reference, optional Neo4j graph, and offline name index.

The worker normally waits the configured interval (3 seconds by default) between cycles; when it has a backlog it immediately takes the next bounded batch. Each cycle reads new transactions in `ingest_seq` order. It finds the sender and receiver accounts touched by those rows, loads their recent transactions and login activity from the rolling 72-bank-hour window, and gathers relevant account/company/beneficiary records. The transaction model scores newly arrived transactions using that window as behavioral history. Window-based detectors recompute evidence for touched accounts; the worker also carries forward prior transaction findings for transactions still in the window so account-level fusion sees recent evidence.

The live detector set is:

1. **ML transaction** — an XGBoost model scores each new account-to-account transfer using behavioral features such as amount relative to typical activity, sender/receiver activity, repeats, pass-through behavior, dormancy, devices, and cross-border movement. It deliberately omits generator-only hints such as channel/type/IP/time and beneficiary/company references.
2. **Scenario/typology** — observable transfer patterns identify structuring, mule activity, layering, circular transfers, funnel accounts, shell-company links, dormant-account reactivation, cross-border chains, and rapid fan-out patterns. This agent derives patterns from transactions/account status rather than planted labels.
3. **Anomaly** — a rolling population reference scores burst and account-behavior features with Isolation Forest and One-Class SVM. An autoencoder diagnostic is calculated for analysis but is not part of the shipped ensemble. The detector reference avoids needing a full cold-start refit on every process restart.
4. **Behavior** — combines transfer activity with login events to identify account behavior changes such as device/country diversity, failed logins, or bursts.
5. **Similarity** — highlights repeated sender/receiver/amount route fingerprints.
6. **Graph** — optional Neo4j hotspot metrics for touched accounts and their neighbors. Without Neo4j, the graph signal is empty and the rest of the cycle continues.
7. **OSINT** — fuzzy name matching on relevant company and beneficiary records against locally indexed OpenSanctions/ICIJ names. If the files are absent, name matching is disabled with a warning.
8. **Decision** — maps findings back to accounts and fuses the strongest per-agent signals with learned logistic weights. Live weights include ML, scenario, anomaly, behavior, similarity, corroboration, and an optional sanctions-match OSINT signal. It produces probability, score, level, contributing agents, typologies, and signal contributions.

Scores are upserted as the latest result for an entity/agent pair. A `HIGH` decision upserts one active alert per account; repeat highs update the active alert. Closing an alert leaves its history intact, and a later high can open a new alert. The worker updates `live.worker_state` only after writing results, so failures retry without advancing the cursor. `lag_seq` and `lag_seconds` expose how far behind it is.

### 5.7 Case reconstruction and grounded narrative

An investigator thread polls the alert table for the oldest open alert without a saved investigation. It reconstructs a recent transfer neighborhood, matches a typology case where possible (or uses the alerted account's recent trail), assigns structural roles, and traces scheme funds proportionally from origin accounts through each transfer. The result includes amount entered, amount still at risk outside its origin, current holders, account roles, companies/devices, and a time-ordered trail.

The narrative provider defaults to local Ollama (`qwen2.5:14b`). Anthropic is an optional provider configured with `AML_LLM_PROVIDER=anthropic` and credentials. The model receives only the reconstructed case and must return a fixed JSON shape. The verifier checks cited IDs and evidence against the case, and checks stated amounts against known case amounts. An unavailable model, malformed output, or invented/uncited identifiers falls back to a deterministic template. Failed investigations remain queued and retry with backoff. Analysts can also request a narrative and download a Markdown STR draft through API endpoints.

Generated narratives assist review; the UI presents evidence and recommended next steps for an analyst rather than automatically taking action on a bank account.

## 6. PostgreSQL data model and answer-key boundary

| Schema/table group | What it stores | Main consumers |
|---|---|---|
| `live.customers`, `accounts`, `devices`, `companies`, `beneficiaries`, `account_payees` | Bank population and entity relationships | Bank, API, agents |
| `live.transactions`, `login_events` | Observable payments and authentication activity; daily partitions | Bank/feed, worker, API |
| `live.agent_scores` | Latest persisted result per entity and agent, with evidence JSON | Worker, API, dashboard |
| `live.alerts` | Account-level high-risk alert queue and status | Worker, investigator, API/UI |
| `live.cases` | Analyst-owned case status, priority, assignee, disposition, notes | API/UI |
| `live.investigations` | Generated narrative JSON and investigation state | Investigator, API/UI |
| `live.worker_state`, `bank_control` | Cursor/lag and bank run controls/status | Worker, bank, API/UI |
| `labels.schemes`, `scheme_steps` | Planned scheme and step schedule/emission history | Bank scheduler, gated API, scorecard |
| `labels.transaction_labels`, `account_labels` | Ground truth for planted transactions/accounts and sanctions exposure | Scorecard and gated detail APIs |
| `labels.real_entities` | Provenance for real-world seeded entities | Data seeding/evaluation paths |

This separation is enforced by application query paths: `live.worker` and detector modules query observable `live.*` data; they do not use `labels.*`. The scorecard needs labels to calculate precision/recall, and `/api/live/schemes`, `/api/scenarios`, and their details are hidden unless `reveal=true`. Scorecard access does not require the reveal flag. This is an evaluation boundary in the application, not a substitute for database network/role security in a deployment.

## 7. Backend and API responsibilities

FastAPI is the single read/write boundary used by the dashboard. `backend/app.py` registers report and analytics routes and delegates SQL to small service modules. `backend/live_api.py` owns live controls, alerts, ingestion, scorecard/realism, scheme reveal, and server-sent events. The API uses a 15-second per-statement timeout by default and windowed analytics use bank time, not the host clock.

Common read routes accept `window=1h|24h|7d|all` (default `24h`). Population summaries describe the whole population; ID-keyed case routes use the alert's investigation window. Important route families:

- `/api/live/*`: controls, stream, alerts, scorecard, realism, schemes.
- `/api/overview/*`, `/api/population/*`, `/api/customers`: population summaries and customer data.
- `/api/transactions/*`: summaries, activity, types/channels, filters, paginated/searchable transaction list.
- `/api/behavior/*`, `/api/drift/*`: activity analytics and daily drift profiles.
- `/api/networks/*`: account neighborhoods, network metrics, suspicious structures.
- `/api/agents/*`: latest findings, worker run metadata, evidence lookup.
- `/api/investigation-cases/*`: reconstructed trail, narrative generation/read, downloadable STR draft.
- `/api/cases`: analyst case creation and updates.
- `/api/scenarios/*`: answer-key scenario inspection; requires `reveal=true`.
- `POST /api/ingest/transactions`: keyed external transaction ingestion.

`/api/live/stream` emits `tick` events (bank time, TPS, volume, recent transfers, worker lag, bank/planner status) and new `alert` events. The frontend uses `EventSource`, closes it on component unmount, and reconnects after a short delay if the connection drops. Ordinary analytics remain JSON request/response APIs.

The API's default CORS allowlist covers local Vite dev/preview origins and can be overridden with `AML_CORS_ORIGINS`. There is no user login/session authorization in this project; the ingest key only protects external ingestion. Bind to localhost for local use and put suitable authentication, TLS, request-size controls, and network restrictions in front of any exposed deployment.

## 8. Frontend: user-facing workflow

`frontend/src/main.jsx` mounts React. `App.jsx` owns the active page, time window, hidden-answer-key toggle, bank status, global search, and cross-page focus. `api.js` centralizes `/api` JSON calls, JSON mutation headers, error handling, and SSE reconnection. Vite proxies `/api` to the configured backend port during development.

The dashboard contains 11 views:

1. **Live Bank** — start/pause, compression and suspicious level controls, real-time feed/alerts, answer-key scorecard, realism.
2. **Overview** — high-level population and transaction indicators.
3. **Population** — customer segments, income/age/geography and account mix.
4. **Transaction Intelligence** — searchable/filterable transfer list and activity/type/channel views.
5. **Behavior Analytics** — hourly rhythm, devices, beneficiary growth, and customer-group comparison.
6. **Concept Drift** — compare bank-day amount/channel/cross-border/device-sharing patterns.
7. **Scenarios** — inspect planted scenarios only after enabling reveal.
8. **Network Intelligence** — account neighborhood, links, network metrics, suspicious structures.
9. **Agent Intelligence** — latest agent results sorted by recency or score, filters, and evidence.
10. **Money Trail** — reconstructed cases, role/transaction timeline, verified narrative, STR draft.
11. **Case Management** — assign alerts, set status/priority/disposition, and record analyst notes.

Global search routes alert IDs (`ALT_<12 hex>`) to their money trail, analyst case IDs (`CASE_<12 hex>`) to case management, and other search text to transaction search. Cross-links preserve the target ID so a user can move between findings, trails, and analyst cases. The reveal toggle resets off on page load and only controls display/API requests for answer-key detail.

## 9. Models, training, and evaluation

Live inference uses these shipped artifacts:

| Artifact | Consumer | Role |
|---|---|---|
| `models/live_profiles.json` | Bank traffic and realism report | Empirical traffic distributions and cadence |
| `models/live_transaction_model.json` | Live worker transaction agent | Trained per-transfer risk model |
| `models/live_decision_weights.json` | Live worker decision agent | Logistic weights, thresholds, and signal names for account-level fusion |
| `models/live_anomaly_reference.json` | Rolling anomaly detector | Population reference for anomaly scores across restarts |

The legacy batch artifacts (`models/transaction_model.json`, `models/decision_weights.json`) belong to batch train/evaluate workflows. Do not replace live weights with batch weights without retraining and validating against live-shaped cycles.

`python -m live.warmup` produces live-shaped transaction, decision, and anomaly artifacts by running headless bank traffic and replaying worker-sized cycles. It refuses to run unless its database name ends in `_warmup`; use a disposable database. For example:

```bash
AML_WARMUP_POSTGRES_URI=postgresql+psycopg://user:pass@localhost:5432/aml_warmup \
  python -m live.warmup --fresh
```

Batch training/evaluation uses finite simulator outputs and labels only for fitting/scoring; live inference never reads answer-key labels. See [ML Transaction Agent](ML_TRANSACTION_AGENT.md), [Anomaly Agent](ANOMALY_AGENT.md), [Decision Agent](DECISION_AGENT.md), [LLM Investigator](LLM_INVESTIGATOR.md), and [PROOF.md](../PROOF.md) for methodology, limitations, and experiment results. Keep live operational performance distinct from held-out batch results.

## 10. Configuration and optional integrations

Primary live settings are in [`config/live.yaml`](../config/live.yaml). The environment variable `AML_POSTGRES_URI` overrides its database URI. Other commonly used environment variables:

| Variable | Purpose |
|---|---|
| `AML_POSTGRES_URI` | Live PostgreSQL connection string |
| `AML_INGEST_KEY` | Enables and authenticates external transaction ingestion |
| `AML_NEO4J_URI`, `AML_NEO4J_USER`, `AML_NEO4J_PASSWORD`, `AML_NEO4J_DATABASE` | Optional live graph connection |
| `AML_OLLAMA_URL`, `AML_OLLAMA_MODEL`, `AML_OLLAMA_NUM_CTX` | Local planner/narrative model endpoint and model settings |
| `AML_LLM_PROVIDER` | Narrative provider: `ollama` (default) or `anthropic` |
| `ANTHROPIC_API_KEY` | Credentials when the optional Anthropic narrative provider is selected |
| `AML_CORS_ORIGINS` | Comma-separated API browser origins |
| `API_PORT`, `UI_PORT` | Launcher ports; defaults `8000` and `5173` |
| `PYTHON` | Python executable used by `start_live.sh`; defaults to `.venv/bin/python` |

Neo4j stores an optional derived graph of aggregated account-to-account payment links. PostgreSQL remains the system of record. A failed graph query returns no hotspots rather than preventing ordinary scoring. Ollama is also optional: the planner uses scheme templates and the investigator uses a verified template narrative when its provider is unavailable.

## 11. Operations and troubleshooting

- **Bank shows no activity:** Start it from Live Bank. Confirm `live.bank_control.running`, PostgreSQL availability, and that `models/live_profiles.json` exists.
- **Worker scores nothing:** Check new rows in `live.transactions`, `live.worker_state.last_seq`, and worker logs. Keep exactly one worker per database; it holds an advisory lock.
- **Worker backlog grows:** Inspect `lag_seq`, `lag_seconds`, per-agent timings in worker logs, database load, Neo4j latency, and configured `max_tps`/worker interval.
- **Ingest returns 503:** Set `AML_INGEST_KEY`; check PostgreSQL and free disk. A low-disk guard pauses both the bank and ingestion.
- **Ingest returns 401:** Send the configured `X-Ingest-Key` value. The key is compared in constant time and is not logged.
- **Ingest returns 422:** Check transaction field names, supported currency, timestamp range against bank time/retention, and row error details.
- **No scheme names appear:** Add local watchlist files under `data/opensanctions/` and `data/icij/`; missing inputs intentionally disable fuzzy name matching.
- **Planner/narrative uses a template:** Check Ollama availability/model download and `AML_OLLAMA_URL`; templates are the designed fallback.
- **Scorecard is empty:** It only evaluates labelled synthetic scheme/sanctions-exposure data. External ingested rows have no labels and are omitted from answer-key calculations.
- **Old data disappeared from live tables:** Check retention settings and `data/archive/`; expired daily partitions are archived and then removed from the active tables.

Soak checks can be run against a separate database ending in `_soak`, for example `AML_POSTGRES_URI=.../aml_soak python -m live.soak --seconds 300 --tps 1000`. Do not point warm-up, soak, or database integration tests at a production database.

## 12. Tests and safe verification

The repository uses pytest. The default suite does not require a database; PostgreSQL-specific tests skip unless a scratch URI is explicitly configured. Database integration tests expect a disposable database whose name ends with `_test`.

```bash
pytest
AML_TEST_POSTGRES_URI=postgresql+psycopg://user:pass@localhost:5432/aml_live_test pytest
```

Useful focused areas include `tests/live/` for live config, bank, worker, ingestion, graph and database behavior; `tests/test_agents.py` and the individual agent tests for scoring; `tests/test_investigation.py` and `tests/test_llm_investigator.py` for reconstruction/narratives; and `tests/test_dashboard_api.py` / `tests/live/test_live_api.py` for HTTP contracts. Frontend scripts are in `frontend/package.json` (`npm run build`, `npm run lint`).

## 13. Suggested reading order for a new contributor

1. [README](../README.md) for quick start and data requirements.
2. [Architecture diagram](architecture.svg) and this guide's runtime sequence.
3. [Live config](../config/live.yaml) and [configuration loader](../live/config.py).
4. [Bank process](../live/bank.py), [traffic generator](../live/traffic.py), and [atomic writer](../live/writer.py).
5. [Database schema/migrations](../live/db.py) and [worker cycle](../live/worker.py).
6. [Scoring agents](../backend/agents/scoring.py), [decision fusion](../backend/agents/decision.py), and [typology logic](../backend/agents/typologies.py).
7. [Money-trail reconstruction](../backend/agents/investigation.py) and [narrative verification](../backend/agents/llm_investigator.py).
8. [API contract](../backend/API_CONTRACT.md), [services](../backend/services/), and frontend `App.jsx`/page components.
9. Read [batch simulator](../aml_simulator/) only when working on finite simulations or historical evaluation.

## 14. Glossary

- **Bank time:** Synthetic clock stored in `live.bank_control`; advances faster than wall-clock time when compression is greater than one.
- **Touched account:** Sender or receiver of a newly ingested transaction, whose recent neighborhood is re-evaluated in the worker cycle.
- **Ingest sequence (`ingest_seq`):** Monotonic cursor used by the worker to find newly committed transaction rows.
- **Scheme:** A planted multi-step synthetic laundering scenario with ground-truth metadata under `labels.*`.
- **Signal/evidence:** Output from a detector. Decision fusion combines these into an account probability and risk tier.
- **Alert:** Persisted account-level record created/updated when a decision reaches `HIGH`.
- **Investigation case:** Reconstructed money trail behind one or more related alerts; distinct from an analyst-managed case row in `live.cases`.
- **Answer key:** Ground-truth labels used by scorecards and reveal-gated scenario inspection, excluded from the worker's scoring inputs.
