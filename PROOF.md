# AML-X: Verification Proof, Experimental Metrics, Confusion Matrices & Comparison

This document compiles empirical verification evidence for **AML-X** across live PostgreSQL streaming execution, automated test suites, agent confusion matrices, held-out multi-seed model benchmarks, baseline/peer-system comparisons, and full-page Playwright UI captures suitable for research-paper figures.

---

## 1. System Execution & Software Quality Proof

| Verification Layer | Command / Source | Result Observed |
|---|---|---|
| Backend & Agent Test Suite | `pytest -q` (against scratch `aml_live_test` PostgreSQL) | **267 passed**, 2 skipped, 1 deselected (110.14 s) |
| Investigation & Dashboard API Subset | `pytest tests/test_investigation_api.py tests/test_dashboard_api.py -q` | **37 passed** (3.53 s) |
| Frontend Static Lint | `node ./node_modules/.bin/oxlint` | **0 errors** across 39 source files (`29 ms`) |
| Frontend Production Build | `node ./node_modules/.bin/vite build` | **Built cleanly** in `172 ms` (`301.43 kB` bundle) |
| Live Streaming Runtime | `./scripts/start_live.sh` (`uvicorn :8000`, `vite :5173`, `live.bank`, `live.worker`) | Continuous `10x` bank-time simulation, `84,748` scored rows in `live.agent_scores` |
| Causal Control & DB Persistence | Playwright + direct DB/API checks | `Pause`/`Start`, `1x–60x` speed, `Crime wave` scheme injection (`labels.schemes`), `Window`, `POST /api/cases`, `PATCH /api/cases/{id}` verified end-to-end |

---

## 2. Live Bank Scale & Traffic Realism Proof

Snapshot measured on the running live PostgreSQL instance (`window=24h`, bank time `2026-12-12T03:45`):

### 2.1 Population, Network & Activity Totals (`/api/overview/summary`, `/api/networks/metrics`)

| Metric | Observed Value |
|---|---|
| Customers / Accounts / Devices | `150,000` / `200,000` / `150,000` (`1.33` accounts/customer) |
| Window Transactions / Distinct IPs | `337,455` / `99,503` |
| Valid Transaction & Login Timestamps | `100.0%` / `100.0%` |
| Transfer Graph Nodes / Links | `155,001` active accounts / `171,382` transfer links |
| Connected Components / Largest Component | `5,680` / `139,678` accounts (`2.21` avg counterparties, density `0.00001`) |
| Planted & Alerted Activity | `74` investigation cases (`0.11%` window tx from alerted accounts) |

### 2.2 Traffic Realism Benchmark (`/api/live/realism`)

Compares the live bank's generated distributions against the reference datasets (IBM AML HI-Small / empirical target curve):

| Realism Dimension | Statistical Distance | Score (/ 100) |
|---|---|---|
| **Overall Realism Score** | — | **87.4 / 100** |
| Transfer Amounts (`amounts`) | KS = `0.0065` | **99.4** |
| Channel Mix (`channel_mix`) | TV = `0.0009` | **99.9** |
| Transactions / Account / Day | Distance = `0.0483` (`2.855` vs target `3.0`) | **95.2** |
| Sender Out-Degree (`out_degree`) | KS = `0.1099` | **89.0** |
| Hourly Rhythm (`hourly`) | TV = `0.4648` (`rhythm_source=default` fallback without SAML-D) | **53.5** |

---

## 3. Live Multi-Agent Confusion Matrices & Scorecard

Measured live from `GET /api/live/scorecard?window=24h` against hidden ground truth (`labels` schema) over **154,917 active accounts** (**268 positives**, **154,649 negatives**; `84,748` findings in `live.agent_scores`):

