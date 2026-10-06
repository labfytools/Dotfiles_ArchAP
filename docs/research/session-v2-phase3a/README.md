# Preuves Phase 3A

Toutes les fenêtres runtime viennent des laboratoires TEST_ONLY et d'un SwayFX
headless possédé. Aucun socket de la session utilisateur n'est utilisé par ces
tests. Le Firefox de test est une copie dédiée avec HOME/XDG/profil isolés.

| Artefact | Nature de preuve |
| --- | --- |
| `runtime.json` | 35 restaurations structurelles réussies du backend production |
| `failures.json` | 3 scénarios runtime d'échec attendu : manque, surplus, cible occupée |
| `crash.json` | 7 injections SIGKILL + 2 contrôles, pas 9 crashes |
| `firefox.json` | 1 scénario intégré du candidat production, close/restore puis restart complet en ordre inverse, host absent/reconnecté |
| `security.json` | 22 cas de sécurité/protocole, pas des restaurations |
| `smoke.json` | essai préliminaire conservé, exclu des totaux finaux |
| `validation.json` | tests unitaires, contrôles documentaires, hachages et gates séparés |

Les 20 cycles de persistance Phase 2B restent dans leurs preuves figées. Ils ne
sont ni rejoués ni comptés comme 20 restaurations du backend production.

## Reproduction

```sh
python -B -m unittest discover -s tests/session_v2 -p 'test_*.py'
python -B tests/session_v2/runtime.py
python -B tests/session_v2/crashes.py
python -B tests/session_v2/firefox.py
python -B tests/session_v2/failures.py
python -B tests/session_v2/security.py
python -B tools/build-session-v2.py
python -B tests/session_v2/validate.py
```

Ces commandes sont destinées exclusivement au worktree de recherche. Les
fixtures créent leurs répertoires temporaires et nettoient leurs processus.
Ne pas utiliser les scripts de laboratoire comme installateurs production.
Les tests Python utilisent `jsonschema` ; les fixtures runtime requièrent les
outils locaux déjà audités en Phase 2/2B (SwayFX, GTK3, Kitty, Firefox, autotiling).

L'inversion Firefox est créée en fermant la fenêtre synthétique A puis en
exécutant la commande UI native « restaurer la fenêtre fermée » dans le Firefox
de laboratoire avant son arrêt complet. Le host candidat n'a aucun canal de
commande UI, n'utilise pas Marionette et ne peut pas fermer/créer des fenêtres.
Le contrôleur de test utilise Marionette uniquement dans ce profil privé pour
la préparation et l'arrêt propre, sans lire sessionstore ou les onglets.

Les rapports ne contiennent ni titre sémantique, URL, profil, environnement,
cookie ou contenu. Les UUID et con_id des fenêtres synthétiques sont conservés
comme preuves ; l'égalité des titres et des PID est seulement un booléen.
