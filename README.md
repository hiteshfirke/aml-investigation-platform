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

The simulator deliberately keeps ground truth separate from observable banking data.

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
  ├─ OSINT Agent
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

## Quick start

```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# Linux/macOS:
# source .venv/bin/activate

pip install -r requirements.txt
# Optional database exporters
pip install sqlalchemy neo4j
python -m aml_simulator.main
```

Outputs are written to `outputs/<simulation_id>/`.
- A static dashboard is also generated at `dashboard.html` within the simulation output folder.

For the first milestone, CSV files are used so the engine can be tested without
requiring PostgreSQL or Neo4j. Database exporters are available in the storage
configuration and can be enabled once a database connection is available.

## Important

All data is synthetic. IPs, identities, companies, and OSINT records are
simulation artifacts and must not be represented as real people or entities.
