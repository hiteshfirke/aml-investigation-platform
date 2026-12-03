from aml_simulator.config import load_env_file
from aml_simulator.simulator import AMLSimulator

if __name__ == "__main__":
    load_env_file()
    simulator = AMLSimulator("config/simulation.yaml")
    output = simulator.run("outputs")
    print(f"\nSimulation complete: {output}\n")
