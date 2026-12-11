# Project plan

> **Historical note:** This V1 plan tracks the August 2026 batch prototype and is superseded for live mode by [README.md](README.md), [backend/API_CONTRACT.md](backend/API_CONTRACT.md), and [docs/SYNOPSIS_STATUS.md](docs/SYNOPSIS_STATUS.md).

## Completed
- Synthetic banking population generation with customers, accounts, companies, merchants, devices, IPs, beneficiaries, and relationships
- Behavior-driven transaction generation and login event simulation
- Multi-stage laundering scenario engine with ground-truth generation
- Concept drift and difficulty controls integrated into simulation behavior
- Validation layer with summary and drift reporting
- Premium light-theme dashboard for the simulation environment
- Frozen canonical dataset contract at DATASET_CONTRACT.md
- End-to-end simulation run confirmed through the project entrypoint
- PostgreSQL-ready schema bootstrap created in [database/postgres_schema.sql](C:/Users/rajar/OneDrive/Desktop/aml_simulation_engine/database/postgres_schema.sql)
- Schema generator and migration validation added to [aml_simulator/exporters/postgres.py](C:/Users/rajar/OneDrive/Desktop/aml_simulation_engine/aml_simulator/exporters/postgres.py) and [tests/test_postgres_schema.py](C:/Users/rajar/OneDrive/Desktop/aml_simulation_engine/tests/test_postgres_schema.py)

## Current focus
- Backend service layer completion and API contract wiring for analytics endpoints
- Data model alignment to the frozen schema contract
- Production-grade dashboard and analytics polish aligned to an executive banking dashboard layout
- Frontend pages are now wired to the live /api contract with graceful mock fallback behavior
- Move from mock-and-contract prototype into live analytics + persistence continuity
- Real service-layer analytics are now implemented and verified against generated simulation output

## PostgreSQL status
- Schema bootstrap is ready in [database/postgres_schema.sql](C:/Users/rajar/OneDrive/Desktop/aml_simulation_engine/database/postgres_schema.sql)
- Exporter and schema generation are implemented in [aml_simulator/exporters/postgres.py](C:/Users/rajar/OneDrive/Desktop/aml_simulation_engine/aml_simulator/exporters/postgres.py)
- Real environment validation is currently blocked because no Postgres server is reachable on localhost:5432 in this environment
- Once a live Postgres endpoint or connection string is available, the next step is to run schema initialization and insert a sample dataset to validate the canonical contract end-to-end

## Update 2026-08-27 — Neo4j integration
- Added a modular Neo4j exporter in [aml_simulator/exporters/neo4j.py](C:/Users/rajar/OneDrive/Desktop/aml_simulation_engine/aml_simulator/exporters/neo4j.py) that builds an observable graph from the canonical CSV datasets.
- Node labels created: Customer, Account, Company, Device, Beneficiary, IPAddress.
- Relationship types created: OWNS, USES, TRANSFERS_TO, LOGGED_IN_FROM, REGISTERED_TO, BENEFICIARY_OF, WORKS_FOR, DIRECTOR_OF.
- Export is MERGE-based and idempotent on re-export; node IDs and stable relationship IDs are preserved.
- Added [scripts/verify_neo4j_export.ps1](C:/Users/rajar/OneDrive/Desktop/aml_simulation_engine/scripts/verify_neo4j_export.ps1) for deterministic simulation + export verification.
- Added tests for node creation, relationship creation, idempotent re-export, invalid foreign references, and graph integrity.
- Verified the plan builder against a small deterministic simulation; observable node and relationship counts were produced successfully in-memory.
- Schema ambiguity discovered: merchant-linked beneficiaries are preserved as Beneficiary properties because Merchant nodes are out of scope for this phase; merchant transactions are resolved through Beneficiary links when possible, otherwise skipped with a warning.

## Remaining work
1. Complete live data wiring for Overview, Behavior, Population, Scenarios, Validation, and Reports pages and verify end-to-end payloads
2. Add PostgreSQL connection and schema initialization in a real environment (requires a running DB or provided connection string)
3. Add live Neo4j verification against a running database endpoint
4. Add deeper AML investigation workflows beyond the dashboard shell and analytics endpoints
5. Continue dashboard polish for the remaining pages and refine the executive narrative

## Next phases
1. PostgreSQL storage integration in a real environment
2. Neo4j graph modeling and relationship export
3. AML agent layer implementation
4. AML investigation dashboard
5. Research experiments and production refinement

