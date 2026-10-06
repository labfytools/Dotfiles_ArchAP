"""Validation consolidée Phase 2B ; aucun compteur documentaire = restauration."""
import ast
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from research import HERE, REPO, atomic_json, exact_assignment

BASELINE = "168bedb486231a6be40dc6173165f9883e49cf83"
ACTIVE_DIFF = "fa6046538b3bf452009993cb79de9c123d54095336240e8942c127885716e2f3"
OUT = REPO / "docs/research/session-v2-phase2b"


def sha(data): return hashlib.sha256(data).hexdigest()
def git(*args, cwd=REPO): return subprocess.check_output(["git", *args], cwd=cwd)


def main():
    checks = []
    def check(name, good):
        checks.append({"name": name, "pass": bool(good)})
        assert good, name
    check("phase2_commit", git("rev-parse", "HEAD").decode().strip() == BASELINE)
    check("isolated_branch", git("branch", "--show-current").decode().strip() == "refactor/session-restore-v2")
    check("frozen_tracked_files", not git("diff", "HEAD", "--"))
    check("real_index_empty", not git("diff", "--cached", "--"))
    check("active_head", git("rev-parse", "HEAD", cwd="/home/fy59/.dotfiles").decode().strip() == "d41131037fc9aa468350134451cb137e37bfb3e4")
    check("active_diff", sha(git("diff", "--binary", "HEAD", cwd="/home/fy59/.dotfiles")) == ACTIVE_DIFF)
    p2 = json.loads((REPO / "docs/research/session-v2-phase2/validation.json").read_text())
    for row in p2["files"]: check("phase2_sha:" + row["path"], sha((REPO / row["path"]).read_bytes()) == row["sha256"])
    check("phase2_gates", p2["gates"]["anchors_swap"] == "GO_ANCHORS_SWAP" and p2["gates"]["firefox_exact"] == "NO_GO_FIREFOX_EXACT_IDENTITY")
    manifest = json.loads((HERE / "extension/manifest.json").read_text())
    check("minimal_permissions", set(manifest["permissions"]) == {"sessions", "nativeMessaging"})
    check("no_content_or_hosts", not any(k in manifest for k in ("host_permissions", "content_scripts", "optional_permissions")))
    check("fixed_extension_id", manifest["browser_specific_settings"]["gecko"]["id"] == "labfy-window-identity-test@labfy.invalid")
    background = (HERE / "extension/background.js").read_text()
    check("no_navigation_api", not any(s in background for s in ("browser.tabs.", "browser.history.", "browser.cookies.", "browser.sessions.getRecentlyClosed(", ".title;", ".url;")))
    check("getall_unpopulated", "populate: false" in background)
    host = (HERE / "native_host.py").read_text()
    check("no_host_execution", not any(s in host for s in ("subprocess", "os.system", "eval(", "exec(")))
    check("strict_input_fields", 'set(message) != {"op", "uuid", "runtime_token"}' in host)
    for file in HERE.glob("*.py"):
        ast.parse(file.read_text())
        check("python_syntax:" + file.name, True)
    subprocess.run(["node", "--check", str(HERE / "extension/background.js")], check=True)
    check("javascript_syntax", True)
    data = json.loads((OUT / "results.json").read_text())
    check("suite_result", data["result"] == "PASS")
    check("no_profile_or_navigation_read", data["navigation_data_read"] is False and data["user_profile_access"] is False)
    expected = set(data["logical_uuids"].values())
    check("distinct_source_uuids", len(expected) == 2)
    close = data["close_restore"]
    check("close_restore_uuid", {r["uuid"] for r in close["rows"]} == expected)
    check("close_restore_changed_id", {r["windowId"] for r in close["before"]} != {r["windowId"] for r in close["rows"]})
    check("twenty_full_restarts", len(data["cycles"]) == 20)
    for row in data["cycles"]:
        check("restart:" + str(row["cycle"]), row["clean_exit"] and row["cardinality"] == 2 and
              not row["collisions"] and not row["missing"] and {r["uuid"] for r in row["new"]} == expected and
              all(r["existed"] for r in row["ready"]["rows"]))
    for row in data["runtime_checks"]: check("runtime:" + row["name"], row["pass"])
    check("extension_actually_absent", data["extension_absent"]["pass"])
    swap = next(r for r in data["runtime_checks"] if r["name"] == "exact_firefox_anchors_swap")
    check("final_tree", swap["final_tree"] == {"TEST_ONLY_EXACT": {"splitv": ["A", {"splith": ["K", "B"]}]}})
    check("final_zero_anchors", swap["anchors_remaining"] == 0)
    titles = json.loads((OUT / "title-cases.json").read_text())
    check("two_three_titles", titles["pass"] and [r["count"] for r in titles["cases"]] == [2, 3] and
          all(r["same_pid"] and r["titles_equal"] and r["cleaned"] for r in titles["cases"]))
    security = json.loads((OUT / "security.json").read_text())["checks"]
    check("security_tests", len(security) == 22 and all(r["pass"] for r in security))
    check("missing_expected_uuid_no_fallback", exact_assignment(expected, [{"uuid": "different"}]) == "EXACT_WINDOW_IDENTITY_MISSING")
    audit = json.loads((OUT / "api-audit.json").read_text())
    check("nine_local_apis", len(audit["apis"]) == 9 and all(r["available"] for r in audit["apis"]))
    private = Path(data["laboratory"]) / "identity"
    for file in ("firefox", "libxul.so", "omni.ja", "browser/omni.ja"):
        check("unmodified_firefox:" + file, sha((private / "firefox" / file).read_bytes()) == sha((Path("/usr/lib/firefox") / file).read_bytes()))
    for name in ("labfy_test_identity", "labfy_test_control"):
        file = private / "home/.mozilla/native-messaging-hosts" / (name + ".json")
        native = json.loads(file.read_text())
        check("native_allowlist:" + name, native["allowed_extensions"] == [manifest["browser_specific_settings"]["gecko"]["id"]] and native["type"] == "stdio" and
              Path(native["path"]).parent == private and file.stat().st_mode & 0o777 == 0o600)
    # Ne conserver aucun environnement : simple détection du préfixe du labo.
    remaining = []
    for proc in Path("/proc").iterdir():
        if not proc.name.isdigit(): continue
        try:
            if b"XDG_RUNTIME_DIR=/tmp/labfy-session-v2-TEST_ONLY-" in (proc / "environ").read_bytes(): remaining.append(proc.name)
        except (PermissionError, FileNotFoundError, ProcessLookupError): pass
    check("no_test_processes", not remaining)
    # Champs de résultats sensibles interdits, y compris dans les listes imbriquées.
    def private_keys(value):
        if isinstance(value, dict):
            return not ({"url", "title", "cookies", "history", "sessionstore", "environment", "tabs", "content"} & set(value)) and all(private_keys(v) for v in value.values())
        if isinstance(value, list): return all(private_keys(v) for v in value)
        return True
    check("result_privacy_fields", private_keys(data) and private_keys(titles))
    files = sorted([p for p in HERE.rglob("*") if p.is_file() and "__pycache__" not in p.parts] +
                   [p for p in OUT.glob("*") if p.is_file() and p.name not in ("validation.json", "phase2b.patch")] +
                   [REPO / "docs/session-restore-v2-phase2b.md"])
    entries, patches = [], []
    for file in files:
        content = file.read_bytes()
        check("whitespace:" + str(file.relative_to(REPO)), all(line.rstrip(b" \t") == line for line in content.splitlines()))
        entries.append({"path": str(file.relative_to(REPO)), "sha256": sha(content)})
        diff = subprocess.run(["git", "diff", "--no-index", "--", "/dev/null", str(file.relative_to(REPO))], cwd=REPO, capture_output=True)
        assert diff.returncode in (0, 1)
        patches.append(diff.stdout)
    patch = b"".join(patches)
    (OUT / "phase2b.patch").write_bytes(patch)
    totals = {"evidence_checks": len(checks), "full_restart_series": 20, "additional_inverted_full_restart": 1,
              "runtime_checks": len(data["runtime_checks"]), "extension_absent": 1, "title_cases": len(titles["cases"]),
              "security_checks": len(security)}
    gates = {"window_value_close_restore": "PASS", "window_value_full_restart_restore": "PASS",
             "duplicate_title_uuid_identity": "PASS", "title_preface_sway_correlation": "PASS",
             "focus_correlation": "NOT_TESTED_NOT_NEEDED", "exact_firefox_anchors_swap": "PASS",
             "privacy": "PASS", "native_host": "PASS", "identity_bridge": "GO_FIREFOX_EXACT_IDENTITY_BRIDGE",
             "phase3_identity": "GO_FIREFOX_EXACT_IDENTITY", "production": "NOT_STARTED", "multi_output_physical": "UNVALIDATED"}
    atomic_json(OUT / "validation.json", {"phase2_commit": BASELINE, "evidence_checks": checks, "totals": totals,
                "runtime_identity_tests": data["runtime_checks"], "security_tests": security, "gates": gates,
                "files": entries, "patch_sha256": sha(patch), "active_diff_sha256": ACTIVE_DIFF})
    print(json.dumps({"totals": totals, "gates": gates}))


if __name__ == "__main__": main()
