from pathlib import Path
text = Path('aml_simulator/simulator.py').read_text(encoding='utf-8')
lines = text.splitlines()
line = lines[177]
print(repr(line))
print([ord(c) for c in line])
