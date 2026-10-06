#!/usr/bin/env python3
"""Audit en lecture seule ; sortie allowlistée, jamais de contenu de navigation.

Les seuls fichiers de profil ouverts sont profiles.ini, installs.ini et
.parentlock. Aucun prefs.js utilisateur, historique, URL ou sessionstore lu.
"""
import configparser
import errno
import fcntl
import hashlib
import json
import os
from pathlib import Path
import stat
import tarfile
from probe import ROOT, run


def main():
    result = {"packages": run(["pacman", "-Q", "swayfx", "firefox", "kitty", "autotiling", "uwsm"]).stdout.splitlines()}
    archive = Path("/usr/lib/firefox/browser/omni.ja")
    # omni.ja est un ZIP optimisé Mozilla que zipfile ne lit pas directement.
    selected = ["defaults/preferences/firefox.js", "chrome/browser/content/browser/preferences/main.js"]
    result["firefox_packaged_preference"] = []
    for name in selected:
        extracted = run(["unzip", "-p", str(archive), name])
        expected_size = {selected[0]: 96040, selected[1]: 85748}[name]
        assert extracted.returncode in (0, 1, 2) and len(extracted.stdout.encode()) == expected_size
        result["archive_extraction"] = "unzip compense le répertoire central optimisé ; tailles locales vérifiées"
        lines = extracted.stdout.splitlines()
        hits = []
        for i, line in enumerate(lines):
            if "browser.startup.page" in line:
                hits.append({"line": i + 1, "context": lines[max(0, i - 2):i + 4]})
        if hits:
            result["firefox_packaged_preference"].append({"entry": name, "hits": hits})
    base = Path.home() / ".mozilla/firefox"
    ini = configparser.ConfigParser()
    ini.read(base / "profiles.ini")
    result["profiles"] = []
    for section in ini.sections():
        if not section.startswith("Profile"):
            continue
        path = Path(ini[section]["Path"])
        if ini[section].get("IsRelative") == "1":
            path = base / path
        record = {"profile_ref": hashlib.sha256(str(path).encode()).hexdigest()[:16]}
        lock = path / ".parentlock"
        try:
            st = lock.lstat()
            record["lock_exists"] = True
            if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid():
                record["lock_state"] = "unknown"
            else:
                fd = os.open(lock, os.O_RDWR | os.O_CLOEXEC | os.O_NOFOLLOW)
                try:
                    opened = os.fstat(fd)
                    if (st.st_dev, st.st_ino) != (opened.st_dev, opened.st_ino):
                        record["lock_state"] = "unknown"
                    else:
                        try:
                            fcntl.lockf(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        except OSError as e:
                            record["lock_state"] = "held" if e.errno in (errno.EACCES, errno.EAGAIN) else "unknown"
                        else:
                            record["lock_state"] = "unheld"
                            fcntl.lockf(fd, fcntl.LOCK_UN)
                finally:
                    os.close(fd)
        except FileNotFoundError:
            record.update(lock_exists=False, lock_state="absent")
        except OSError:
            record["lock_state"] = "unknown"
        result["profiles"].append(record)
    result["firefox_process_count"] = 0
    for comm in Path("/proc").glob("[0-9]*/comm"):
        try:
            if comm.read_text().strip() in ("firefox", "firefox-bin"):
                result["firefox_process_count"] += 1
        except OSError:
            pass
    files = [
        "docs/session-restore-v1.md",
        "quickshell/.config/quickshell/labfy-sway/SessionStartupPrompt.qml",
        "quickshell/.config/quickshell/labfy-sway/controlcenter/SessionManager.qml",
        "quickshell/.config/quickshell/labfy-sway/controlcenter/SessionExitGate.qml",
    ] + [f"quickshell/.config/quickshell/labfy-sway/session/{name}.py" for name in
         ("session_snapshot", "session_restore", "session_executor", "session_tree_restore")]
    base = Path("/home/fy59/.dotfiles")
    files += [str(p.relative_to(base)) for p in (base / "tests").glob("test_session*.py")]
    result["v1_knowledge_manifest"] = [{"path": name, "sha256": hashlib.sha256((base / name).read_bytes()).hexdigest()} for name in sorted(files)]
    # Archive documentaire privée, jamais installée ou importée par V2.
    archive_path = ROOT / "v1-knowledge.tar.gz"
    with tarfile.open(archive_path, "w:gz") as archive:
        for name in sorted(files):
            archive.add(base / name, arcname=name, recursive=False)
    archive_path.chmod(0o600)
    result["v1_archive_sha256"] = hashlib.sha256(archive_path.read_bytes()).hexdigest()
    (ROOT / "local-audit.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k != "v1_knowledge_manifest"}, indent=2))


if __name__ == "__main__":
    main()
