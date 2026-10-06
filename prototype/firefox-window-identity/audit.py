"""Audit des schémas/code du paquet Firefox installé, jamais des profils."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
from research import REPO, atomic_json


class Archive:
    """omni.ja est un ZIP optimisé Mozilla ; Info-ZIP sait lire son index décalé."""
    def __init__(self, path): self.path = path
    def read(self, member):
        reply = subprocess.run(["unzip", "-p", self.path, member], capture_output=True, timeout=5)
        if not reply.stdout or len(reply.stdout) > 1024 * 1024: raise ValueError("SOURCE_EXTRACTION_FAILED")
        return reply.stdout
    def __enter__(self): return self
    def __exit__(self, *_): pass


def main():
    sources = []
    apis = []
    with Archive("/usr/lib/firefox/browser/omni.ja") as archive:
        for name, required in (("sessions", ["setWindowValue", "getWindowValue", "removeWindowValue"]),
                               ("windows", ["getAll", "update", "onCreated", "onRemoved"])):
            path = f"chrome/browser/content/browser/schemas/{name}.json"
            data = archive.read(path)
            schema = next(x for x in json.loads(data) if x["namespace"] == name)
            sources.append({"archive": "browser/omni.ja", "member": path, "sha256": hashlib.sha256(data).hexdigest()})
            for api in required:
                item = next(x for x in schema.get("functions", []) + schema.get("events", []) if x["name"] == api)
                apis.append({"api": name + "." + api, "available": True,
                             "permissions": item.get("permissions", schema.get("permissions", []))})
        for name in ("ext-sessions.js", "ext-windows.js"):
            path = "chrome/browser/content/browser/parent/" + name
            data = archive.read(path)
            sources.append({"archive": "browser/omni.ja", "member": path, "sha256": hashlib.sha256(data).hexdigest()})
    with Archive("/usr/lib/firefox/omni.ja") as archive:
        path = "chrome/toolkit/content/extensions/schemas/runtime.json"
        data = archive.read(path)
        schema = next(x for x in json.loads(data) if x["namespace"] == "runtime")
        sources.append({"archive": "omni.ja", "member": path, "sha256": hashlib.sha256(data).hexdigest()})
        for name in ("connectNative", "sendNativeMessage"):
            api = next(x for x in schema["functions"] if x["name"] == name)
            apis.append({"api": "runtime." + name, "available": True, "permissions": api["permissions"]})
        constants = archive.read("modules/AppConstants.sys.mjs").decode()
        signing = "MOZ_REQUIRE_SIGNING: true" in constants
        unsigned_app = "MOZ_UNSIGNED_APP_SCOPE: true" in constants
        for path in ("modules/AppConstants.sys.mjs", "modules/addons/XPIInstall.sys.mjs", "modules/addons/XPIDatabase.sys.mjs"):
            sources.append({"archive": "omni.ja", "member": path, "sha256": hashlib.sha256(archive.read(path)).hexdigest()})
    app = Path("/usr/lib/firefox/application.ini").read_text()
    stamp = re.search(r"SourceStamp=(\w+)", app)[1]
    result = {"version": "157.0", "package": "157.0-1", "source_revision": stamp,
              "apis": apis, "sources": sources, "require_signing": signing, "unsigned_application_scope": unsigned_app,
              "official_documentation": [
                  "https://developer.mozilla.org/en-US/docs/Mozilla/Add-ons/WebExtensions/API/" + r["api"].replace(".", "/") for r in apis],
              "profile_read": False}
    atomic_json(REPO / "docs/research/session-v2-phase2b/api-audit.json", result)
    print("local APIs", len(apis), "PASS")


if __name__ == "__main__": main()