| Agent | TP | FP | FN | TN | Accuracy | Specificity | FPR | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **Decision Agent (Fusion)** | **73** | **1** | **195** | **154,648** | **99.87%** | **99.999%** | **0.0006%** | **0.986** | **0.272** | **0.427** |
| **OSINT Agent** | 75 | 10 | 193 | 154,639 | 99.87% | 99.994% | 0.0065% | 0.882 | 0.280 | 0.425 |
| **Transaction Agent (XGBoost)** | 76 | 2,692 | 192 | 151,957 | 98.14% | 98.259% | 1.7407% | 0.027 | 0.284 | 0.050 |
| **Similarity Agent** | 24 | 3,587 | 244 | 151,062 | 97.53% | 97.681% | 2.3194% | 0.007 | 0.090 | 0.012 |
| **Scenario Agent (Typologies)** | 173 | 38,958 | 95 | 115,691 | 74.79% | 74.809% | 25.1912% | 0.004 | 0.646 | 0.009 |
| **Anomaly Agent (IF + OCSVM)** | 43 | 11,064 | 225 | 143,585 | 92.71% | 92.846% | 7.1543% | 0.004 | 0.160 | 0.008 |
| **Behavior Agent** | 0 | 1 | 268 | 154,648 | 99.83% | 99.999% | 0.0006% | 0.000 | 0.000 | 0.000 |
| **Graph Agent (Neo4j offline)** | 0 | 0 | 268 | 154,649 | 99.83% | 100.000% | 0.0000% | 0.000 | 0.000 | 0.000 |

