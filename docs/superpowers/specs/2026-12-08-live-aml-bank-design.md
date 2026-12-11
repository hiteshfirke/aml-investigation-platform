# Live AML Bank — Design

Date: 2026-12-08 (original design)
Status: implemented; retained as a historical design record. The current system is live mode with legacy batch tools retained for offline evaluation; this file is not the operational contract. See the root README, `backend/API_CONTRACT.md`, and `docs/SYNOPSIS_STATUS.md` for the as-built behavior.

## 1. Intent

At the time of this design, the project was a batch simulator: the user clicked **Generate**, a seeded
script built 30 days of synthetic bank data in one go, then the agents ran over
the finished set. Those were the original motivations for this change:

- It does not look or behave like a real system. A real AML platform watches a
  bank's transaction stream continuously.
- The data comes from a script with random numbers, not from real-world
  behaviour.

The owner wants the project to become **real-life implementable**:

- A bank produces transactions **continuously, in random bursts** (one second
  may bring 10 transactions, the next 1,000).
- The data is **produced by AI and grounded in real datasets** (IBM AML
  HI-Small, SAML-D, PaySim, OpenSanctions, ICIJ Offshore Leaks), not by a
  random-number script.
- The **agents check the data live** and raise alerts as it arrives.
- For demonstrations there is a **control to make the AI produce more or less
  suspicious activity**.
- The **Generate button and the batch-simulation mode are removed entirely.**
- **The database must not break** under continuous load.

Success: a demo where the bank runs live, the presenter turns up the
suspicious rate, the LLM plans a laundering scheme, the scheme flows into the
stream, and the agents catch it on screen — with live accuracy scores computed
against the hidden answer key, and a realism score showing the data matches
the real datasets.

## 2. Goals, non-goals, anti-goals

Goals
- Continuous bursty transaction stream (about 10–1,000 tx per real second) that
  emerges from a realistic population, not from hyperactive customers.
- Normal behaviour learned from IBM HI-Small (+ SAML-D, PaySim when present).
- Suspicious behaviour planned by the local LLM (Ollama `qwen2.5:14b`),
  grounded in real laundering patterns from the datasets.
- Real sanctioned names (OpenSanctions) and real offshore entities (ICIJ)
  appear as some counterparties.
- Agents process the stream incrementally; alerts reach the UI within seconds.
- Database survives sustained maximum load: no loss, no duplicates, bounded
  disk.
- The generator is replaceable by a real bank feed without changing agents,
  storage, API or UI.

Non-goals
- Production hardening for an actual bank (auth/SSO, multi-tenant, HA
  clustering, regulatory filing integration).
- Kafka or any new message broker.
- Real-time (sub-second) alerting; a few seconds of latency is fine.
- Keeping the batch simulator working.

Anti-goals (failure even if it technically runs)
- The LLM writes individual transactions (too slow, unrealistic numbers).
- Datasets glued together row-for-row into one incoherent "bank".
- Agents can see the answer key (ground-truth leak — this project already fixed
  one; it must not return).
- Demo stalls or crashes because the DB fills, slows, or locks.
- Data that "looks random": uniform amounts, no daily rhythm, random
  receivers.

## 3. Constraints

- Runs on one laptop (macOS): Postgres.app on localhost:5432 (db `aml_sim`),
  Neo4j as a brew service, Ollama `qwen2.5:14b` (several seconds per answer).
- Stack stays: Python, FastAPI backend, React 19 + Vite + Tailwind frontend.
- Datasets live under `data/` (gitignored, never committed):
  - `data/ibm_aml/HI-Small_Trans.csv`, `HI-Small_accounts.csv`,
    `HI-Small_Patterns.txt` (present)
  - `data/opensanctions/targets.simple.csv` (present, 75,936 targets)
  - `data/icij/full-oldb/*.csv` (present, 814k entities + officers,
    intermediaries, relationships)
  - `data/saml_d/`, `data/paysim/` (the owner downloads from Kaggle; the system
    must work without them and use them when present)
- Licences: IBM CDLA-Sharing-1.0, OpenSanctions CC BY-NC (non-commercial —
  fine for an academic project), ICIJ ODbL. Attribution goes in the README.
- Secrets: Neo4j password stays in gitignored `.env`; no keys in code or chat.
- Currency shown is INR; source amounts (mostly USD) are converted and rescaled
  to Indian-looking amounts while keeping the distribution's shape.

## 4. Approaches considered

**A. Everything inside the FastAPI process.** Background task generates,
writes, runs agents, pushes to the browser. Simplest; but one crash kills all,
and bank and AML system are the same program — the opposite of reality.

