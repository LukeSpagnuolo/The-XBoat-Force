#!/usr/bin/env python3
import re
from pathlib import Path
p = Path('Peach_Force_cut_below_589.csv')
if not p.exists():
    raise SystemExit('Peach_Force_cut_below_589.csv not found')
orig = p.read_text()
lines = orig.splitlines()
backup = Path('Peach_Force_cut_below_589_backup.csv')
backup.write_text(orig)
blank_re = re.compile(r'^[,\s]*$')
clean = [ln for ln in lines if not blank_re.match(ln)]
out = Path('Peach_Force_cut_below_589_clean.csv')
out.write_text('\n'.join(clean) + ('\n' if orig.endswith('\n') else ''))
print(f'Wrote {out} ({len(clean)} lines); backup at {backup}')
