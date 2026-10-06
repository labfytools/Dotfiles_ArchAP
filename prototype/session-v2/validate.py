"""Validation consolidée : catégories séparées et empreintes, sans mutation Sway."""
import ast
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
import tarfile
import jsonschema
from lab import REPO, ROOT, atomic_json

OUT = REPO / "docs/research/session-v2-phase2"
PHASE1 = "ede8111b66e883c8dfe916703a03ba6a8afeece2"


def main():
    checks = []
    def check(name, value):
        checks.append({"name": name, "pass": bool(value)})
        if not value: raise AssertionError(name)
    def git(*args, cwd=REPO):
        return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True).stdout
    previous = json.loads((REPO / "docs/research/session-v2/validation.json").read_text())
    for entry in previous["files"]:
        check("Phase1 " + entry["path"], hashlib.sha256((REPO / entry["path"]).read_bytes()).hexdigest() == entry["sha256"])
    check("Commit Phase1", git("rev-parse", "HEAD").decode().strip() == PHASE1)
    check("Aucun delta suivi après commit Phase1", not git("diff", "--name-only", "HEAD"))
    active = Path("/home/fy59/.dotfiles")
    check("HEAD dépôt actif", git("rev-parse", "HEAD", cwd=active).decode().strip() == "d41131037fc9aa468350134451cb137e37bfb3e4")
    active_hash = hashlib.sha256(git("diff", "--binary", "HEAD", cwd=active)).hexdigest()
    check("Diff actif intact", active_hash == previous["active_tracked_diff_sha256"])
    audit = json.loads((REPO / "docs/research/session-v2/local-audit.json").read_text())
    check("Archive V1", hashlib.sha256((REPO / "docs/research/session-v2/v1-knowledge.tar.gz").read_bytes()).hexdigest() == audit["v1_archive_sha256"])
    check("Sources V1 actives intactes", all(hashlib.sha256((active / f["path"]).read_bytes()).hexdigest() == f["sha256"] for f in audit["v1_knowledge_manifest"]))
    for file in ROOT.glob("*.py"):
        ast.parse(file.read_text(), filename=str(file))
    check("Syntaxe Python", True)
    schema = json.loads((OUT / "session-schema.json").read_text())
    sample = json.loads((OUT / "session-example.json").read_text())
    jsonschema.Draft202012Validator.check_schema(schema)
    jsonschema.validate(sample, schema)
    check("Schéma et exemple JSON", True)
    # Les relations croisées complètent le JSON Schema sans charger le modèle runtime.
    apps = {a["application_id"]: a for a in sample["applications"]}
    slots = {s["slot_id"]: s for s in sample["window_slots"]}
    seen = set()
    def visit(node, workspace, path):
        if "slot_id" in node:
            s = slots[node["slot_id"]]
            assert s["slot_id"] not in seen and s["workspace"] == workspace and s["tree_path"] == path
            seen.add(s["slot_id"])
        else:
            for index, child in enumerate(node["children"]): visit(child, workspace, path + [index])
    for w in sample["workspaces"]: visit(w["root"], w["workspace"], [])
    check("Exemple : relations slots/arbre/cardinalité", seen == set(slots) and all(
        sum(s["application_id"] == a for s in slots.values()) == app["expected_windows"] for a, app in apps.items()))
    runtime = json.loads((OUT / "runtime.json").read_text())["runtime_restore_tests"]
    base = [r for r in runtime if "order_index" in r]
    check("15 shapes, 84 exécutions ordonnées", len(base) == 84 and len({r["shape_name"] for r in base}) == 15)
    check("Arbres, ordre et nettoyage", all(r["status"] == "PASS" and r["anchors_final"] == 0 and
          r["final_live_normalized"] == r["target"] == r["post_resume"] for r in base))
    check("Contrôle autotiling actif divergent", any(r["autotiling"] == "active" and r["shape_name"] == "H_ABC" and r["status"] == "FAIL" for r in runtime))
    check("Aucune autre divergence inattendue", all(r["status"] == "PASS" or (r["autotiling"] == "active" and r["shape_name"] == "H_ABC") for r in runtime))
    check("Autotiling suspendu maîtrisé", all(r["status"] == "PASS" for r in runtime if r["autotiling"] == "suspended"))
    check("Tous les ancrages nettoyés", all(r["anchors_final"] == 0 for r in runtime))
    check("Same-app cardinalité et identité séparées", all(r["semantic_window_identity"] == "UNPROVEN" and r["slot_cardinality"] == "PROVEN" for r in runtime if r["same_app"]))
    check("Same-app métadonnées observées identiques", all(len(r["same_app_observed"]) == r["same_app_count"] and all(len({n[k] for n in r["same_app_observed"]}) == 1 for k in ("app_id", "pid", "title")) for r in runtime if r["same_app"]))
    check("Floating et multi-workspace", any(r.get("multi_workspace") and r["floating"]["verified"] and r["focus_verified"] for r in runtime))
    safety = json.loads((OUT / "safety.json").read_text())
    check("Tests purs et sûreté runtime", all(r["pass"] for group in ("evidence_checks", "runtime_restore_tests") for r in safety[group]))
    crashes = json.loads((OUT / "crash.json").read_text())["crash_tests"]
    check("9 tests guard", len(crashes) == 9 and all(c["pass"] for c in crashes))
    check("Six SIGKILL et borne de reprise", all(c["engine_returncode"] == -9 and c["kill_to_guard_complete_ms"] < 2000 and c["helpers_resumed"] == 1 for c in crashes[:6]))
    fox = json.loads((OUT / "firefox.json").read_text())
    cycles = fox["cycles"]
    check("10 cycles Firefox complets et propres", len(cycles) == 10 and fox["final_exit"] == 0 and all(c["clean_exit"] == 0 and c["count"] == 2 and c["event_error"] is None for c in cycles))
    check("Snapshot logique A,B réellement construit", all(c["snapshot_tree_order"] == ["A", "B"] for c in cycles))
    title_probe = json.loads((OUT / "firefox-title.json").read_text())
    check("Collision de titres synthétiques", len(title_probe["title_collision_metadata"]) == 2 and len({n["title"] for n in title_probe["title_collision_metadata"]}) == 1)
    check("Marks non persistants", not any(c["marks_persisted"] for c in cycles))
    check("Pas de lecture état interne ou profil utilisateur", not fox["user_profile_access"] and not fox["sessionstore_read"] and not fox["web_content_read"])
    # Contrôle local d'absence de processus du laboratoire ; environnements non conservés.
    leaks = []
    for p in Path("/proc").glob("[0-9]*/environ"):
        try:
            if b"XDG_RUNTIME_DIR=/tmp/labfy-session-v2-TEST_ONLY-" in p.read_bytes(): leaks.append(int(p.parent.name))
        except OSError: pass
    check("Aucun processus TEST_ONLY résiduel", not leaks)
    files = sorted([p for p in ROOT.rglob("*") if p.is_file() and "__pycache__" not in p.parts] +
                   [p for p in OUT.iterdir() if p.is_file() and p.name not in ("validation.json", "phase2.patch")])
    doc = REPO / "docs/session-restore-v2-phase2.md"
    if doc.exists(): files.append(doc)
    for file in files:
        check("Whitespace " + file.name, all(l == l.rstrip() for l in file.read_text().splitlines()))
    runtime_summary = [{"index": i, "shape": r.get("shape_name"), "autotiling": r["autotiling"],
                        "observed": r["status"], "expected": "FAIL" if r["autotiling"] == "active" and r.get("shape_name") == "H_ABC" else "PASS",
                        "anchors_final": r["anchors_final"]} for i, r in enumerate(runtime)]
    result = {"phase1_commit": PHASE1,
              "evidence_checks": checks + safety["evidence_checks"],
              "runtime_restore_tests": {"structural": runtime_summary, "safety": safety["runtime_restore_tests"]},
              "crash_tests": crashes,
              "identity_tests": {"firefox_cycles": cycles, "title_collision": True, "same_app": [{"windows": r["same_app_count"], "cardinality": r["slot_cardinality"], "semantic_identity": r["semantic_window_identity"]} for r in runtime if r.get("same_app_count")]},
              "totals": {"evidence_checks": len(checks) + len(safety["evidence_checks"]), "structural_runtime": len(runtime), "structural_successes": sum(r["status"] == "PASS" for r in runtime), "expected_interference_failures": 1, "safety_runtime": len(safety["runtime_restore_tests"]), "crash_guard": len(crashes), "firefox_restore_cycles": len(cycles)},
              "gates": {"anchors_swap": "GO_ANCHORS_SWAP", "arrival_order": "PASS", "firefox_identity": "UNPROVEN", "firefox_exact": "NO_GO_FIREFOX_EXACT_IDENTITY", "multi_output_physical": "UNVALIDATED"},
              "active_diff_sha256": active_hash, "files": [{"path": str(p.relative_to(REPO)), "sha256": hashlib.sha256(p.read_bytes()).hexdigest()} for p in files]}
    patch = bytearray()
    for file in files:
        r = subprocess.run(["git", "diff", "--no-index", "--", "/dev/null", str(file.relative_to(REPO))], cwd=REPO, capture_output=True)
        assert r.returncode == 1
        patch.extend(r.stdout)
    (OUT / "phase2.patch").write_bytes(patch)
    result["patch_sha256"] = hashlib.sha256(patch).hexdigest()
    atomic_json(OUT / "validation.json", result)
    print(json.dumps({"totals": result["totals"], "gates": result["gates"]}))


if __name__ == "__main__": main()
