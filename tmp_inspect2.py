from pathlib import Path
text = Path('aml_simulator/simulator.py').read_text(encoding='utf-8')
idx = text.find('******')
print('index', idx)
print(repr(text[idx-40:idx+40]))
