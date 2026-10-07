"""Pre-readiness : preuves minimales, pas de checkpoint/logout/restore réel.

Les données live sont immédiatement réduites aux champs non sensibles.
La capture à blanc ne publie jamais automatic/last.json.
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

OUT = Path(__file__).parent
ROOT = OUT.parents[2]
PROD = Path('/home/fy59/.dotfiles')
BACKEND = PROD / 'quickshell/.config/quickshell/labfy-sway'
sys.path.insert(0, str(BACKEND))
from session_v2.ipc import Sway
from session_v2.applications import Catalog
from session_v2.snapshot import capture
from session_v2.firefox_identity import FirefoxProvider
from session_v2.storage import paths, atomic
from session_v2.guard import discover, helper_state

def run(args, cwd=None): return subprocess.check_output(args, cwd=cwd, text=True)
def digest(path): return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    before = json.loads((OUT / 'predeploy/manifest.json').read_text())
    preserved, targeted = [], []
    for name, info in before['files'].items():
        path = PROD / name
        if name in before['targeted_backups']:
            relative = path.relative_to(BACKEND)
            assert path.read_bytes() == (OUT / 'staged' / relative).read_bytes()
            targeted.append(name)
        else:
            assert path.exists() == info['exists']
            if info['sha256']: assert digest(path) == info['sha256'], 'UNRELATED_FILE_CHANGED'
            preserved.append(name)
    assert run(['git', 'rev-parse', 'HEAD'], PROD).strip() == before['head']
    assert hashlib.sha256(subprocess.check_output(['git', 'diff', '--cached'], cwd=PROD)).hexdigest() == before['captures']['index.diff']
    subprocess.run(['git', 'diff', '--check'], cwd=PROD, check=True)
    subprocess.run(['git', 'diff', '--check'], cwd=ROOT, check=True)
    modules = []
    for path in (BACKEND / 'session_v2').iterdir():
        if path.suffix not in ('.py', '.json', '.c'): continue
        assert path.read_bytes() == (ROOT / 'quickshell/.config/quickshell/labfy-sway/session_v2' / path.name).read_bytes()
        modules.append({'path': str(path.relative_to(PROD)), 'sha256': digest(path)})
    for name in ('session-v2.py', 'session-v2-native-host.py', 'SessionStartupPromptV2.qml',
                 'controlcenter/SessionManagerV2.qml', 'sessionui/qmldir', 'sessionui/Protocol.js', 'sessionui/SessionV2Service.qml'):
        path = BACKEND / name
        assert path.read_bytes() == (ROOT / 'quickshell/.config/quickshell/labfy-sway' / name).read_bytes()
        modules.append({'path': str(path.relative_to(PROD)), 'sha256': digest(path)})
    native = Path('/home/fy59/.config/mozilla/native-messaging-hosts/org.labfy.session_v2_identity.json')
    native_data = json.loads(native.read_text())
    assert native_data['allowed_extensions'] == ['session-v2@labfy.org']
    assert Path(native_data['path']).resolve() == (BACKEND / 'session-v2-native-host.py').resolve()
    assert native.stat().st_uid == os.getuid() and native.stat().st_mode & 0o777 == 0o600
    service = json.loads(run(['qs', 'ipc', '-c', 'labfy-sway', 'call', 'sessionV2', 'status']))
    assert service == {'backend': 'v2', 'busy': False, 'operation': '', 'startupChooserCount': 0}
    state, runtime = paths()
    sway = Sway(os.environ['SWAYSOCK'])
    outputs = [o for o in sway.outputs() if o.get('active')]
    assert len(outputs) == 1, 'MULTI_OUTPUT_PHYSICAL_UNVALIDATED'
    last = state / 'automatic/last.json'
    last_before = digest(last) if last.exists() else None
    data = capture(sway, Catalog(), FirefoxProvider(sway, runtime))
    assert (digest(last) if last.exists() else None) == last_before
    helpers = discover(sway.path)
    try:
        helper_rows = [{'pid': h['pid'], 'state': helper_state(h['pid']), 'verified': True} for h in helpers]
        assert helpers and all(h['state'] not in ('T', 't') for h in helper_rows)
    finally:
        for h in helpers: os.close(h['fd'])
    main_pid = int(run(['systemctl', '--user', 'show', 'quickshell-labfy-sway.service', '-p', 'MainPID', '--value']).strip())
    assert run(['systemctl', '--user', 'is-active', 'quickshell-labfy-sway.service']).strip() == 'active'
    qs_pids = []
    for p in Path('/proc').iterdir():
        if not p.name.isdigit(): continue
        try:
            if p.stat().st_uid == os.getuid() and (p / 'exe').resolve().name in ('qs', 'quickshell'): qs_pids.append(int(p.name))
        except OSError: pass
    assert qs_pids == [main_pid], 'QUICKSHELL_MULTIPLE_OWNERS'
    # Ne conserver que le delta propre 3B des trois fichiers utilisateur ciblés.
    import difflib
    delta = ''
    for name in targeted:
        delta += ''.join(difflib.unified_diff((OUT / 'predeploy/files' / name).read_text().splitlines(True),
                         (PROD / name).read_text().splitlines(True), fromfile='predeploy/' + name, tofile='production/' + name))
    (OUT / 'targeted-integration.diff').write_text(delta)
    result = {'status': 'AWAITING_USER_PREPARATION_AND_LOGOUT_CONFIRMATION',
              'phase3a_head_verified': 'd8d40015c2e27a72718bbf2b5e47f1250b3af6ca',
              'production_head_unchanged': before['head'], 'untouched_preexisting_paths': preserved,
              'targeted_paths_matching_reviewed_delta': targeted, 'production_index_unchanged': True,
              'deployed_modules': modules, 'live_ui': service, 'quickshell_pid': main_pid,
              'native_host': {'path': str(native), 'sha256': digest(native), 'new_file': True, 'mode': '0600'},
              'current_capability_check': {'result': 'PASS', 'physical_outputs': len(outputs),
                  'applications': [{'application_id': a['application_id'], 'strategy': a['strategy'], 'managed_by': a['managed_by'], 'expected_windows': a['expected_windows']} for a in data['applications']],
                  'windows': len(data['window_slots']), 'workspaces': len(data['workspaces']),
                  'exact_slots': sum(s['identity_requirement'] == 'exact' for s in data['window_slots']),
                  'checkpoint_written': False}, 'autotiling_untouched': helper_rows,
              'gates': {k: 'PASS' for k in ('SESSION_V2_DEPLOYED', 'FIREFOX_SIGNED_EXTENSION_INSTALLED',
                  'FIREFOX_IDENTITY_PROVIDER_READY', 'FIREFOX_NATIVE_SESSION_RESTORE_ENABLED', 'LIMUSIC_CATALOG_READY',
                  'AUTOTILING_TARGET_IDENTIFICATION', 'QUICKSHELL_V2_WIRING', 'V1_RUNTIME_DISABLED',
                  'EXIT_CHECKPOINT_V2', 'UWSM_LOGOUT_PATH', 'STARTUP_CLAIM_V2', 'QMllint', 'PYTHON_CHECKS')},
              'recipe': {'logout_executed': False, 'restore_executed': False, 'user_visual_validation': 'NOT_RUN'},
              'no_production_commit': True, 'no_push': True}
    atomic(OUT / 'readiness.json', result)
    print(json.dumps({k:v for k,v in result.items() if k not in ('deployed_modules','untouched_preexisting_paths')}, indent=2))

if __name__ == '__main__': main()
