# Recherche TEST_ONLY — restauration V2

Ces scripts ne sont utilisés par aucun composant de production. Ils ne doivent
pas être installés dans la configuration Sway ou QuickShell.

Depuis le worktree isolé :

```sh
python -B docs/research/session-v2/probe.py
python -B docs/research/session-v2/anchor_probe.py
python -B docs/research/session-v2/local_audit.py
python -B docs/research/session-v2/source_audit.py
python -B docs/research/session-v2/verify_evidence.py
```

Pré requis locaux : SwayFX, Kitty, Python/PyGObject GTK3, autotiling/i3ipc,
unzip, pacman, man. `source_audit.py` utilise les sources publiques via HTTPS.
`local_audit.py` lit les sources V1 et les métadonnées de profils Firefox mais
ne change pas les préférences. Il crée aussi l'archive documentaire V1 ; la
réexécution remplace les preuves locales et cette archive.

Chaque probe graphique crée un compositeur headless, un `XDG_RUNTIME_DIR` et
un `TMPDIR` privés. Les commandes IPC utilisent explicitement son propre
socket. Aucun raccourci ne doit omettre ce socket. Les helpers et Kitty sont
détenus par le probe ; `finally` reprend et termine ces enfants. Les petits
répertoires `/tmp/labfy-session-v2-TEST_ONLY-*` restent disponibles pour
diagnostic ; leurs logs ne concernent que les processus synthétiques.

| Fichier | Rôle |
|---|---|
| `append-layout-evidence.json` | Matrice A–J et critères Kitty Wayland |
| `anchor-evidence.json` | Structure neuve, swaps, multi-window, échec injecté et reprise helper |
| `local-audit.json` | Versions, préférence dans le code Firefox installé, contention des locks, manifeste V1 |
| `source-audit.json` | Manuels installés, tables de commandes amont et empreintes |
| `v1-knowledge.tar.gz` | Archive documentaire 0600 des modules, UI, documentation et tests V1 |
| `validation.json` | Contrôles des preuves, intégrité V1, syntaxe, nettoyage et manifeste final |
| `research-change.patch` | Diff complet des livrables de recherche, archive incluse, sans écriture de l'index Git |

Les arbres bruts de recherche ne contiennent que les titres `TEST_ONLY` et
fenêtres synthétiques. Le journal V2 de production proposé n'enregistrera pas
d'arbre brut ni de titre. Les modes graphiques testés ne certifient pas un
vrai logout/login, les surfaces physiques, l'identité sémantique Firefox ou
la reprise après SIGKILL. Voir `../../session-restore-v2-design.md`.
