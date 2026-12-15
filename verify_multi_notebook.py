from pathlib import Path
from hashlib import sha256
import os
import nbformat
from nbclient import NotebookClient
from ad_analysis import load_config

root = Path(__file__).resolve().parent
os.environ['IPYTHONDIR'] = str(root / '.venv' / '.ipython')
os.environ['JUPYTER_RUNTIME_DIR'] = str(root / '.uv-cache' / 'jupyter-runtime')
os.environ['MPLCONFIGDIR'] = str(root / '.uv-cache' / 'matplotlib')
os.environ['PYTHONUTF8'] = '1'
source = Path(load_config()['source'])
before = sha256(source.read_bytes()).hexdigest()
path = root / '多型号SP广告分析.ipynb'
book = nbformat.read(path, as_version=4)
book.cells.append(nbformat.v4.new_code_cell('''
assert result.models['Air'].metadata['reconciliation'] == {'一致':646}
for model in selector.options:
    selector.value = model
    assert not any(x.get('output_type') == 'error' for x in output.outputs), model
selector.value = 'Air'
assert sum('application/vnd.plotly.v1+json' in x.get('data', {}) for x in output.outputs) == 5
print('All five selector options verified; Air detail contains five figures.')
'''))
NotebookClient(book, timeout=120, kernel_name='ribao-py312', resources={'metadata':{'path':str(root)}}).execute()
assert sha256(source.read_bytes()).hexdigest() == before
assert not any(o.output_type == 'error' for c in book.cells if c.cell_type == 'code' for o in c.outputs)
print('Notebook executed, five model selections checked; Air 646 comparisons consistent; source unchanged.')
book.cells.pop()
nbformat.write(book, path)
