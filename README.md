# AML Simulation Engine — V1

A configurable synthetic banking environment for research and evaluation of an
AI-based Anti-Money Laundering (AML) detection platform.

## V1 scope

Generates:
- customers
- accounts
- companies
- merchants
- devices
- synthetic IP intelligence
- beneficiaries
- account-device relationships
- account-beneficiary relationships
- normal transactions
- criminal scenarios: money mule, structuring, layering, circular transfers,
  dormant-account activation, funnel account, shell-company network, cross-border chain
- login events
- scenario metadata
- combined scenario sequence support via configuration
- concept drift and difficulty control for suspicious behavior
- automated simulation validation and reporting
- strict dataset schema validation for generated CSV outputs
- ground truth

The simulator deliberately keeps ground truth separate from observable banking data:
`transactions.csv` carries no scenario reference, and the label datasets
(`criminal_scenarios`, `scenario_entities`, `ground_truth`) are exported to the
PostgreSQL `labels` schema, which the AML agents never read.

## System architecture

```text
Synthetic Banking System (SBS)
  ↓
Synthetic Banking Engine
  ├─ Population Generator
  ├─ Behavior Engine
  ├─ Transaction Engine
  ├─ Scenario Engine
  └─ Login Engine
  ↓
Validation and Labeling
  ↓
Data Storage Layer
  ├─ PostgreSQL
  └─ Neo4j
  ↓
AML Intelligence Layer
  ├─ Transaction Agent
  ├─ Behavior Agent
  ├─ Graph Agent
  ├─ Similarity Agent
  ├─ OSINT Agent (simulated company and beneficiary intelligence)
  ├─ Scenario Agent (laundering typologies from observable transfer patterns)
  └─ Decision Agent / LLM Investigator
  ↓
AML Investigation Dashboard
```

## Product roadmap

1. Phase 1: Synthetic Banking Engine
   - Customers, accounts, companies, merchants, devices, IPs, beneficiaries, and relationships.
   - Behavioral transaction logic, login events, and criminal scenario generation.
   - Concept drift and difficulty-driven behavior changes across the simulated timeline.
2. Phase 2: PostgreSQL
   - Canonical data persistence for operational analytics and reporting.
3. Phase 3: Neo4j
   - Network modeling for ownership, transfers, device usage, and beneficiary relationships.
4. Phase 4: AML Intelligence Layer
   - Graph, similarity, transaction, behavior, and OSINT agents with a decision layer.
5. Phase 5: AML Investigation Dashboard
   - Risk scoring, alert triage, case workflows, and investigation reports.

The Scenario Agent (`backend/agents/typologies.py`) detects structuring, money-mule
rings, circular transfers, layering, funnel accounts, shell-company pass-through,
dormant-account reactivation and cross-border routes using only transfers and
account status. It never reads the label datasets. Score it against a
simulation's hidden ground truth with:

```bash
python -m aml_simulator.evaluation outputs/SIM_<id>
```

On held-out seeds (default config, all difficulty levels) it scored precision
~0.80-0.85, scenario recall ~0.91-0.95 and typology accuracy ~0.82-0.86.

### ML Transaction Agent

An XGBoost model scores every account-to-account transfer from behaviour
features available at that moment (no look-ahead, no generator artifacts) and
explains each alert. On 5 unseen simulations: precision 0.92, recall 0.91,
F1 0.91, PR-AUC 0.97, against F1 0.23 for the previous rule-based agent.
The trained model ships in `models/`; the agent runner uses it automatically
and falls back to the rules if it is missing. Method, ablations and
limitations: [docs/ML_TRANSACTION_AGENT.md](docs/ML_TRANSACTION_AGENT.md).

```bash
python -m backend.agents.transaction_model train outputs/SIM_<a> outputs/SIM_<b> ...
python -m backend.agents.transaction_model evaluate outputs/SIM_<held-out> ...
```

### Anomaly Detection Agent

Unsupervised: Isolation Forest, One-Class SVM and an autoencoder score each
account's peak behaviour against the rest of the population, with no labels.
The top 5% of accounts are flagged with the features that deviate most. On
unseen simulations: precision 0.46 at that budget (base rate 0.15), PR-AUC 0.29.
It mainly serves as a label-free safety net and corroborating signal; details
and limitations in [docs/ANOMALY_AGENT.md](docs/ANOMALY_AGENT.md).

