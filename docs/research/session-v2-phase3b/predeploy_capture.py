"""Capture ciblée avant toute mutation production ; aucune donnée Firefox.

CONTRACT : création exclusive, aucun écrasement d'une baseline déjà conservée.
Les diffs sont du code/config Git ; les données de navigation ne sont pas lues.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

ROOT = Path('/home/fy59/.dotfiles')
OUT = Path(__file__).parent / 'predeploy'
TARGETS = ['quickshell/.config/quickshell/labfy-sway/Bar.qml',
           'quickshell/.config/quickshell/labfy-sway/controlcenter/ControlCenter.qml',
           'quickshell/.config/quickshell/labfy-sway/controlcenter/SessionExitGate.qml']

def git(*args): return subprocess.check_output(['git', *args], cwd=ROOT)
def digest(raw): return hashlib.sha256(raw).hexdigest()
def write(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with path.open('xb') as stream:
        os.chmod(path, 0o600)
        stream.write(raw)

def main():
    assert not OUT.exists(), 'PREDEPLOY_ALREADY_EXISTS'
    captures = {'head.txt': git('rev-parse', 'HEAD'), 'status.txt': git('status', '--short'),
                'working.diff': git('diff'), 'index.diff': git('diff', '--cached'),
                'untracked.txt': git('ls-files', '--others', '--exclude-standard')}
    # Refuser la copie si un marqueur de secret concret est présent ; aucune
    # ligne suspecte n'est exportée dans l'erreur.
    patterns = [rb'-----BEGIN [A-Z ]*PRIVATE KEY-----', rb'gh[pousr]_[A-Za-z0-9]{30,}',
                rb'sk-(?:proj-|live_)[A-Za-z0-9_-]{20,}', rb'AKIA[0-9A-Z]{16}']
    assert not any(re.search(p, raw) for p in patterns for raw in captures.values()), 'SENSITIVE_DIFF_REQUIRES_REVIEW'
    modified = git('diff', '--name-only', '-z', 'HEAD').decode().split('\0')
    untracked = git('ls-files', '--others', '--exclude-standard', '-z').decode().split('\0')
    files = {}
    for name in sorted(set(modified + untracked) - {''}):
        path = ROOT / name
        files[name] = {'exists': path.exists(), 'sha256': digest(path.read_bytes()) if path.is_file() else None}
    OUT.mkdir(mode=0o700)
    for name, raw in captures.items(): write(OUT / name, raw)
    backups = {}
    for name in TARGETS:
        path = ROOT / name
        raw = path.read_bytes()
        write(OUT / 'files' / name, raw)
        backups[name] = {'sha256': digest(raw), 'mode': oct(path.stat().st_mode & 0o777)}
    value = {'head': captures['head.txt'].decode().strip(), 'files': files, 'targeted_backups': backups,
             'captures': {name: digest(raw) for name, raw in captures.items()}}
    write(OUT / 'manifest.json', (json.dumps(value, indent=2) + '\n').encode())
    print(json.dumps({'modified_or_untracked': len(files), 'targeted_backups': len(backups), 'predeploy': str(OUT)}))

if __name__ == '__main__': main()
