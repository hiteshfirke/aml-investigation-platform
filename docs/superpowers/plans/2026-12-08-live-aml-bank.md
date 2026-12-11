# Live AML Bank Implementation Plan

> **Archive status (12 Dec 2026):** this implementation plan is complete and retained as a historical build record. Its checklist, proposed file structure, and task instructions describe the plan as written on 8 Dec; do not use them as current setup or API documentation. The delivered system and current limitations are summarized in [SYNOPSIS_STATUS.md](../../SYNOPSIS_STATUS.md), the root README, and [`backend/API_CONTRACT.md`](../../../backend/API_CONTRACT.md).

> **Original planning note:** the steps below were the proposed execution sequence. Checkbox states are preserved from that working plan and are not a current task list.

**Goal:** Replace the batch simulator with a continuously running AI-driven bank (learned normal behaviour + LLM-planned laundering schemes) whose bursty transaction stream is analysed live by the existing agents, with a live dashboard, demo controls, scorecard and realism check.

**Architecture:** Three processes meet in Postgres (spec approach C): `live.bank` writes one `COPY` batch per real second into a day-partitioned `live` schema (answer key into `labels`), `live.worker` polls new rows by `ingest_seq` cursor and runs the agents on sliding windows, and the FastAPI app serves windowed reads, SSE live push and controls. Neo4j holds aggregated account-pair edges.

**Tech Stack:** Python 3.14, pandas, numpy, SQLAlchemy 2 + psycopg 3 (`COPY`), neo4j driver, XGBoost, FastAPI (SSE via `StreamingResponse`), Ollama `qwen2.5:14b` over HTTP, React 19 + Vite + Tailwind.

**Spec:** `docs/superpowers/specs/2026-12-08-live-aml-bank-design.md`

## Global Constraints

- Population default ~150,000 customers / ~200,000 accounts; configurable.
- Time compression default 10× (1 real minute = 10 bank minutes); adjustable at runtime.
- Burst ceiling default 1,000 tx per real second; average ~70 tx/s emerges from population × activity curve.
- Worker cycle 3 s; window 72 bank hours.
- Retention 14 bank days; optional Parquet archive to `data/archive/` before dropping a partition.
- Bank pauses when free disk < 5 GB.
- Suspicious levels exactly: `off`, `low`, `normal`, `high`, `crime_wave`.
- Schemes complete within a configurable horizon, default 4 bank hours.
- LLM: Ollama `qwen2.5:14b`, URL from `AML_OLLAMA_URL` (default `http://127.0.0.1:11434`); never on the stream's hot path.
- Agents read only `live.*`; only the scorecard endpoint, scheme endpoint (behind the answer-key toggle), warm-up and evaluation scripts read `labels.*`.
- New tables only in schemas `live` and `labels`; existing `public` tables untouched.
- Datasets read from `data/` (gitignored); SAML-D (`data/saml_d/`) and PaySim (`data/paysim/`) optional — everything works without them.
- Currency INR everywhere in the UI.
- State-changing routes keep `STATE_CHANGING` (JSON-required guard) from `backend/app.py`.
- Tests never touch the developer's DB or Ollama: DB tests skip unless `AML_TEST_POSTGRES_URI` / `AML_TEST_NEO4J_URI` is set (existing pattern in `tests/test_postgres_live.py`); `tests/conftest.py` already points `AML_OLLAMA_URL` at a dead port.
- Never commit `data/`, `.env`, `outputs/`, `.claude/launch.json`. Commit only when the owner has authorised commits for this execution; never push. Work on a new branch `feat/live-bank`.
- Licence attribution for IBM (CDLA-Sharing-1.0), OpenSanctions (CC BY-NC), ICIJ (ODbL) in README.

## Review Focus

- **Fresh empty database** (bank never started, or just started): every API endpoint and every page returns/shows an empty state, never a 500 or blank crash. → test in Task 12 (`test_endpoints_on_empty_live_schema`) and checked in Task 14.
- **Ollama not running or slow**: the stream keeps flowing; schemes fall back to dataset templates; the Live page shows "LLM offline". → test in Task 6 (`test_plan_scheme_falls_back_when_llm_unreachable`) and Task 8 (`test_tick_never_waits_for_planner`).
- **LLM returns a bad plan** (accounts not in its pool, negative/zero amounts, steps beyond the horizon, invalid JSON): rejected, retried once, then template. → test in Task 6 (`test_validate_plan_rejects_foreign_accounts_and_bad_amounts`).
- **Bank restarted mid-scheme**: remaining steps resume from `labels.scheme_steps` at their bank times; already-emitted steps are not emitted twice. → test in Task 8 (`test_restart_resumes_pending_scheme_steps_once`).
- **Bad ingest payload** (duplicate IDs, missing fields, string amounts, far-future timestamps, >5,000 rows): 422 with per-row errors for invalid rows, duplicates silently ignored, oversize rejected whole. → tests in Task 9.

---

## File Structure

```
config/live.yaml                    live settings (defaults above)
live/__init__.py
live/config.py                      LiveConfig + load
live/db.py                          engine, migrate (schemas/tables/partitions), retention
live/writer.py                      Batch + write_batch (COPY → staging → INSERT ON CONFLICT)
live/profiles.py                    fit behaviour profiles from IBM/SAML-D/PaySim; IBM pattern parser
live/entities.py                    OpenSanctions + ICIJ loaders, NameIndex for OSINT
live/population.py                  bootstrap 150k customers/200k accounts with per-account profiles
live/clock.py                       BankClock (compression)
live/traffic.py                     arrival process + normal transaction generation
live/criminal.py                    LLM scheme planner, validation, templates, scheduler
live/graph.py                       Neo4j aggregated PAID edges + graph metrics for worker
live/bank.py                        Bank process (python -m live.bank)
live/ingest.py                      row validation for /api/ingest
live/worker.py                      Worker process (python -m live.worker)
live/scorecard.py                   live confusion matrix vs labels
live/realism.py                     realism report vs profiles
live/warmup.py                      headless warm-up + retrain (python -m live.warmup)
live/soak.py                        soak test (python -m live.soak)
backend/live_api.py                 APIRouter: control, stream (SSE), ingest, scorecard, realism, schemes, alerts
backend/services/_live.py           Window parsing + bounded SQL read helpers
backend/services/*.py               migrated from sim_id/CSV to window/Postgres
backend/app.py                      include router; remove generate/batch routes; window params
backend/agents/transaction_model.py add train_rows()
backend/agents/decision.py          add fit_rows()
frontend/src/api.js                 fetch helpers with window param (new)
frontend/src/pages/Live/LivePage.jsx (+ small components in same folder)
frontend/src/App.jsx                remove Generate + simulation picker, add window selector + Live route
scripts/start_live.sh               start bank, worker, api, frontend
tests/live/...                      one test file per live module
```

