CREATE SCHEMA IF NOT EXISTS "public";

CREATE TABLE IF NOT EXISTS "public"."customers" (
  "customer_id" VARCHAR(64) PRIMARY KEY,
  "simulation_id" VARCHAR(64) NOT NULL,
  "customer_type" VARCHAR(128) NOT NULL,
  "age" INTEGER NOT NULL,
  "occupation" VARCHAR(128) NOT NULL,
  "country" VARCHAR(8) NOT NULL,
  "city" VARCHAR(128) NOT NULL,
  "income_monthly" DECIMAL(18,2) NOT NULL,
  "customer_since" TIMESTAMP NOT NULL,
  "risk_profile" VARCHAR(128) NOT NULL,
  "status" VARCHAR(64) NOT NULL
);

CREATE TABLE IF NOT EXISTS "public"."accounts" (
  "account_id" VARCHAR(64) PRIMARY KEY,
  "simulation_id" VARCHAR(64) NOT NULL,
  "customer_id" VARCHAR(64) NOT NULL,
  "account_type" VARCHAR(255) NOT NULL,
  "currency" VARCHAR(8) NOT NULL,
  "country" VARCHAR(8) NOT NULL,
  "opened_at" TIMESTAMP NOT NULL,
  "closed_at" TIMESTAMP,
  "status" VARCHAR(64) NOT NULL,
  "initial_balance" DECIMAL(18,2) NOT NULL,
  "current_balance" DECIMAL(18,2) NOT NULL,
  FOREIGN KEY ("customer_id") REFERENCES "customers"("customer_id")
);

CREATE TABLE IF NOT EXISTS "public"."companies" (
  "company_id" VARCHAR(64) PRIMARY KEY,
  "simulation_id" VARCHAR(64) NOT NULL,
  "company_name" VARCHAR(255) NOT NULL,
  "industry" VARCHAR(255) NOT NULL,
  "country" VARCHAR(8) NOT NULL,
  "city" VARCHAR(128) NOT NULL,
  "registration_date" TIMESTAMP NOT NULL,
  "status" VARCHAR(64) NOT NULL,
  "company_type" VARCHAR(255) NOT NULL,
  "risk_profile" VARCHAR(128) NOT NULL
);

CREATE TABLE IF NOT EXISTS "public"."company_ownership" (
  "ownership_id" VARCHAR(64) PRIMARY KEY,
  "simulation_id" VARCHAR(64) NOT NULL,
  "company_id" VARCHAR(64) NOT NULL,
  "customer_id" VARCHAR(64) NOT NULL,
  "role" VARCHAR(64) NOT NULL,
  "ownership_percentage" DECIMAL(18,2) NOT NULL,
  "start_date" TIMESTAMP NOT NULL,
  FOREIGN KEY ("company_id") REFERENCES "companies"("company_id"),
  FOREIGN KEY ("customer_id") REFERENCES "customers"("customer_id")
);

CREATE TABLE IF NOT EXISTS "public"."merchants" (
  "merchant_id" VARCHAR(64) PRIMARY KEY,
  "simulation_id" VARCHAR(64) NOT NULL,
  "merchant_name" VARCHAR(255) NOT NULL,
  "merchant_category" VARCHAR(128) NOT NULL,
  "country" VARCHAR(8) NOT NULL,
  "risk_profile" VARCHAR(128) NOT NULL
);

CREATE TABLE IF NOT EXISTS "public"."devices" (
  "device_id" VARCHAR(64) PRIMARY KEY,
  "simulation_id" VARCHAR(64) NOT NULL,
  "device_type" VARCHAR(64) NOT NULL,
  "os" VARCHAR(128) NOT NULL,
  "browser" VARCHAR(128) NOT NULL,
  "device_model" VARCHAR(255) NOT NULL,
  "country" VARCHAR(8) NOT NULL,
  "first_seen" TIMESTAMP NOT NULL,
  "last_seen" TIMESTAMP NOT NULL,
  "is_emulator" BOOLEAN NOT NULL,
  "is_vpn_capable" BOOLEAN NOT NULL
);

