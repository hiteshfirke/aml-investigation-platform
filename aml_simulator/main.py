from aml_simulator.simulator import AMLSimulator

if __name__ == "__main__":
    simulator = AMLSimulator("config/simulation.yaml")
    output = simulator.run("outputs")
    print(f"\nSimulation complete: {output}\n")
