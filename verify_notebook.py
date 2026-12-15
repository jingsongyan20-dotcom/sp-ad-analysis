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
path = root / 'SP广告分析.ipynb'
nb = nbformat.read(path, as_version=4)
NotebookClient(nb, timeout=120, kernel_name='ribao-py312', resources={'metadata': {'path': str(root)}}).execute()
assert before == sha256(source.read_bytes()).hexdigest(), 'Source workbook changed during verification'
nbformat.write(nb, path)
code_cells = [c for c in nb.cells if c.cell_type == 'code']
assert all(c.execution_count is not None for c in code_cells)
assert not any(o.output_type == 'error' for c in code_cells for o in c.outputs)
plots = sum('application/vnd.plotly.v1+json' in o.get('data', {}) for c in code_cells for o in c.outputs)
assert plots == 5, plots
print(f'Notebook executed: {len(code_cells)} code cells, {plots} Plotly figures; source workbook hash unchanged.')
