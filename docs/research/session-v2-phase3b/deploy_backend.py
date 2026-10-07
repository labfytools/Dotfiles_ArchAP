"""Copie initiale exclusive du candidat Phase 3A ; jamais une mise à jour aveugle."""
import hashlib
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / 'quickshell/.config/quickshell/labfy-sway'
DEST = Path('/home/fy59/.dotfiles/quickshell/.config/quickshell/labfy-sway')
OUT = Path(__file__).parent

def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()
def main():
    assert (OUT / 'predeploy/manifest.json').exists()
    assert not (DEST / 'session_v2').exists()
    checks = json.loads((ROOT / 'docs/research/session-v2-phase3a/validation.json').read_text())
    expected = {f['path']: f['sha256'] for f in checks['files']}
    files = list((SOURCE / 'session_v2').glob('*.py')) + list((SOURCE / 'session_v2').glob('*.json')) + [SOURCE / 'session_v2/anchor_helper.c', SOURCE / 'session-v2.py', SOURCE / 'session-v2-native-host.py']
    assert all(sha(p) == expected[str(p.relative_to(ROOT))] for p in files)
    binary = OUT / 'labfy-v2-anchor-check'
    flags = subprocess.check_output(['pkg-config', '--cflags', '--libs', 'gtk+-3.0', 'gdk-wayland-3.0'], text=True).split()
    subprocess.run(['cc', '-std=c17', '-O2', '-Wall', '-Wextra', '-Werror', str(SOURCE / 'session_v2/anchor_helper.c'), '-o', str(binary), *flags], check=True)
    assert sha(binary) == sha(ROOT / 'build/session-v2/labfy-v2-anchor')
    pairs = [(p, DEST / p.relative_to(SOURCE), 0o755 if p.parent == SOURCE else 0o644) for p in files]
    pairs.append((binary, DEST / 'session_v2/libexec/labfy-v2-anchor', 0o755))
    assert all(not p.exists() and not p.is_symlink() for _, p, _ in pairs)
    deployed = []
    for source, target, mode in pairs:
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open('xb') as stream: stream.write(source.read_bytes())
        target.chmod(mode)
        assert sha(target) == sha(source) and target.stat().st_uid == os.getuid()
        deployed.append({'path': str(target.relative_to(DEST)), 'sha256': sha(target), 'mode': oct(mode)})
    (OUT / 'backend-deployment.json').write_text(json.dumps({'phase3a': 'd8d40015c2e27a72718bbf2b5e47f1250b3af6ca', 'files': deployed}, indent=2) + '\n')
    print(json.dumps({'deployed': len(deployed), 'binary_matches_phase3a': True}))

if __name__ == '__main__': main()