CREATE TABLE IF NOT EXISTS "public"."ip_addresses" (
  "ip_id" VARCHAR(64) PRIMARY KEY,
  "simulation_id" VARCHAR(64) NOT NULL,
  "ip_address" VARCHAR(255) NOT NULL,
  "country" VARCHAR(8) NOT NULL,
  "city" VARCHAR(128) NOT NULL,
  "isp_type" VARCHAR(255) NOT NULL,
  "is_vpn" BOOLEAN NOT NULL,
  "is_proxy" BOOLEAN NOT NULL,
  "is_tor" BOOLEAN NOT NULL,
  "first_seen" TIMESTAMP NOT NULL
);

CREATE TABLE IF NOT EXISTS "public"."beneficiaries" (
  "beneficiary_id" VARCHAR(64) PRIMARY KEY,
  "simulation_id" VARCHAR(64) NOT NULL,
  "beneficiary_type" VARCHAR(255) NOT NULL,
  "account_id" VARCHAR(64),
  "company_id" VARCHAR(64),
  "merchant_id" VARCHAR(64),
  "country" VARCHAR(8) NOT NULL,
  "created_at" TIMESTAMP NOT NULL,
  "risk_profile" VARCHAR(128) NOT NULL,
  FOREIGN KEY ("account_id") REFERENCES "accounts"("account_id"),
  FOREIGN KEY ("company_id") REFERENCES "companies"("company_id"),
  FOREIGN KEY ("merchant_id") REFERENCES "merchants"("merchant_id")
);

CREATE TABLE IF NOT EXISTS "public"."account_beneficiaries" (
  "id" VARCHAR(64) PRIMARY KEY,
  "simulation_id" VARCHAR(64) NOT NULL,
  "account_id" VARCHAR(64) NOT NULL,
  "beneficiary_id" VARCHAR(64) NOT NULL,
  "added_at" TIMESTAMP NOT NULL,
  "last_used_at" TIMESTAMP,
  "transaction_count" INTEGER NOT NULL,
  FOREIGN KEY ("account_id") REFERENCES "accounts"("account_id"),
  FOREIGN KEY ("beneficiary_id") REFERENCES "beneficiaries"("beneficiary_id")
);

CREATE TABLE IF NOT EXISTS "public"."account_devices" (
  "id" VARCHAR(64) PRIMARY KEY,
  "simulation_id" VARCHAR(64) NOT NULL,
  "account_id" VARCHAR(64) NOT NULL,
  "device_id" VARCHAR(64) NOT NULL,
  "first_seen" TIMESTAMP NOT NULL,
  "last_seen" TIMESTAMP NOT NULL,
  "is_primary" BOOLEAN NOT NULL,
  FOREIGN KEY ("account_id") REFERENCES "accounts"("account_id"),
  FOREIGN KEY ("device_id") REFERENCES "devices"("device_id")
);

CREATE TABLE IF NOT EXISTS "public"."transactions" (
  "transaction_id" VARCHAR(64) PRIMARY KEY,
  "simulation_id" VARCHAR(64) NOT NULL,
  "timestamp" TIMESTAMP NOT NULL,
  "sender_account_id" VARCHAR(64),
  "receiver_account_id" VARCHAR(64),
  "beneficiary_id" VARCHAR(64),
  "company_id" VARCHAR(64),
  "merchant_id" VARCHAR(64),
  "amount" DECIMAL(18,2) NOT NULL,
  "currency" VARCHAR(8) NOT NULL,
  "transaction_type" VARCHAR(64) NOT NULL,
  "channel" VARCHAR(64) NOT NULL,
  "sender_country" VARCHAR(255) NOT NULL,
  "receiver_country" VARCHAR(255) NOT NULL,
  "device_id" VARCHAR(64),
  "ip_id" VARCHAR(64),
  "status" VARCHAR(64) NOT NULL,
  "reference_transaction_id" VARCHAR(64),
  "scenario_id" VARCHAR(64),
  FOREIGN KEY ("sender_account_id") REFERENCES "accounts"("account_id"),
  FOREIGN KEY ("receiver_account_id") REFERENCES "accounts"("account_id"),
  FOREIGN KEY ("beneficiary_id") REFERENCES "beneficiaries"("beneficiary_id"),
  FOREIGN KEY ("company_id") REFERENCES "companies"("company_id"),
  FOREIGN KEY ("merchant_id") REFERENCES "merchants"("merchant_id"),
  FOREIGN KEY ("device_id") REFERENCES "devices"("device_id"),
  FOREIGN KEY ("ip_id") REFERENCES "ip_addresses"("ip_id"),
  FOREIGN KEY ("scenario_id") REFERENCES "criminal_scenarios"("scenario_id")
);