---

### Task 1: Config, schema migration, partitions, retention

**Files:**
- Create: `config/live.yaml`, `live/__init__.py`, `live/config.py`, `live/db.py`
- Test: `tests/live/test_config.py`, `tests/live/test_db.py`

**Interfaces:**
- Produces:
  - `LiveConfig` (frozen dataclass) fields: `postgres_uri: str` (env `AML_POSTGRES_URI` overrides), `customers: int = 150_000`, `accounts: int = 200_000`, `compression: float = 10.0`, `max_tps: int = 1000`, `retention_bank_days: int = 14`, `archive_dir: Path | None = Path("data/archive")`, `min_free_disk_gb: float = 5.0`, `worker_interval_s: float = 3.0`, `window_bank_hours: int = 72`, `scheme_horizon_bank_hours: float = 4.0`, `sanction_share: float = 0.002`, `offshore_share: float = 0.005`, `levels: dict[str, LevelSpec]`, `data_dir: Path = Path("data")`, `seed: int | None = None`.
  - `LevelSpec(plan_interval_s: float | None, controlled_share: float)`; defaults: off `(None, 0.0)`, low `(300, 0.002)`, normal `(120, 0.005)`, high `(45, 0.01)`, crime_wave `(15, 0.02)`.
  - `load_live_config(path: Path = Path("config/live.yaml")) -> LiveConfig`
  - `live.db.make_engine(cfg: LiveConfig) -> Engine`
  - `live.db.migrate(engine: Engine) -> None` — idempotent.
  - `live.db.ensure_partitions(engine, first_day: date, days: int) -> list[str]` (names created)
  - `live.db.drop_old_partitions(engine, before: date, archive_dir: Path | None) -> list[str]` (names dropped)
  - `live.db.main()`: `python -m live.db` runs `migrate` and `ensure_partitions` for today + 2 days.
  - Tables created by `migrate` (all `IF NOT EXISTS`):
    - `live.customers`, `live.accounts`, `live.devices`, `live.companies`, `live.beneficiaries` — columns = `aml_simulator/schema.py` lists for the same names, plus `live.accounts.profile JSONB`.
    - `live.account_payees(account_id, payee_account_id, kind, weight)`.
    - `live.transactions` — schema.py `transactions` columns + `ingest_seq BIGINT DEFAULT nextval('live.ingest_seq')`, `source TEXT`; `PARTITION BY RANGE (timestamp)`; PK `(transaction_id, timestamp)`; indexes `timestamp`, `sender_account_id`, `receiver_account_id`, `ingest_seq`.
    - `live.login_events` — schema.py columns, partitioned on `timestamp` the same way.
    - `live.agent_scores(entity_id, agent_name, score, result_data JSONB, bank_time, updated_at, PRIMARY KEY(entity_id, agent_name))`.
    - `live.alerts(alert_id, account_id UNIQUE, risk_level, probability, agents JSONB, first_seen_bank, last_seen_bank, status DEFAULT 'open', case_id)`.
    - `live.cases`, `live.investigations` — columns as today's `public` case/investigation tables, keyed by `alert_id` instead of `simulation_id`.
    - `live.worker_state(id=1, last_seq, last_cycle_at, lag_seq, lag_seconds)`.
    - `live.bank_control(id=1, running BOOL, level TEXT, compression FLOAT, bank_time TIMESTAMP, status JSONB)` — seeded with `running=false, level='normal', compression=10`.
    - `labels.schemes(scheme_id, typology, source, plan JSONB, plan_text, status, start_bank, end_bank)`, `labels.scheme_steps(scheme_id, step_no, due_bank, from_account, to_account, amount, channel, emitted BOOL, transaction_id)`, `labels.transaction_labels(transaction_id, scheme_id, reason)`, `labels.account_labels(account_id, reason, scheme_id, from_bank, to_bank)`.

- [ ] **Step 1: Write failing tests**
  - `test_defaults_match_spec`: `load_live_config(tmp_yaml_with_nothing)` → `customers == 150_000`, `compression == 10.0`, `max_tps == 1000`, `retention_bank_days == 14`, `min_free_disk_gb == 5.0`, `worker_interval_s == 3.0`, `window_bank_hours == 72`, `set(levels) == {"off","low","normal","high","crime_wave"}`, `levels["off"].plan_interval_s is None`.
  - `test_env_overrides_postgres_uri` (monkeypatch `AML_POSTGRES_URI`).
  - DB tests (skip without `AML_TEST_POSTGRES_URI`; each uses a throwaway schema suffix or drops `live`/`labels` in teardown):
    - `test_migrate_is_idempotent`: `migrate` twice, no error; `live.bank_control` has exactly 1 row.
    - `test_migrate_leaves_public_untouched`: create `public.sentinel(x int)` with one row, `migrate`, row still there.
    - `test_ensure_partitions_creates_daily_ranges`: 3 days → 3 names `transactions_YYYYMMDD` (+ logins); calling again creates none.
    - `test_drop_old_partitions_archives_then_drops`: insert 1 row in an old partition, drop with `archive_dir=tmp` → name returned, Parquet file exists with 1 row, partition gone.
- [ ] **Step 2: Run** `pytest tests/live/test_config.py tests/live/test_db.py -v` → FAIL (module not found).
- [ ] **Step 3: Implement** `config/live.yaml`, `live/config.py`, `live/db.py`. Archive with `pandas.read_sql` → `to_parquet` (pyarrow if installed, else write CSV.gz and say so in the log; add `pyarrow` to `requirements.txt`).
- [ ] **Step 4: Run** same command → PASS (DB tests run when `AML_TEST_POSTGRES_URI` set; run them once locally against a scratch DB).
- [ ] **Step 5: Commit** `feat(live): config, live/labels schema migration, partitions, retention`

### Task 2: Batch writer

**Files:**
- Create: `live/writer.py`
- Test: `tests/live/test_writer.py`

