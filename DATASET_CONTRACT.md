# Synthetic Banking System (SBS) - Dataset Contract

Version: 1.1
Effective date: 2026-12-02
Status: Frozen for downstream development

This document defines the canonical contract for all simulator-generated datasets.

Important rules:
- This contract is the authoritative schema for the Synthetic Banking System.
- No schema changes are allowed after this contract is finalized.
- Observable simulation data and ground-truth data are kept separate.
- Label datasets (`criminal_scenarios`, `scenario_entities`, `ground_truth`) are the answer key. In PostgreSQL they live in the `labels` schema; detection code reads only the observable schema (`public`).
- Internal analytics metadata used during simulation may exist transiently in memory, but the canonical exported CSVs must conform to the contract below.
- PostgreSQL, Neo4j, and AML intelligence layers must use this canonical contract as their source schema.

---

## 1. Canonical datasets

The canonical exported datasets are:

- customers
- accounts
- companies
- company_ownership
- merchants
- devices
- ip_addresses
- beneficiaries
- account_devices
- account_beneficiaries
- transactions
- login_events
- criminal_scenarios
- scenario_entities
- ground_truth

The last three are label datasets (see Important rules).

### Changes in 1.1
- Removed `transactions.scenario_id`. It exposed the answer key to detection agents. The transaction-to-scenario link is in `ground_truth` (`entity_type = TRANSACTION`, `ground_truth_id = GT_TX_<transaction_id>`).
- Label datasets are exported to the PostgreSQL `labels` schema instead of `public`.

---

## 2. Data conventions

- All IDs are synthetic and non-personal.
- All timestamps are UTC ISO-8601 strings in the form `YYYY-MM-DDTHH:MM:SS`.
- Monetary amounts are numeric decimals stored as floats or decimals, with two-decimal precision in exported data.
- Country codes use ISO-style values such as `IN`, `AE`, `US`, `GB`, `SG`, `DE`.
- Boolean fields are exported as `true`, `false`, or `1`, `0` depending on downstream tooling.
- `NULL` is used when a field is not applicable.

---

## 3. Dataset definitions

## 3.1 customers

Purpose: customer population and profile metadata.

Columns:

| Column | Type | Required | Key | Description |
|---|---|---:|---|---|
| customer_id | VARCHAR(64) | Yes | PK | Synthetic customer identifier |
| customer_type | VARCHAR(64) | Yes |  | Customer profile type, e.g. employee, student, business_owner, retired, money_mule |
| age | INTEGER | Yes |  | Synthetic age |
| occupation | VARCHAR(128) | Yes |  | Occupation or professional category |
| country | VARCHAR(8) | Yes |  | Customer country |
| city | VARCHAR(128) | Yes |  | Customer city |
| income_monthly | DECIMAL(18,2) | Yes |  | Monthly income |
| customer_since | TIMESTAMP | Yes |  | Customer onboarding date |
| risk_profile | VARCHAR(32) | Yes |  | low / medium / high |
| status | VARCHAR(32) | Yes |  | active / inactive / dormant |

Relationships:
- One customer may have many accounts.
- One customer may own multiple companies via `company_ownership`.

---

## 3.2 accounts

Purpose: customer bank account record.

Columns:

| Column | Type | Required | Key | Description |
|---|---|---:|---|---|
| account_id | VARCHAR(64) | Yes | PK | Synthetic account identifier |
| customer_id | VARCHAR(64) | Yes | FK -> customers.customer_id | Customer owner |
| account_type | VARCHAR(32) | Yes |  | SAVINGS, CURRENT, BUSINESS, SALARY, STUDENT |
| currency | VARCHAR(8) | Yes |  | Account currency |
| country | VARCHAR(8) | Yes |  | Account country |
| opened_at | TIMESTAMP | Yes |  | Opening date |
| closed_at | TIMESTAMP | No |  | Closing date if account closed |
| status | VARCHAR(32) | Yes |  | ACTIVE, DORMANT, FROZEN, CLOSED |
| initial_balance | DECIMAL(18,2) | Yes |  | Opening balance |
| current_balance | DECIMAL(18,2) | Yes |  | Current balance |

