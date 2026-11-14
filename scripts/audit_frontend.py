import os
import re
from pathlib import Path

frontend_dir = Path('frontend')
js_files = list(frontend_dir.glob('**/*.js'))
html_files = list(frontend_dir.glob('**/*.html'))

print(f'Checking {len(js_files)} JS files and {len(html_files)} HTML files...')

errors = []
for js in js_files:
    content = js.read_text(encoding='utf-8', errors='ignore')
    imports = re.findall(r'from\s+[\'"]([^\'"]+)[\'"]', content)
    imports += re.findall(r'import\s+[\'"]([^\'"]+)[\'"]', content)
    for imp in imports:
        if imp.startswith('.'):
            resolved = (js.parent / imp).resolve()
            if not resolved.exists() and not resolved.with_suffix('.js').exists():
                errors.append(f'{js}: Broken import {imp}')

for html in html_files:
    content = html.read_text(encoding='utf-8', errors='ignore')
    scripts = re.findall(r'<script\s+[^>]*src=[\'"]([^\'"]+)[\'"]', content)
    links = re.findall(r'<link\s+[^>]*href=[\'"]([^\'"]+)[\'"]', content)
    for s in scripts:
        if s.startswith('http'):
            continue
        resolved = (html.parent / s).resolve()
        if not resolved.exists():
            errors.append(f'{html}: Broken script src {s}')
    for l in links:
        if l.startswith('http') or 'stylesheet' not in content:
            continue
        resolved = (html.parent / l).resolve()
        if not resolved.exists():
            errors.append(f'{html}: Broken link href {l}')

if errors:
    print('Found errors:')
    for e in errors:
        print('  -', e)
else:
    print('All imports, scripts, and stylesheet links resolved perfectly!')
