"""Merge the W1-W4 notebooks into final/merged_notebook.ipynb.

All imports are moved into one shared setup cell (each listed once, unused ones
dropped), shared constants are defined once, and headings are shifted down one
level so each workstream becomes a section. The source notebooks are not changed.

Usage (from the repo root): python scripts/merge_notebooks.py
"""
import ast
import json
import re
from pathlib import Path

root = Path(__file__).resolve().parent.parent
SOURCES = ['w1_data_cleaning', 'w2_eda', 'w3_baseline_model', 'w4_advanced_model_evaluation']
OUT = root / 'final' / 'merged_notebook.ipynb'

plain_imports = []          # "import x" / "import x as y", in first-seen order
from_imports = {}           # module -> ordered list of "name" / "name as alias"
constants = {}              # shared constants defined once in setup
setup_extra = []            # non-import setup lines that belong with the imports
cells_out = []


def src(cell):
    s = cell['source']
    return ''.join(s) if isinstance(s, list) else s


def add_unique(lst, item):
    if item not in lst:
        lst.append(item)


def strip_imports(code):
    """Remove top-level imports (recording them) and shared constants from a code cell."""
    tree = ast.parse(code)
    lines = code.splitlines()
    drop = set()
    for node in tree.body:
        rng = range(node.lineno - 1, node.end_lineno)
        if isinstance(node, ast.Import):
            for a in node.names:
                add_unique(plain_imports, a.name + (f' as {a.asname}' if a.asname else ''))
            drop.update(rng)
        elif isinstance(node, ast.ImportFrom):
            names = from_imports.setdefault(node.module, [])
            for a in node.names:
                add_unique(names, a.name + (f' as {a.asname}' if a.asname else ''))
            drop.update(rng)
        elif (isinstance(node, ast.Assign) and len(node.targets) == 1
              and isinstance(node.targets[0], ast.Name)
              and node.targets[0].id in ('RANDOM_STATE', 'HORIZONS')):
            line = '\n'.join(lines[i] for i in rng)
            name = node.targets[0].id
            if name in constants and constants[name].split('#')[0].strip() != line.split('#')[0].strip():
                raise SystemExit(f'{name} defined differently: {constants[name]!r} vs {line!r}')
            constants.setdefault(name, line)
            drop.update(rng)
        elif (isinstance(node, ast.Expr) and 'getLogger' in ast.unparse(node)):
            add_unique(setup_extra, '\n'.join(lines[i] for i in rng))
            drop.update(rng)
    kept = [l for i, l in enumerate(lines) if i not in drop]
    # drop a leading "import libraries" comment left orphaned, and trim blank edges
    while kept and (not kept[0].strip() or re.match(r'#\s*import', kept[0], re.I)):
        kept.pop(0)
    while kept and not kept[-1].strip():
        kept.pop()
    return '\n'.join(kept)


def demote(md):
    """Shift markdown headings down one level, skipping fenced code blocks."""
    out, fenced = [], False
    for l in md.split('\n'):
        if l.lstrip().startswith('```'):
            fenced = not fenced
        if not fenced and re.match(r'#{1,5} ', l):
            l = '#' + l
        out.append(l)
    return '\n'.join(out)


for name in SOURCES:
    nb = json.loads((root / 'notebooks' / f'{name}.ipynb').read_text())
    for cell in nb['cells']:
        s = src(cell)
        if cell['cell_type'] == 'code':
            s = strip_imports(s)
            if not s.strip():
                continue
            cells_out.append({'cell_type': 'code', 'execution_count': None,
                              'metadata': {}, 'outputs': [], 'source': s})
        else:
            cells_out.append({'cell_type': cell['cell_type'], 'metadata': {}, 'source': demote(s)})


def names_used():
    """Every name read anywhere in the merged code cells and the setup lines."""
    code = [c['source'] for c in cells_out if c['cell_type'] == 'code'] + setup_extra
    return {node.id for s in code for node in ast.walk(ast.parse(s)) if isinstance(node, ast.Name)}


def drop_unused():
    """Remove imports no cell uses (e.g. leftovers from a notebook's template)."""
    used = names_used()
    bound = lambda imp: imp.split(' as ')[-1].split('.')[0]
    plain_imports[:] = [i for i in plain_imports if bound(i) in used]
    for mod in list(from_imports):
        from_imports[mod] = [n for n in from_imports[mod] if bound(n) in used]
        if not from_imports[mod]:
            del from_imports[mod]


def import_block():
    drop_unused()
    std ={'re', 'logging', 'tarfile', 'pathlib', 'os', 'sys', 'json', 'math', 'collections', 'itertools'}
    top = lambda m: m.split('.')[0].split(' ')[0]
    groups = {'std': [], 'third': [], 'sklearn': []}

    def bucket(mod):
        return 'std' if top(mod) in std else 'sklearn' if top(mod) == 'sklearn' else 'third'

    for imp in plain_imports:
        groups[bucket(imp)].append(f'import {imp}')
    for mod, names in from_imports.items():
        groups[bucket(mod)].append(f'from {mod} import {", ".join(names)}')
    blocks = ['\n'.join(sorted(g, key=lambda l: (l.startswith('from'), l))) for g in groups.values() if g]
    body = '# Shared imports and settings for every section (W1-W4)\n' + '\n\n'.join(blocks)
    if setup_extra:
        body += '\n\n' + '\n'.join(setup_extra)
    body += '\n\n' + '\n'.join(constants.values())
    return body


title = {'cell_type': 'markdown', 'metadata': {}, 'source':
         '# MSIN0143 Group Coursework\n'
         '_Merged notebook: W1 data cleaning, W2 EDA, W3 baseline model and '
         'W4 advanced model and evaluation, in order. All imports are in the setup cell below._'}
setup = {'cell_type': 'code', 'execution_count': None, 'metadata': {}, 'outputs': [],
         'source': import_block()}

merged = {'cells': [title, setup] + cells_out,
          'metadata': {'kernelspec': {'display_name': 'Python 3', 'language': 'python', 'name': 'python3'},
                       'language_info': {'name': 'python'}},
          'nbformat': 4, 'nbformat_minor': 5}
for i, c in enumerate(merged['cells']):
    c['id'] = str(i)
    c['source'] = c['source'].splitlines(keepends=True)
OUT.write_text(json.dumps(merged, indent=1, ensure_ascii=False) + '\n')
print(f'Wrote {OUT} with {len(merged["cells"])} cells')
print('---- setup cell ----')
print(''.join(setup['source']))
