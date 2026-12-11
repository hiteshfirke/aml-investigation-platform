# AML-X: synopsis (FF 180) vs delivered system

Synopsis: "AML-X: An Explainable Multi-Agent AI Platform for Financial Crime Detection and Investigation", project area "Agentic AI, Fintech, Web Dev", approved July 2026.
Delivered: branch `feat/live-bank` (live mode), status as of 12 Dec 2026. The previous version of this page described the batch simulator at commit `43f92bb` (3 Dec 2026).

Status: **Done** = built and measured · **Partial** = exists but weaker than promised · **Missing** = not built.

The agent pages under `docs/` report offline batch-simulator experiments, not live-stream measurements. Batch benchmarks come from held-out runs (`python -m aml_simulator.evaluation`). Live performance is evaluated separately against the hidden `labels` schema in the dashboard's **Scorecard** (`GET /api/live/scorecard`) and **Realism** (`GET /api/live/realism`) panels or with `python -m live.warmup`. Current API behavior is documented in [backend/API_CONTRACT.md](../backend/API_CONTRACT.md); setup and operating instructions are in the root [README](../README.md).

## Objectives

| # | Synopsis objective | Status | What exists today |
|---|---|---|---|
| 1 | AI-powered multi-agent AML detection platform | Done | The synthetic bank writes transactions to PostgreSQL; one worker reads by `ingest_seq`, scores new transfers plus touched accounts over a rolling window, upserts findings, opens alerts, and queues alert investigations. The default worker interval is 3 seconds. |
| 2 | Transaction Agent using **machine learning** (diagram: Random Forest, XGBoost) | Done | The live worker uses `models/live_transaction_model.json`; the separate batch model is `models/transaction_model.json`. The published batch held-out result is F1 0.91, PR-AUC 0.97. Live quality is reported by `GET /api/live/scorecard`; do not treat batch metrics as live results. |
| 3 | Behavior Agent: profile behaviour, detect **abnormal changes** | Partial | Thresholds on countries, devices and failed logins over the 72-bank-hour window; dashboard adds interactive hourly, device, beneficiary-growth and customer-group comparison views, but no per-customer longitudinal baseline/change-point detector |
| 4 | Graph Agent with Neo4j for mule networks, circular transactions, shell companies, layering (diagram: community detection, GNN) | Partial | 8 laundering typologies are detected in Python over each cycle's window; Neo4j is updated live when available and the Graph Agent flags high-degree hotspots; interactive SVG ego-network & structure drilldowns query PostgreSQL directly; no community detection or GNN |
| 5 | Device Intelligence Agent: shared devices, shared IPs, login patterns | Missing | No separate agent; device and login counts feed the Behavior Agent; cases list shared devices |
| 6 | Explainable investigation reports using **LLMs** | Done | Each alert is investigated by `qwen2.5:14b` via Ollama (or Claude when `AML_LLM_PROVIDER=anthropic`); IDs and amounts are verified against case data, with deterministic template fallback and STR Markdown draft export |
| 7 | Decision Agent: overall risk score and **investigation recommendation** (diagram: weighted fusion, Low/Medium/High) | Done | Live logistic fusion uses seven signals (ML transaction, scenario, anomaly, behavior, similarity, corroborating-agent count, and OpenSanctions exposure) from `models/live_decision_weights.json`. The live HIGH threshold was fit with a 50% validation precision target and capped at a 0.5% normal-account alert budget. The batch model and its held-out PR-AUC 0.979 are separate. |
| 8 | Dashboard: networks, behavioural profiles, risk scores, reports, criminal relationships | Done (interactive UI; no single-customer longitudinal profile page) | 11 interactive React views: Live Bank (controls, stream, alerts, scorecard, realism, answer key), Overview, Population, Transaction Intelligence, Behavior Analytics, Concept Drift, Scenarios, Network Intelligence, Agent Intelligence (ranked findings and evidence drawer), Money Trail (fund flow, narrative and STR draft), and Case Management (alert-to-case workflow). |

## Architecture diagram components

| Component | Status | Notes |
|---|---|---|
| Simulation engine | Done | Live bank: ~150k customers / 200k accounts, bursty per-second traffic learned from IBM (and SAML-D/PaySim when present), 1x–60x bank time |
| Criminal scenario generator | Done | A planner (`qwen2.5:14b` when Ollama is available, otherwise templates) schedules schemes across `off` / `low` / `normal` / `high` / `crime_wave`; ground truth is isolated in `labels.*` |
| Graph builder, label generator, PostgreSQL + Neo4j | Done | Daily partitions, 14-bank-day retention with streamed Parquet archive; labels isolated from agents |
| Data ingestion layer (**real-time** / batch) | Done | Live bank stream plus `POST /api/ingest/transactions` (key-protected, validated, retention-bounded) and CSV replay tool |
| Preprocessing & feature engineering | Partial | Features are computed per agent from each cycle's 72-bank-hour window; no shared feature store |
| Anomaly Detection Agent (Isolation Forest, Autoencoder, One-Class SVM) | Done | All three detectors, unsupervised (`models/live_anomaly_reference.json`), intended as corroboration alongside supervised agents (batch held-out precision 0.459 at 5% budget, PR-AUC 0.289) |
| Similarity Search Agent (embeddings, FAISS, similar criminal accounts) | Missing | The "similarity" agent counts repeated identical routes; no embeddings or vector search |
| OSINT Agent (sanctions, PEP, high-risk countries, watchlists) + external integrations | Partial | Offline name matching against OpenSanctions and ICIJ Offshore Leaks files; no PEP-specific scoring, high-risk-country list or live external lookups |
| Evidence fusion engine | Done | See objective 7 |
| LLM Investigator | Done | See objective 6 |

## Built beyond the synopsis

- A live, continuously running synthetic bank with time-compression controls and a hidden answer key (live per-agent confusion scorecard, decision recall by reason, schemes caught).
- Automated realism report comparing live traffic against reference profiles (`GET /api/live/realism`).
- Warm-up retraining pipeline (`python -m live.warmup`) calibrating the XGBoost, Decision, and Anomaly models on held-out bank time.
- End-to-end Money Trail fund tracing (account roles, amount at risk, interactive timeline filtering) linked bidirectionally with Case Management.
- Soak test (`python -m live.soak`, targeting 1,000 tx/s for 5 minutes).

## Summary

The platform runs end to end across traffic generation and external ingestion, eight scoring agents, logistic fusion, alert triage, verified LLM investigation, and an 11-view interactive dashboard. Remaining gaps against the original synopsis are a dedicated per-customer longitudinal Behavior/Device Intelligence pipeline, Graph community detection / GNNs, vector-embedding Similarity Search, and live PEP/high-risk-country OSINT feeds. For the exact route contract and operational caveats, use the root README and `backend/API_CONTRACT.md` as the current references.
