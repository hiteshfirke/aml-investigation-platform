# AML-X: synopsis (FF 180) vs delivered system

Synopsis: "AML-X: An Explainable Multi-Agent AI Platform for Financial Crime Detection and Investigation", project area "Agentic AI, Fintech, Web Dev", approved July 2026.
Delivered: branch `fix/ground-truth-leak` at commit `43f92bb` (3 Dec 2026).

Status: **Done** = built and measured · **Partial** = exists but weaker than promised · **Missing** = not built.

## Objectives

| # | Synopsis objective | Status | What exists today |
|---|---|---|---|
| 1 | AI-powered multi-agent AML detection platform | Partial | 7 agents run together and are fused per entity, but every agent is rule-based; no AI or ML model anywhere |
| 2 | Transaction Agent using **machine learning** (diagram: Random Forest, XGBoost) | Done | XGBoost on leak-free behaviour features, trained on 8 simulations, tested on 5 unseen ones: F1 0.92, PR-AUC 0.98 (rules: F1 0.23); per-alert explanations; Random Forest compared. See docs/ML_TRANSACTION_AGENT.md |
| 3 | Behavior Agent: profile behaviour, detect **abnormal changes** | Partial | Thresholds on countries, devices and failed logins; no per-customer baseline or change detection |
| 4 | Graph Agent with Neo4j for mule networks, circular transactions, shell companies, layering (diagram: community detection, GNN) | Partial | Typologies are detected (8 patterns, precision ~0.82, recall ~0.93) but in Python, not Neo4j; the Neo4j Graph Agent only flags high-degree nodes; no community detection, no GNN |
| 5 | Device Intelligence Agent: shared devices, shared IPs, login patterns | Missing | No separate agent; device count is one input of the Behavior Agent; cases list devices shared by their accounts |
| 6 | Explainable investigation reports using **LLMs** | Done | A local open model (qwen2.5:14b via Ollama, free, offline) or Claude writes each case narrative, findings with cited evidence, recommended action and gaps from the case data only; every id is verified (invented ids reject the output) and amounts are checked; verified narratives feed the STR draft; template fallback without credentials. See docs/LLM_INVESTIGATOR.md |
| 7 | Decision Agent: overall risk score and **investigation recommendation** (diagram: weighted fusion, Low/Medium/High) | Done | Learned weighted fusion of all agents per account, High/Medium/Low levels set to measured precision, recommended action and per-signal contributions. Unseen simulations: PR-AUC 0.98 vs 0.33 for the old combiner. See docs/DECISION_AGENT.md |
| 8 | Dashboard: networks, behavioural profiles, risk scores, reports, criminal relationships | Partial | 12 pages incl. Money Trail flow diagram, agent findings, cases; no network graph visualisation and no per-customer behaviour profile page |

## Architecture diagram components

| Component | Status | Notes |
|---|---|---|
| Simulation engine: customer, account, company, behaviour, device/IP, transaction generators | Done | Plus merchants, beneficiaries, logins, concept drift, difficulty profiles |
| Criminal scenario generator (structuring, layering, mule, shell, cross-border, circular, dormant) | Done | All 7, plus funnel accounts |
| Graph builder (NetworkX / Neo4j), label generator, PostgreSQL + Neo4j | Done | Labels isolated in a separate `labels` schema |
| Data ingestion layer (**real-time** / batch) | Partial | Batch only |
| Preprocessing & feature engineering | Missing | No shared feature pipeline |
| Anomaly Detection Agent (Isolation Forest, Autoencoder, One-Class SVM) | Done | All three detectors, unsupervised, on peak-behaviour account features; ensemble precision 0.46 at a 5% alert budget (base rate 0.15), PR-AUC 0.29 on unseen simulations. Adds little beyond the other agents on this simulator (see docs/ANOMALY_AGENT.md) |
| Similarity Search Agent (embeddings, FAISS, similar criminal accounts) | Missing | Current "similarity" agent counts repeated identical routes |
| OSINT Agent (sanctions, PEP, high-risk countries, watchlists) + external integrations | Partial | Scores simulated company/beneficiary risk profiles only; no sanctions, PEP, watchlist or high-risk-country data |
| Evidence fusion engine | Done | Logistic-regression weights over agent signals (Graph and OSINT shown as evidence, not scored) |
| LLM Investigator (case summary, reasoning, report, recommended action) | Done | Structured, grounded output from a local model (default) or Claude, with verification and template fallback |

## Built but not in the synopsis

- Investigation cases with pro-rata fund tracing, account roles and amount at risk, measured against ground truth (completeness 0.93, role accuracy 0.91).
- Evaluation harness for detection and investigation quality (`python -m aml_simulator.evaluation`).
- Ground-truth leak fix and label isolation.
- CSV-first operation without databases.

## Summary

The simulation engine and the investigation side are delivered and measured. The **"AI"** in the title is not: the synopsis promises machine-learning, anomaly-detection, similarity-search and LLM components, and none exists yet. These are the items reviewers will check first, because the title and project area ("Agentic AI") rest on them.
