# AML-X System Architecture

**AML-X** is a real-time synthetic banking, multi-agent anti-money laundering (AML) detection, and grounded LLM investigation platform backed by partitioned PostgreSQL tables and an interactive 11-view React dashboard.

> Verified and rendered using **[tt-a1i/archify](https://github.com/tt-a1i/archify)** (`finalize architecture --quality showcase` at commit [`7ccd502`](commit/7ccd5029ab51508fb5cdd85c92cd5bb74ef86500): `validate`, `deliver`, `check`, and `browser-check` all **pass**, `21` repository source citations verified, `0` route crossovers). Exports: vector [`docs/architecture.svg`](docs/architecture.svg) and high-resolution [`docs/architecture.png`](docs/architecture.png).

![AML-X System Architecture (Archify Showcase)](docs/architecture.png)

---

## Interactive Source Architecture (Mermaid)

```mermaid
flowchart TB
    subgraph L1["Layer 1 · Reference Profiles, Bank Simulation & Real-Time Ingestion"]
        REF["Reference Datasets & Watchlists<br/>IBM HI-Small · SAML-D · PaySim<br/>OpenSanctions · ICIJ Offshore Leaks<br/>(live/profiles.py · live/entities.py)"]
        BANK["Live Synthetic Bank Engine<br/>150k customers · 200k accounts<br/>1x–60x clock compression<br/>(live/bank.py · live/traffic.py · live/clock.py)"]
        CRIM["Criminal Scenario Planner<br/>Local Ollama qwen2.5:14b or Templates<br/>8 typologies · off..crime_wave<br/>(live/criminal.py)"]
        ING["Real-Time Ingest Guard<br/>POST /api/ingest/transactions<br/>X-Ingest-Key · max 5,000 rows<br/>(live/ingest.py · backend/live_api.py)"]
        REF --> BANK
        CRIM --> BANK
    end

    subgraph L2["Layer 2 · Partitioned Storage & Strict Label Isolation Firewall"]
        PG["PostgreSQL 18 (live.* · Observable Only)<br/>Partitioned transactions & login_events<br/>14-day retention + Parquet archive<br/>customers · accounts · agent_scores · alerts · cases · investigations"]
        NEO["Neo4j Property Graph (Optional)<br/>Incremental MERGE mirror (:7687)<br/>(live/graph.py)"]
        LBL["ISOLATED ANSWER KEY (labels.*)<br/>schemes · scheme_steps · scheme_accounts<br/>NEVER READ BY WORKER OR AGENTS"]
    end

    subgraph L3["Layer 3 · Streaming Multi-Agent Worker (live/worker.py · 3s cycle · 72h window)"]
        A1["Transaction Agent<br/>XGBoost (14 leak-free features)<br/>PR-AUC 0.97"]
        A2["Scenario Agent<br/>8 temporal/graph detectors<br/>typologies.py"]
        A3["Anomaly Agent<br/>IF + OCSVM + AE<br/>Unsupervised top 5%"]
        A4["OSINT Agent<br/>OpenSanctions & ICIJ<br/>offline watchlist match"]
        A5["Behavior Agent<br/>Device/country/login<br/>thresholds"]
        A6["Similarity Agent<br/>Repeated route<br/>fingerprints"]
        A7["Graph Agent (Opt.)<br/>Neo4j degree &<br/>shared-device hotspots"]
        DEC["Decision Agent & Evidence Fusion<br/>7-signal Logistic Regression (PR-AUC 0.979)<br/>HIGH bounded by <= 0.5% normal-account FP budget<br/>(backend/agents/decision.py)"]
        INV["Money Trail & Grounded LLM Investigator<br/>Origin -> Exit role & holding attribution<br/>Ollama qwen2.5:14b / Claude + ID/INR Verifier<br/>(investigation.py · llm_investigator.py)"]
        A1 & A2 & A3 & A4 & A5 & A6 & A7 --> DEC --> INV
    end

    subgraph L4["Layer 4 · FastAPI Backend (:8000) & Interactive React Dashboard (:5173)"]
        API["FastAPI + SSE Server<br/>Rolling windows (1h|24h|7d|all)<br/>/api/live/stream · /api/agents/results?sort=score<br/>/api/cases CRUD · STR draft (.md)<br/>(backend/app.py · backend/live_api.py)"]
        UI["11-View React 19 + Vite UI<br/>Live Bank · Overview · Population · Tx Intelligence<br/>Behavior Analytics · Concept Drift · Scenarios<br/>Network Intelligence · Agent Intelligence<br/>Money Trail · Case Management"]
        API --> UI
    end

    BANK -- "live.writer batches" --> PG
    ING -- "validated tx batches" --> PG
    CRIM -. "ground-truth schemes" .-> LBL
    PG --> L3
    NEO -. "optional hotspots" .-> A7
    INV -- "write alerts, investigations" --> PG
    PG --> API
    LBL -. "Scorecard & ?reveal=true ONLY" .-> API
```

---

## Layer-by-Layer Architecture

### Layer 1: Data Generation, Watchlists & Real-Time Ingestion
- **Empirical Calibration ([`live/profiles.py`](live/profiles.py)):** Extracts transaction amount, channel mix, hourly/weekday cadence, and account degree distributions from IBM AML `HI-Small` (and optional `SAML-D` / `PaySim`) into [`models/live_profiles.json`](models/live_profiles.json).
- **Watchlist Seeders ([`live/entities.py`](live/entities.py)):** Indexes names from `OpenSanctions` and `ICIJ Offshore Leaks` under `data/` so synthetic shell companies and beneficiaries embed realistic watchlist targets completely offline.
- **Continuous Bank & Clock ([`live/bank.py`](live/bank.py), [`live/traffic.py`](live/traffic.py), [`live/clock.py`](live/clock.py)):** Maintains `150,000` customers and `200,000` accounts generating bursty INR streams across 7 channels (`CHEQUE`, `CARD`, `NEFT`, `CASH`, `INTERNAL`, `RTGS`, `CRYPTO`) under user-controlled `1×–60×` bank-time compression.
- **Criminal Scenario Planner ([`live/criminal.py`](live/criminal.py)):** Plans multi-stage laundering schemes (≤ 4 bank hours duration) at 5 intensities (`off`, `low`, `normal`, `high`, `crime_wave`) using local Ollama (`qwen2.5:14b`) or pattern templates derived from real AML topologies.
- **External Bank Ingest ([`live/ingest.py`](live/ingest.py), [`scripts/replay_csv.py`](scripts/replay_csv.py)):** Exposes `POST /api/ingest/transactions` protected by `X-Ingest-Key` (`AML_INGEST_KEY`), enforcing a 5,000-row cap, retention-bounded timestamps, automatic daily partition creation, and a disk-space circuit breaker (`503` below `min_free_disk_gb`).

### Layer 2: Partitioned PostgreSQL Storage & Ground-Truth Firewall
- **Observable Schema (`live.*` in [`live/db.py`](live/db.py)):** Stores operational entities and daily partitioned `live.transactions` / `live.login_events` ordered monotonically by `ingest_seq` via advisory-locked batch writes ([`live/writer.py`](live/writer.py)).
- **Zero-Downtime Retention & Archival:** Partitions older than `14` bank days are streamed to compressed Parquet in `data/archive/`, detached via `DETACH PARTITION ... CONCURRENTLY` (never blocking live readers), and dropped.
- **Strict Label Isolation (`labels.*`):** Ground truth (`labels.schemes`, `labels.scheme_steps`, `labels.scheme_accounts`) resides in a separate PostgreSQL schema. Neither `live/worker.py` nor any scoring module queries `labels.*`; only [`/api/live/scorecard`](live/scorecard.py), `/api/live/schemes?reveal=true`, and `/api/scenarios?reveal=true` access it (returning `403` unless explicitly revealed).

### Layer 3: Streaming Multi-Agent Worker & Grounded LLM Investigator
Every `3 s` cycle, [`live/worker.py`](live/worker.py) advances a persistent `live.worker_state` cursor over new `ingest_seq` rows and evaluates a **72-bank-hour rolling window** using 8 specialized agents ([`backend/agents/scoring.py`](backend/agents/scoring.py)):

1. **ML Transaction Agent ([`backend/agents/transaction_model.py`](backend/agents/transaction_model.py)):** 300-tree XGBoost classifier over **14 leak-free behavioural features** (`models/live_transaction_model.json`), excluding simulator artifacts (`beneficiary present`, `company ref`, `IP`, `tx channel/clock`).
2. **Scenario Agent ([`backend/agents/typologies.py`](backend/agents/typologies.py)):** Graph & temporal detectors for 8 typologies (`structuring`, `money_mule`, `layering`, `circular_transfer`, `funnel_account`, `shell_company`, `dormant_reactivation`, `cross_border_chain`).
3. **Anomaly Agent ([`backend/agents/anomaly.py`](backend/agents/anomaly.py)):** Unsupervised Isolation Forest (300 trees) + One-Class SVM (`RBF`, `nu=0.05`) + MLP Autoencoder scoring peak-burst z-scores against [`models/live_anomaly_reference.json`](models/live_anomaly_reference.json) at a 5% review budget.
4. **OSINT Agent:** Offline fuzzy watchlist matching against indexed OpenSanctions/ICIJ names.
5. **Behavior Agent:** Monitors distinct devices, multi-country hops, failed logins, and high-frequency bursts.
6. **Similarity Agent:** Detects repeated sender–receiver–amount route fingerprints.
7. **Graph Agent (Optional):** Queries Neo4j ([`live/graph.py`](live/graph.py)) for connected hub/shared-device hotspots when Neo4j is running.
8. **Decision Agent ([`backend/agents/decision.py`](backend/agents/decision.py)):** Logistic fusion across all 7 signals (`models/live_decision_weights.json`) producing continuous scores (`0–100`), calibrated `Low`/`Medium`/`High` tiers (where `HIGH` is bounded by precision target and a **≤ 0.5% normal-account false-positive budget**), per-signal log-odds contributions, and alerts in `live.alerts`.

On a dedicated investigator thread inside [`live/worker.py`](live/worker.py) (and on-demand via API):
- **Money Trail Builder ([`backend/agents/investigation.py`](backend/agents/investigation.py)):** Reconstructs multi-account scheme paths, assigns structural roles (`Origin`, `Distributor`, `Intermediary`, `Collector`, `Exit`), attributes proportional final holdings and amount at risk, and merges overlapping alerted scheme accounts into unified cases.
- **Grounded LLM Investigator ([`backend/agents/llm_investigator.py`](backend/agents/llm_investigator.py)):** Prompts local **Ollama (`qwen2.5:14b`)** (or opt-in Anthropic Claude) with structured JSON schema output (`temperature = 0`, 16k context). A deterministic post-check rejects any narrative citing nonexistent entity/transaction IDs or uncited findings, flags mismatched INR amounts, falls back safely to a verified template when offline, and feeds verified grounds into downloadable Markdown STR drafts.

### Layer 4: FastAPI Serving Layer & Interactive Investigation Dashboard
- **FastAPI API ([`backend/app.py`](backend/app.py), [`backend/live_api.py`](backend/live_api.py)):** All analytical routes share a SQL rolling window (`1h|24h|7d|all`) backed by PostgreSQL indexes and `15s` statement timeouts; [`/api/live/stream`](backend/live_api.py) pushes sub-second SSE telemetry ticks and alerts; [`/api/agents/results`](backend/app.py) supports `sort=recent|score` ranking.
- **React 19 + Vite UI ([`frontend/src/App.jsx`](frontend/src/App.jsx)):** Eleven interactive operational and investigative views (`Live Bank`, `Overview`, `Population`, `Transaction Intelligence`, `Behavior Analytics`, `Concept Drift`, `Scenarios`, `Network Intelligence`, `Agent Intelligence`, `Money Trail`, `Case Management`) with bidirectional cross-page context navigation (`openFocus`).

---

## Archify Code Analysis Recheck (`tt-a1i/archify`)

Static dependency and architectural health scan run across the working tree using `archify code-analysis prepare`:

| Scope | Parser | Analyzed Files | Parse Errors | Errors | Warnings | Key Findings |
|---|---|---:|---:|---:|---:|---|
| **Python Backend & Live Engine** | `pyright-parser@1.1.414` | `81` (+ `34` test files excluded) | `0` | **`0`** | `16` | Zero cycles or errors in `live/` and `backend/`; legacy batch package cycle `aml_simulator ↔ aml_simulator/exporters` (`aml_simulator/simulator.py:170`); `live/ingest.py:7` and `backend/live_api.py:24` import `DATASET_SCHEMA` from `aml_simulator.schema`, coupling live ingestion to the batch package; complexity hotspots in `build_neo4j_export_plan` (CC `68`), `TransactionGenerator.generate` (CC `46`), `build_features` (CC `35`), `bootstrap_population` (CC `27`), `account_features` (CC `26`). |
| **Frontend React Dashboard** | `typescript@5.9.3` | `39` | `0` | **`1`** | `6` | Package-level dependency cycle `frontend/src → frontend/src/components → frontend/src` ([`frontend/src/App.jsx:13`](frontend/src/App.jsx#L13)) caused by [`frontend/src/components/NotificationsMenu.jsx:2`](frontend/src/components/NotificationsMenu.jsx#L2) importing `../api` (`frontend/src/api.js` at `src/` root; zero runtime file cycle—relocating `api.js` to `src/lib/api.js` breaks the package cycle); page component complexity signals in `MoneyTrailPage` (CC `48`), `AgentIntelligencePage` (CC `45`), `DriftPage` (CC `44`), `ScenariosPage` (CC `35`), `NetworkPage` (CC `29`), and `CaseManagementPage` (CC `25`). |

**Diagram Gate Receipt (`archify finalize architecture --quality showcase`):**
- `validate`: **pass** · `deliver`: **pass** · `check`: **pass** · `browser-check`: **pass**
- `diagnostics`: **0** · `resolvedCrossovers`: **0** · `repositoryReferences`: **21/21 verified** at `7ccd5029ab51508fb5cdd85c92cd5bb74ef86500`

---

## Verification & Empirical Results

Full live confusion matrices (`154,917` active accounts, Decision Precision `98.6%`), held-out multi-seed benchmarks (`XGBoost F1 0.91`, `Decision Fusion PR-AUC 0.979`), traffic realism scores (`87.4 / 100`), FraudGraph head-to-head comparisons, and Playwright UI captures are documented in **[PROOF.md](PROOF.md)**.
