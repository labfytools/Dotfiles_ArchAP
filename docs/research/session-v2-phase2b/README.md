# Firefox Window Identity — Phase 2B TEST_ONLY

Rapport : [Phase 2B](../../session-restore-v2-phase2b.md).

Depuis le worktree isolé, avec les outils déjà présents :

```sh
python -B prototype/firefox-window-identity/audit.py
python -B prototype/firefox-window-identity/security_tests.py
python -B prototype/firefox-window-identity/research.py 20
python -B prototype/firefox-window-identity/title_cases.py
python -B prototype/firefox-window-identity/validate.py
git diff --check
```

Les commandes remplacent uniquement leurs preuves expérimentales. Ne pas pointer
ces scripts vers un profil ou un socket utilisateur. Firefox 157.0-1 Arch est
copié sans patch dans le laboratoire temporaire ; le XPI est installé dans le
scope de cette seule copie. Ne pas installer ce XPI ou les manifests natifs dans
le HOME utilisateur. Aucune signature production n'est revendiquée.

| Fichier | Preuve |
|---|---|
| api-audit.json | Neuf APIs dans le paquet local, permissions, empreintes |
| results.json | Vingt cycles, close/restore, erreurs, restart extension, inversion et swaps |
| title-cases.json | Deux/trois titres identiques et coûts séparés |
| security.json | Vingt-deux tests de parseur, protocole et IPC |
| validation.json | Catégories de résultats, gates et manifeste SHA-256 |
| phase2b.patch | Capture des nouveaux fichiers, hors auto-référence |

Les UUID sont synthétiques. Les preuves ne contiennent pas de titre ou d'URL.
Le canal de pilotage expérimental n'est pas le host de corrélation et ne doit pas
être intégré à une future version production. Le moteur anchors-swap Phase 2 est
importé en lecture seule, sans modification de sa protection TEST_ONLY.
