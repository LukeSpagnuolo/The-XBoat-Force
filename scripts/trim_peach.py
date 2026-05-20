#!/usr/bin/env python3
from pathlib import Path
p = Path('Peach_Force.csv')
if not p.exists():
    raise SystemExit('Peach_Force.csv not found')
orig = p.read_text()
lines = orig.splitlines()
backup = Path('Peach_Force_original_backup.csv')
backup.write_text(orig)
start = 589  # zero-based index for line 590
if start >= len(lines):
    print(f'File has only {len(lines)} lines; nothing to trim.')
else:
    trimmed = "\n".join(lines[start:])
    # Preserve trailing newline if original had one
    if orig.endswith('\n'):
        trimmed += '\n'
    out = Path('Peach_Force_cut_below_589.csv')
    out.write_text(trimmed)
    print(f'Wrote backup {backup} and trimmed file {out} ({len(lines)-start} lines)')
