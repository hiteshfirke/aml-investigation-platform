from pathlib import Path
path = Path('aml_simulator/simulator.py')
text = path.read_text(encoding='utf-8')
new = text.replace('                ******\n', '                password=password,\n')
if text == new:
    raise SystemExit('No replacement made')
path.write_text(new, encoding='utf-8')
print('Replaced placeholder in simulator.py')