**B. Kafka between generator and agents.** What large banks run; but heavy
infrastructure on a laptop, more demo failure points, overkill at
1,000 tx/s.

**C. Separate processes meeting in Postgres (chosen).** The generator ("the
bank") is its own process writing to Postgres; an AML worker process reads new
rows every few seconds and writes alerts; FastAPI pushes the feed and alerts to
the browser. No new infrastructure, each part restarts independently, and a
real bank replaces only the generator. Cost: one more process to start and a
few seconds of alert latency.

The owner chose **C**.

## 5. Architecture

```
 BANK (generator)  --batch/sec-->  POSTGRES (live schema) + NEO4J  <--poll--  AML WORKER
   normal model                     transactions, accounts, ...                agents
   LLM criminal                     alerts, agent_scores                       decision
   control (slider)                 labels.* (answer key, hidden)              LLM investigator
        ^                                      |
        | control row                          v
        +-------------  FastAPI  --SSE-->  React dashboard
```

Three long-running processes plus the existing API:

1. `bank` — the generator (`python -m live.bank`).
2. `worker` — the AML worker (`python -m live.worker`).
3. `api` — existing FastAPI app, extended.

One start script (`scripts/start_live.sh` or a launch config) starts all three.

### 5.1 Data model (Postgres schema `live`)

New schema `live`; existing `public` tables are left untouched (a later cleanup
may drop them once the owner agrees).

- `live.customers`, `live.accounts`, `live.devices`, `live.companies`,
  `live.beneficiaries` — the bank's population, created once at bank start-up
  (see 5.2) and grown slowly (new customers/accounts appear over time).
- `live.transactions` — **range-partitioned by day on `event_time`**
  (simulated bank time). Columns follow the existing transaction schema
  (`aml_simulator/schema.py`) so agents keep working, plus `ingest_seq BIGINT`
  (monotonic, from a sequence) and `source` (`generator` / `ingest_api`).
  Primary key `(transaction_id, event_time)`; indexes on `event_time`,
  `sender_account`, `receiver_account`, `ingest_seq`.
- `live.login_events` — same partitioning, needed by the Behavior agent.
- `live.agent_scores` — per-entity score per agent per worker cycle (latest
  kept per entity+agent; history optional).
- `live.alerts` — one row when an account crosses into High risk: account,
  risk level, contributing agents and scores, first seen, status
  (open/under investigation/closed), linked case.
- `live.worker_state` — single row: last processed `ingest_seq`, last cycle
  time, lag.
- `live.bank_control` — single row: running/paused, suspicious-rate level,
  time-compression factor. Written by the API, read by the bank each second.
- `live.schemes` — each LLM-planned scheme: id, typology, plan JSON, plan text,
  status (planned/running/done), accounts involved. **Answer-key data**: lives
  in the `labels` schema (`labels.schemes`, `labels.transaction_labels`), never
  read by agents.

### 5.2 The bank (generator)

**Population bootstrapping.** At first start the bank builds a customer base
(default ~150,000 customers, ~200,000 accounts — a mid-size cooperative bank,
**chosen by the owner** so that realistic per-customer activity (2–5 tx/day)
adds up to the target traffic) whose attributes come from the
source data: account counts per bank and degree distribution from
`HI-Small_accounts.csv`/`HI-Small_Trans.csv`; Indian names, cities, age and
income from the existing generators (Faker `en_IN`), which stay. Each customer
gets a persistent **behaviour profile** (see below). Population is stored once
and reused across restarts.

**Normal behaviour model (learned, not random).** Fitted offline once from the
datasets by `python -m live.fit_profiles`, saved to `models/live_profiles.*`:

- amount distributions per payment format (log-space mixture / empirical
  quantiles), converted to INR and rescaled;
- hour-of-day × day-of-week activity curve;
- payment-format mix;
- counterparty structure: each account gets a stable set of regular payees
  (rent, utilities, family, merchants) sized from the IBM out-degree
  distribution, plus occasional new payees;
- recurring events: salary in, rent/EMI out, bills on fixed days;
- from SAML-D (if present): normal typology mix, cross-border share,
  high-risk-country list; from PaySim (if present): cash-in / cash-out /
  transfer mix for mobile-money style accounts.

Each customer's profile samples from these fitted distributions, so customers
differ from each other but stay consistent over time.

**Arrival process.** Simulated time advances `compression` × real time
(default **10×**: 1 real minute = 10 bank minutes). Traffic is the sum of
customer behaviour: each real second the bank computes the expected count from
the learned activity curve × active population (~70 tx/s average, higher at
peak hours), multiplies by a random heavy-tailed burst factor, adds calendar
spikes (salary days, month-end), clips to the ceiling (default 1,000/s), and
emits that many transactions from customers whose profiles say they are active
now. Per-account activity stays realistic, so the realism score can pass.

**LLM criminal (scheme planner).** On a timer whose rate comes from the
suspicious-rate control, the bank asks Ollama for one scheme:

- Prompt includes: a few real laundering patterns sampled from
  `HI-Small_Patterns.txt` (and SAML-D suspicious typologies if present) as
  examples; a pool of controlled accounts (dedicated criminal/mule accounts
  plus some compromised normal ones); optionally a shell company drawn from
  ICIJ with its officer/intermediary chain; constraints (amount bands, time
  horizon). Schemes are **fast** — completed within a few bank hours (fast
  pass-through mule rings, rapid layering), so at 10× they play out within a
  demo. Horizon is configurable.
- The LLM returns structured JSON (typology, steps: from, to, amount, delay,
  channel) — validated against a schema; invalid plans are retried once, then
  replaced with a template from the dataset patterns.
- The engine schedules the steps into the stream at their bank times.
- The LLM runs off the hot path (separate thread/task); the stream never waits
  for it.

**Suspicious-rate control.** Five levels (Off, Low, Normal, High, Crime wave)
map to scheme-planning intervals and to the share of controlled accounts. Off
means only normal traffic.

**Real-world entities.** A small configurable share of counterparties
(beneficiaries, companies) are real names: OpenSanctions targets (preferring
India-linked ones) and ICIJ offshore entities. Most appear in normal-looking
traffic (and some in schemes) so the OSINT agent's hits are meaningful.

**Writes.** One batch per real second: transactions + logins + any answer-key
rows in **one Postgres transaction**, using `COPY` (psycopg `copy`). Neo4j is
updated in the same cycle with `UNWIND` batches into aggregated
`(:Account)-[:PAID {count, total, last_time}]->(:Account)` relationships
(one edge per account pair, not per transaction).

**Back-pressure.** If a batch write takes longer than one second, the bank
skips ahead rather than queueing in memory (bounded queue); it logs the drop
count. If free disk falls below a threshold (default 5 GB), the bank pauses and
reports it to the UI.

### 5.3 Ingest API (real-bank entry point)

`POST /api/ingest/transactions` accepts a batch of transactions in the same
schema, validates each row (types, required fields, amount > 0, known currency,
timestamps not far in the future), deduplicates on `transaction_id`, and writes
through the same writer as the bank. This is the documented way to connect a
real feed. CSV replay of a file (e.g. IBM rows) through this endpoint is
provided as a script for demonstrations.

### 5.4 The AML worker

Loop every N real seconds (default 3):

1. Read rows with `ingest_seq > last_seq` (bounded batch size); if behind,
   process in chunks until caught up. Commit `last_seq` only after the cycle's
   results are written (at-least-once processing; result writes are
   idempotent).
2. Per-transaction agents (ML Transaction) score only the new rows.
3. Window agents (Scenario, Graph, Anomaly, Behavior, Similarity) run on a
   sliding window of recent bank time (default 72 bank hours) for the accounts
   touched in this cycle only.
4. OSINT checks new counterparties against OpenSanctions/ICIJ (indexed name
   lookup built at start-up).
5. Decision agent fuses latest scores per account into a risk level.
6. Accounts newly at High get an `alerts` row; existing alerts are updated.
7. The LLM Investigator runs asynchronously on new alerts only (queue,
   one at a time), producing the narrative and STR draft as today.

Agents keep their current functions where possible; the change is feeding them
windows instead of a whole simulation. Agents must read only `live.*`, never
`labels.*`.

**Models.** The ML Transaction model and Decision weights were trained on the
old simulator's data. They are retrained on live-generated data plus the
answer key by a script (`python -m live.retrain`) after a warm-up run, and the
retrained files replace `models/transaction_model.json` and
`models/decision_weights.json`.

### 5.5 API and live push

- Remove `POST /api/simulations/generate` and the batch run endpoint.
- Existing read endpoints switch from `sim_id` to a **time window**
  (`?window=1h|24h|7d|all`, bank time). URL shapes may change; the frontend is
  updated in the same change.
- `GET /api/live/stream` — Server-Sent Events: per-second summary (tx count,
  volume), a sample of recent transactions, new alerts, worker lag, bank
  status.
- `GET/PUT /api/live/control` — start/pause, suspicious level, compression.
- `GET /api/live/scorecard` — live confusion matrix per agent against
  `labels.*` (computed server-side; the only place labels are read besides
  evaluation scripts).
- `GET /api/live/realism` — realism report (5.7).
- `GET /api/live/schemes/{id}` — the LLM's plan, shown beside the alert that
  caught it (labels-side; display only after an alert exists or in the
  presenter view).
- State-changing routes keep the existing JSON-required guard.

### 5.6 Frontend

- Remove the Generate button and simulation picker.
- New **Live** page (default landing): status bar (running/paused, bank time,
  tx/sec, worker lag), control panel (start/pause, suspicious-level selector,
  speed), scrolling transaction feed, alert stream, live scorecard, realism
  score, and a scheme panel pairing each LLM plan with its alert.
- Existing pages (Overview, Population, Transactions, Behavior/Drift, Agents,
  Cases, Money Trail, Investigation) get a time-window selector instead of a
  simulation selector and read windowed endpoints.
- Header search and notifications read from live data; notifications fire on
  new alerts.

### 5.7 Realism check

`GET /api/live/realism` compares the last window of live data with the source
datasets on: amount distribution (KS statistic per payment format), hour-of-day
profile, payment-format mix, out-degree distribution, and suspicious share.
Returns per-metric scores and an overall 0–100 match score shown on the Live
page.

### 5.8 Database safety

| Risk | Guard |
|---|---|
| Insert overload | one `COPY` batch per second per table |
| Partial writes on crash | each batch is a single DB transaction (data + labels together) |
| Duplicates on restart | unique `transaction_id`; ingest dedupes; worker writes idempotent |
| Disk growth | daily partitions; partitions older than retention (default 14 bank days ≈ 1.4 real days at 10×;
expected volume ~6M rows per real day) dropped, optionally exported to Parquet under `data/archive/` first; disk-space pause |
| Slow pages | indexes on time and account; every query bounded by window |
| Neo4j growth | aggregated account-pair edges only |
| Worker falls behind | `ingest_seq` cursor; chunked catch-up; lag shown in UI |
| Old data | `public` schema untouched; new tables only in `live` and `labels` |
| Schema changes | created by an idempotent migration script (`python -m live.migrate`) |

A soak test runs the bank at maximum rate for a set period and asserts: row
counts in Postgres equal rows emitted, no duplicate IDs, worker catches up,
disk within bound, API latency within bound.

## 6. Decisions made by Claude (owner may override)

- Simulated time compression, default 10× (owner chose the big-bank option;
  speed adjustable from the Live page).
- Retention default 14 bank days, archive to Parquet before dropping.
- Worker cycle 3 s; window 72 bank hours.
- Five suspicious levels rather than a free slider.
- Elliptic dataset dropped (bitcoin graph, does not fit a bank).
- Population ~150k customers / ~200k accounts (owner's choice, option A);
  configurable. Dashboards must aggregate server-side, never ship raw
  population to the browser.
- SSE (not WebSockets) for live push — one-way, simpler, works through FastAPI.
- `live` schema instead of reusing `public`.

### 6.1 Settled after builder review (Claude's calls)

- **Worker load target.** Lag must stay bounded at the sustained *mean* rate;
  after a spike the worker may fall behind and must catch up within a few
  cycles. Agents that recompute whole windows are made incremental (per-account
  running state) only where profiling shows they break this target.
- **Scorecard unit.** Account level, matching the existing confusion matrices.
  An account is positive if it sent or received any scheme transaction while
  the scheme ran (compromised accounts included), **or** transacted with an
  OpenSanctions target (sanctions exposure is a real reportable hit). ICIJ
  offshore entities alone are not positive — offshore is not illegal. Rows from
  `/api/ingest` carry no labels and are excluded from scoring.
  `labels.account_labels` (account, reason, scheme id, from/to bank time) is
  added alongside `labels.transaction_labels`.
- **Models before retraining.** The repo ships live-trained models: a scripted
  warm-up (`python -m live.warmup`) runs the bank headless at maximum speed for
  several bank days across all suspicious levels, then retrains. Its output
  files are committed like today's `models/*.json`, so the first demo already
  uses live-trained models.
- **Cases.** Investigation cases are grouped from live alerts automatically
  (as today's investigation cases are grouped from results); analyst cases are
  created from an alert by the analyst (as today). Case tables move to the
  `live` schema; old `public` cases are not shown.
- **Scheme visibility.** The Live page has a "Show answer key" toggle, off by
  default, that reveals LLM plans next to alerts. No auth exists, so this is a
  presentation toggle, not a security boundary.

## 7. Left to the builder

- Exact fitting method for amount distributions and burst factor.
- Prompt wording and JSON schema details for the LLM planner.
- Module layout under a new `live/` package and how existing generators are
  reused.
- How each existing agent is adapted to windowed input.
- UI layout details of the Live page within the existing design language.
- Which old code (batch simulator, `public` readers, dashboard.py) is deleted
  vs left dormant, as long as nothing user-visible depends on it.
