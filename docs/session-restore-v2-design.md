# QUICKSHELL_SWAY_SESSION_RESTORE_V2_ARCHITECTURE_V1

Document de recherche, sans implémentation de production. Architecture proposée
à la revue humaine ; V1 reste active. Les expériences sont exclusivement
TEST_ONLY dans un compositeur headless séparé.

## Baseline et isolation

- HEAD vérifié : `d41131037fc9aa468350134451cb137e37bfb3e4`,
  `feat(session): add QuickShell session manager`.
- Dépôt actif lu seulement : `/home/fy59/.dotfiles`, branche `main`.
- Worktree : `/home/fy59/Documents/Development/labfy-session-restore-v2`.
- Branche : `refactor/session-restore-v2`.
- Aucun stage, commit, stash, reset, restore ou clean.
- Empreinte initiale du diff suivi contre HEAD, obtenu par
  `git diff --binary HEAD | sha256sum` :
  `fa6046538b3bf452009993cb79de9c123d54095336240e8942c127885716e2f3`.

## Lessons learned from V1

1. `PID` et `con_id` identifient une exécution, jamais une fenêtre persistante.
2. Plusieurs fenêtres Firefox ne signifient pas plusieurs lancements.
3. Firefox restaure son état applicatif ; Labfy ne doit pas le reconstituer.
4. `autotiling` modifie les splits sur événements et interfère avec les mutations.
5. Les corrections incrémentales `move/split` accumulent les états intermédiaires.
6. Les wrappers split mono-enfant doivent être normalisés, pas les conteneurs
   `tabbed` ou `stacked` dont la sémantique est distincte.
7. Une reconstruction manuelle exige la stabilisation des applications avant
   le placement des fenêtres réelles.
8. Aucune fermeture de fenêtre ambiguë, même qualifiée de « bootstrap ».
9. Le checkpoint atomique avant logout est une base utile.
10. La sortie Sway doit passer par `uwsm stop`.
11. Le chooser layer-shell est à conserver plutôt qu'un PopupWindow capturant
    les entrées de façon problématique.
12. Chaque tentative doit être observable et diagnostiquable sans données privées.

## Décision architecturale

Le binaire installé annonce `swayfx version 0.6 (based on sway 1.12.0)`.
Les dix variantes runtime rejettent `append_layout` avec
`Unknown/invalid command 'append_layout'`. Les résultats se trouvent dans
`research/session-v2/append-layout-evidence.json`.

**NO_GO_APPEND_LAYOUT** : l'absence de commande précède toute interprétation
du JSON. Aucun test de consommation de swallows ne peut être déclaré réussi.
L'alternative proposée est une **construction neuve avec fenêtres d'ancrage
temporaires puis échanges natifs `swap`**, sans réconciliation itérative de
l'ancien arbre. Son prototype minimal passe ; un moteur général et la
restauration sémantique des fenêtres Firefox restent à valider après revue.

Le statut de ce document ne signifie ni V2 implémentée, ni recette utilisateur
réussie. `USER_INTERACTIONS_AFTER_RESTORE_CLICK = 0` reste impératif : succès
vérifié ou échec final explicite, jamais une procédure manuelle de reprise.

## 1. Périmètre audité et archive V1

La V1 non commitée a été lue à son emplacement actif. Les quatre modules
`session_snapshot.py`, `session_restore.py`, `session_executor.py`,
`session_tree_restore.py`, les interfaces `SessionStartupPrompt.qml`,
`SessionManager.qml`, `SessionExitGate.qml`, la documentation V1 et les tests
session sont archivés dans `research/session-v2/v1-knowledge.tar.gz` (0600).
Le manifeste SHA-256 par fichier et l'empreinte de l'archive sont dans
`research/session-v2/local-audit.json`. L'archive est documentaire : aucun
module de production ne la charge. Le HEAD conserve la base STEP19D ; l'archive
préserve les enseignements non commités sans les installer dans le worktree.

L'audit couvre les frontières et chemins critiques, pas une certification
exhaustive de toutes les branches V1. Les tests V1 sont lus comme preuves de
contrats attendus, pas assimilés aux expériences runtime V2.

| Composant V1 | Constat dans le code local | Conséquence V2 |
|---|---|---|
| Snapshot | Collecte Sway, catalogue desktop, stockage, startup, audit et écriture Firefox réunis | Séparer capture, persistance, transaction et intégration applicative |
| Planner | Matching global pondéré, incluant `title_hint`, ambiguïtés et rematching | Des contrats de slots explicites ; pas de score transformé en preuve |
| Executor | Cohortes, attente, replanification, reprise browser, preuve de bootstrap, nettoyage, mutations | Une machine d'états linéaire, un lancement par stratégie, aucun recovery wizard |
| Tree compiler | Reconnaissance de formes, réordonnancement et wrappers | Construire une cible neuve connue au lieu de corriger l'arbre reçu |
| Startup | `PanelWindow`, état runtime, acquittement après succès | Garder layer-shell ; acquérir le choix avant lancement pour empêcher les doublons après crash UI |
| Exit gate | Capture avant `uwsm stop` ou action système | Conserver cette frontière et la publication atomique |
| Tests | Faux mondes pour executor, fixtures de layouts, tests de locks et stockage | Réutiliser les exigences, ajouter les gates runtime isolés |