## Immediate actions
- finalize live analytics service payloads for each /api endpoint
- validate export path against the canonical contract in a real DB environment
- then move to Neo4j node/relationship creation
- continue refining the remaining dashboard pages and case-level drill-downs
- keep validating the simulated output bundle after each integration milestone

## UI progress (updated 2026-08-16)
- Concept Drift Laboratory: implemented (frontend mock + interactive selector)
- Network Intelligence: implemented (interactive SVG graph, filters, investigation panel)
- Transaction Intelligence: implemented (filters, KPIs, activity chart, types, channels, transaction explorer + side drawer)

Next UI pages (planned order):
1. Overview (in progress)
2. Behavior Analytics
3. Population Analytics
4. Scenario Intelligence
5. Validation
6. Reports

After UI completion: implement backend services and PostgreSQL integration.

## Data generation — how the simulator creates data (detailed)
This section documents the exact generation flow, where logic lives, how concept drift and difficulty are applied, and how to run reproducible simulations.

1. Configuration and orchestration
   - Central tuning: config/simulation.yaml — population sizes, drift schedule, difficulty, seed, export toggles.
   - Orchestration: aml_simulator/simulator.py runs the pipeline in order: population → behavior → transactions → login events → scenarios injection → validation → exports.
   - Outputs are written to outputs/SIM_<id>/ and include canonical CSVs, simulation_report.json, and validation artifacts.

2. Population Generator (aml_simulator/generators/)
   - Produces: customers.csv, accounts.csv, companies.csv, devices.csv, ip_addresses.csv, beneficiaries.csv, merchants.csv, account_devices.csv, account_beneficiaries.csv.
   - Behavior templates are assigned per customer_type (student, employee, business_owner, retired, freelancer, high_net_worth).
   - See: [aml_simulator/generators/behavior.py](/C:/Users/rajar/OneDrive/Desktop/aml_simulation_engine/aml_simulator/generators/behavior.py)

3. Behavior Engine
   - Defines per-customer behavior profiles used by transaction sampling: frequency, amount distribution, preferred channels, active hours, beneficiary growth, device/IP usage.
   - Behavior sampling accepts a drift_profile to perturb defaults (amount multipliers, channel weights, timing shifts, device-sharing increases).

4. Transaction Engine (single source for drift): aml_simulator/generators/transactions.py
   - For each account the engine:
     - Selects a behavior template using customer_type and account attributes.
     - Looks up the drift_profile for the simulation day (config/simulation.yaml drift periods).
     - Samples next transaction timestamp respecting drift velocity (min_gap/max_gap minutes).
     - Samples amount: base_amount_sample * drift.amount_multiplier * lognormal_noise(sigma≈0.15).
     - Selects channel via weighted choice (drift_profile.channels + behavior preferences).
     - Picks transaction_type consistent with channel (UPI, IMPS, NEFT, RTGS, ATM, POS, WIRE, CARD).
     - Assigns device_id and ip_id according to account/device pools — drift controls device-sharing probability.
     - Marks scenario_id when transaction belongs to an injected criminal scenario.
   - All observable fields are written to transactions.csv; internal metadata (drift_profile used, internal flags) are summarized in simulation_report.json but not embedded in canonical CSVs.
   - See: [aml_simulator/generators/transactions.py](/C:/Users/rajar/OneDrive/Desktop/aml_simulation_engine/aml_simulator/generators/transactions.py)

5. Login Engine
   - Generates login events (login_id, account_id, device_id, ip_id, timestamp) to feed transaction timelines and device/IP switching signals.
   - Login sequences are correlated with transaction timestamps to enable realistic timelines.

6. Criminal Scenario Engine (aml_simulator/scenarios/manager.py)
   - Implements scenarios: Money Mule, Structuring, Layering, Circular Transfers, Dormant Activation, Funnel Accounts, Shell Companies, Cross-Border chains.
   - Each scenario selects participants and emits a staged sequence of transactions with timestamps and amounts aligned to the scenario type.
   - Ground truth labels are written to criminal_scenarios.csv and ground_truth.csv.
   - See: [aml_simulator/scenarios/manager.py](/C:/Users/rajar/OneDrive/Desktop/aml_simulation_engine/aml_simulator/scenarios/manager.py)