CREATE TABLE IF NOT EXISTS "public"."login_events" (
  "event_id" VARCHAR(64) PRIMARY KEY,
  "simulation_id" VARCHAR(64) NOT NULL,
  "account_id" VARCHAR(64) NOT NULL,
  "timestamp" TIMESTAMP NOT NULL,
  "device_id" VARCHAR(64),
  "ip_id" VARCHAR(64),
  "country" VARCHAR(8) NOT NULL,
  "city" VARCHAR(128) NOT NULL,
  "event_type" VARCHAR(64) NOT NULL,
  "success" BOOLEAN NOT NULL,
  FOREIGN KEY ("account_id") REFERENCES "accounts"("account_id"),
  FOREIGN KEY ("device_id") REFERENCES "devices"("device_id"),
  FOREIGN KEY ("ip_id") REFERENCES "ip_addresses"("ip_id")
);

CREATE TABLE IF NOT EXISTS "public"."criminal_scenarios" (
  "scenario_id" VARCHAR(64) PRIMARY KEY,
  "simulation_id" VARCHAR(64) NOT NULL,
  "scenario_type" VARCHAR(64) NOT NULL,
  "description" TEXT NOT NULL,
  "start_time" TIMESTAMP NOT NULL,
  "end_time" TIMESTAMP NOT NULL,
  "severity" VARCHAR(128) NOT NULL,
  "created_by_simulator" BOOLEAN NOT NULL,
  "drift_period" VARCHAR(128),
  "drift_profile" VARCHAR(128),
  "difficulty_level" VARCHAR(128)
);

CREATE TABLE IF NOT EXISTS "public"."scenario_entities" (
  "id" VARCHAR(64) PRIMARY KEY,
  "simulation_id" VARCHAR(64) NOT NULL,
  "scenario_id" VARCHAR(64) NOT NULL,
  "entity_type" VARCHAR(64) NOT NULL,
  "entity_id" VARCHAR(64) NOT NULL,
  "role" VARCHAR(64) NOT NULL,
  FOREIGN KEY ("scenario_id") REFERENCES "criminal_scenarios"("scenario_id")
);

CREATE TABLE IF NOT EXISTS "public"."ground_truth" (
  "ground_truth_id" VARCHAR(64) PRIMARY KEY,
  "simulation_id" VARCHAR(64) NOT NULL,
  "entity_type" VARCHAR(64) NOT NULL,
  "entity_id" VARCHAR(64) NOT NULL,
  "scenario_id" VARCHAR(64) NOT NULL,
  "label" VARCHAR(128) NOT NULL,
  "is_suspicious" BOOLEAN NOT NULL,
  "confidence" DECIMAL(4,3) NOT NULL,
  FOREIGN KEY ("scenario_id") REFERENCES "criminal_scenarios"("scenario_id")
);