**Interfaces:**
- Consumes: `migrate`, `ensure_partitions` (Task 1).
- Produces:
  - `Batch` dataclass: `transactions: list[dict]`, `logins: list[dict]`, `transaction_labels: list[dict]`, `account_labels: list[dict]`, `scheme_steps_emitted: list[tuple[str, int, str]]` (scheme_id, step_no, transaction_id).
  - `write_batch(engine: Engine, batch: Batch, source: str = "generator") -> WriteResult` where `WriteResult(inserted: int, duplicates: int, seconds: float)`.
  - Behaviour: one DB transaction; `COPY` each list into a `TEMP ... ON COMMIT DROP` staging table, then `INSERT INTO live.transactions SELECT ... ON CONFLICT DO NOTHING`; labels and step flags in the same transaction.

- [ ] **Step 1: Write failing tests** (DB, skip without URI)
  - `test_write_batch_inserts_and_assigns_increasing_seq`: 3 tx → `inserted == 3`; `ingest_seq` strictly increasing in insert order.
  - `test_duplicate_transaction_ids_ignored`: write same batch twice → second `inserted == 0, duplicates == 3`, table count 3.
  - `test_labels_rollback_with_data`: batch whose `transaction_labels` has a row violating NOT NULL → raises; `live.transactions` count unchanged (atomic).
  - `test_1000_rows_under_one_second`: 1,000 synthetic rows → `seconds < 1.0`.
- [ ] **Step 2: Run** `pytest tests/live/test_writer.py -v` → FAIL.
- [ ] **Step 3: Implement** `write_batch` using `psycopg` `cursor.copy()` via `engine.raw_connection()`.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(live): atomic COPY batch writer with dedupe`

### Task 3: Behaviour profiles from real datasets

**Files:**
- Create: `live/profiles.py`
- Test: `tests/live/test_profiles.py` (uses small fixture CSVs written in the test, never `data/`)

**Interfaces:**
- Produces:
  - `Profiles` dataclass, JSON-serialisable: `amount_log_quantiles: dict[str, list[float]]` (101 quantiles of ln(INR amount) per channel), `hourly_weights: list[float]` (24, sum 1), `weekday_weights: list[float]` (7, sum 1), `channel_mix: dict[str, float]`, `out_degree_quantiles: list[float]` (101), `tx_per_account_day: float`, `cross_border_share: float`, `high_risk_countries: list[str]`, `mobile_money_mix: dict[str, float] | None`, `sources: list[str]`.
  - `fit_ibm(trans_csv: Path, max_rows: int = 2_000_000) -> dict` — normal rows only (`Is Laundering == 0`).
  - `fit_saml_d(dir: Path) -> dict | None`, `fit_paysim(dir: Path) -> dict | None` — `None` when the folder has no CSV.
  - `build_profiles(data_dir: Path) -> Profiles`; `save_profiles(p, path=Path("models/live_profiles.json"))`; `load_profiles(path) -> Profiles`.
  - `parse_ibm_patterns(path: Path) -> list[PatternExample]`; `PatternExample(typology: str, steps: list[dict])`, each step `{offset_minutes, from_idx, to_idx, amount_inr, channel}` with accounts replaced by indices in order of appearance.
  - `to_inr(amount: float, currency: str) -> float` — fixed table in module (`USD_RATES`: IBM currency names → USD) × `USD_TO_INR = 83.0`, then `INR_SCALE`.
  - Constants: IBM `Payment Format` → project channel map `{"ACH": "NEFT", "Wire": "RTGS", "Credit Card": "CARD", "Cheque": "CHEQUE", "Cash": "CASH", "Reinvestment": "INTERNAL", "Bitcoin": "CRYPTO"}`; `INR_TARGET_MEDIAN = 1_500.0` — rescale in log space so the overall median maps to this, preserving spread.
- Module also has `main()`: `python -m live.profiles` builds and saves from `data/`, prints sources used.

- [ ] **Step 1: Write failing tests**
  - `test_fit_ibm_ignores_laundering_rows_and_normalises_weights`: fixture of 6 rows (2 laundering at hour 3) → `hourly_weights[3] == 0`, `sum(hourly_weights) == pytest.approx(1)`.
  - `test_amounts_rescaled_to_target_median`: built profiles → `exp(median of all quantile-50s weighted by channel_mix)` within 10 % of 1,500.
  - `test_optional_datasets_absent_is_fine`: `build_profiles(tmp_with_only_ibm).sources == ["ibm"]`.
  - `test_parse_ibm_patterns_reads_typology_and_indices`: fixture text with a `FAN-OUT` block of 3 lines → `typology == "FAN-OUT"`, 3 steps, `from_idx == 0` for all, distinct `to_idx`.
  - `test_to_inr_known_and_unknown_currency`: `to_inr(1, "US Dollar") > 0`; unknown currency raises `ValueError`.
- [ ] **Step 2: Run** `pytest tests/live/test_profiles.py -v` → FAIL.
- [ ] **Step 3: Implement.** Read IBM with pandas in chunks (`usecols`, `dtype=str` for bank IDs); quantiles via `numpy.quantile`.
- [ ] **Step 4: Run** → PASS. Then run `python -m live.profiles` on the real `data/` once; confirm `models/live_profiles.json` written and `sources` includes `ibm`.
- [ ] **Step 5: Commit** (include `models/live_profiles.json`) `feat(live): fit behaviour profiles from IBM/SAML-D/PaySim`

### Task 4: Real-world entities and OSINT name index

**Files:**
- Create: `live/entities.py`
- Test: `tests/live/test_entities.py` (fixture CSVs in test)

**Interfaces:**
- Produces:
  - `load_sanctions(csv: Path, limit: int, prefer_country: str = "in") -> list[dict]` — rows `{entity_id, name, kind, countries, source:"opensanctions", sanctioned: True}`; only schemas `Person`, `Organization`, `Company`, `LegalEntity`; India-linked first.
  - `load_offshore(icij_dir: Path, limit: int) -> list[dict]` — `{entity_id, name, jurisdiction, source:"icij", officers: [names], intermediary: name|None}` using `relationships.csv` to attach officers/intermediaries.
  - `normalise_name(name: str) -> str` (casefold, strip punctuation, collapse spaces, drop company suffixes `ltd limited inc corp llc sa`).
  - `NameIndex.build(sanctions_csv: Path, icij_dir: Path) -> NameIndex`; `NameIndex.match(name: str) -> list[Hit]`; `Hit(source, entity_id, matched_name)`. Exact match on normalised name (dict lookup); built once at worker start.

- [ ] **Step 1: Write failing tests**
  - `test_sanctions_prefers_india_and_filters_schema` (fixture: 1 CryptoWallet, 1 Person `in`, 1 Person `ru`; limit 1 → the `in` Person).
  - `test_offshore_attaches_officers_and_intermediary`.
  - `test_name_index_matches_suffix_and_case_variants`: index has "ACME HOLDINGS LIMITED" → `match("Acme Holdings Ltd.")` returns 1 hit; `match("Acme")` returns none.
- [ ] **Step 2: Run** `pytest tests/live/test_entities.py -v` → FAIL.
- [ ] **Step 3: Implement** (pandas `usecols`, chunked for ICIJ).
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(live): OpenSanctions/ICIJ loaders and OSINT name index`