7. Concept Drift Engine
   - Drift is a first-class lookup (drift_profile(day)) used by the Transaction Engine.
   - Drift affects: amount multipliers, hourly distributions, channel mixes, velocity (gaps), device-sharing, international activity.
   - Typical schedule: Days 1–90, 91–180, 181–270, 271–365. Each period defines a profile applied to all sampling functions.
   - The generator records profile counts and statistical summaries in simulation_report.json for validation and dashboard seeding.

8. Difficulty Engine
   - Difficulty (easy/medium/hard/advanced) adjusts signal-to-noise ratio:
     - Easy: obvious patterns, high signal strength, larger transfer amounts and consistent timing.
     - Medium: mixed legitimate activity, moderate obfuscation.
     - Hard: patterns resemble normal customers (low signal-to-noise).
     - Advanced: multi-technique laundering across many accounts, cross-border and layered techniques.
   - Difficulty is applied in scenario construction and transaction sampling (amount scaling, interspersed legitimate transactions, beneficiary counts).

9. Validation Engine (aml_simulator/validator.py)
   - Performs integrity and statistical checks: counts, means/medians/percentiles, hourly distributions, channel mixes, international share, device-sharing fraction.
   - Scenario integrity: ensures transactions for scenarios are present and properly linked.
   - Outputs: simulation_report.json (detailed metrics), simulation_summary.txt, simulation_validation.txt.
   - See: [aml_simulator/validator.py](/C:/Users/rajar/OneDrive/Desktop/aml_simulation_engine/aml_simulator/validator.py)

10. Exporters
    - CSV: canonical CSVs per DATASET_CONTRACT.md are written by the simulator.
    - Postgres: aml_simulator/exporters/postgres.py normalizes DataFrames, applies PKs/indexes and is dialect-aware (skips CREATE SCHEMA on non-Postgres engines).
    - Neo4j: exporter scaffolding planned — will export nodes and relationships from the canonical CSVs.

11. Reproducibility and seeds
    - Set random_seed in config/simulation.yaml or the simulator CLI to produce deterministic runs.
    - Each simulation writes simulation_id and seed to simulation_report.json so runs can be replayed.

12. Running a simulation (quick)
    - Edit: config/simulation.yaml (population_size, days, drift_profile, difficulty, random_seed).
    - Run: python -m aml_simulator.main
    - Output: outputs/SIM_<id>/ with CSVs and report files. Example: outputs/SIM_fa048c458d/
    - View: open outputs/SIM_<id>/dashboard.html or use the React frontend (dev server) seeded with public/simulation_report.json.

13. Recommendations / Next wiring steps
    - Replace frontend CSV parsing with PapaParse for large files or implement a small FastAPI backend to serve CSVs with pagination and filtering.
    - Implement Neo4j exporter and verify node/relationship integrity using a small Neo4j instance.
    - Wire Chart.js / Recharts components in frontend to simulation_report.json for live charts; implement API endpoints for time-sliced queries to support the drift slider.


If anything here needs to be changed (different drift schedule, different difficulty semantics, more/less scenario injection), specify the change and it will be applied to config/simulation.yaml and generator parameters.


## Update 2026-08-27 — Postgres export validation
- Ran one simulation and exported the generated canonical CSVs into PostgreSQL (database: aml_sim, schema: public) using the provided connection.
- Verified key table row counts: customers, accounts, transactions, devices, beneficiaries, criminal_scenarios were populated.
- Discovered and mitigated a schema bootstrap ordering issue: FK constraints could cause CREATE TABLE ordering failures. A safer two-phase schema initialization (create tables without FK clauses, then add FK constraints and indexes) was implemented in aml_simulator/exporters/postgres.py to avoid runtime errors during schema initialization.
- Export completed successfully without modifying unrelated project files; the change to the exporter is surgical and improves robustness for future exports.

## Immediate next steps
1. Review and commit the exporter fix (aml_simulator/exporters/postgres.py) to persist the two-phase schema initialization.
2. Optionally run the full schema SQL (database/postgres_schema.sql) against the target DB for a manual verification pass.
3. Implement a CI job or smoke test that runs a small simulation and attempts an export to a test Postgres instance to catch regressions.
4. Proceed with Neo4j exporter implementation (recommended next for Network Intelligence).

If you want the next action automated, say one of:
- "Commit exporter fix and create verification script" — I'll stage and commit the change and produce a PowerShell verification script.
- "Create PowerShell script to run simulation + export locally" — I'll produce a ready-to-run script you can run on your machine.
- "Start Neo4j exporter" — I'll implement the Neo4j exporter next.