CREATE TABLE IF NOT EXISTS "public"."agent_results" (
  "result_id" VARCHAR(64) PRIMARY KEY,
  "simulation_id" VARCHAR(64) NOT NULL,
  "run_id" VARCHAR(64),
  "entity_type" VARCHAR(64) NOT NULL,
  "entity_id" VARCHAR(64) NOT NULL,
  "agent_name" VARCHAR(128) NOT NULL,
  "result_type" VARCHAR(128) NOT NULL,
  "result_data" TEXT NOT NULL,
  "created_at" TIMESTAMP NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_public_agent_results_run_id
ON "public"."agent_results" ("run_id");

CREATE TABLE IF NOT EXISTS "public"."agent_cases" (
  "case_id" VARCHAR(64) PRIMARY KEY,
  "simulation_id" VARCHAR(64) NOT NULL,
  "result_id" VARCHAR(64) NOT NULL,
  "run_id" VARCHAR(64),
  "status" VARCHAR(32) NOT NULL DEFAULT 'OPEN',
  "priority" VARCHAR(32) NOT NULL DEFAULT 'MEDIUM',
  "assignee" VARCHAR(128),
  "disposition" VARCHAR(64) NOT NULL DEFAULT 'NONE',
  "notes" TEXT NOT NULL DEFAULT '',
  "created_at" TIMESTAMP NOT NULL,
  "updated_at" TIMESTAMP NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_public_agent_cases_sim_result
ON "public"."agent_cases" ("simulation_id", "result_id");

CREATE INDEX IF NOT EXISTS idx_public_customers_customer_id ON "public"."customers" ("customer_id");

CREATE INDEX IF NOT EXISTS idx_public_customers_country ON "public"."customers" ("country");

CREATE INDEX IF NOT EXISTS idx_public_customers_risk_profile ON "public"."customers" ("risk_profile");

CREATE INDEX IF NOT EXISTS idx_public_customers_status ON "public"."customers" ("status");

CREATE INDEX IF NOT EXISTS idx_public_accounts_customer_id ON "public"."accounts" ("customer_id");

CREATE INDEX IF NOT EXISTS idx_public_accounts_country ON "public"."accounts" ("country");

CREATE INDEX IF NOT EXISTS idx_public_accounts_status ON "public"."accounts" ("status");

CREATE INDEX IF NOT EXISTS idx_public_accounts_account_type ON "public"."accounts" ("account_type");

CREATE INDEX IF NOT EXISTS idx_public_companies_company_id ON "public"."companies" ("company_id");

CREATE INDEX IF NOT EXISTS idx_public_companies_country ON "public"."companies" ("country");

CREATE INDEX IF NOT EXISTS idx_public_companies_status ON "public"."companies" ("status");

CREATE INDEX IF NOT EXISTS idx_public_companies_industry ON "public"."companies" ("industry");

CREATE INDEX IF NOT EXISTS idx_public_company_ownership_company_id ON "public"."company_ownership" ("company_id");

CREATE INDEX IF NOT EXISTS idx_public_company_ownership_customer_id ON "public"."company_ownership" ("customer_id");

CREATE INDEX IF NOT EXISTS idx_public_company_ownership_start_date ON "public"."company_ownership" ("start_date");

CREATE INDEX IF NOT EXISTS idx_public_merchants_merchant_id ON "public"."merchants" ("merchant_id");

CREATE INDEX IF NOT EXISTS idx_public_merchants_merchant_category ON "public"."merchants" ("merchant_category");

CREATE INDEX IF NOT EXISTS idx_public_merchants_risk_profile ON "public"."merchants" ("risk_profile");

CREATE INDEX IF NOT EXISTS idx_public_devices_device_id ON "public"."devices" ("device_id");

CREATE INDEX IF NOT EXISTS idx_public_devices_device_type ON "public"."devices" ("device_type");

CREATE INDEX IF NOT EXISTS idx_public_devices_country ON "public"."devices" ("country");

CREATE INDEX IF NOT EXISTS idx_public_devices_is_emulator ON "public"."devices" ("is_emulator");

CREATE INDEX IF NOT EXISTS idx_public_ip_addresses_ip_id ON "public"."ip_addresses" ("ip_id");

CREATE INDEX IF NOT EXISTS idx_public_ip_addresses_country ON "public"."ip_addresses" ("country");

CREATE INDEX IF NOT EXISTS idx_public_ip_addresses_is_vpn ON "public"."ip_addresses" ("is_vpn");

CREATE INDEX IF NOT EXISTS idx_public_ip_addresses_is_proxy ON "public"."ip_addresses" ("is_proxy");

CREATE INDEX IF NOT EXISTS idx_public_beneficiaries_beneficiary_id ON "public"."beneficiaries" ("beneficiary_id");

CREATE INDEX IF NOT EXISTS idx_public_beneficiaries_beneficiary_type ON "public"."beneficiaries" ("beneficiary_type");

CREATE INDEX IF NOT EXISTS idx_public_beneficiaries_country ON "public"."beneficiaries" ("country");

CREATE INDEX IF NOT EXISTS idx_public_account_beneficiaries_account_id ON "public"."account_beneficiaries" ("account_id");

CREATE INDEX IF NOT EXISTS idx_public_account_beneficiaries_beneficiary_id ON "public"."account_beneficiaries" ("beneficiary_id");

CREATE INDEX IF NOT EXISTS idx_public_account_beneficiaries_transaction_count ON "public"."account_beneficiaries" ("transaction_count");

CREATE INDEX IF NOT EXISTS idx_public_account_devices_account_id ON "public"."account_devices" ("account_id");

CREATE INDEX IF NOT EXISTS idx_public_account_devices_device_id ON "public"."account_devices" ("device_id");

CREATE INDEX IF NOT EXISTS idx_public_account_devices_is_primary ON "public"."account_devices" ("is_primary");

CREATE INDEX IF NOT EXISTS idx_public_transactions_timestamp ON "public"."transactions" ("timestamp");

CREATE INDEX IF NOT EXISTS idx_public_transactions_sender_account_id ON "public"."transactions" ("sender_account_id");

CREATE INDEX IF NOT EXISTS idx_public_transactions_receiver_account_id ON "public"."transactions" ("receiver_account_id");

CREATE INDEX IF NOT EXISTS idx_public_transactions_scenario_id ON "public"."transactions" ("scenario_id");

CREATE INDEX IF NOT EXISTS idx_public_transactions_transaction_type ON "public"."transactions" ("transaction_type");

CREATE INDEX IF NOT EXISTS idx_public_transactions_status ON "public"."transactions" ("status");

CREATE INDEX IF NOT EXISTS idx_public_login_events_account_id ON "public"."login_events" ("account_id");

CREATE INDEX IF NOT EXISTS idx_public_login_events_timestamp ON "public"."login_events" ("timestamp");

CREATE INDEX IF NOT EXISTS idx_public_login_events_device_id ON "public"."login_events" ("device_id");

CREATE INDEX IF NOT EXISTS idx_public_login_events_ip_id ON "public"."login_events" ("ip_id");

CREATE INDEX IF NOT EXISTS idx_public_login_events_success ON "public"."login_events" ("success");

CREATE INDEX IF NOT EXISTS idx_public_criminal_scenarios_scenario_type ON "public"."criminal_scenarios" ("scenario_type");

CREATE INDEX IF NOT EXISTS idx_public_criminal_scenarios_start_time ON "public"."criminal_scenarios" ("start_time");

CREATE INDEX IF NOT EXISTS idx_public_criminal_scenarios_severity ON "public"."criminal_scenarios" ("severity");

CREATE INDEX IF NOT EXISTS idx_public_criminal_scenarios_difficulty_level ON "public"."criminal_scenarios" ("difficulty_level");

CREATE INDEX IF NOT EXISTS idx_public_scenario_entities_scenario_id ON "public"."scenario_entities" ("scenario_id");

CREATE INDEX IF NOT EXISTS idx_public_scenario_entities_entity_type ON "public"."scenario_entities" ("entity_type");

CREATE INDEX IF NOT EXISTS idx_public_scenario_entities_entity_id ON "public"."scenario_entities" ("entity_id");

CREATE INDEX IF NOT EXISTS idx_public_ground_truth_scenario_id ON "public"."ground_truth" ("scenario_id");

CREATE INDEX IF NOT EXISTS idx_public_ground_truth_entity_type ON "public"."ground_truth" ("entity_type");

CREATE INDEX IF NOT EXISTS idx_public_ground_truth_entity_id ON "public"."ground_truth" ("entity_id");

CREATE INDEX IF NOT EXISTS idx_public_ground_truth_label ON "public"."ground_truth" ("label");

CREATE INDEX IF NOT EXISTS idx_public_agent_results_entity_type ON "public"."agent_results" ("entity_type");

CREATE INDEX IF NOT EXISTS idx_public_agent_results_entity_id ON "public"."agent_results" ("entity_id");

CREATE INDEX IF NOT EXISTS idx_public_agent_results_agent_name ON "public"."agent_results" ("agent_name");

CREATE INDEX IF NOT EXISTS idx_public_agent_results_created_at ON "public"."agent_results" ("created_at");