### Task 5: Population bootstrap

**Files:**
- Create: `live/population.py`
- Test: `tests/live/test_population.py`

**Interfaces:**
- Consumes: `Profiles` (Task 3), `load_sanctions`, `load_offshore` (Task 4), existing Faker `en_IN` usage patterns in `aml_simulator/generators/customers.py`, `accounts.py`.
- Produces:
  - `bootstrap_population(cfg: LiveConfig, profiles: Profiles, sanctions: list[dict], offshore: list[dict], rng: np.random.Generator) -> dict[str, pd.DataFrame]` with keys `customers, accounts, devices, companies, beneficiaries, account_payees`.
  - Each `accounts.profile` JSON: `{activity_per_day: float, home_hours_shift: int, salary_day: int|None, rent_day: int|None, mobile_money: bool, controlled: bool}`; `activity_per_day` sampled so the population mean equals `profiles.tx_per_account_day` (clipped to 0.2–20).
  - `account_payees`: per account, regular payee count sampled from `out_degree_quantiles`; kinds `family, rent, utility, merchant, employer`; weights sum to 1 per account.
  - Beneficiaries/companies: `round(sanction_share × accounts)` sanctioned names and `round(offshore_share × accounts)` offshore entities included, flagged in a column `real_source` (`opensanctions|icij|null`). Sanction *status* is not a column agents can read — `beneficiaries` holds name and country only; the answer key records exposure.
  - `ensure_population(engine, cfg, profiles, sanctions, offshore, rng) -> int` — writes with `COPY` only if `live.customers` is empty; returns customer count.

- [ ] **Step 1: Write failing tests**
  - `test_counts_and_mean_activity` with `customers=2_000, accounts=2_600`: counts exact; mean `activity_per_day` within 10 % of `profiles.tx_per_account_day`.
  - `test_payee_weights_sum_to_one_per_account`.
  - `test_real_entities_share`: sanctioned + offshore rows ≈ shares × accounts (± 1).
  - `test_bootstrap_150k_under_60s` (marked `slow`, skipped by default via `-m "not slow"` in `pytest.ini`/`pyproject`): full default size completes < 60 s.
  - DB: `test_ensure_population_runs_once`.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** vectorised with numpy/pandas (no per-row Faker for 150k — sample from pre-generated name pools of ~5k first/last names).
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(live): bootstrap 150k-customer bank population`

### Task 6: LLM criminal planner

**Files:**
- Create: `live/criminal.py`
- Test: `tests/live/test_criminal.py`

**Interfaces:**
- Consumes: `PatternExample` (Task 3), offshore entities (Task 4).
- Produces:
  - `Step(offset_minutes: float, from_account: str, to_account: str, amount_inr: float, channel: str)`; `Scheme(scheme_id: str, typology: str, steps: list[Step], plan_text: str, source: Literal["llm","template"])`.
  - `TYPOLOGIES = ("FAN-OUT","FAN-IN","CYCLE","SCATTER-GATHER","GATHER-SCATTER","STACK","RANDOM","BIPARTITE","MULE-RING","LAYERING")` — first eight from IBM patterns.
  - `examples` = `parse_ibm_patterns` output plus, when `data/saml_d/` exists, one `PatternExample` per SAML-D suspicious typology built by `live.profiles.saml_d_examples(dir) -> list[PatternExample]` (add to Task 3, returns `[]` when absent).
  - `build_prompt(examples: list[PatternExample], pool: list[str], shell: dict | None, horizon_minutes: float) -> str` — asks for JSON `{typology, plan_text, steps:[{offset_minutes, from, to, amount_inr, channel}]}`.
  - `validate_plan(raw: dict, pool: set[str], horizon_minutes: float, channels: set[str]) -> Scheme` — raises `PlanError` if: not dict / missing keys; any account outside `pool`; amount ≤ 0 or > 5 crore; offset < 0 or > horizon; channel unknown; fewer than 3 steps or more than 60.
  - `ollama_json(prompt: str, timeout_s: float = 120) -> dict` — `POST {AML_OLLAMA_URL}/api/generate` with `model=qwen2.5:14b, format=json, stream=false`; raises `PlannerUnavailable` on connection error/timeout.
  - `template_scheme(example: PatternExample, pool: list[str], horizon_minutes: float, rng) -> Scheme` — maps indices to pool accounts, rescales offsets into horizon, jitters amounts ±15 %.
  - `plan_scheme(llm: Callable[[str], dict], examples, pool, shell, horizon_minutes, rng) -> Scheme` — call, validate; on `PlanError` retry once; on second failure or `PlannerUnavailable` → `template_scheme`.

- [ ] **Step 1: Write failing tests** (LLM is a stub callable)
  - `test_validate_plan_rejects_foreign_accounts_and_bad_amounts`: parametrised cases (account not in pool, amount 0, amount −5, offset > horizon, channel "TELEPORT", 2 steps, non-JSON-dict) → `PlanError`.
  - `test_valid_llm_plan_used`: stub returns a valid plan → `source == "llm"`, steps match.
  - `test_retry_once_then_template`: stub returns invalid twice → called exactly 2 times, `source == "template"`.
  - `test_plan_scheme_falls_back_when_llm_unreachable`: real `ollama_json` with conftest's dead URL → `source == "template"` within 5 s.
  - `test_template_scheme_stays_in_horizon_and_pool`.
  - `test_prompt_contains_examples_pool_and_horizon`.
- [ ] **Step 2: Run** `pytest tests/live/test_criminal.py -v` → FAIL.
- [ ] **Step 3: Implement** (HTTP via `httpx`, already a dependency).
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(live): LLM scheme planner with validation and template fallback`

