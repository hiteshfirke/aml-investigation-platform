from aml_simulator.simulator import AMLSimulator

def test_simulation_runs(tmp_path):
    sim = AMLSimulator("config/simulation.yaml")
    out = sim.run(tmp_path)
    assert (out / "customers.csv").exists()
    assert (out / "accounts.csv").exists()
    assert (out / "transactions.csv").exists()
    assert (out / "ground_truth.csv").exists()
    assert (out / "dashboard.html").exists()


def test_env_file_fills_missing_variables_only(tmp_path, monkeypatch):
    from aml_simulator.config import load_env_file

    env = tmp_path / ".env"
    env.write_text("# comment\nAML_T_ONE=from_file\nexport AML_T_TWO='quoted'\nAML_T_SET=from_file\n")
    monkeypatch.delenv("AML_T_ONE", raising=False)
    monkeypatch.delenv("AML_T_TWO", raising=False)
    monkeypatch.setenv("AML_T_SET", "from_shell")
    load_env_file(env)
    import os

    assert (os.environ["AML_T_ONE"], os.environ["AML_T_TWO"], os.environ["AML_T_SET"]) == ("from_file", "quoted", "from_shell")
    load_env_file(tmp_path / "missing.env")  # no file: nothing happens
