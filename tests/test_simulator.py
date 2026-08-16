from pathlib import Path
from aml_simulator.simulator import AMLSimulator

def test_simulation_runs(tmp_path):
    sim = AMLSimulator("config/simulation.yaml")
    out = sim.run(tmp_path)
    assert (out / "customers.csv").exists()
    assert (out / "accounts.csv").exists()
    assert (out / "transactions.csv").exists()
    assert (out / "ground_truth.csv").exists()
    assert (out / "dashboard.html").exists()