### Task 7: Clock, traffic and normal transactions

**Files:**
- Create: `live/clock.py`, `live/traffic.py`
- Test: `tests/live/test_traffic.py`

**Interfaces:**
- Consumes: `Profiles`, population frames (Task 5).
- Produces:
  - `BankClock(start: datetime, compression: float, now_fn=time.monotonic)`; `.now() -> datetime`; `.set_compression(x: float)` keeps bank time continuous.
  - `expected_per_second(profiles, total_activity_per_day: float, bank_time: datetime, compression: float) -> float` = `total_activity_per_day / 86400 × compression × 24·hourly_weights[h] × 7·weekday_weights[d] × calendar_factor(bank_time)`.
  - `calendar_factor(bank_time) -> float`: 3.0 on day 1 between 09:00–13:00 (salary), 2.0 on the last 2 days of month, else 1.0.
  - `burst_count(expected: float, rng, max_tps: int) -> int` — `Poisson(expected × B)` with `B ~ LogNormal(0, 0.6)` and a 1 % chance of a spike `× U(5, 15)`; clipped to `max_tps`.
  - `TrafficModel(population: dict[str, pd.DataFrame], profiles: Profiles, rng)`; `.generate(n: int, bank_from: datetime, bank_to: datetime) -> tuple[list[dict], list[dict]]` (transactions, logins) — senders drawn ∝ `activity_per_day × hour-shifted activity`; receiver from the sender's `account_payees` with probability 0.9, else a random account; amount from the sender's channel quantiles (with salary/rent fixed amounts on their days); rows use `aml_simulator/schema.py` transaction columns; ~1 login per 3 transactions from the account's devices.

- [ ] **Step 1: Write failing tests**
  - `test_clock_compression_10x`: fake `now_fn` advancing 6 s → bank advanced 60 s; `set_compression(20)` then 6 s → +120 s more, no jump.
  - `test_expected_rate_for_default_population`: activity 200,000 × 3/day, compression 10, flat weights → ≈ 69.4 tx/s.
  - `test_burst_count_never_exceeds_max_and_varies`: 10,000 draws at expected 70 → max ≤ 1000, std > 20, some draw ≥ 300.
  - `test_generated_rows_follow_payees_and_schema`: ≥ 85 % of receivers are in the sender's payees; columns == schema list; all timestamps within `[bank_from, bank_to)`; amounts > 0.
- [ ] **Step 2: Run** `pytest tests/live/test_traffic.py -v` → FAIL.
- [ ] **Step 3: Implement** vectorised (numpy choice over precomputed CDFs; no per-row Python loops beyond list construction).
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(live): bank clock and learned bursty traffic model`

### Task 8: Neo4j edges and the bank process

**Files:**
- Create: `live/graph.py`, `live/bank.py`
- Test: `tests/live/test_bank.py`, `tests/live/test_graph.py`

**Interfaces:**
- Consumes: Tasks 1–7.
- Produces:
  - `live.graph.LiveGraph(uri, user, password)`; `.update_edges(rows: list[dict]) -> None` — aggregate rows per (sender, receiver) in Python, then one `UNWIND` `MERGE (a:LiveAccount {id})-[r:PAID]->(b:LiveAccount {id}) SET r.count = coalesce(r.count,0)+x.count, r.total = coalesce(r.total,0)+x.total, r.last_time = x.last_time`; `.metrics(account_ids: list[str]) -> dict` returning the same shape `backend/agents/runner._neo4j_metrics` returns today (`{"hotspots": [...]}`) for those accounts. Credentials from `.env` keys used today (`AML_NEO4J_URI`, `AML_NEO4J_USER`, `AML_NEO4J_PASSWORD`).
  - `SchemeScheduler(engine)`: `.add(scheme: Scheme, start_bank: datetime)` persists to `labels.schemes` + `labels.scheme_steps`; `.due(until_bank: datetime) -> list[tuple[Scheme step rows]]` returns unemitted steps with `due_bank < until_bank`; on construction loads pending steps from DB (resume after restart).
  - `Bank(cfg, engine, graph: LiveGraph | None, planner: Callable[..., Scheme], rng)`; `.tick() -> TickStats(count, scheme_steps, wrote_seconds, dropped, paused_reason)`; `.planner_status -> "online"|"offline"`.
  - Each tick: read `live.bank_control`; if not running or disk < threshold → write `status` and return; compute `n = burst_count(...)`; `TrafficModel.generate`; append due scheme steps as transactions + `transaction_labels` + `account_labels` (+ sanctions-exposure account labels for normal transactions paying a sanctioned beneficiary); `write_batch`; `graph.update_edges`; update `bank_control.bank_time` and `status` JSON (`tps`, `planner`, `last_scheme_id`, `dropped`).
  - Planner runs in a background thread on `LevelSpec.plan_interval_s`; picks a pool of `controlled` accounts (size from `controlled_share`, ≥ 5) and optionally one offshore shell; never blocks `tick`.
  - Back-pressure: if a tick's write took > 1 s, the next tick generates `n` for the elapsed real time but caps at `max_tps` and counts the excess in `dropped`.
  - Hourly (bank time): `ensure_partitions` for the next 2 bank days and `drop_old_partitions` past retention.
  - `main()`: `python -m live.bank` — migrate, load profiles/entities, `ensure_population`, loop `tick()` once per real second; SIGINT exits cleanly after the current batch.

- [ ] **Step 1: Write failing tests** (DB tests skip without URI; graph tests skip without `AML_TEST_NEO4J_URI`; planner stubbed)
  - `test_tick_writes_batch_and_labels_scheme_steps`: control running, one scheme with 3 steps all due → tx count ≥ 3, 3 `transaction_labels` rows, step rows `emitted = true`.
  - `test_paused_bank_writes_nothing`.
  - `test_low_disk_pauses_with_reason` (monkeypatch free-disk function to 1 GB) → `paused_reason == "low_disk"`, status JSON says so.
  - `test_tick_never_waits_for_planner`: planner stub sleeps 10 s; `tick()` returns in < 1.5 s.
  - `test_restart_resumes_pending_scheme_steps_once`: schedule 4 steps, tick until 2 emitted, build a new `Bank` (new scheduler from DB), tick past end → each step's transaction appears exactly once (4 total).
  - `test_sanctioned_beneficiary_payment_labels_account`.
  - Graph: `test_update_edges_aggregates_counts`: two rows A→B → one `PAID` edge `count=2`, `total` = sum.
- [ ] **Step 2: Run** `pytest tests/live/test_bank.py tests/live/test_graph.py -v` → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** → PASS. Manual: `python -m live.bank` against local Postgres for 60 s; `SELECT count(*), max(ingest_seq) FROM live.transactions` grows; log shows tx/s varying.
- [ ] **Step 5: Commit** `feat(live): bank process with scheme scheduler, Neo4j edges, back-pressure`

### Task 9: Ingest API

**Files:**
- Create: `live/ingest.py`, `backend/live_api.py` (router, first endpoint)
- Modify: `backend/app.py` (`app.include_router(live_router)`)
- Test: `tests/live/test_ingest.py`

**Interfaces:**
- Consumes: `write_batch` (Task 2).
- Produces:
  - `validate_rows(rows: list[Any], now_bank: datetime) -> tuple[list[dict], list[dict]]` (valid, errors `{index, field, message}`). Rules: required `transaction_id, timestamp, sender_account_id, receiver_account_id, amount, currency, channel`; `amount` numeric > 0 (string numerals rejected); `currency` in `{"INR"}` plus configured list; `timestamp` ISO-8601 and ≤ `now_bank + 1 day`; unknown extra keys ignored.
  - `POST /api/ingest/transactions` (STATE_CHANGING) body `{"transactions": [...]}`: > 5,000 rows → 413; any invalid → 422 `{"errors": [...], "accepted": 0}` (whole batch rejected so callers fix and resend); else 200 `{"accepted": inserted, "duplicates": n}`; written with `source="ingest_api"`.
  - `scripts/replay_csv.py <csv> --rate N` posts rows from an IBM-format or schema-format CSV (converts IBM rows with `to_inr` and channel map).

- [ ] **Step 1: Write failing tests** (FastAPI `TestClient`; `write_batch` monkeypatched to a recorder)
  - `test_ingest_accepts_valid_batch`.
  - `test_ingest_rejects_string_amount_missing_field_future_time` → 422 with three errors at the right indices.
  - `test_ingest_oversize_413`.
  - `test_ingest_duplicates_reported_not_errors` (recorder returns `duplicates=2`).
  - `test_ingest_requires_json` → 415 for form content type.
- [ ] **Step 2: Run** `pytest tests/live/test_ingest.py -v` → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(live): validated ingest endpoint and CSV replay script`