```bash
python -m backend.agents.anomaly evaluate outputs/SIM_<id> ...
```

### Decision Agent

Fuses every agent's evidence into one decision per account: a learned weighted
score, a High / Medium / Low level and a recommended action, with each signal's
contribution. Weights are learned on simulations the ML agent never saw and
stored as plain JSON in `models/decision_weights.json`. On unseen simulations:
PR-AUC 0.98 (previous combiner 0.42); High is 93% precise and catches 94% of
fraud accounts. Details:
[docs/DECISION_AGENT.md](docs/DECISION_AGENT.md).

```bash
python -m backend.agents.decision train outputs/SIM_<a> ...     # not the ML agent's training runs
python -m backend.agents.decision evaluate outputs/SIM_<held-out> ...
```

### Investigation cases

`backend/agents/investigation.py` turns each detected pattern into a case: the
ordered money trail, the role of every account (origin, intermediary,
collector, distributor, exit), where the scheme's money ended up (proportional
attribution along the trail), the amount still at risk, referenced companies,
and devices shared by case accounts. Cases are ordered by amount at risk.

```bash
python -m aml_simulator.evaluation --cases outputs/SIM_<id> [outputs/SIM_<id> ...]
```

Held-out results (5 seeds, mean ± std): trail completeness 0.93 ± 0.01,
purity 0.89 ± 0.03, role accuracy 0.91 ± 0.03, final-holder recall
0.91 ± 0.02, amount-at-risk error 0.18 ± 0.11, shell company identified 1.00.
Linking outside accounts through shared devices was evaluated and dropped: it
scored below the random base rate (0.09 vs 0.15).

### LLM Investigator

