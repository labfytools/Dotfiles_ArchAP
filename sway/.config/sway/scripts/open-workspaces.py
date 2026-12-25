#!/usr/bin/env python3
"""Ouvrir Carstio, Tryton et le site Flo Méca sur leurs workspaces au login.

WHY: les trois pages sont des fenêtres Firefox au même app_id ; `assign` ne peut
pas les distinguer, et une règle sur le titre déplacerait aussi les fenêtres
ouvertes plus tard dans la journée. Le script ne vise que les fenêtres créées
pendant son exécution, puis se termine.
"""

import json
import re
import subprocess
import time
import urllib.error
import urllib.request

# (workspace, adresse, titre attendu de la fenêtre)
PAGES = (
    (1, "http://carstio.local/", r"\bCarstio\b"),
    (2, "http://compta.local/#flo_demo", r"^(.* - )?Flo Méca( [-—] Mozilla Firefox)?$"),
    (3, "https://flo-meca.fr/", r"Mécanicien à domicile"),
)
# Les conteneurs Podman et le réseau peuvent démarrer après Sway.
READY_TIMEOUT = 120
WINDOW_TIMEOUT = 45


def swaymsg(*args):
    result = subprocess.run(["swaymsg", *args], capture_output=True, text=True,
                            timeout=5, check=True)
    return result.stdout


def firefox_windows():
    """Associer l'identifiant Sway de chaque fenêtre Firefox à son titre."""
    pending = [json.loads(swaymsg("-t", "get_tree", "-r"))]
    windows = {}
    while pending:
        node = pending.pop()
        pending += node.get("nodes", []) + node.get("floating_nodes", [])
        if node.get("app_id") in ("firefox", "org.mozilla.firefox"):
            windows[node["id"]] = node.get("name") or ""
    return windows


def ready(url):
    try:
        with urllib.request.urlopen(url, timeout=3):
            return True
    except urllib.error.HTTPError as error:
        # Nginx répond 502 tant que le conteneur n'est pas prêt.
        return error.code < 500
    except OSError:
        return False


def open_page(workspace, url, title):
    before = set(firefox_windows())
    subprocess.Popen(["firefox", "--new-window", url], start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL)
    deadline = time.monotonic() + WINDOW_TIMEOUT
    while time.monotonic() < deadline:
        time.sleep(0.3)
        for window, name in firefox_windows().items():
            if window not in before and re.search(title, name):
                swaymsg(f"[con_id={window}] move container to workspace number {workspace}")
                return
    print(f"Fenêtre introuvable pour {url} : elle reste où Firefox l'a ouverte.")


def main():
    waiting = list(PAGES)
    deadline = time.monotonic() + READY_TIMEOUT
    while waiting:
        # Une page en retard ne bloque pas les autres ; au délai, on l'ouvre quand même.
        expired = time.monotonic() >= deadline
        for page in [item for item in waiting if expired or ready(item[1])]:
            waiting.remove(page)
            open_page(*page)
        if waiting:
            time.sleep(1)


if __name__ == "__main__":
    main()
