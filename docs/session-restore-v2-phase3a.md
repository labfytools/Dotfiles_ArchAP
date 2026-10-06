# QUICKSHELL_SWAY_SESSION_RESTORE_V2_PHASE3A_PRODUCTION_BACKEND_V1

## Résultat et baseline

Backend V2 candidat séparé, sans déploiement. Les sources, paquets non installés
et preuves sont dans le worktree `/home/fy59/Documents/Development/labfy-session-restore-v2`,
branche `refactor/session-restore-v2`. Le dépôt actif `~/.dotfiles`, QuickShell V1
et le profil Firefox utilisateur restent intacts. Aucun logout, reboot ou push.

Phase 2B revalidée puis figée dans le commit local
`2db854ff5d658ce84a70c94a1aacd3ca3cbfdda2` :
`research(session-v2): prove exact Firefox window identity`.
Phase 2 : `168bedb486231a6be40dc6173165f9883e49cf83`.
Les anciens artefacts sont contrôlés par hachages, pas réécrits.

Le contrat complet, les limites et les modules sont décrits dans
[production-design](session-restore-v2-production-design.md). Les preuves
machine sont dans [validation.json](research/session-v2-phase3a/validation.json).

## Livraison

Le namespace `session_v2/` contient le schéma fermé version 1, le modèle
Application/Window Slot/arbre, la capture live, le stockage privé atomique,
le plan typé, le helper anchors GTK3, le runner, le guard pidfd externe,
l'observabilité, le provider Firefox abstrait et le native host lecture seule.
Les points d'entrée CLI sont indépendants de QuickShell.

Les sources Firefox et le template natif sont dans `firefox-extension/session-v2/`.
`tools/build-session-v2.py` produit dans `build/session-v2/` :

- `labfy-session-v2-unsigned.xpi` ;
- `labfy-session-v2-backend.tar.gz` ;
- `labfy-v2-anchor` ;
- `manifest.json`, hachages et indicateurs `signed=false`, `installed=false`.

Le package production ne contient pas le host mutateur de laboratoire. L'ID est
`session-v2@labfy.org`, permissions `sessions/nativeMessaging` uniquement.
La stratégie viable est `AMO_UNLISTED_SIGNED_XPI_WITH_EXPLICIT_OPT_IN`.
Le candidat n'est pas signé ; obtenir et tester la signature Mozilla, puis le
consentement d'installation, est un préalable au déploiement Phase 3B.
Voir [signature/installation](../firefox-extension/session-v2/README.md).

## Contrats vérifiés

Application ≠ Slot : lancement au niveau application, jamais un lancement par
slot Firefox. Browser-self-restore lance une seule fois lorsque Firefox est
absent ; les UUID exactes remplissent les slots. Aucun fallback titre/ordre.
Le catalogue initial contient Firefox et Kitty, pas encore Limusic.

Checkpoint : namespace V2 distinct, répertoires 0700/fichiers 0600, temporaire
exclusif, fsync, relecture validée, rename, fsync directory. Aucun PID/con_id
persistant, aucune copie de snapshot V1. L'analyse migration est read-only.

Anchors : structure neuve, arité et nesting préservés, propriété exacte vérifiée
par transaction/slot/PID helper/pidfd avant mutation et suppression. Un canari
portant le même préfixe mais possédé par un autre processus est préservé.
Les applications ne sont jamais tuées sur simple cardinalité.

Guard : processus indépendant, lock hérité, suspension ACK, deadline 120 s,
reprise sur mort worker et handshake final après vérification. Initialement
stoppé reste stoppé. Le SIGKILL du worker ne dépend d'aucun finally du worker.
Pas de promesse ACID : un layout partiellement modifié peut survivre à l'échec.

La CLI impose --execute avant mutations de session, y compris capture Firefox
avec préfixe temporaire. Le chooser/checkpoint/logout QuickShell n'est pas câblé.
`startup-status --execute` réclame la session une fois ; `restore-status` expose
le rapport runtime versionné, fermé et 0600.

## Tests, catégories distinctes

| Catégorie | Résultat |
| --- | --- |
| Tests unitaires Python | 25 PASS |
| Restaurations structurelles runtime | 35 PASS |
| Échecs runtime attendus | 3 PASS |
| Injections SIGKILL réelles | 7 PASS |
| Contrôles guard sans crash | 2 PASS |
| Scénario Firefox production intégré | 1 PASS, avec plusieurs assertions d'identité et reprise provider |
| Sécurité/protocole | 22 PASS |
| Contrôles de preuve, packaging et intégrité | nombre séparé dans validation.json |

Les contrôles de preuves ne sont pas des restaurations. Le smoke et les 20
cycles Phase 2B ne sont pas ajoutés aux nombres runtime Phase 3A.
La revue finale est un audit local du delta ; aucune revue indépendante par
sous-agent n'est revendiquée.

Les 35 restores incluent 14 formes × deux ordres d'arrivée, trois tailles
performance, deux workspaces, floating et trois fenêtres même app_id/PID/titre
en modes interchangeable puis best-effort. Les formes couvrent splits n-aires,
nesting ≥3, tabbed/stacked simples et imbriqués. Chaque résultat vérifie arbre,
focus, nombre d'anchors nettoyés et niveau d'identité annoncé.

Les tests d'erreur établissent `APPLICATION_WINDOWS_INCOMPLETE`,
`UNEXPECTED_EXTRA_WINDOW`, `WORKSPACE_OCCUPIED`, conservation des apps,
cleanup des anchors et récupération du helper. Les tests unitaires/provider
établissent aussi UUID absente, collision, provider absent/périmé, JSON malformé,
champs interdits, verrou, traversal et séparation V1/V2.

## Firefox intégré et confidentialité

