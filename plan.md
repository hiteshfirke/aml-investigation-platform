# Project plan

## Completed
- Synthetic banking population generation with customers, accounts, companies, merchants, devices, IPs, beneficiaries, and relationships
- Behavior-driven transaction generation and login event simulation
- Multi-stage laundering scenario engine with ground-truth generation
- Concept drift and difficulty controls integrated into simulation behavior
- Validation layer with summary and drift reporting
- Premium light-theme dashboard for the simulation environment
- Frozen canonical dataset contract at DATASET_CONTRACT.md
- End-to-end simulation run confirmed through the project entrypoint

## Current focus
- Backend service layer completion and API contract wiring for analytics endpoints
- Data model alignment to the frozen schema contract
- Production-grade dashboard and analytics polish aligned to an executive banking dashboard layout
- Next: smoke-test FastAPI app, wire the remaining contract endpoints, then connect frontend pages to real API responses

## Next phases
1. PostgreSQL storage integration and migration-ready schema setup
2. Neo4j graph modeling and relationship export
3. AML agent layer implementation
4. AML investigation dashboard
5. Research experiments and production refinement

## Immediate actions
- finalize Postgres schema initialization and indexes
- validate export path with the canonical contract
- then move to Neo4j node/relationship creation
- continue refining the executive dashboard into a full multi-page professional banking interface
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