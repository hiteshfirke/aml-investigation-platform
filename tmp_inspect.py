from pathlib import Path
import pandas as pd
from aml_simulator.simulator import AMLSimulator
sim = AMLSimulator('config/simulation.yaml')
out = sim.run('tmp_out_run')
print('Output', out)
for fname in ['customers','accounts','companies','company_ownership','merchants','devices','ip_addresses','beneficiaries','account_devices','account_beneficiaries','transactions','login_events','criminal_scenarios','scenario_entities','ground_truth']:
    df = pd.read_csv(Path(out) / f'{fname}.csv')
    print(fname, df.shape, df.columns.tolist())
