"""Consolidation honnête : tests exécutés != scénarios runtime != hachages.

Les expériences runtime sont exécutées par leurs runners dédiés. Ce programme
ne les invente pas ni ne multiplie leur nombre par celui de leurs assertions.
"""
import ast
import hashlib
import io
import json
import subprocess
import tarfile
import unittest
import zipfile
from common import *
from session_v2.storage import atomic
from session_v2.observability import validate as report_validate

BASELINE = "2db854ff5d658ce84a70c94a1aacd3ca3cbfdda2"
ACTIVE_HEAD = "d41131037fc9aa468350134451cb137e37bfb3e4"
ACTIVE_DIFF = "fa6046538b3bf452009993cb79de9c123d54095336240e8942c127885716e2f3"
EVIDENCE = REPO / "docs/research/session-v2-phase3a"


def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()
def git(*args, cwd=REPO): return subprocess.check_output(["git", *args], cwd=cwd)
def read_json(path): return json.loads(path.read_text())


def main():
    checks = []
    def check(name, okay):
        checks.append({"name": name, "pass": bool(okay)})
        assert okay, name
    check("isolated-worktree", str(REPO) == "/home/fy59/Documents/Development/labfy-session-restore-v2")
    check("branch", git("branch", "--show-current").decode().strip() == "refactor/session-restore-v2")
    check("phase2b-ancestor", subprocess.run(["git", "merge-base", "--is-ancestor", BASELINE, "HEAD"], cwd=REPO).returncode == 0)
    old = set(git("ls-tree", "-r", "--name-only", BASELINE).decode().splitlines())
    changed = set(git("diff", "--name-only", BASELINE).decode().splitlines())
    check("all-pre-phase3a-tracked-files-unchanged", not old.intersection(changed))
    check("active-head-unchanged", git("rev-parse", "HEAD", cwd="/home/fy59/.dotfiles").decode().strip() == ACTIVE_HEAD)
    check("active-diff-unchanged", hashlib.sha256(git("diff", "--binary", "HEAD", cwd="/home/fy59/.dotfiles")).hexdigest() == ACTIVE_DIFF)
    for phase in ("session-v2-phase2", "session-v2-phase2b"):
        previous = read_json(REPO / "docs/research" / phase / "validation.json")
        for f in previous["files"]: check("frozen:" + f["path"], sha(REPO / f["path"]) == f["sha256"])
    check("phase2b-exact-approved", previous["gates"]["identity_bridge"] == "GO_FIREFOX_EXACT_IDENTITY_BRIDGE" and previous["gates"]["phase3_identity"] == "GO_FIREFOX_EXACT_IDENTITY")

    suite = unittest.defaultTestLoader.discover(str(REPO / "tests/session_v2"), pattern="test_*.py")
    unit = unittest.TextTestRunner(stream=io.StringIO()).run(suite)
    check("unit-suite", unit.wasSuccessful())

    runtime = read_json(EVIDENCE / "runtime.json")["cases"]
    check("structural-count", len(runtime) == 35)
    for i, row in enumerate(runtime):
        r = report_validate(row["result"])
        check(f"runtime-result-{i}", r["status"] == "success" and r["final_tree_verified"] and r["final_focus_verified"] and r["anchors_created"] == r["anchors_cleaned"])
    failures = read_json(EVIDENCE / "failures.json")["cases"]
    check("runtime-negative-reasons", {r["report"]["reason"] for r in failures} == {"APPLICATION_WINDOWS_INCOMPLETE", "UNEXPECTED_EXTRA_WINDOW", "WORKSPACE_OCCUPIED"})
    check("runtime-negative-safety", all(r["apps_preserved"] and r["anchors_remaining"] == 0 and r["helper_recovered"] for r in failures))
    crashes = read_json(EVIDENCE / "crash.json")["cases"]
    killed = [r for r in crashes if r["kill_to_recovery_ms"] is not None]
    check("seven-real-sigkill", len(killed) == 7 and all(r["returncode"] == -9 and r["report"]["status"] == "interrupted" and r["kill_to_recovery_ms"] < 3000 for r in killed))
    check("crash-ownership-recovery", len(crashes) == 9 and all(r["apps_preserved"] and r["foreign_preserved"] and r["state_preserved"] and r["anchors_remaining"] == 0 for r in crashes))
    firefox = read_json(EVIDENCE / "firefox.json")
    check("firefox-integrated-success", firefox["result"] == "PASS" and firefox["restore"]["status"] == "success" and firefox["capture_exact"] and firefox["close_restore_uuid"])
    old_order = [key for key, value in sorted(firefox["initial"].items(), key=lambda pair: pair[1])]
    check("firefox-reverse-identical-titles", firefox["inverted"]["runtime_uuid_order"] == list(reversed(old_order)) and firefox["inverted"]["same_pid"] and firefox["inverted"]["duplicate_titles"])
    check("firefox-exact-final", firefox["anchors_remaining"] == 0 and firefox["restore"]["identity_level"] == "exact" and firefox["restore"]["final_tree_verified"] and firefox["restore"]["final_focus_verified"])
    check("firefox-provider-restart", firefox["host_restart"] and firefox["missing_provider"] == "FIREFOX_IDENTITY_PROVIDER_UNAVAILABLE")
    security = read_json(EVIDENCE / "security.json")["cases"]
    check("security-suite", len(security) == 22 and all(r["pass"] for r in security))

    source = BACKEND / "session_v2"
    for p in sorted(source.glob("*.py")):
        ast.parse(p.read_text())
        check("no-v1-prototype-dependency:" + p.name, "prototype/" not in p.read_text() and "from session." not in p.read_text() and "import session." not in p.read_text())
    check("javascript-syntax", subprocess.run(["node", "--check", str(REPO / "firefox-extension/session-v2/background.js")], capture_output=True).returncode == 0)
    package = REPO / "build/session-v2"
    manifest = read_json(package / "manifest.json")
    check("packages-not-signed-not-installed", manifest["signed"] is False and manifest["installed"] is False)
    for name, digest in manifest["files"].items(): check("package-sha:" + name, sha(package / name) == digest)
    with zipfile.ZipFile(package / "labfy-session-v2-unsigned.xpi") as archive:
        check("xpi-exact-sources", set(archive.namelist()) == {"manifest.json", "background.js"} and all(archive.read(n) == (REPO / "firefox-extension/session-v2" / n).read_bytes() for n in archive.namelist()))
    with tarfile.open(package / "labfy-session-v2-backend.tar.gz") as archive:
        check("backend-package-current", all(archive.extractfile("session_v2/" + p.name).read() == p.read_bytes() for p in source.glob("*.py")))
        check("schema-package-current", archive.extractfile("session_v2/schema-v1.json").read() == (source / "schema-v1.json").read_bytes())
        check("anchor-package-current", archive.extractfile("session_v2/libexec/labfy-v2-anchor").read() == (package / "labfy-v2-anchor").read_bytes())
    check("git-diff-check", subprocess.run(["git", "diff", "--check"], cwd=REPO).returncode == 0)
    # Vérification de durée de vie, sans exporter cmdline ni environnement.
    # Seuls les sockets TEST_ONLY sous le préfixe possédé sont concernés.
    residual = 0
    for p in Path("/proc").iterdir():
        if not p.name.isdigit(): continue
        try:
            if p.stat().st_uid != os.getuid(): continue
            with (p / "environ").open("rb") as stream: entries = stream.read(65536).split(b"\0")
            if any(e.startswith(b"SWAYSOCK=/tmp/labfy-session-v2-TEST_ONLY-") for e in entries): residual += 1
        except (OSError, ProcessLookupError): pass
    check("no-test-only-process-left", residual == 0)

    paths = list(source.glob("*")) + list((REPO / "tests/session_v2").glob("*.py"))
    paths += list((REPO / "firefox-extension/session-v2").glob("*")) + list(package.glob("*"))
    paths += list(EVIDENCE.glob("*.json")) + [EVIDENCE / "README.md", REPO / "tools/build-session-v2.py",
              BACKEND / "session-v2.py", BACKEND / "session-v2-native-host.py",
              REPO / "docs/session-restore-v2-production-design.md", REPO / "docs/session-restore-v2-phase3a.md"]
    paths = sorted(set(p for p in paths if p.is_file() and p.name != "validation.json"))
    for p in paths:
        if p.suffix in (".py", ".c", ".js", ".md", ".json", ".in"):
            check("whitespace:" + str(p.relative_to(REPO)), all(line == line.rstrip() for line in p.read_text().splitlines()))
    gates = {name: "PASS" for name in ("SESSION_V2_SCHEMA_READY", "CHECKPOINT_V2_READY", "APPLICATION_SLOT_MODEL_READY",
              "ANCHORS_SWAP_PRODUCTION_READY", "CRASH_GUARD_READY", "AUTOTILING_RECOVERY_READY", "FIREFOX_EXACT_PROVIDER_READY",
              "FIREFOX_PROVIDER_PACKAGE_READY", "FIREFOX_IDENTITY_PROVIDER_PACKAGE_READY", "RESTORE_ATTEMPT_V2_READY", "CLI_V2_READY", "V1_V2_COEXISTENCE_READY", "FULL_TEST_MATRIX_PASS")}
    gates.update(NO_PRODUCTION_DEPLOYMENT=True, MULTI_OUTPUT_PHYSICAL="UNVALIDATED",
                 FIREFOX_EXTENSION_PRODUCTION_INSTALL_STRATEGY="AMO_UNLISTED_SIGNED_XPI_WITH_EXPLICIT_OPT_IN")
    result = {"baseline_phase2b_commit": BASELINE, "active_head": ACTIVE_HEAD, "active_diff_sha256": ACTIVE_DIFF,
              "unit_tests": {"run": unit.testsRun, "failures": len(unit.failures), "errors": len(unit.errors)},
              "runtime_restore_tests": {"structural_successes": len(runtime), "expected_failures": len(failures)},
              "crash_tests": {"sigkill": len(killed), "controls": len(crashes) - len(killed)},
              "identity_tests": {"production_integrated_scenarios": 1, "phase2b_cycles_not_recounted": 20},
              "security_tests": {"cases": len(security)}, "evidence_checks": checks,
              "evidence_checks_total": len(checks), "gates": gates,
              "files": [{"path": str(p.relative_to(REPO)), "sha256": sha(p)} for p in paths]}
    atomic(EVIDENCE / "validation.json", result)
    print(json.dumps({k: v for k, v in result.items() if k not in ("files", "evidence_checks")}, indent=2))


if __name__ == "__main__": main()