Relationships:
- Many accounts belong to one customer.
- Accounts send and receive transactions.
- Accounts can be linked to devices via `account_devices`.
- Accounts can have beneficiaries via `account_beneficiaries`.

---

## 3.3 companies

Purpose: synthetic commercial entities used for payroll, supplier, and business activity.

Columns:

| Column | Type | Required | Key | Description |
|---|---|---:|---|---|
| company_id | VARCHAR(64) | Yes | PK | Synthetic company identifier |
| company_name | VARCHAR(255) | Yes |  | Company name |
| industry | VARCHAR(128) | Yes |  | Industry classification |
| country | VARCHAR(8) | Yes |  | Company country |
| city | VARCHAR(128) | Yes |  | Company city |
| registration_date | TIMESTAMP | Yes |  | Registry date |
| status | VARCHAR(32) | Yes |  | active / inactive / dissolved |
| company_type | VARCHAR(64) | Yes |  | corporate, startup, small_business, shell |
| risk_profile | VARCHAR(32) | Yes |  | low / medium / high |

Relationships:
- Companies can have multiple owners and directors through `company_ownership`.
- Companies are counterparties in many transactions.

---

## 3.4 company_ownership

Purpose: ownership and governance relationships between people and companies.

Columns:

| Column | Type | Required | Key | Description |
|---|---|---:|---|---|
| ownership_id | VARCHAR(64) | Yes | PK | Ownership record identifier |
| company_id | VARCHAR(64) | Yes | FK -> companies.company_id | Company |
| customer_id | VARCHAR(64) | Yes | FK -> customers.customer_id | Owner or director |
| role | VARCHAR(32) | Yes |  | OWNER, DIRECTOR, PARTNER, BENEFICIAL_OWNER |
| ownership_percentage | DECIMAL(5,2) | Yes |  | Ownership proportion |
| start_date | TIMESTAMP | Yes |  | Ownership start date |

Relationships:
- Many customers may own or direct one company.
- One customer may have multiple company relationships.

---

## 3.5 merchants

Purpose: merchant pool for card, POS, online, and retail payments.

Columns:

| Column | Type | Required | Key | Description |
|---|---|---:|---|---|
| merchant_id | VARCHAR(64) | Yes | PK | Merchant identifier |
| merchant_name | VARCHAR(255) | Yes |  | Merchant name |
| merchant_category | VARCHAR(64) | Yes |  | GROCERY, RESTAURANT, TRAVEL, E_COMMERCE, FUEL, HEALTHCARE, ENTERTAINMENT, PROFESSIONAL_SERVICES |
| country | VARCHAR(8) | Yes |  | Merchant country |
| risk_profile | VARCHAR(32) | Yes |  | low / medium / high |

Relationships:
- Merchants appear as payment counterparties in transactions.

---

## 3.6 devices

Purpose: digital device inventory for banking access and device intelligence.

Columns:

| Column | Type | Required | Key | Description |
|---|---|---:|---|---|
| device_id | VARCHAR(64) | Yes | PK | Device identifier |
| device_type | VARCHAR(32) | Yes |  | mobile, laptop, tablet, desktop |
| os | VARCHAR(64) | Yes |  | Operating system |
| browser | VARCHAR(64) | Yes |  | Browser |
| device_model | VARCHAR(128) | Yes |  | Device model |
| country | VARCHAR(8) | Yes |  | Device registration country |
| first_seen | TIMESTAMP | Yes |  | Device first seen |
| last_seen | TIMESTAMP | Yes |  | Device last seen |
| is_emulator | BOOLEAN | Yes |  | Device indicates emulator |
| is_vpn_capable | BOOLEAN | Yes |  | VPN capable |

Relationships:
- Devices are associated with accounts through `account_devices`.
- Devices appear in login events and transaction records.