### Task 10: AML worker

**Files:**
- Create: `live/worker.py`
- Modify: `backend/agents/scoring.py` only if an agent needs a parameter for windowed input (keep existing signatures working; add keyword args with defaults)
- Test: `tests/live/test_worker.py`

**Interfaces:**
- Consumes: agent functions in `backend/agents/scoring.py` (`ml_transaction_agent`, `transaction_agent`, `behavior_agent`, `anomaly_agent`, `graph_agent`, `similarity_agent`, `osint_agent`, `scenario_agent`), `decision.decision_agent`/`decision.load`, `transaction_model.load`, `llm_investigator.generate`, `NameIndex` (Task 4), `LiveGraph.metrics` (Task 8).
- Produces:
  - `fetch_new(conn, after_seq: int, limit: int = 50_000) -> list[dict]`.
  - `window_rows(conn, accounts: list[str], since_bank: datetime) -> list[dict]` — transactions where sender or receiver in `accounts` and `timestamp >= since_bank` (use `= ANY(:accounts)` on indexed columns).
  - `run_cycle_agents(new_rows, window, accounts, logins, companies, beneficiaries, graph_metrics, name_index, model, weights) -> list[dict]` — returns result dicts in the existing `_result` shape. ML scores only `new_rows`; window agents run on `window` and keep results only for touched accounts; OSINT uses `name_index` on new counterparties (beneficiary/company names).
  - `Worker(cfg, engine, graph, name_index)`; `.cycle() -> CycleStats(new_rows, accounts_touched, alerts_opened, seconds, lag_seq)`.
  - Cycle order: read `last_seq`; `fetch_new`; if none → update `last_cycle_at`, return; compute touched accounts; `window_rows` since `bank_time − window_bank_hours`; run agents; upsert `live.agent_scores` (ON CONFLICT (entity_id, agent_name) DO UPDATE); Decision → for each account at `High` upsert `live.alerts` (new → `status='open'`, `first_seen_bank`); enqueue new alerts for the investigator thread; **then** write `last_seq = max(ingest_seq)` in the same transaction as scores/alerts.
  - Investigator thread: one alert at a time → `llm_investigator.generate(case)` → `live.investigations`; failures logged, alert stays open.
  - Errors (DB connection lost): log, sleep `min(30, 2**n)` s, retry; cursor not advanced.
  - `main()`: `python -m live.worker` loops `cycle()` every `worker_interval_s`.

- [ ] **Step 1: Write failing tests**
  - Pure: `test_run_cycle_agents_scores_only_new_rows_for_ml` (stub model counts calls); `test_window_agents_limited_to_touched_accounts`; `test_osint_hit_from_name_index`.
  - Pure: `test_agents_never_query_labels`: run `run_cycle_agents` and `Worker.cycle` with a SQLAlchemy `before_cursor_execute` listener → no statement contains `labels.`.
  - DB: `test_cycle_advances_cursor_only_after_results`: make `upsert_scores` raise → `last_seq` unchanged; then succeed → `last_seq == max seq`.
  - DB: `test_high_account_opens_one_alert` (decision stub returns High twice across two cycles) → one alert row, `last_seen_bank` updated.
  - DB: `test_catch_up_processes_backlog_in_chunks`: 120,000 rows backlog with `limit=50_000` → three cycles reach `lag_seq == 0`.
