"""Self-test utilisateur autorisé : identité seulement, aucune restauration.

Le tree reste en mémoire ; seuls UUID/con_id et booléens sont conservés.
Aucune URL, aucun titre original, aucune donnée d'onglet n'est exporté.
"""
import hashlib
import json
import os
from pathlib import Path
import sys
import zipfile

OUT = Path(__file__).parent
ROOT = OUT.parents[2]
BACKEND = Path('/home/fy59/.dotfiles/quickshell/.config/quickshell/labfy-sway')
sys.path.insert(0, str(BACKEND))
from session_v2.ipc import Sway
from session_v2.storage import paths, atomic
from session_v2.firefox_identity import FirefoxProvider
from session_v2.guard import discover, helper_state
from session_v2.errors import Failure

def main():
    profile = Path('/home/fy59/.config/mozilla/firefox/v9ybzf14.default-release')
    addon = next(a for a in json.loads((profile / 'extensions.json').read_text())['addons'] if a['id'] == 'session-v2@labfy.org')
    package = Path(addon['path']).resolve()
    with zipfile.ZipFile(package) as archive:
        manifest = json.loads(archive.read('manifest.json'))
        expected = json.loads((ROOT / 'firefox-extension/session-v2/manifest.json').read_text())
        assert manifest == expected
        assert archive.read('background.js') == (ROOT / 'firefox-extension/session-v2/background.js').read_bytes()
        assert {'META-INF/mozilla.rsa', 'META-INF/cose.sig'}.issubset(archive.namelist())
    assert addon['signedState'] == 2 and addon['active'] and not addon['userDisabled'] and not addon['appDisabled']
    assert addon['location'] == 'app-profile' and not addon.get('temporarilyInstalled', False)
    evidence = {'extension': {'id': addon['id'], 'version': addon['version'], 'enabled': True,
                'install_type': 'app-profile', 'signature': 'SIGNEDSTATE_SIGNED', 'signed_state': 2,
                'package': str(package), 'sha256': hashlib.sha256(package.read_bytes()).hexdigest(),
                'permissions': manifest['permissions'], 'candidate_code_identical': True},
                'FIREFOX_SIGNED_EXTENSION_INSTALLED': 'PASS'}
    # Lire exclusivement la préférence autorisée ; jamais exporter prefs.js.
    import re
    preference = re.findall(r'^user_pref\("browser.startup.page", (\d+)\);$', (profile / 'prefs.js').read_text(), re.M)
    evidence['browser_startup_page_recorded'] = int(preference[-1]) if preference else None
    sway = Sway(os.environ['SWAYSOCK'])
    _, runtime = paths()
    provider = FirefoxProvider(sway, runtime)
    nodes = [n for n in sway.windows() if n.get('app_id') in ('firefox', 'org.mozilla.firefox')]
    try:
        mapping = provider.capture(nodes)
        assert nodes and len(mapping) == len(nodes)
        clean = not any((n.get('name') or '').startswith('[LABFY:') for n in sway.windows() if n.get('app_id') in ('firefox', 'org.mozilla.firefox'))
        assert clean
        evidence.update(provider_handshake='PASS', title_preface_cleanup='PASS', mapping=mapping)
    except Failure as exc:
        evidence.update(provider_handshake='FAIL', reason=exc.code)
    helpers = discover(sway.path)
    try:
        evidence['autotiling'] = [{'pid': h['pid'], 'script': h['script'], 'state': helper_state(h['pid']), 'uid_executable_socket_verified': True} for h in helpers]
    finally:
        for h in helpers: os.close(h['fd'])
    evidence['application_counts'] = {}
    for n in sway.windows():
        app = n.get('app_id') or 'xwayland-unsupported'
        evidence['application_counts'][app] = evidence['application_counts'].get(app, 0) + 1
    atomic(OUT / 'firefox-and-runtime-audit.json', evidence)
    print(json.dumps(evidence, indent=2))

if __name__ == '__main__': main()