---

## 3.7 ip_addresses

Purpose: synthetic IP metadata and network activity metadata.

Columns:

| Column | Type | Required | Key | Description |
|---|---|---:|---|---|
| ip_id | VARCHAR(64) | Yes | PK | Synthetic IP identifier |
| ip_address | VARCHAR(64) | Yes |  | Synthetic IP string |
| country | VARCHAR(8) | Yes |  | IP country |
| city | VARCHAR(128) | Yes |  | IP city |
| isp_type | VARCHAR(64) | Yes |  | ISP classification |
| is_vpn | BOOLEAN | Yes |  | VPN marker |
| is_proxy | BOOLEAN | Yes |  | Proxy marker |
| is_tor | BOOLEAN | Yes |  | Tor marker |
| first_seen | TIMESTAMP | Yes |  | IP first seen |

Relationships:
- IPs appear in transactions and login events.
- Multiple accounts may share the same IP over time.

---

## 3.8 beneficiaries

Purpose: contact and recipient metadata for transaction behavior modeling.

Columns:

| Column | Type | Required | Key | Description |
|---|---|---:|---|---|
| beneficiary_id | VARCHAR(64) | Yes | PK | Beneficiary identifier |
| beneficiary_type | VARCHAR(32) | Yes |  | PERSON, ACCOUNT, COMPANY, MERCHANT, EXTERNAL_BANK |
| account_id | VARCHAR(64) | No | FK -> accounts.account_id | Account-linked beneficiary |
| company_id | VARCHAR(64) | No | FK -> companies.company_id | Company-linked beneficiary |
| merchant_id | VARCHAR(64) | No | FK -> merchants.merchant_id | Merchant-linked beneficiary |
| country | VARCHAR(8) | Yes |  | Beneficiary country |
| created_at | TIMESTAMP | Yes |  | Creation date |
| risk_profile | VARCHAR(32) | Yes |  | low / medium / high |

Relationships:
- Beneficiaries are attached to accounts via `account_beneficiaries`.
- Transactions may reference a beneficiary directly.

---

## 3.9 account_devices

Purpose: link accounts to devices.

Columns:

| Column | Type | Required | Key | Description |
|---|---|---:|---|---|
| id | VARCHAR(64) | Yes | PK | Link record identifier |
| account_id | VARCHAR(64) | Yes | FK -> accounts.account_id | Account |
| device_id | VARCHAR(64) | Yes | FK -> devices.device_id | Device |
| first_seen | TIMESTAMP | Yes |  | First date linked |
| last_seen | TIMESTAMP | Yes |  | Last date linked |
| is_primary | BOOLEAN | Yes |  | Primary device indicator |

Relationships:
- One account may have many devices.
- Many accounts may share the same device under suspicious conditions.

---

## 3.10 account_beneficiaries

Purpose: account to beneficiary relationship and behavior tracking.

Columns:

| Column | Type | Required | Key | Description |
|---|---|---:|---|---|
| id | VARCHAR(64) | Yes | PK | Link record identifier |
| account_id | VARCHAR(64) | Yes | FK -> accounts.account_id | Account |
| beneficiary_id | VARCHAR(64) | Yes | FK -> beneficiaries.beneficiary_id | Beneficiary |
| added_at | TIMESTAMP | Yes |  | Date added |
| last_used_at | TIMESTAMP | No |  | Date last used |
| transaction_count | INTEGER | Yes |  | Count of transactions using this beneficiary |

Relationships:
- One account may have many account-beneficiary links.
- Beneficiary usage patterns support behavior analysis.

---

## 3.11 transactions

Purpose: ledger-level financial activity data for detection and behavior analysis.

Columns:

| Column | Type | Required | Key | Description |
|---|---|---:|---|---|
| transaction_id | VARCHAR(64) | Yes | PK | Transaction identifier |
| timestamp | TIMESTAMP | Yes |  | Transaction timestamp |
| sender_account_id | VARCHAR(64) | No | FK -> accounts.account_id | Sending account |
| receiver_account_id | VARCHAR(64) | No | FK -> accounts.account_id | Receiving account |
| beneficiary_id | VARCHAR(64) | No | FK -> beneficiaries.beneficiary_id | Beneficiary reference |
| company_id | VARCHAR(64) | No | FK -> companies.company_id | Company reference |
| merchant_id | VARCHAR(64) | No | FK -> merchants.merchant_id | Merchant reference |
| amount | DECIMAL(18,2) | Yes |  | Transaction amount |
| currency | VARCHAR(8) | Yes |  | Transaction currency |
| transaction_type | VARCHAR(64) | Yes |  | Transfer, card, cash, business, international type |
| channel | VARCHAR(32) | Yes |  | mobile, web, branch, atm, pos |
| sender_country | VARCHAR(8) | Yes |  | Sender country |
| receiver_country | VARCHAR(8) | Yes |  | Receiver country |
| device_id | VARCHAR(64) | No | FK -> devices.device_id | Device used |
| ip_id | VARCHAR(64) | No | FK -> ip_addresses.ip_id | IP used |
| status | VARCHAR(32) | Yes |  | SUCCESS, PENDING, FAILED |
| reference_transaction_id | VARCHAR(64) | No |  | Linking reference for related transactions |

Relationships:
- Transactions connect sender and receiver accounts.
- Transactions may reference device, IP, beneficiary, merchant, or company.
- Scenario membership is not observable here; it is recorded only in `ground_truth`.

---

## 3.12 login_events

Purpose: user login and device activity events.

Columns:

| Column | Type | Required | Key | Description |
|---|---|---:|---|---|
| event_id | VARCHAR(64) | Yes | PK | Login event identifier |
| account_id | VARCHAR(64) | Yes | FK -> accounts.account_id | Account |
| timestamp | TIMESTAMP | Yes |  | Event timestamp |
| device_id | VARCHAR(64) | No | FK -> devices.device_id | Event device |
| ip_id | VARCHAR(64) | No | FK -> ip_addresses.ip_id | Event IP |
| country | VARCHAR(8) | Yes |  | Event country |
| city | VARCHAR(128) | Yes |  | Event city |
| event_type | VARCHAR(32) | Yes |  | LOGIN, LOGOUT, DEVICE_REGISTERED, DEVICE_CHANGED, PASSWORD_CHANGED, IP_CHANGED, LOCATION_CHANGED |
| success | BOOLEAN | Yes |  | Event success indicator |

Relationships:
- Many login events belong to one account.
- Device and IP paths support later device-intelligence and behavior analysis.

---

## 3.13 criminal_scenarios

Purpose: ground-truth criminal scenario metadata.

Columns:

| Column | Type | Required | Key | Description |
|---|---|---:|---|---|
| scenario_id | VARCHAR(64) | Yes | PK | Scenario identifier |
| scenario_type | VARCHAR(64) | Yes |  | Money mule, structuring, layering, circular_transfer, dormant_account_activation, funnel_account, shell_company, cross_border_chain |
| description | TEXT | Yes |  | Scenario description |
| start_time | TIMESTAMP | Yes |  | Scenario start time |
| end_time | TIMESTAMP | Yes |  | Scenario end time |
| severity | VARCHAR(32) | Yes |  | low / medium / high |
| created_by_simulator | BOOLEAN | Yes |  | Flag indicating synthetic creation |
| drift_period | VARCHAR(64) | No |  | Drift phase label |
| drift_profile | VARCHAR(64) | No |  | Drift profile name |
| difficulty_level | VARCHAR(32) | No |  | Easy / Medium / Hard / Advanced |

Relationships:
- One scenario has many scenario_entities.
- One scenario has many ground-truth rows, including one per injected transaction.

---

## 3.14 scenario_entities

Purpose: entity membership within a scenario.

Columns:

| Column | Type | Required | Key | Description |
|---|---|---:|---|---|
| id | VARCHAR(64) | Yes | PK | Scenario entity record ID |
| scenario_id | VARCHAR(64) | Yes | FK -> criminal_scenarios.scenario_id | Scenario |
| entity_type | VARCHAR(32) | Yes |  | ACCOUNT, COMPANY, CUSTOMER, MERCHANT, DEVICE, IP |
| entity_id | VARCHAR(64) | Yes |  | Entity identifier value |
| role | VARCHAR(64) | Yes |  | Source, mule, beneficiary, director, shell, funnel, route, etc. |

Relationships:
- Links scenario metadata to concrete entities in the banking environment.

---

## 3.15 ground_truth

Purpose: hidden label table used for evaluation and benchmarking only.

Columns:

| Column | Type | Required | Key | Description |
|---|---|---:|---|---|
| ground_truth_id | VARCHAR(64) | Yes | PK | Synthetic ground-truth identifier |
| entity_type | VARCHAR(32) | Yes |  | TRANSACTION, ACCOUNT, COMPANY, NETWORK, CUSTOMER |
| entity_id | VARCHAR(64) | Yes |  | Entity identifier |
| scenario_id | VARCHAR(64) | Yes | FK -> criminal_scenarios.scenario_id | Scenario linked to label |
| label | VARCHAR(128) | Yes |  | Scenario-specific label or role |
| is_suspicious | BOOLEAN | Yes |  | Suspicious flag |
| confidence | DECIMAL(4,3) | Yes |  | Label confidence |

Relationships:
- Ground truth is not exposed to downstream AML models during inference.
- It is reserved for evaluation, benchmarking, and model performance measurement.

---

## 4. Relationship map

The canonical schema expresses the following key relationships:

- customers -> accounts
- customers -> company_ownership -> companies
- accounts -> account_devices -> devices
- accounts -> account_beneficiaries -> beneficiaries
- accounts -> transactions (as sender/receiver)
- companies -> transactions
- merchants -> transactions
- devices -> transactions
- ip_addresses -> transactions
- accounts -> login_events
- devices -> login_events
- ip_addresses -> login_events
- criminal_scenarios -> scenario_entities
- criminal_scenarios -> ground_truth
- ground_truth -> transactions (entity_type = TRANSACTION)

---

## 5. Canonical database contract summary

Primary keys:
- All dataset tables use synthetic surrogate or natural IDs as primary keys.
- Entity IDs are not personally identifying.

Foreign keys:
- All references are enforced logically in the system, even when exported CSVs are not always fully relationally normalized.

Normalization:
- The current simulator uses a practical relational CSV layout rather than a fully denormalized warehouse model.
- This structure is intentionally readable and suitable for PostgreSQL ingestion.

---

## 6. Contract freeze policy

After this contract is finalized:
- No new canonical columns are added.
- No canonical dataset is removed.
- No redefinition of key relationships is allowed without a version bump.
- Downstream PostgreSQL, Neo4j, and detection layers must be built against this contract.

This contract is the frozen schema boundary for the Synthetic Banking System.

---

## 7. Downstream usage rules

- PostgreSQL ingestion must map these datasets to tables using the exact column names above.
- Neo4j graph nodes and edges must derive from these entity tables.
- AML agents must consume only observable data and not ground truth during inference.
- Ground truth must only be used for evaluation and benchmarking.

---

## 8. Data minimization and realism guardrails

- Synthetic data only.
- No real customer identities, personal addresses, or real IP addresses.
- No private communications, user content, or sensitive device data.
- No social media or unauthorized personal intelligence.
- OSINT outputs are limited to corporate/publicly observable entities and listed risks.

---

## 9. Final statement

This dataset contract defines the stable synthetic banking data layer for the SBS platform. It is the foundation for PostgreSQL loading, Neo4j graph modeling, AML intelligence services, and downstream investigation workflows.

No further schema changes should be made unless a formal contract version bump is approved.