Profil/HOME/XDG privés, Firefox 157 de laboratoire, deux pages locales aux
titres identiques et changeants. Le XPI candidat et le host candidat sont utilisés,
pas le host prototype. Aucune extension n'est installée dans le vrai profil.

Résultat réellement vérifié après arrêt complet et un seul lancement par
l'executor : runtime B puis A, même PID, titres identiques, UUID distinctes.

```text
V[
  Firefox UUID_A,
  H[ Kitty, Firefox UUID_B ]
]
```

UUID_A est dans le slot supérieur et UUID_B dans le slot bas-droite, malgré
l'ordre runtime inversé. `anchors_remaining=0`, helper suspendu/repris=1/1,
`final_tree_verified=true`, `final_focus_verified=true`, `identity_level=exact`.
Absence du host : erreur provider explicite ; reconnexion : mêmes UUID.

Aucune URL/titre sémantique n'est transmise ou persistée. La corrélation utilise
un token runtime temporaire, retiré avant que le provider livre son mapping.
La sécurité teste schema strict, duplicate keys, framing/UTF-8/bornes, ID
extension et absence de canal mutateur. Le host ne lit que GET_TREE pour Sway.

## Crashes

SIGKILL après un anchor, tous les anchors, un swap, plusieurs swaps, avant
cleanup, pendant cleanup et après reprise du helper. Les sept rapports sont
`interrupted`, les applications et le canari étranger survivent, aucun anchor
possédé ne reste et l'état helper est correct. Délai mesuré de récupération
environ 25–46 ms sur cette machine (borne du test : 3 s, pas un SLA universel).

La recette contrôle aussi le succès normal et un helper initialement stoppé.
La perte du watchdog lui-même ou du compositeur n'est pas couverte par une
garantie de reprise ; elle est explicitement distincte du SIGKILL worker.

## Performance indicative

Temps en millisecondes, fenêtres synthétiques déjà présentes pour séparer la
construction structurelle de l'attente applicative :

| Fenêtres | Anchors | Swaps | Vérification | Cleanup | Attente apps |
| --- | ---: | ---: | ---: | ---: | ---: |
| 3 | 83,7 | 4,0 | 0,8 | 2,0 | 1,6 |
| 5 | 139,8 | 9,3 | 1,1 | 5,3 | 1,6 |
| 10 | 284,6 | 30,3 | 1,5 | 11,7 | 5,2 |

La construction de dix fenêtres est environ 19 % plus lente que la mesure
prototype Phase 2 (~239 ms), avec validations/rapports supplémentaires ; ce ne
sont pas des benchmarks statistiquement équivalents. Aucun travail d'optimisation
prématuré n'est entrepris. Les timings bruts figurent dans runtime.json.

Le scénario Firefox mesure ~579 ms d'attente de lancement, ~84 ms de construction,
~493 ms de vérification et ~29 ms de cleanup. Sa phase swap instrumentée (~505 ms)
inclut la sonde de test qui constate l'ordre inversé ; ne pas l'interpréter comme
le coût brut de trois swaps. La dernière vérification provider est aussi faite
après reprise et n'est pas incluse dans ce seul compteur de vérification.

## Limites et prérequis Phase 3B

- `MULTI_OUTPUT_PHYSICAL=UNVALIDATED` ; règles synthétiques seulement.
- Fullscreen/scratchpad : unsupported, refus explicite.
- Floating : géométrie exacte vérifiée, échec si le client impose autre chose.
- Ratios, contenu terminal/programme Codex : non restaurés.
- Plusieurs profils Firefox : unsupported dans ce provider candidat.
- Noms hors alphabet admis et tabbed/stacked mono-enfant : refus explicite.
- Limusic/autres applications : compléter le catalogue de confiance et tester.
- Valider le mode réel de lancement autotiling, le socket et les exécutables.
- Obtenir le XPI signé, consentement d'installation et opt-in de restauration Firefox.
- Revoir les artefacts puis autoriser séparément le branchement QuickShell,
  checkpoint avant UWSM/action système et tests utilisateur logout/login.

Le backend est prêt à la revue de branchement pour les capacités déclarées ;
cela ne signifie pas que la recette utilisateur complète avec Limusic/Codex,
plusieurs sorties et un vrai logout/login a déjà été validée.

## Gates

Les gates finales sont évaluées par `tests/session_v2/validate.py` et conservées
dans `validation.json` : schéma, checkpoint, Application/Slot, anchors-swap,
guard/reprise autotiling, provider exact/package, Restore Attempt, CLI,
coexistence, matrice et absence de déploiement. La stratégie de signature est
viable mais le package reste volontairement non signé/non installé.

```text
SESSION_V2_SCHEMA_READY=PASS
CHECKPOINT_V2_READY=PASS
APPLICATION_SLOT_MODEL_READY=PASS
ANCHORS_SWAP_PRODUCTION_READY=PASS
CRASH_GUARD_READY=PASS
AUTOTILING_RECOVERY_READY=PASS
FIREFOX_EXACT_PROVIDER_READY=PASS
FIREFOX_PROVIDER_PACKAGE_READY=PASS
FIREFOX_IDENTITY_PROVIDER_PACKAGE_READY=PASS
RESTORE_ATTEMPT_V2_READY=PASS
CLI_V2_READY=PASS
V1_V2_COEXISTENCE_READY=PASS
FULL_TEST_MATRIX_PASS=PASS
NO_PRODUCTION_DEPLOYMENT=TRUE
```

Les commits locaux Phase 3A sont découpés par modèle/stockage, moteur/provider,
puis packaging/tests/documentation. Les SHA finaux sont donnés dans le rapport
de clôture afin de ne pas introduire d'auto-référence dans le dernier commit.
