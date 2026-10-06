#!/usr/bin/env python3
"""Validation des preuves de recherche, sans exécuter la V1 ni muter Sway."""
import ast
import hashlib
import json
from pathlib import Path
import subprocess
import tarfile
from probe import ROOT, walk


def main():
    repository = ROOT.parents[2]
    checks = []

    def check(name, condition):
        checks.append({"name": name, "pass": bool(condition)})
        if not condition:
            raise AssertionError(name)

    app = json.loads((ROOT / "append-layout-evidence.json").read_text())
    check("A-J exécutés", len(app["cases"]) == 10)
    check("Rejet natif sans mutation pour chaque variante", all(
        c["append_reply"] == [{"success": False, "parse_error": True,
                               "error": "Unknown/invalid command 'append_layout'"}]
        and not c["append_mutated_tree"] for c in app["cases"]))
    check("Critères Wayland", {k: v["matched"] for k, v in app["criteria"].items()} ==
          {"app_id": True, "class": False, "instance": False, "title": True})
    check("Autotiling change le contrôle d'arrivée", app["cases"][6]["live_shape"] != app["cases"][7]["live_shape"])
    anchors = json.loads((ROOT / "anchor-evidence.json").read_text())
    check("Trois variantes de swaps donnent la cible exacte", all(c["equal"] for c in anchors["cases"][:3]))
    check("Fenêtres réelles conservées y compris échec", all(c["real_windows_preserved"] for c in anchors["cases"]))
    check("Helpers repris", all(c.get("helper_resumed", True) for c in anchors["cases"]))
    check("Structure reste correcte après reprise", anchors["cases"][2]["post_resume_shape"] == anchors["cases"][2]["target"])
    check("Échec injecté sans ancrages résiduels", anchors["cases"][3]["post_resume_shape"] is None)
    multi = anchors["same_process"]
    check("Un helper produit deux fenêtres indiscernables", multi["count"] == 2 and
          all(multi[k] for k in ("same_app_id", "same_pid", "same_title", "pid_is_helper")) and not multi["identity_proven"])
    multi_tree = anchors["floating_multiple_workspaces"]
    workspaces = [n for n in walk(multi_tree) if n.get("type") == "workspace"]
    check("Floating et plusieurs espaces", len(workspaces) >= 2 and any(
        any(n.get("app_id") == "TEST_ONLY_MULTI" for c in ws["floating_nodes"] for n in walk(c))
        for ws in workspaces))
    check("Extra préservée", anchors["unexpected_preserved"])
    audit = json.loads((ROOT / "local-audit.json").read_text())
    archived = {}
    with tarfile.open(ROOT / "v1-knowledge.tar.gz") as archive:
        for entry in archive.getmembers():
            assert entry.isfile()
            archived[entry.name] = hashlib.sha256(archive.extractfile(entry).read()).hexdigest()
    check("Archive V1 égale au manifeste", archived == {v["path"]: v["sha256"] for v in audit["v1_knowledge_manifest"]})
    check("Archive 0600", (ROOT / "v1-knowledge.tar.gz").stat().st_mode & 0o777 == 0o600)
    current_diff = subprocess.run(["git", "-C", "/home/fy59/.dotfiles", "diff", "--binary", "HEAD"], check=True, capture_output=True).stdout
    current_hash = hashlib.sha256(current_diff).hexdigest()
    check("Diff suivi du dépôt actif intact", current_hash == "fa6046538b3bf452009993cb79de9c123d54095336240e8942c127885716e2f3")
    for name, expected in archived.items():
        check("V1 active intacte : " + name, hashlib.sha256((Path("/home/fy59/.dotfiles") / name).read_bytes()).hexdigest() == expected)
    expected_head = "d41131037fc9aa468350134451cb137e37bfb3e4"
    for root in (repository, Path("/home/fy59/.dotfiles")):
        head = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], check=True, text=True, capture_output=True).stdout.strip()
        check("HEAD vérifié : " + str(root), head == expected_head)
    check("Aucun fichier de production suivi modifié", not subprocess.run(
        ["git", "diff", "--name-only", "HEAD"], cwd=repository, check=True, capture_output=True).stdout)
    for path in ROOT.glob("*.py"):
        ast.parse(path.read_text(), filename=str(path))
    checks.append({"name": "Syntaxe Python de tous les probes", "pass": True})
    # Les environnements ne sont ni conservés ni affichés ; seul le préfixe
    # privé d'identification du laboratoire est recherché pour détecter un leak.
    leaks = []
    for path in Path("/proc").glob("[0-9]*/environ"):
        try:
            environment = path.read_bytes()
            if b"XDG_RUNTIME_DIR=/tmp/labfy-session-v2-TEST_ONLY-" in environment:
                leaks.append(int(path.parent.name))
        except OSError:
            pass
    check("Aucun processus restant du laboratoire", not leaks)
    files = [repository / "docs/session-restore-v2-design.md"] + sorted(
        p for p in ROOT.iterdir() if p.is_file() and p.name not in ("validation.json", "research-change.patch"))
    for path in files:
        if path.suffix in (".md", ".py", ".json", ".conf"):
            check("Pas de whitespace terminal : " + path.name, all(line == line.rstrip() for line in path.read_text().splitlines()))
    # Capture complète des nouveaux fichiers, sans toucher au véritable index.
    patch = bytearray()
    for path in files:
        relative = str(path.relative_to(repository))
        result = subprocess.run(["git", "diff", "--no-index", "--binary", "--", "/dev/null", relative],
                                cwd=repository, capture_output=True)
        assert result.returncode == 1
        patch.extend(result.stdout)
    (ROOT / "research-change.patch").write_bytes(patch)
    report = {"checks": checks, "check_count": len(checks), "all_pass": all(c["pass"] for c in checks),
              "active_tracked_diff_sha256": current_hash,
              "research_patch_sha256": hashlib.sha256(patch).hexdigest(),
              "files": [{"path": str(p.relative_to(repository)), "sha256": hashlib.sha256(p.read_bytes()).hexdigest()} for p in files]}
    (ROOT / "validation.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"checks": len(checks), "all_pass": report["all_pass"], "leaks": leaks}))


if __name__ == "__main__":
    main()
