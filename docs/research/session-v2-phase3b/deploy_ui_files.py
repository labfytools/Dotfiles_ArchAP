"""Déployer seulement les nouveaux composants, avant tout raccordement live."""
import hashlib
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / 'quickshell/.config/quickshell/labfy-sway'
DEST = Path('/home/fy59/.dotfiles/quickshell/.config/quickshell/labfy-sway')
NAMES = ['SessionStartupPromptV2.qml', 'controlcenter/SessionManagerV2.qml',
         'sessionui/qmldir', 'sessionui/Protocol.js', 'sessionui/SessionV2Service.qml']

def main():
    manifest = json.loads((Path(__file__).parent / 'predeploy/manifest.json').read_text())
    for name, old in manifest['files'].items():
        p = Path('/home/fy59/.dotfiles') / name
        assert p.exists() == old['exists']
        if old['sha256']: assert hashlib.sha256(p.read_bytes()).hexdigest() == old['sha256'], 'PREEXISTING_FILE_CHANGED'
    assert all(not (DEST / name).exists() for name in NAMES)
    for name in NAMES:
        target = DEST / name
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open('xb') as stream: stream.write((SOURCE / name).read_bytes())
        target.chmod(0o644)
    print('PREEXISTING_FILES_UNCHANGED=PASS; NEW_UI_COMPONENTS_DEPLOYED=5')

if __name__ == '__main__': main()