Le diff V1 suivi concernant les modules, tests et document représente des
milliers de lignes : continuer d'empiler des adaptations n'est pas la voie
retenue. Les exemples de reprise présents dans les signatures backend ne
deviennent pas des interfaces V2.

## 2. API Sway réellement disponible

Environnement mesuré le 6 octobre 2026 :

| Élément | Version locale |
|---|---|
| SwayFX | `0.6-1`, basé sur `Sway 1.12.0` |
| Kitty | `0.49.2-1` |
| Firefox | `157.0-1` |
| autotiling | `1.9.4-1` |
| UWSM | `0.27.0-1` |

`sway(1)` renvoie à `sway(5)` pour les commandes ; `swaymsg(1)` décrit le
transport IPC, pas un interpréteur de layout i3 supplémentaire. `sway-ipc(7)`
décrit les réponses, dont `get_tree`. Les quatre manuels installés ne
documentent ni `append_layout` ni `swallows`.

Le binaire `/usr/bin/sway` est SwayFX ; aucun second exécutable Sway vanilla
1.12 n'a été exécuté. La table de commandes des sources exactes
[Sway 1.12](https://github.com/swaywm/sway/blob/1.12/sway/commands.c) et
[SwayFX 0.6](https://github.com/WillPower3309/swayfx/blob/0.6/sway/commands.c)
confirme l'absence d'un handler `append_layout`. Les URLs, empreintes et
résultats de recherche sont dans `source-audit.json`. Cette distinction évite
de présenter un audit source comme un deuxième test binaire.

Les primitives utiles réellement disponibles sont `workspace`, `layout`,
`split`, `swap container with con_id`, `move … workspace`, `floating`,
`fullscreen`, `scratchpad` et `focus`. `get_tree` est une observation : son JSON
n'est pas un format réimportable. `client.placeholder` dans la table source
est un no-op de compatibilité, pas un moteur de placeholders.

## 3. Format JSON et critères

Ce JSON est une **entrée expérimentale de type i3**, pas un format Sway accepté :

```json
{
  "type": "con",
  "layout": "splitv",
  "nodes": [
    {"type": "con", "swallows": [{"app_id": "^TEST_ONLY_A$"}]},
    {"type": "con", "layout": "splith", "nodes": [
      {"type": "con", "swallows": [{"app_id": "^TEST_ONLY_B$"}]},
      {"type": "con", "swallows": [{"app_id": "^TEST_ONLY_C$"}]}
    ]}
  ]
}
```

Le rejet runtime est :

```json
[{"success":false,"parse_error":true,"error":"Unknown/invalid command 'append_layout'"}]
```

Il intervient au choix de commande, avant toute lecture du layout. Changer les
champs, les regex ou les marks ne peut pas rendre cette primitive disponible.

| Propriété | Documentation locale / essai réel sur Kitty Wayland | Usage V2 |
|---|---|---|
| `app_id` | Critère Wayland, sélection et mark réussis | Identité applicative préférée, pas identité persistante d'une fenêtre |
| `class` | Critère X11/XWayland ; aucun match sur Kitty Wayland | Seulement pour adaptateur XWayland explicitement testé |
| `instance` | Critère X11/XWayland ; aucun match sur Kitty Wayland | Même réserve ; pas de faux fallback Wayland |
| `title` | Match positif sur le titre synthétique `TEST_ONLY` | Exclu comme identité principale ; aucun titre utilisateur journalisé |
| `con_mark` | Label Sway, durée de vie du conteneur | Éventuel repère transitoire ; pas une identité après logout |
| `con_id` / `pid` | Exécution courante | Ciblage validé runtime uniquement, jamais sérialisé comme identité durable |

Les propriétés `class`/`instance` n'ont pas été testées avec une application
XWayland : XWayland est désactivé dans le laboratoire. Aucun résultat positif
sur une commande à critères ne constitue une preuve de support des swallows.

## 4. Protocole et matrice runtime A–J

Le laboratoire lance `/usr/bin/sway` avec backend headless et rendu logiciel,
configuration minimale sans `include`, service, autostart, QuickShell ou sortie
physique. Chaque exécution possède un répertoire runtime privé, son socket
IPC explicite, son socket Wayland et ses processus enfants. Kitty démarre avec
`--config NONE`, une commande `sleep` synthétique et des identités `TEST_ONLY`.
Le bureau de l'utilisateur n'est pas utilisé pour les mutations IPC.

Les fichiers `append-layout-evidence.json` et `anchor-evidence.json` contiennent
les commandes rejetées, les formes canoniques et des arbres exclusivement
synthétiques. La normalisation de recherche retire les wrappers mono-enfant
pour ces seuls fixtures split ; ce n'est pas le futur normaliseur général.

| Test obligatoire | Résultat `append_layout` | Observation complémentaire |
|---|---|---|
| A. Trois Kitty | Rejet de commande, arbre inchangé après append | Arrivée ordinaire `H[A,B,C]`, différente de `V[A,H[B,C]]` |
| B. Nested | Même rejet | Le JSON nested ne crée aucune structure vide |
| C. Deux fenêtres même `app_id` | Même rejet | Deux Kitty identiques arrivent ; le helper GTK confirme aussi deux top-levels dans un seul processus |
| D. Absente / tardive | Même rejet | A arrive puis B après délai contrôlé ; aucun emplacement réservé |
| E. Floating | Même rejet | `floating enable` fonctionne séparément sur la seule fenêtre synthétique |
| F. Plusieurs workspaces | Rejet sur chacun des deux espaces | Les fenêtres ordinaires apparaissent dans leurs espaces de lancement ; aucun layout importé |
| G. autotiling actif | Même rejet | L'arrivée produit `H[A,V[B,C]]`, contrairement au contrôle sans helper |
| H. autotiling suspendu | Même rejet | L'arrivée produit `H[A,B,C]`, helper repris ensuite |
| I. Placeholder non rempli | Même rejet | Zéro placeholder créé ; ne pas confondre absence d'application et réservation native |
| J. Application supplémentaire | Même rejet | `EXTRA` apparaît normalement ; aucune isolation par swallow |

Les dix scénarios ont été exécutés ; **aucun n'est un PASS de swallowing**.
Les sous-tests de consommation/ordre/expiration des placeholders sont
inapplicables puisque la primitive est absente. Cette absence est une preuve
suffisante pour NO-GO, pas une raison de simuler un succès i3.

Le helper `multi_window_helper.py` ouvre deux fenêtres de même `app_id`, même
PID et même titre. La commande append est tentée avant leur lancement. Aucun
ordre de consommation de placeholders n'existe à mesurer. Un classement des
nouveaux `con_id` n'apporterait qu'un ordre runtime, pas une identité intersession.

Les premières expériences ont révélé qu'une réponse `kill` réussie précède
parfois la disparition du top-level : les probes attendent maintenant cette
postcondition. Les résultats retenus proviennent de cette version corrigée.
Le premier essai utilisait le répertoire temporaire hérité pour autotiling ;
son code peut supprimer `$TMPDIR/autotiling` au démarrage. L'existence initiale
de ce fichier n'a pas été capturée, donc aucun effet sur ce fichier auxiliaire
ne peut être certifié rétrospectivement. Les résultats retenus ont été rejoués
avec `TMPDIR` privé. Aucun fichier de configuration ou fenêtre utilisateur n'a
été ciblé par les probes.

## 5. Alternative proposée : structure neuve puis échanges

```text
snapshot validé + applications stabilisées + affectation des slots prouvée
                              ↓
             suspension bornée des helpers interférents
                              ↓
           fenêtres d'ancrage Labfy dans une structure neuve
                              ↓
          un swap ciblé par fenêtre réelle vers son ancrage
                              ↓
             fermeture des seuls ancrages détenus
                              ↓
          états, focus, reprise helpers, vérification finale
```

Le helper de production envisagé aurait **un processus et N petits top-levels
Wayland**, chacun avec un identifiant de slot propre à la tentative. Les Kitty
utilisées pour le prototype ne sont pas une proposition de N terminaux en
production. Ce helper est spécifique au restore, sans ordonnanceur ni système
de persistance supplémentaire.

Pour le motif demandé, la construction prouvée est : ancrage A, `split v`,
ancrage B, `split h`, ancrage C. Les fenêtres réelles arrivent dans un espace
temporaire séparé, puis trois `swap container with con_id` remplacent les trois
ancrages. Les ancrages déplacés vers cet espace sont fermés, et leur disparition
est vérifiée. Aucun `move-relative`, mark ou `move-to-mark` n'est utilisé.

| Variante du prototype | `canonical target == canonical live` | Nettoyage |
|---|---|---|
| Sans autotiling, applications lancées C puis B puis A | Oui | Les trois fenêtres réelles sont conservées |
| Avec autotiling actif | Oui sur ce motif précis | Cela n'annule pas l'interférence mesurée dans le contrôle G |
| Avec autotiling suspendu | Oui, encore égal après reprise | Helper repris ; fenêtres réelles conservées |
| Échec injecté avant les swaps | Succès non annoncé | Ancrages supprimés, fenêtres réelles conservées, helper repris |
| Deux fenêtres d'un même processus GTK | Structure `V[MULTI,MULTI]` obtenue | Affectation sémantique individuelle non prouvée |
| Floating et espaces distincts | État et arbre bruts conservés | Vérification structurelle bornée ; pas une recette multi-écran |

Ce qui rend cette proposition plus simple que V1 : l'état initial de la
structure construite est connu ; il n'y a pas de recherche itérative d'un diff
entre deux arbres arbitraires ni de convergence heuristique. Une disparition
de fenêtre ou une mutation étrangère invalide la tentative ; on ne « répare »
pas en boucle. La cible est compilée une fois, chaque étape a une postcondition.

Ce qui **n'est pas prouvé** : compilateur récursif général, n-ary splits,
tabbed/stacked, plusieurs sorties réelles, fullscreen global, scratchpad,
rapport exact de ratios, crash du superviseur, politique de focus concurrent.
Le prototype construit les ancrages avant les applications pour tester leur
tenue ; la transaction proposée attend d'abord les applications, puis construit
les ancrages pour réduire la durée de suspension. Cet ordre exact reste un gate.

## 6. Autotiling : causalité et protocole proposé

Le fichier installé `autotiling/main.py` s'abonne par défaut à `WINDOW` et
`MODE`. Son callback recherche la fenêtre actuellement focalisée et décide
`splitv` ou `splith` selon le ratio hauteur/largeur. Il ne traite donc pas
uniquement la fenêtre mentionnée dans l'événement. Le contrôle G/H démontre
une interférence réelle, même si le motif V/H du prototype peut réussir avec
le helper actif.

Proposition : attendre les applications, puis suspendre seulement les instances
du helper du même utilisateur et du même socket Sway, pendant la construction,
les swaps et la vérification. Ne pas appliquer de `pkill` global. L'identité
runtime du processus doit être protégée contre la réutilisation de PID
(`pidfd` ou preuve équivalente). Conserver les états initialement absents,
actifs ou déjà stoppés ; ne reprendre que ceux suspendus par cette tentative.

Le `finally` est obligatoire mais **insuffisant face à SIGKILL**. Avant toute
production, le propriétaire de la tentative doit garantir la reprise depuis
un superviseur distinct, avec délai maximal, et tester la mort du worker.
L'intégration proposée réutilise UWSM/systemd utilisateur ; elle ne crée pas
de framework de processus. Sans preuve de reprise, suspension non admissible.
Le prototype possède ses helpers et vérifie le chemin normal/échec injecté,
pas encore cette garantie de crash.

Des événements peuvent s'accumuler pendant SIGSTOP. Après SIGCONT, laisser
drainer les événements et vérifier de nouveau le layout. Une quiet period
seule n'est pas une preuve universelle d'absence d'événement futur ; les
mutations ultérieures de l'utilisateur restent hors transaction. Les fixtures
retenus conservent leur forme après reprise, sans prétendre couvrir tout arbre.

## 7. Firefox : état interne, opt-in et limite d'identité

**Firefox restaure son état interne. Labfy restaure l'enveloppe Sway.** La
documentation officielle décrit la restauration automatique des fenêtres et
onglets via le réglage de démarrage
[Firefox Session Restore](https://support.mozilla.org/en-US/kb/restore-previous-session).
Ce réglage ne constitue pas une API de correspondance entre fenêtres et slots.

L'archive installée `browser/omni.ja`, uniquement dans ses fichiers de code
`firefox.js` et `preferences/main.js`, confirme un défaut `browser.startup.page=1`
et la valeur `3` pour la restauration. Cela ne prouve pas la valeur effective
du profil utilisateur : ses `prefs.js` et `user.js` n'ont pas été lus dans cet
audit. Ni profil, ni préférence, ni fenêtre Firefox utilisateur n'ont été modifiés.

L'audit allowlisté de `profiles.ini` et des locks montre deux chemins de profil
distincts : un `.parentlock` libre et un autre réellement détenu. Une entrée
de profil référence deux fois le même chemin ; les trois lignes du relevé ne
sont donc pas trois profils distincts. Un processus Firefox principal est
présent. Les noms/chemins de profil ne sont pas publiés dans le relevé.

Le [code Firefox 157 de verrouillage](https://github.com/mozilla-firefox/firefox/blob/FIREFOX_157_0_RELEASE/toolkit/profile/nsProfileLock.cpp)
utilise un verrou `fcntl` et conserve normalement le fichier après déverrouillage.
Le diagnostic doit distinguer `in-use`, `unlocked` et `unknown` ; existence du
fichier seule, PID isolé ou absence de fenêtre Sway ne prouvent pas l'état du
profil. Les variantes de verrou symlink/NFS et l'ambiguïté de sélection du
profil doivent échouer prudemment, jamais conduire à supprimer un lock.

**Opt-in proposé avant toute tentative de restore** : utiliser d'abord le
réglage standard Firefox « Ouvrir les fenêtres et onglets précédents », avec
consentement explicite. La carte Labfy peut indiquer le prérequis et son état,
mais la phase initiale V2 n'a pas besoin de reprendre l'éditeur offline V1 de
`prefs.js`. Si un bouton Labfy `[Activer]` écrivant la préférence est retenu à
la revue, il devra former une opération séparée, sous vrai verrou exclusif,
sans écrasement de `user.js` ou politique administrateur et sans fermeture de
Firefox. Profil occupé : diagnostic précis, aucun report silencieux de modification.

Après clic Restaurer : un seul `uwsm app -- firefox.desktop` pour le profil
déterminé, puis attente bornée du nombre attendu de top-levels. Aucun second
lancement, clic automatisé dans Firefox, lecture sessionstore/historique/URL,
ni suppression d'une fenêtre présumée bootstrap. Une fenêtre manquante,
supplémentaire, un profil indisponible ou une boîte interne bloquante termine
en échec explicite. Pas de retour demandé dans Firefox ou Session Manager.

### Limite essentielle pour Netflix / ChatGPT

Deux fenêtres partageant les propriétés autorisées présentent deux affectations
possibles aux slots. Une permutation entre Netflix et ChatGPT peut conserver
exactement la même forme `V[Firefox,H[Kitty,Firefox]]`. Ni `app_id`, ni un ordinal
de snapshot, ni l'ordre des nouveaux `con_id`, ni les marks perdus au logout
ne distinguent ces affectations. Le helper GTK matérialise cette ambiguïté.

La recommandation V2 stricte est **échec `WINDOW_IDENTITY_UNPROVEN`** pour ces
slots si aucun adaptateur ne fournit de preuve durable et opaque. Le comptage
de deux fenêtres et la forme de l'arbre ne doivent pas être présentés comme
une réussite de la recette Netflix/ChatGPT. Le moteur ne lit pas les titres
pour contourner ce problème.

Un éventuel protocole coopératif fournissant une identité opaque par fenêtre
serait une recherche ultérieure, avec revue de consentement et de confidentialité.
Aucune extension Firefox, modification navigateur ou élargissement d'accès n'est
introduit ici. La phase 1 ne garantit donc pas la réussite de la recette Y ;
elle identifie honnêtement ce gate, tout en conservant le droit à l'échec propre.

## 8. Modèle Application / Window Slot et stratégies

Une application est une unité de lancement et de politique d'attente. Un slot
est une feuille attendue de l'enveloppe Sway. `slot_id` est une référence propre
au snapshot ; ce n'est pas, à lui seul, l'identité d'une fenêtre future.

| Stratégie | Lancements | Attente / affectation | Échec |
|---|---|---|---|
| `managed-autostart` | 0 | Attendre le propriétaire existant, puis une correspondance exacte | Absence au délai, multiplicité ou identité ambiguë |
| `single-window` | 0 si instance autorisée déjà présente, sinon 1 | Une fenêtre et un slot sans concurrence | Plus d'un top-level non prévu, fenêtre manquante |
| `multi-instance` | Un par instance explicitement adressable | Token opaque si supporté, sinon lancement séquentiel dont la causalité doit être démontrée | Les lancements fusionnent ou l'affectation reste ambiguë |
| `terminal` | Un par slot admis | Nouvelle fenêtre terminale avec identité de lancement contrôlée | Ne sait pas reprendre une commande interactive/processus historique |
| `browser-self-restore` | Au plus 1 par profil prouvé | Attendre N fenêtres puis prouver la bijection individuelle | Pas de relance de secours, ambiguïté ou fenêtre supplémentaire = échec |
| `unknown` | 0 | Rejet de capacité au preflight | Application non prise en charge |

Limusic est réellement lancé par `sway/autostart` et assigné au workspace `10`
via `app_id="limusic-app"` : `managed-autostart`, pas un lancement de plus.
Les catalogues desktop permettent un lancement autorisé, sans sérialiser une
ligne de commande arbitraire ni évaluer un shell.

Kitty Codex : rouvrir une enveloppe Kitty n'est pas reprendre une session Codex
interactive. Sans adaptateur applicatif autorisé pour cet état, le résultat
ne peut être décrit comme une reprise de la conversation/processus. Le design
V2 doit annoncer cette limite avant de déclarer la recette complète satisfaite.

## 9. Proposition de snapshot minimal V2

Nouvel espace `${XDG_STATE_HOME:-$HOME/.local/state}/labfy-sway/session-v2/`.
`schema="labfy.sway.session-v2"`, `version=1` désigne la première version du
schéma V2, indépendamment de la version V1 précédente.

```json
{
  "schema": "labfy.sway.session-v2",
  "version": 1,
  "metadata": {
    "captured_at": "<UTC>",
    "source_session_key": "<opaque>",
    "reason": "logout"
  },
  "outputs": [{"output_id": "o1", "connector": "<connector>"}],
  "applications": [
    {"application_id": "a1", "desktop_entry": "firefox.desktop", "strategy": "browser-self-restore", "match": {"app_id": "firefox"}},
    {"application_id": "a2", "desktop_entry": "kitty.desktop", "strategy": "terminal", "match": {"app_id": "kitty"}},
    {"application_id": "a3", "desktop_entry": "<resolved-desktop-entry>", "strategy": "managed-autostart", "match": {"app_id": "limusic-app"}}
  ],
  "slots": [
    {"slot_id": "s1", "application_id": "a1", "identity": {"kind": "unproven"}, "state": {"floating": false, "fullscreen": "none", "scratchpad": "none"}},
    {"slot_id": "s2", "application_id": "a2", "identity": {"kind": "adapter-issued"}, "state": {"floating": false, "fullscreen": "none", "scratchpad": "none"}},
    {"slot_id": "s3", "application_id": "a1", "identity": {"kind": "unproven"}, "state": {"floating": false, "fullscreen": "none", "scratchpad": "none"}},
    {"slot_id": "s4", "application_id": "a3", "identity": {"kind": "singleton"}, "state": {"floating": false, "fullscreen": "none", "scratchpad": "none"}}
  ],
  "workspaces": [
    {"name": "1", "output_id": "o1", "tiling": {"layout": "splitv", "children": ["s1", {"layout": "splith", "children": ["s2", "s3"]}]}, "floating": []},
    {"name": "10", "output_id": "o1", "tiling": "s4", "floating": []}
  ],
  "scratchpad_hidden": [],
  "focus": {"workspace": "1", "slot_id": "s2"}
}
```

Exemple conceptuel, **pas un checkpoint restaurable validé** : les identités
Firefox sont volontairement `unproven`, les valeurs entre chevrons à résoudre,
et `adapter-issued` nécessite un contrat précis avant implémentation. Cela
évite de baptiser `firefox#1` une preuve qui n'existe pas.

La position d'un slot provient uniquement de son occurrence dans l'arbre,
dans une liste floating ou scratchpad : pas de workspace redondant à maintenir.
Pour floating, prévoir un rectangle relatif à l'output de référence et valider
ses bornes ; les ratios tiling sont des poids facultatifs, secondaires au MVP.
Sans identité matérielle d'output fiable, une correspondance ambiguë échoue au
preflight ; aucun remapping silencieux d'écran absent.

Validation avant mutation : taille bornée avant parsing, profondeur/nombre de
nœuds bornés, références uniques, chaque slot placé exactement une fois, aucune
boucle, toutes applications/output/focus référencés existent, layouts et états
allowlistés, nombres finis, dimensions positives, IDs/chaînes bornés. Aucun
`PID`, ancien `con_id`, titre, URL, environnement, sessionstore, commande shell
ou jeton secret. Les budgets de ressources ne deviennent pas des rejets
« scientifiques » : un dépassement annonce une limite opérationnelle explicite.

## 10. Transaction proposée et conditions de succès

1. Prendre le verrou par session ; consommer atomiquement le choix Restaurer
   avant le premier effet externe. Débuter le journal de tentative.
2. Valider snapshot, stratégies, identités, topologie d'outputs et capacités.
   Identité non prouvée connue à ce stade : échec avant lancement.
3. Observer les fenêtres existantes et les autostarts ; refuser les conflits
   non attribuables. Ne jamais vider un workspace utilisateur pour l'utiliser.
4. Lancer les applications par stratégie via UWSM, une seule fois au niveau
   Application ; attendre les top-levels avec échéance monotone par application
   et échéance globale. Les valeurs de délai seront calibrées sur tests ; pas
   de prétendue garantie à partir des seules 750 ms / 1,5 s historiques.
5. Prouver la bijection slots/fenêtres, cardinalité exacte, absence d'extra
   ambigu ; une quiet period est une règle d'attente, pas une identité.
6. Suspendre les helpers identifiés seulement si le protocole de reprise
   garantit leur état initial ; armer la borne de temps supervisée.
7. Créer les ancrages et la structure neuve dans des workspaces temporaires
   propres, liés aux outputs cibles. Construire et vérifier en un passage.
8. Échanger les fenêtres réelles avec les slots prouvés, une fois chacune ;
   vérifier chaque résultat. Fermer seulement les ancrages détenus, attendre
   leur retrait. Publier les workspaces cibles sans écraser un espace occupé.
   Les conflits de noms et l'adoption d'autostarts doivent être testés ; le
   renommage n'est pas traité comme une opération atomique multi-workspace.
9. Appliquer les états floating/fullscreen/scratchpad pris en charge ; restaurer
   le focus en dernier. État non pris en charge : refus au preflight.
10. Vérifier l'arbre canonique, ordre des enfants, affectations, états, outputs,
    workspaces et focus ; aucune fenêtre réelle ne remplit deux slots.
11. `finally` : supprimer les seuls ancrages détenus restants, libérer les
    ressources et remettre les helpers dans leur état initial.
12. Après reprise, vérifier encore la stabilité du résultat et l'absence
    d'ancrage/processus temporaire ; publier succès ou échec définitif.

Sway n'offre pas de transaction atomique couvrant ces étapes. Le terme
« transaction » signifie orchestration bornée et observable, pas rollback
ACID. En cas d'échec partiel, préserver les applications réelles et ne pas
promettre leur retour exact à l'état initial. Aucun retry automatique de
lancement après crash : résultat externe éventuellement incertain = échec,
pas une seconde instance. Le nettoyage cible exclusivement les possessions
de la tentative et n'utilise jamais un critère applicatif générique pour tuer.

Lancement fini, fenêtre apparue, nombre correct, arbre correct et identité
correcte sont cinq assertions distinctes. `success` exige toutes les assertions
requises ainsi que la reprise des helpers. L'application supplémentaire
inattendue reste intacte et produit un diagnostic, jamais une suppression.

## 11. Startup et contrat UX

```text
Session précédente
4 fenêtres • 2 espaces
[ Nouvelle session ] [ Restaurer ]
```

Un clic Restaurer déclenche seulement « Restauration en cours… », puis
« Session restaurée » et fermeture automatique, ou « Impossible de restaurer
complètement la session. » avec `[Détails]` et `[Nouvelle session]`. Ces boutons
sont facultatifs après un échec final ; ils ne constituent pas des étapes
nécessaires pour terminer une restauration en cours. Aucun bouton Reprendre,
Continuer sur le bureau, Fermer bootstrap ou retour requis au gestionnaire.

Une unique surface layer-shell, un seul hôte par session, pas de restauration
par défaut. L'identité de session doit suivre la durée de vie du compositeur,
pas celle de QuickShell : clé opaque issue du boot et de l'identité runtime
vérifiée du compositeur/socket, protégée contre réutilisation du PID/chemin.
Le tuple historique boot/session/socket constitue une base, pas une preuve
suffisante contre toutes les réutilisations de nom de socket.

Sous verrou, le marqueur runtime passe par `offered`, `running`,
`finished-success`, `finished-failure` ou `new`. Le chooser n'est offert qu'une
fois à une nouvelle session ayant un checkpoint précédent. Un restart
QuickShell ne recrée pas un chooser : si une tentative tourne, il peut
rattacher l'affichage d'avancement ; sinon il affiche éventuellement son état
final sans relancer. Un état `running` orphelin devient échec après vérification
du propriétaire, pas reprise implicite de lancement. Le cas crash entre
`offered` et affichage nécessite un test explicite de cette politique « une fois ».

## 12. Checkpoint et durabilité

Conserver les exigences STEP18, pas nécessairement son schéma applicatif :
répertoire 0700 sous XDG state, checkpoint 0600, verrou, temporaire dans le
même répertoire, écriture complète, `fsync` du fichier, validation avant
publication, `rename` atomique, `fsync` du répertoire. Refuser symlinks,
propriétaire inattendu, troncature, débordement et version inconnue. Un échec
avant publication laisse l'ancien checkpoint disponible.

Capture cohérente à partir des observations Sway ; si l'arbre évolue, retry
borné, puis erreur sans écraser l'ancien checkpoint. Capture et sortie sont
sérialisées contre restore pour éviter une course interne.

```text
QuickShell logout   → checkpoint durable → uwsm stop
QuickShell reboot   → checkpoint durable → systemctl reboot
QuickShell poweroff → checkpoint durable → systemctl poweroff
```

Une capture échouée bloque l'action système automatique. Une sortie externe
à QuickShell ou une coupure brutale n'a pas la garantie de dernier checkpoint.
La durabilité du checkpoint Sway ne prouve pas que Firefox a finalisé son
état interne ; la recette future doit tester la fermeture via UWSM, les délais
de terminaison et le prochain lancement, avec profil de test uniquement.

## 13. Observabilité et bornes

Chemin conservé : `${XDG_RUNTIME_DIR}/labfy-sway/last-restore-attempt.json`,
répertoire 0700 et publication atomique 0600. Discriminant versionné V2 ;
un seul moteur actif à la migration pour éviter que V1 et V2 écrivent ensemble.

Champs proposés : `schema`, `version`, `attempt_id`, `session_key`, `status`,
`phase`, `reason`, temps monotones écoulés, stratégies par référence applicative,
`slots_expected`, `slots_filled`, `slots_identity_verified`,
`layout_backend`, `layout_appended`, `final_tree_verified`,
`helpers_restored`, `cleanup_complete`.

Avec le backend retenu, `layout_backend="anchors-swap"` et
`layout_appended=false` sont normaux : ne pas mentir pour conserver le vocabulaire
de l'hypothèse rejetée. Utiliser les références de slots, pas un arbre brut.
Aucun titre, URL, cookie, token, sessionstore, environnement, sortie stderr
applicative brute ou chemin de profil. Le journal ne devient pas un second
snapshot ni un magasin d'état Firefox.

Un worker par tentative ; un helper d'ancrages borné ; IPC à délais bornés,
taille de réponses et logs limitée ; abonnement événements avec stratégie
explicite de dépassement ; buffers d'image minimaux ; nombre de surfaces admis
avant allocation ; toutes les ressources possédées libérées. Un refus de
ressources doit être explicite. Les prototypes sont de petites expériences
finies, pas une implémentation complète de ces garanties de production.

## 14. Migration

1. Revue du présent document ; aucun changement production avant cette revue.
2. Développer en parallèle dans `session_v2/` et composants QML dédiés, sans
   réutiliser les commandes internes V1 par obligation de compatibilité.
3. Conserver stockage et moteur V1, sans exécution simultanée. Prévoir une
   sélection explicite de moteur pour les essais, pas un fallback silencieux.
4. Un import STEP18 éventuel ne conserve que les données pertinentes. Les
   identités ambiguës restent marquées comme telles ; aucun titre/PID/con_id
   historique ne devient preuve de slot. Importer ne détruit pas la source.
5. Tests runtime isolés, puis recette login/logout sur session de test dédiée.
6. Seulement après réussite complète du périmètre convenu : désactiver V1.
7. Suppression V1 dans un lot ultérieur explicitement autorisé.

## 15. Risques et gates qui ne doivent pas être masqués

| Risque | Décision / gate |
|---|---|
| `append_layout` absent | NO_GO définitif sur le binaire audité ; pas de patch Sway imposé |
| Deux fenêtres Firefox sans identité durable | Échec strict ; pas de succès par simple permutation |
| Session terminale interactive | Enveloppe terminale distincte de l'état Codex ; adaptateur requis pour une promesse plus forte |
| Autotiling, événements accumulés, SIGKILL | Protocole supervisé de reprise et contrôle après reprise obligatoires |
| Fenêtres temporaires / ressources | Un helper léger, borné et possédé ; pas N Kitty en production |
| Arbres généraux | Prototype V/H validé seulement ; nested profond/tabbed/stacked à tester |
| Output absent, identité écran ambiguë | Échec avant mutation ; pas de remapping silencieux |
| Autostart Limusic et assignations | Attente du propriétaire existant, adoption ciblée, pas double lancement |
| Nouvelle fenêtre ou action concurrente | Invalidation propre ; aucune fermeture ambiguë ni boucle de convergence |
| Crash après lancement / avant journal | Ne pas relancer aveuglément ; propriétaire/état externe à diagnostiquer |
| Arrêt UWSM vs sauvegarde Firefox | Test applicatif séparé obligatoire ; checkpoint Sway seul insuffisant |
| Ratios et géométrie floating | Structure prioritaire, ratios secondaires ; géométrie bornée explicitement |

## 16. Roadmap proposée après revue

1. **Gates de recherche complémentaires, avant moteur général** : compiler
   des arbres neufs plus profonds et n-ary, utiliser un helper multi-surfaces
   pour les ancrages, inverser/rejouer les ordres d'arrivée, tuer le worker
   pendant suspension et valider le nettoyeur/superviseur. Tester l'ordre
   transactionnel stabilisation → ancrages et les événements retardés.
2. **Gate identité navigateur** : chercher une interface coopérative opaque
   compatible avec la frontière de confidentialité. À défaut, conserver
   l'échec explicite pour Firefox multi-window ; ne pas présenter cela comme
   la recette finale réussie. Toute intégration navigateur nouvelle est à revoir.
3. **Contrats `session_v2/`** : schéma minimal, validation, catalogue de
   stratégies, propriété des ressources, normalisation canonique et codes
   d'échec. Tests purs de sérialisation et de corruption.
4. **Capture/checkpoint** : cohérence, 0600/0700, atomicité, reprise après crash,
   conservation de l'ancien checkpoint sur erreur ; intégration ExitGate.
5. **Moteur** : worker linéaire, lancement UWSM, attente bornée, ancrages/swap,
   postconditions, nettoyage et journal. Aucun moteur de correction itérative.
6. **UI** : chooser unique layer-shell, progression, succès/échec final ;
   scénario de restart QuickShell pendant chacune des phases.
7. **Recette intégrée** : session de test comportant 2 Firefox, 1 Kitty,
   1 Limusic, deux espaces et la cible V/H. Mesurer réellement login → un clic
   → état final, sans intervention. Vérifier séparément identité des fenêtres,
   état applicatif et enveloppe Sway. Aucun test sur les fenêtres utilisateur
   sans autorisation spécifique à cette étape.
8. **Revue, activation puis retrait différé V1**, uniquement après les gates.

## 17. Conclusion de phase 1

`APPEND_LAYOUT_PROTOTYPE=NO_GO_APPEND_LAYOUT` : preuve runtime reproductible,
corroborée par les manuels locaux et les tables de commandes des versions exactes.

`ANCHORS_SWAP_MINIMAL_PROTOTYPE=PASS` pour le motif V/H synthétique ; ceci
n'accorde pas un GO global au moteur V2 ni à Firefox multi-window sémantique.

`PRODUCTION_IMPLEMENTATION=NOT_STARTED`.

Le livrable est prêt pour revue d'architecture. La décision de revue porte sur
l'alternative et ses gates, sans renoncer à zéro interaction après Restaurer
ni transformer une identité ambiguë en succès.

## 18. Vérification de livraison

`verify_evidence.py` valide 49 assertions sur les preuves, les résultats attendus,
l'intégrité de l'archive V1, les fichiers V1 actifs, les deux HEAD, le diff suivi
initial, la syntaxe Python et l'absence de processus restants du laboratoire.
Ces 49 assertions ne sont pas 49 recettes de restauration applicative : elles
vérifient le livrable de recherche et ses conclusions. Aucun test login/logout
utilisateur n'a été exécuté.

`validation.json` conserve les résultats et empreintes finales.
`research-change.patch` capture intégralement les nouveaux documents, probes,
preuves et l'archive, sans stage ni modification du véritable index Git. Les
fichiers de production du worktree de recherche restent identiques au HEAD.
Les vérifications de ce livrable ont été effectuées dans cette session ; aucune
revue humaine de l'architecture ni revue indépendante ne sont revendiquées.

QUICKSHELL_SWAY_SESSION_RESTORE_V2_ARCHITECTURE_V1=READY_FOR_REVIEW