**Decision Agent Breakdown by Label Reason (`decision_recall_by_reason`):**
- `sanctions_exposure`: **73 / 75** positives caught (**97.3% recall**)
- `scheme_account`: **0 / 193** reached `HIGH` in this early rolling slice (`25` planted schemes), while Scenario (`0.646` recall) and Transaction XGBoost (`0.284` recall) surface sub-threshold signals to investigators.
- **Why live Decision FP is only `1` (`98.6%` precision):** `models/live_decision_weights.json` (`backend/agents/decision.py`, commit `17e1a78`) caps the `HIGH` alert threshold by a strict **≤ 0.5% normal-account false-positive budget**, suppressing noisy single-agent triggers (Notice Scenario alone produces `38,958` FP vs Decision's `1` FP).
- **Operational notes:** Neo4j is optional and was not started, giving Graph Agent `0` alerts (`Network Intelligence` queries PostgreSQL directly); live traffic assigns 1 device per customer (`DEV_i`), giving Behavior Agent low alert volume unless multi-country/multi-device failures occur.

---

## 4. Controlled Held-Out Model & Investigation Benchmarks

Measured on 5 untouched held-out simulations (seeds `101, 202, 303, 404, 505`; ~191 fraud accounts / simulation; documented in [ML_TRANSACTION_AGENT.md](docs/ML_TRANSACTION_AGENT.md), [DECISION_AGENT.md](docs/DECISION_AGENT.md), [ANOMALY_AGENT.md](docs/ANOMALY_AGENT.md), [LLM_INVESTIGATOR.md](docs/LLM_INVESTIGATOR.md), and [README.md](README.md)). All generator-artifact columns (`beneficiary present`, `company reference present`, `tx type/channel`, `IP`, `exact clock minute`) are strictly excluded to prevent data leakage.

### 4.1 ML Transaction Agent & Feature Ablation

| Model / Baseline | Precision | Recall | F1 | PR-AUC |
|---|---:|---:|---:|---:|
| **ML Transaction Agent (XGBoost, 14 leak-free features)** | `0.92 ± 0.02` | `0.91 ± 0.02` | **`0.91 ± 0.01`** | **`0.97`** |
| Random Forest (same 14 features) | `0.90 ± 0.01` | `0.93 ± 0.02` | `0.91 ± 0.01` | `0.97` |
| Typology rules (Scenario Agent) | `0.85 ± 0.03` | `0.97 ± 0.01` | `0.91 ± 0.02` | — |
| Previous rule-based Transaction Agent | `0.17 ± 0.02` | `0.36 ± 0.07` | `0.23 ± 0.01` | — |

**Per-Typology Recall & Feature Ablation (PR-AUC):**

| Typology | XGBoost Recall | Typology Rules Recall | Previous Rules | Feature Set Tested | PR-AUC |
|---|---:|---:|---:|---|---:|
| Shell company | 99% | 100% | 77% | **All 14 leak-free features** | **0.977** |
| Circular transfer | 95% | 100% | 74% | Without `cross_border` | 0.873 |
| Layering | 95% | 92% | 86% | Behaviour & graph features only (no amount) | 0.715 |
| Money mule | 91% | 100% | 22% | Amount only | 0.324 |
| Funnel account | 83% | 96% | 24% | Excluded artifact columns only (not shipped) | 0.910 |
| Dormant reactivation | **100%** | 74% | 98% | | |
| Cross-border chain | 53% | **88%** | 97% | | |

### 4.2 Decision Agent Fusion & Leave-One-Out Ablation

Trained on 5 separate fusion simulations never seen by the ML Transaction Agent; evaluated on the 5 held-out simulations (`models/decision_weights.json`):

| Method | PR-AUC | Held-Out Precision (`HIGH`) | Held-Out Recall (`HIGH+MED`) |
|---|---:|---:|---:|
| **Decision Agent (Learned Logistic Fusion)** | **`0.979`** | **`0.933`** (`194` accts/sim) | **`0.939`** |
| Strongest single agent signal | `0.949` | — | — |
| Count of agreeing agents | `0.821` | — | — |
| Previous heuristic combiner (`max + 15/agent`) | `0.420` | — | — |

**Signal Ablation (`PR-AUC` when removed):** None removed `0.979`, remove ML Transaction `0.976`, remove Scenario `0.976`, remove Anomaly/Behavior/Similarity `0.979`, remove Corroborating count `0.980`.

### 4.3 Unsupervised Anomaly Ensemble (`backend/agents/anomaly.py`)

Evaluated without labels at a 5% analyst review budget (population base rate `~15%`):

| Detector | PR-AUC | Precision @ 5% | Recall @ 5% |
|---|---:|---:|---:|
| **Ensemble (Isolation Forest + One-Class SVM)** | **`0.289`** | `0.459` | `0.156` |
| Isolation Forest (300 trees, peak features) | `0.284` | **`0.489`** | **`0.167`** |
| One-Class SVM (`RBF`, `nu=0.05`) | `0.282` | `0.434` | `0.148` |
| Autoencoder (MLP `11-8-3-8-11`) | `0.245` | `0.317` | `0.108` |

### 4.4 Money Trail Case Reconstruction & LLM Investigator Verification

- **Fund Trail Reconstruction (`5` held-out seeds, mean ± std, `backend/agents/investigation.py`):**
  - Trail completeness: **`0.93 ± 0.01`**
  - Account purity: **`0.89 ± 0.03`**
  - Account role accuracy (Origin / Distributor / Intermediary / Collector / Exit): **`0.91 ± 0.03`**
  - Final-holder recall: **`0.91 ± 0.02`**
  - Amount-at-risk relative error: **`0.18 ± 0.11`**
  - Shell company identification rate: **`1.00`**
- **LLM Investigator Verification (`qwen2.5:14b` via Ollama, Apple M1 Max, 6 highest-risk cases):**
  - Narratives passing automated ID/amount verification: **`6 / 6`** (`0` invented IDs across `22+` checked IDs, `0` unmatched INR amounts, `56–73 s` per narrative), with deterministic verified template fallback when Ollama is offline.

---

## 5. Comparative Evaluation: AML-X vs FraudGraph & Baselines

Comparison run on the **same 5 held-out multi-typology simulations** (seeds `101, 202, 303, 404, 505`; `1,298–1,300` accounts/run; `~190` fraud accounts/run) against a re-implementation of **FraudGraph** (SY-K Group 9 EDI report, sections 5.3–5.6: Mahalanobis Graph Drift Index + Louvain community detection, tuned to 1-day/3-day windows matching attack duration):

### 5.1 Account-Level Detection Benchmark

| Method | Precision | Recall | F1 | FPR | Avg Flags |
|---|---:|---:|---:|---:|---:|
| Rule baseline (`amount >= p99` or `>= 15 counterparties`) | `0.223 ± 0.011` | `0.664 ± 0.043` | `0.334 ± 0.016` | `0.397` | `567` |
| Isolation Forest (FraudGraph 8 features, top 5%) | `0.508 ± 0.087` | `0.173 ± 0.030` | `0.258 ± 0.045` | `0.029` | `65` |
| FraudGraph Layer 1 (GDI, whole run, top 5%) | `0.471 ± 0.073` | `0.161 ± 0.026` | `0.239 ± 0.038` | `0.031` | `65` |
| FraudGraph 1-day windows | `0.478 ± 0.054` | `0.103 ± 0.011` | `0.169 ± 0.018` | `0.019` | `41` |
| FraudGraph 3-day windows | `0.397 ± 0.027` | `0.251 ± 0.021` | `0.307 ± 0.023` | `0.065` | `120` |
| FraudGraph multi-scale union (`1d + 3d`) | `0.374 ± 0.027` | `0.263 ± 0.020` | `0.309 ± 0.023` | `0.076` | `134` |
| FraudGraph at matching alert volume (`236` flags) | `0.255 ± 0.029` | `0.316 ± 0.040` | `0.282 ± 0.033` | `0.159` | `236` |
| **AML-X Scenario Agent (all finding accounts)** | **`0.776 ± 0.032`** | **`0.958 ± 0.020`** | **`0.857 ± 0.020`** | **`0.048`** | `236` |
| **AML-X Scenario Agent (primary account only)** | **`0.857 ± 0.015`** | `0.264 ± 0.009` | `0.404 ± 0.012` | **`0.008`** | `59` |

### 5.2 Account-Level Recall by Typology (Union of 5 Held-Out Runs)

| Typology | Fraud Accounts | FraudGraph (`1d + 3d`) | AML-X Scenario Agent |
|---|---:|---:|---:|
| Circular transfer | 100 | 13% | **100%** |
| Cross-border chain | 100 | 20% | **91%** |
| Dormant reactivation | 100 | 18% | **81%** |
| Funnel account | 150 | 20% | **97%** |
| Layering | 125 | 19% | **94%** |
| Money mule | 250 | 20% | **100%** |
| Shell company | 125 | 26% | **100%** |
| Structuring | 100 | 99% | **100%** |

### 5.3 Architectural & Methodological Comparison

| Capability | FraudGraph | AML-X (Live System) |
|---|---|---|
| **Scope & Payment Rails** | Single typology (UPI mule fan-in/fan-out rings) | 8 typologies across CHEQUE, CARD, NEFT, RTGS, CASH, INTERNAL, CRYPTO |
| **Runtime Mode** | 45 s SQLite polling stream | Continuous PostgreSQL partitioned live stream (`1x–60x` speed, 3 s worker, SSE telemetry, `POST /api/ingest/transactions` + Parquet retention) |
| **Detection Paradigm** | Unsupervised GDI Mahalanobis distance + Louvain rings | 8-agent hybrid: leak-free XGBoost (`F1 0.91`) + unsupervised IF/OCSVM/AE + OSINT (`OpenSanctions`/`ICIJ`) + typology detectors + learned logistic Decision fusion (`PR-AUC 0.979`) |
| **Explainability & Triage** | Per-feature distance share + peripheral cascade | Full Money Trail reconstruction (`0.93` completeness), account role attribution, verified local LLM narrative (`qwen2.5:14b`), Markdown STR draft export, Case Management |
| **Methodological Caveat** | Tuned for short 2–15 min UPI star attacks (`0.28–0.34` F1 on their own data, weak on dense graphs/IBM AML) | Scenario rules have home-advantage tuning for multi-day bank typologies; fair cross-benchmarking requires evaluating AML-X on FraudGraph's UPI simulator and IBM AML HI-Small |

---

## 6. Research Paper UI Screenshots (`1440px` Playwright Full-Page Captures)

All screenshots were captured directly from the live running stack (`http://localhost:5173/`, `2026-12-11`) at `1440px` desktop width:

| Figure | View | Purpose / Highlights Shown | Screenshot |
|---|---|---|---|
| Fig. 1 | **Live Bank** | Start/Pause, Suspicious level (`Crime wave`), live tx tick table, open alerts, **Detection Scorecard**, **Realism (`87.4/100`)**, **Planted Schemes answer key** | [`01_live_bank.png`](docs/screenshots/01_live_bank.png) |
| Fig. 2 | **Overview** | Population totals, `live -> cases` pipeline health, daily tx chart, pattern counts | [`02_overview.png`](docs/screenshots/02_overview.png) |
| Fig. 3 | **Population** | Customer segments, income/age distributions, country geography | [`03_population.png`](docs/screenshots/03_population.png) |
| Fig. 4 | **Transaction Intelligence** | Country/type/search filter bar, tx KPIs, daily chart, type donut, paginated table | [`04_transactions.png`](docs/screenshots/04_transactions.png) |
| Fig. 5 | **Behavior Analytics** | Interactive 24h heatmap (`Selected hour 19:00`), device distribution, weekly payee growth, two-group comparison (`Swap`) | [`05_behavior_analytics.png`](docs/screenshots/05_behavior_analytics.png) |
| Fig. 6 | **Concept Drift** | Day-over-day comparison, `20%+ shifts only` toggle, clickable day breakdown (`p95` amount, channel mix) | [`06_concept_drift.png`](docs/screenshots/06_concept_drift.png) |
| Fig. 7 | **Scenarios** | Answer-key toggle, source/typology filters, prevalence chips, 14-transfer multi-stage scheme timeline (`SCH_5f2cb3c9cb49`) | [`07_scenarios.png`](docs/screenshots/07_scenarios.png) |
| Fig. 8 | **Network Intelligence** | Interactive ego-network SVG around top alert (`ACC_0062268`), whole-network metrics, pivot links, expanded `Structuring` structures | [`08_network_intelligence.png`](docs/screenshots/08_network_intelligence.png) |
| Fig. 9 | **Agent Intelligence** | 8 clickable agent summary cards + top risk-sorted (`sort=score`) findings table | [`09_agent_intelligence.png`](docs/screenshots/09_agent_intelligence.png) |
| Fig. 10 | **Agent Evidence Drawer** | Decision Agent (`ACC_0014112`, risk `79`) rationale with per-agent weight contributions, related activity, case actions | [`10_agent_evidence.png`](docs/screenshots/10_agent_evidence.png) |
| Fig. 11 | **Money Trail** | Search/sort case queue, clickable flow SVG (`Origin -> Exit`), role table, timeline, **verified investigator narrative** + STR draft button | [`11_money_trail.png`](docs/screenshots/11_money_trail.png) |
| Fig. 12 | **Case Management** | Create case from unassigned alerts, case queue filters, `CASE_e25e7f5e9154` status/priority/disposition/notes & `View Money Trail` link | [`12_case_management.png`](docs/screenshots/12_case_management.png) |

### Embedded Key Figures

#### Fig. 1 — Live Bank Control, Detection Scorecard, Realism & Answer Key
![Live Bank](docs/screenshots/01_live_bank.png)

#### Fig. 5 — Interactive Behavior Analytics
![Behavior Analytics](docs/screenshots/05_behavior_analytics.png)

#### Fig. 6 — Interactive Concept Drift & Period Breakdown
![Concept Drift](docs/screenshots/06_concept_drift.png)

#### Fig. 7 — Multi-Stage Scenario Timeline (`SCH_5f2cb3c9cb49`)
![Scenarios](docs/screenshots/07_scenarios.png)

#### Fig. 8 — Network Intelligence Ego-Graph & Structure Drilldown
![Network Intelligence](docs/screenshots/08_network_intelligence.png)

#### Fig. 10 — Decision Agent Weighted Rationale & Evidence Drawer
![Agent Evidence](docs/screenshots/10_agent_evidence.png)

#### Fig. 11 — Money Trail Reconstruction & Verified Narrative (`ALT_bac4104d38e8`)
![Money Trail](docs/screenshots/11_money_trail.png)

#### Fig. 12 — Case Management Disposition Workflow
![Case Management](docs/screenshots/12_case_management.png)