On the Money Trail page, "Generate narrative" asks an LLM to write the case
summary, chronological narrative, key findings with cited evidence, recommended
action and open questions, using only that case's data. By default it is a free
local model (`qwen2.5:14b` through [Ollama](https://ollama.com): run
`ollama pull qwen2.5:14b` once), so case data never leaves the machine; set
`AML_LLM_PROVIDER=anthropic` to use Claude instead. Every id the model mentions
is checked against the case (an invented id rejects the output) and every
amount is matched against the data. Verified narratives become the STR draft's
grounds of suspicion; if no model is available a template write-up is used.
Details: [docs/LLM_INVESTIGATOR.md](docs/LLM_INVESTIGATOR.md).

The OSINT Agent uses observable synthetic company and beneficiary risk profiles.
It does not query live sanctions lists, news, or external identity providers.
OSINT findings are persisted in `agent_results` and their source records are
available from the investigation evidence endpoint.

## Quick start

```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# Linux/macOS:
# source .venv/bin/activate

pip install -r requirements.txt   # simulator, backend, database drivers, tests
python -m aml_simulator.main
python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
cd frontend && npm ci && npm run dev  # dashboard on http://localhost:5173
pytest                                # never touches your databases
# optional round trip through a real, throwaway PostgreSQL database (export, agents, cases):
AML_TEST_POSTGRES_URI=postgresql://user:pass@localhost:5432/aml_test pytest tests/test_postgres_live.py
```

Agents, findings and cases need PostgreSQL running when the simulation is generated: a simulation
generated while the database was unreachable is kept on disk but cannot be analysed by the agents.

Outputs are written to `outputs/<simulation_id>/`.
- A static dashboard is also generated at `dashboard.html` within the simulation output folder.

PostgreSQL bootstrapping uses the canonical contract in `database/postgres_schema.sql`.
Apply it with a database client before enabling the storage exporter, or invoke the
schema builder from the exporter layer once a PostgreSQL connection string is available.

Neo4j export is configured for `neo4j://127.0.0.1:7687` and database `neo4j`.
Set the password as an environment variable before generating a simulation or
starting the backend, because the Graph Agent uses the same credentials when
loading network hotspots and investigation evidence:

Instead of exporting it in every shell, the password can be kept in a `.env` file in the
project root (gitignored; the backend and `python -m aml_simulator.main` read it, and a
variable already set in the shell wins):

```bash
# macOS: brew install neo4j, then set the password once before the first start
neo4j-admin dbms set-initial-password "<your Neo4j password>"
brew services start neo4j
echo 'AML_NEO4J_PASSWORD=<your Neo4j password>' > .env
```

```powershell
$env:AML_NEO4J_PASSWORD = "<your Neo4j password>"
& ".\.venv-1\Scripts\python.exe" -m aml_simulator.main
& ".\.venv-1\Scripts\python.exe" -m uvicorn backend.app:app --host 127.0.0.1 --port 8000 --reload
```

Exported nodes and relationships are tagged with `simulation_id`. The Graph Agent
uses that property to restrict network hotspots to the selected simulation.

PostgreSQL and Neo4j are optional. Every simulation is written to CSV first;
if a database export then fails, the simulation is still complete and the
dashboard's "Generate Transactions" reports the export failure as a warning.
All dashboard pages, the transaction explorer and the Money Trail page work from
the CSV output. Only Agent Intelligence and Case Management need PostgreSQL.

Configuration through environment variables:

| Variable | Purpose |
|---|---|
| `AML_POSTGRES_URI` | PostgreSQL URL (overrides `storage.postgres.uri`) |
| `AML_NEO4J_URI`, `AML_NEO4J_USER`, `AML_NEO4J_PASSWORD` | Neo4j connection; the password is never stored in config files |
| `AML_CORS_ORIGINS` | Comma-separated origins allowed to call the API (default: the Vite dev and preview servers) |

## Live mode

Live mode runs a synthetic Indian bank that never stops: about 150,000 customers and
200,000 accounts, normal traffic learned from real datasets, and laundering schemes
planted by a criminal planner. The AML worker scores the stream as it arrives and the
dashboard shows the last 72 bank hours. Bank time runs 10x faster than real time by
default (1 real minute = 10 bank minutes, adjustable from 1x to 60x on the Live Bank page).
Amounts are in INR.

### Run it

Needs PostgreSQL on `localhost:5432`, the IBM dataset in `data/ibm_aml/` (see Datasets),
and Node for the dashboard. Neo4j and Ollama are optional; the script warns if they are missing.

```bash
./scripts/start_live.sh                          # API on :8000, dashboard on http://localhost:5173
API_PORT=8100 UI_PORT=5200 ./scripts/start_live.sh   # other ports
```

The dashboard's dev proxy sends `/api` to `API_PORT` (default 8000), so an `API_PORT` left
set in your shell also retargets a plain `npm run dev`.

The script migrates the `live` and `labels` schemas (`python -m live.db`), builds
`models/live_profiles.json` from the datasets if it is missing (`python -m live.profiles`),
then starts the bank (`python -m live.bank`), the worker (`python -m live.worker`), the API
and the dashboard. Ctrl-C stops all four. The first start bootstraps the population, which
takes about a minute. The bank starts stopped: press Start on the Live Bank page.

The database is `AML_POSTGRES_URI` (default `postgres_uri` in `config/live.yaml`, database
`aml_live`); every process the script starts gets the same value. Other settings
(population, compression, burst ceiling, retention, levels) live in `config/live.yaml`.

- **One worker per database.** The worker keeps a single cursor in `live.worker_state`;
  running two against the same database scores rows twice. Start exactly one.
- **Suspicious levels.** The Live Bank page sets how often the planner starts a scheme:
  `off` (none), `low`, `normal`, `high` and `crime_wave`. Schemes finish within 4 bank hours.
  The planner asks the local model (`qwen2.5:14b` through Ollama, `AML_OLLAMA_URL`) and
  falls back to templates of real laundering patterns when it is not running.
- **Answer key.** The planted schemes are ground truth, kept in the `labels` schema, which
  the agents never read. They stay hidden until you turn on "Show answer key" on the Live
  Bank page; the scorecard then compares alerts against them.
- **Hourly rhythm.** Until SAML-D is downloaded, traffic follows a built-in hour-of-day and
  weekday curve. After downloading it, delete `models/live_profiles.json` (or run
  `python -m live.profiles`) to learn the rhythm from SAML-D.
- Expired partitions (older than 14 bank days) are archived to `data/archive/` as Parquet
  and dropped; the bank pauses when free disk falls below 5 GB.

`python -m live.warmup` retrains the live models (`models/live_transaction_model.json`,
`live_decision_weights.json`, `live_anomaly_reference.json`) on headless bank data. It only
runs in a database whose name ends in `_warmup`.

### Connecting a real bank

Transactions can be pushed into the same pipeline through `POST /api/ingest/transactions`
(JSON `{"transactions": [...]}`, up to 5,000 rows per call, columns as in
`live.transactions`). Ingest is disabled until you set `AML_INGEST_KEY` in the API's
environment: without it the endpoint answers 503. Clients send the key in the
`X-Ingest-Key` header; a missing or wrong key gets 401. Choose the key yourself and keep it
in your environment or `.env`; the start script never creates or prints it.

To replay a CSV file (IBM format, or the `live.transactions` columns):

```bash
export AML_INGEST_KEY=...   # the same value the API was started with
python scripts/replay_csv.py path/to/transactions.csv --rate 500 --url http://127.0.0.1:8000
```

Ingested rows are scored like the bank's own; they have no labels, so they never count in
the scorecard.

### Soak test

```bash
AML_POSTGRES_URI=postgresql+psycopg://user:pass@localhost:5432/aml_soak python -m live.soak --seconds 300 --tps 1000
```

Runs the bank at a forced 1,000 transactions per second with the worker and API alongside,
then checks that every row was stored once, the worker catches up within 60 s, disk use
stays within bound, and the stream and summary endpoints stay fast. It prints a JSON
receipt and refuses any database whose name does not end in `_soak`.

### Datasets

Put these under `data/` (gitignored). Only IBM is required; the rest are optional and
everything works without them. Download them yourself: nothing here fetches them for you.

| Dataset | Folder | Used for | Licence |
|---|---|---|---|
| IBM Transactions for Anti Money Laundering (HI-Small), IBM Research, via Kaggle; Altman et al., "Realistic Synthetic Financial Transactions for Anti-Money Laundering Models", 2023 | `data/ibm_aml/` (`HI-Small_Trans.csv`, `HI-Small_Patterns.txt`) | amount, channel and degree profiles; laundering patterns for the planner | CDLA-Sharing-1.0 |
| SAML-D synthetic AML transactions, via Kaggle (kaggle.com/datasets/berkanoztas/synthetic-transaction-monitoring-dataset-aml); Oztas et al., "Enhancing Anti-Money Laundering: Development of a Synthetic Transaction Monitoring Dataset", 2023 | `data/saml_d/*.csv` | hourly and weekday rhythm, cross-border share, extra patterns | CC BY-NC-SA 4.0 (non-commercial, share-alike) |
| PaySim mobile money simulation, via Kaggle (kaggle.com/datasets/ealaxi/paysim1); Lopez-Rojas, Elmir, Axelsson, "PaySim: A financial mobile money simulator for fraud detection", 2016 | `data/paysim/*.csv` | mobile-money type mix | see its Kaggle page (kaggle.com/datasets/ealaxi/paysim1) |
| OpenSanctions targets (`targets.simple.csv`), OpenSanctions.org | `data/opensanctions/` | real sanctioned names as beneficiaries; OSINT name matching | CC BY-NC 4.0 (non-commercial) |
| ICIJ Offshore Leaks database, International Consortium of Investigative Journalists | `data/icij/full-oldb/` | real offshore entity names as shell companies; OSINT name matching | database ODbL 1.0, contents DbCL 1.0 |

SAML-D and PaySim come from Kaggle: sign in, accept the dataset terms on its page, download
the archive and unzip the CSV files into the folder above. Kaggle requires an account, so
this is a manual step. Data derived from these datasets keeps their terms: OpenSanctions
data is for non-commercial use only; SAML-D is non-commercial and share-alike, so a
commercial deployment must not ship profiles derived from it (`models/live_profiles.json`
built with SAML-D present); ICIJ and IBM data must be attributed and shared under the same
licence.

## Important

Transactions, customers, accounts, devices and IPs are synthetic, and so are the batch
simulator's companies and OSINT records. Live mode is different: when the OpenSanctions and
ICIJ Offshore Leaks files are present, it plants real entity names from them into its
synthetic beneficiaries, shell companies and laundering schemes. That use is purely
synthetic: the bank's transactions and schemes are invented and make no claim about the
real entities. As ICIJ notes, there are legitimate uses for offshore companies and trusts,
and appearing in the Offshore Leaks database does not mean a person or entity broke the law
or acted improperly. Never present the live bank's output as findings about real people or
entities.
