from pathlib import Path

import numpy as np
from aml_simulator.config import load_config
from aml_simulator.generators.accounts import AccountGenerator
from aml_simulator.generators.beneficiaries import BeneficiaryGenerator
from aml_simulator.generators.companies import CompanyGenerator
from aml_simulator.generators.devices import DeviceGenerator
from aml_simulator.generators.ips import IPGenerator
from aml_simulator.generators.logins import LoginGenerator
from aml_simulator.generators.merchants import MerchantGenerator
from aml_simulator.generators.population import PopulationGenerator
from aml_simulator.generators.relationships import RelationshipGenerator
from aml_simulator.generators.transactions import TransactionGenerator


def test_behavior_driven_transaction_and_login_generation(tmp_path):
    cfg = load_config(Path("config") / "simulation.yaml")
    cfg["simulation"]["days"] = 7
    cfg["simulation"]["target_transactions"] = 2000

    rng = np.random.default_rng(42)
    pop = PopulationGenerator(cfg, rng)
    customers = pop.customers()
    accounts = pop.accounts(customers)
    companies = CompanyGenerator(cfg, rng).generate()
    merchants = MerchantGenerator(cfg, rng).generate()
    devices = DeviceGenerator(cfg, rng).generate()
    ips = IPGenerator(cfg, rng).generate()
    beneficiaries = BeneficiaryGenerator(cfg, rng).generate(accounts, companies, merchants)

    rel = RelationshipGenerator(rng)
    account_devices = rel.account_devices(accounts, devices)

    tx_gen = TransactionGenerator(cfg, rng)
    transactions = tx_gen.generate(
        accounts, customers, account_devices, beneficiaries,
        companies, merchants, ips, cfg["simulation"]["days"], cfg["simulation"]["target_transactions"]
    )

    assert not transactions.empty
    assert transactions["transaction_id"].nunique() == len(transactions)
    assert (transactions["ground_truth_label"] == "NORMAL").all()
    assert transactions["timestamp"].is_monotonic_increasing
    assert "LOGIN" in transactions["transaction_type"].values or "IMPS" in transactions["transaction_type"].values

    login_gen = LoginGenerator(cfg, rng)
    login_events = login_gen.generate(accounts, customers, account_devices, ips, cfg["simulation"]["days"])

    assert not login_events.empty
    assert set(["LOGIN", "LOGOUT"]).issubset(set(login_events["event_type"].unique()))
    assert login_events["event_id"].nunique() == len(login_events)
    assert login_events["timestamp"].is_monotonic_increasing
