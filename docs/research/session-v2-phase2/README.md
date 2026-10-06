# Prototypes et preuves Phase 2

Compte rendu : [architecture Phase 2](../../session-restore-v2-phase2.md).
Tous les tests graphiques utilisent des sockets headless privés. Ne pas adapter
ces scripts au socket du bureau utilisateur. Rien n'est installé dans QuickShell.

Depuis le worktree :

```sh
python -B prototype/session-v2/runtime_suite.py
python -B prototype/session-v2/safety_suite.py
python -B prototype/session-v2/crash_suite.py
python -B prototype/session-v2/firefox_probe.py 10
python -B prototype/session-v2/firefox_probe.py 0
python -B prototype/session-v2/validate.py
```

Les commandes remplacent leurs propres preuves. `firefox_probe.py 0` effectue
un test distinct de titres après une relance native et écrit `firefox-title.json` ;
il ne remplace pas la série de dix cycles dans `firefox.json`.

Prérequis déjà présents : SwayFX 0.6, Firefox 157, GTK3 avec headers, compilateur
C17, pkg-config, Python avec jsonschema, autotiling et noyau avec pidfd.
Les binaires, sockets, profils Firefox et logs sont créés sous des répertoires
`/tmp/labfy-session-v2-TEST_ONLY-*` privés. Le profil explicite et HOME/XDG privés
de l'enfant Firefox interdisent le fallback vers les profils utilisateur.

| Preuve | Contenu |
|---|---|
| `runtime.json` | 100 scénarios structurels, plans, formes, swaps, métriques et focus |
| `safety.json` | Tests purs et onze scénarios de refus/ownership/cardinalité |
| `crash.json` | Six SIGKILL et trois contrôles guard supplémentaires |
| `firefox.json` | Dix cycles propres, métadonnées top-level synthétiques |
| `firefox-title.json` | Changement/collision de titres synthétiques sur fenêtres restaurées |
| `smoke.json` | Ancien passage de diagnostic, exclu de la validation finale |
| `session-schema.json` / `session-example.json` | Proposition de format, pas loader ou checkpoint production |
| `validation.json` | Quatre catégories de validation, totaux séparés et empreintes |
| `phase2.patch` | Capture complète des fichiers livrés, hors validation auto-référente |

La fin du laboratoire termine uniquement les processus qu'il possède. La reprise
autotiling après SIGKILL est assurée par un guard indépendant du worker testé.
Le harness reprend son helper initialement stoppé seulement pour démonter le
laboratoire ; le résultat du guard vérifie auparavant que cet état est conservé.

Le probe Firefox n'utilise ni API d'onglets, ni lecture d'URL, ni lecture de
sessionstore/historique/cookies. Les pages synthétiques sont connues et leurs
titres sont observés dans Sway ; ces titres ne seront pas des logs production.
