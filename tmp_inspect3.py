from pathlib import Path
text = Path('aml_simulator/simulator.py').read_text(encoding='utf-8')
lines = text.splitlines()
for i in range(170, 183):
    if i < len(lines):
        print(i+1, repr(lines[i]))
