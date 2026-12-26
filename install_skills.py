#!/usr/bin/env python3
"""Copy public skill folders to an explicitly chosen skill discovery directory."""
from pathlib import Path
import argparse
import shutil

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--target', type=Path, required=True)
    p.add_argument('--dry-run', action='store_true')
    a = p.parse_args()
    root = Path(__file__).resolve().parent / 'skills'
    target = a.target.expanduser().resolve()
    if target == root or target.is_relative_to(root):
        p.error('Choose a separate installation directory')
    sources = sorted(d for d in root.iterdir() if (d/'SKILL.md').is_file())
    collisions = [d.name for d in sources if (target/d.name).exists() or (target/d.name).is_symlink()]
    if collisions:
        p.error('Existing skill(s), nothing copied: ' + ', '.join(collisions))
    if a.dry_run:
        print('Would install:', ', '.join(d.name for d in sources))
        print('Destination:', target)
        return
    target.mkdir(parents=True, exist_ok=True)
    for d in sources:
        shutil.copytree(d, target/d.name, ignore=shutil.ignore_patterns('__pycache__', '*.pyc', '.DS_Store'))
    print('Installed:', ', '.join(d.name for d in sources))
    print('Refresh your host skill list; no credentials, tools or models were installed.')

if __name__ == '__main__':
    main()