- [ ] **Step 2: Run** `pytest tests/live/test_worker.py -v` → FAIL.
- [ ] **Step 3: Implement.** Profile a cycle at 70 tx/s × 3 s; if any agent exceeds 1 s on the 72-hour window for touched accounts, give it per-account incremental state (spec 6.1) — note which in the commit message.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(live): AML worker with cursor, windowed agents, alerts, investigator queue`

### Task 11: Scorecard, realism, warm-up and retrain

**Files:**
- Create: `live/scorecard.py`, `live/realism.py`, `live/warmup.py`
- Modify: `backend/agents/transaction_model.py` (add `train_rows`), `backend/agents/decision.py` (add `fit_rows`)
- Test: `tests/live/test_scorecard.py`, `tests/live/test_realism.py`, `tests/test_transaction_model.py`, `tests/test_decision.py` (add cases)

**Interfaces:**
- Produces:
  - `scorecard(conn, since_bank: datetime) -> dict` → `{"agents": {agent: {"tp","fp","fn","tn","precision","recall","f1"}}, "positives": int, "accounts": int, "schemes": {"planned","caught"}}`. Unit: account. Positive = any `labels.account_labels` row overlapping the window. Predicted positive per agent = `agent_scores.score ≥` that agent's threshold (decision: level `High`). Accounts only from `source='generator'` traffic.
  - `realism_report(conn, profiles: Profiles, since_bank: datetime) -> dict` → `{"overall": 0–100, "metrics": {"amounts": {"ks": float, "score": float}, "hourly": {...}, "channel_mix": {...}, "out_degree": {...}, "tx_per_account_day": {...}}}`. Score per metric = `100 × (1 − distance)` with KS for distributions and total-variation distance for mixes; overall = mean.
  - `transaction_model.train_rows(transactions: list[dict], accounts: list[dict], labels: set[str], kind="xgboost") -> dict` (same bundle shape as `train`); `decision.fit_rows(results: list[dict], transactions: list[dict], positives: set[str]) -> dict` (same weights shape as today's file).
  - `python -m live.warmup --bank-days 7`: runs `Bank` headless with a fake clock at maximum speed (no sleeping), cycling levels `normal→high→crime_wave→low`, LLM used for at most 20 plans then templates; runs `Worker` cycles to produce scores; trains with `train_rows`/`fit_rows`; writes `models/transaction_model.json`, `models/transaction_model.meta.json`, `models/decision_weights.json`; prints the scorecard.

- [ ] **Step 1: Write failing tests**
  - `test_scorecard_counts_account_level`: fixture labels {A,B}, decision High {A,C} → decision tp 1, fp 1, fn 1.
  - `test_scorecard_excludes_ingest_api_accounts`.
  - `test_realism_identical_distribution_scores_near_100` and `test_realism_uniform_amounts_scores_low` (< 60).
  - `test_train_rows_matches_train_shape` (bundle keys equal to `train` output keys).
  - `test_fit_rows_produces_loadable_weights` (`decision.load` on saved file works, `level()` returns a valid level).
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** → PASS. Run `python -m live.warmup --bank-days 7` locally; record decision precision/recall in the commit message.
- [ ] **Step 5: Commit** (include `models/*.json`) `feat(live): scorecard, realism report, warm-up retraining`

### Task 12: Live API — control, SSE stream, scorecard, realism, schemes, alerts

**Files:**
- Modify: `backend/live_api.py`, `backend/app.py`
- Test: `tests/live/test_live_api.py`

**Interfaces:**
- Produces (all under `/api/live`):
  - `GET /control` → `{running, level, compression, bank_time, status}`; `PUT /control` (STATE_CHANGING) body any subset of `{running: bool, level: one of 5, compression: 1–60}` → 422 outside these.
  - `GET /stream` → `text/event-stream`; every 1 s an event `tick` `{bank_time, tps, volume_inr, recent: [≤20 tx], worker_lag_s, bank_status, planner}`, and event `alert` per alert opened since last event. Reads only `live.*`.
  - `GET /alerts?status=open&limit=100`, `GET /alerts/{alert_id}` (with scores per agent and investigation if any).
  - `GET /scorecard?window=24h` → `scorecard()`.
  - `GET /realism?window=24h` → `realism_report()`.
  - `GET /schemes?reveal=true` and `GET /schemes/{scheme_id}?reveal=true` — 403 unless `reveal=true` (the UI's answer-key toggle sets it); returns plan, steps, linked alert ids.
  - `Window` parsing in `backend/services/_live.py`: `parse_window(value: str) -> timedelta | None` accepting `1h, 24h, 7d, all`; anything else → 422; `since_bank(conn, window) -> datetime | None` uses `bank_control.bank_time`.

- [ ] **Step 1: Write failing tests** (TestClient against `AML_TEST_POSTGRES_URI`; skip without)
  - `test_put_control_validates_level_and_compression`.
  - `test_stream_emits_tick_event` (read first event from the streaming response, parse JSON, keys present).
  - `test_schemes_hidden_without_reveal` → 403.
  - `test_endpoints_on_empty_live_schema`: after `migrate` only, every `/api/live/*` GET and every migrated read endpoint (Task 13) returns 200 with empty/zero payloads.
  - Pure: `test_parse_window_values`.
- [ ] **Step 2: Run** `pytest tests/live/test_live_api.py -v` → FAIL.
- [ ] **Step 3: Implement** SSE with `StreamingResponse(async generator)`; DB reads via `run_in_threadpool`.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(api): live control, SSE stream, alerts, scorecard, realism, schemes`

### Task 13: Migrate read endpoints from simulations to live windows; remove batch mode

**Files:**
- Modify: `backend/app.py`, `backend/services/population_service.py`, `transaction_service.py`, `behavior_service.py`, `drift_service.py`, `network_service.py`, `case_service.py`, `investigation_service.py`, `scenario_service.py`, `reporting_service.py`, `report_service.py`, `validation_service.py`, `backend/agents/runner.py`, `backend/API_CONTRACT.md`
- Test: update `tests/test_dashboard_api.py`, `tests/test_investigation_api.py`; add `tests/live/test_services_live.py`

**Interfaces:**
- Consumes: `parse_window`, `since_bank` (Task 12).
- Produces:
  - Every existing read route keeps its path but replaces `sim_id` (query or path) with `window` (default `24h`). Routes with `{sim_id}` in the path move to the same path without it (e.g. `/api/simulations/{sim_id}/investigation-cases/{case_id}` → `/api/investigation-cases/{case_id}`).
  - Service functions take `(engine, window: timedelta | None, ...)` and aggregate in SQL (`GROUP BY`, `LIMIT`); no function returns more than 5,000 rows; population/geography/age/income endpoints read `live.customers`/`live.accounts` (not windowed).
  - Drift: periods = consecutive bank days in the window (replaces simulator drift periods); same metric keys as today's `_period_metrics`.
  - Investigation cases: grouped from `live.alerts` (same grouping logic as today's results grouping); analyst cases `POST /api/cases {alert_id}` → `live.cases`; narrative/STR endpoints use `live.investigations`.
  - Scenario endpoints → answer-key data: require `reveal=true` like `/api/live/schemes`.
  - Removed: `POST /api/simulations/generate`, `POST /api/simulations/{sim_id}/agents/run`, `GET /api/simulations`, `/api/simulations/{sim_id}/report`, `/files/{name}`, `/transactions/stream` (superseded by `/api/live/stream`), `/api/validation/*` and `/api/reports/*` (superseded by `/api/live/realism` and `/api/live/scorecard`). `backend/agents/runner.run_agents` and its batch reads are deleted; `get_agent_results`/`get_agent_runs`/`get_investigation` read `live.agent_scores`/`live.alerts`.
  - `API_CONTRACT.md` updated to the new routes.

- [ ] **Step 1: Update/write failing tests**: each kept route called with `?window=24h` against a fixture-loaded `live` schema returns the same top-level keys as before (assert key sets per route, table-driven); removed routes → 404; `test_no_response_exceeds_5000_rows`.
- [ ] **Step 2: Run** `pytest tests/test_dashboard_api.py tests/test_investigation_api.py tests/live/test_services_live.py -v` → FAIL.
- [ ] **Step 3: Implement** service by service (one commit per 2–3 services is fine).
- [ ] **Step 4: Run** full suite `pytest -q` → PASS (tests that only exercised the deleted batch simulator are removed in the same commit as the code they test, listed in the commit message).
- [ ] **Step 5: Commit** `refactor(api): serve all reads from live windows; remove batch simulation endpoints`

### Task 14: Frontend — Live page, window selector, remove Generate

**Files:**
- Create: `frontend/src/api.js`, `frontend/src/pages/Live/LivePage.jsx`, `frontend/src/pages/Live/ControlPanel.jsx`, `frontend/src/pages/Live/LiveFeed.jsx`, `frontend/src/pages/Live/AlertStream.jsx`, `frontend/src/pages/Live/Scorecard.jsx`, `frontend/src/pages/Live/RealismCard.jsx`, `frontend/src/pages/Live/SchemePanel.jsx`
- Modify: `frontend/src/App.jsx`, every page listed by `grep -rln "sim_id\|simulationId\|simulation_id" frontend/src` (OverviewPage, PopulationPage, TransactionPage, BehaviorPage, AgentIntelligencePage, CaseManagementPage, NotificationsMenu, MoneyTrailPage)

**Interfaces:**
- Consumes: Task 12/13 routes.
- Produces:
  - `api.js`: `getJSON(path, {window})`, `putJSON(path, body)`, `openLiveStream(onTick, onAlert) -> () => void` (EventSource; reconnects on error with 3 s delay).
  - App: Live is the default route; header gets a window selector (`1h | 24h | 7d | all`, default `24h`) passed to every page; Generate button, simulation picker and "Run agents" button removed.
  - LivePage: status bar (running/paused, bank time, tx/s, worker lag, planner online/offline, paused reason e.g. low disk), ControlPanel (start/pause, five level buttons, speed 1×–60×), LiveFeed (last 20 tx, amounts in INR), AlertStream, Scorecard (per-agent precision/recall/F1 + "caught X of Y schemes"), RealismCard (overall + per metric), SchemePanel behind "Show answer key" toggle (off by default) pairing each plan with its alert.
  - Empty states on every page when there is no data yet ("Bank not started — press Start on the Live page").

- [ ] **Step 1: Build check** `cd frontend && npm run build` → must succeed after each sub-step.
- [ ] **Step 2: Implement** `api.js` + Live page components.
- [ ] **Step 3: Migrate** each existing page to `window`; remove Generate/picker.
- [ ] **Step 4: Verify in browser** (dev server via `.claude/launch.json`): with bank + worker running — feed scrolls, tx/s varies, switching to `crime_wave` produces alerts within ~2 bank hours, scorecard updates, toggle reveals plans; with nothing running and an empty DB — every page shows its empty state, no console errors. Screenshot the Live page as proof.
- [ ] **Step 5: Commit** `feat(ui): live dashboard, window selector, remove batch Generate`

### Task 15: Start script, soak test, docs

**Files:**
- Create: `scripts/start_live.sh`, `live/soak.py`
- Modify: `README.md`, `.gitignore` (add `data/archive/` if not covered), `requirements.txt`
- Test: `live/soak.py` is itself the check

**Interfaces:**
- Produces:
  - `scripts/start_live.sh`: checks Postgres (`nc -z localhost 5432`), Neo4j, Ollama (warn only); runs `python -m live.db` (migrate), builds profiles if `models/live_profiles.json` missing, starts bank, worker, `uvicorn backend.app:app`, `npm run dev`; traps Ctrl-C to stop all.
  - `python -m live.soak --seconds 300 --tps 1000`: forces `max_tps` for every tick (bursts disabled), runs bank + worker, then asserts: rows in `live.transactions` for the run == rows emitted; zero duplicate `transaction_id`; worker `lag_seq == 0` within 60 s after the bank stops; free disk delta within the expected bound; `GET /api/live/stream` first tick < 2 s and `/api/transactions/summary?window=1h` < 1 s during the run. Prints a JSON receipt.
  - README: how to run live mode, how to connect a real bank (`/api/ingest/transactions` + replay script), datasets and licences with attribution, Kaggle download note for SAML-D/PaySim.

- [ ] **Step 1: Write** `live/soak.py` with the assertions above.
- [ ] **Step 2: Run** `python -m live.soak --seconds 300 --tps 1000` against local Postgres → all assertions pass; keep the JSON receipt.
- [ ] **Step 3: Write** `scripts/start_live.sh`, README sections.
- [ ] **Step 4: Run** `./scripts/start_live.sh` from a clean `live` schema (drop `live`, `labels` first) → dashboard up, bank streaming within 2 minutes (profiles + population bootstrap included).
- [ ] **Step 5: Run** full `pytest -q` → PASS; then independent review (`/code-review` or `pr-review-toolkit:code-reviewer`) on the branch.
- [ ] **Step 6: Commit** `chore(live): start script, soak test, docs`
