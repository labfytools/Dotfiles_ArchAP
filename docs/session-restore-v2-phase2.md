# QUICKSHELL_SWAY_SESSION_RESTORE_V2_PHASE2_ANCHORS_SWAP_ENGINE_V1

Phase 2 exclusivement expérimentale. Aucun branchement QuickShell, backend,
service systemd, checkpoint ou chooser de production. Aucun logout/login réel,
aucune fenêtre ni préférence Firefox utilisateur ciblée, aucun push.

## Décisions proposées à la revue

```text
GO_ANCHORS_SWAP
FINAL_TREE_INDEPENDENT_OF_ARRIVAL_ORDER=PASS
SLOT_CARDINALITY=PROVEN
FIREFOX_WINDOW_IDENTITY=UNPROVEN
NO_GO_FIREFOX_EXACT_IDENTITY
MULTI_OUTPUT_PHYSICAL=UNVALIDATED
```

Le GO anchors-swap porte sur le moteur structurel et le domaine de panne testé :
SwayFX local headless, helper d'ancrages possédé, worker tué ou expiré, guard
indépendant vivant. Ce n'est ni une certification de production, ni une garantie
face à la mort simultanée du guard ou du compositeur. L'identité exacte
Netflix/ChatGPT ne passe pas son gate. Un slot interchangeable peut être rempli
structurellement sans qu'une fenêtre sémantique individuelle soit identifiée.

## 1. Commit Phase 1 et isolation Git

Les empreintes du manifeste, de l'archive V1 et du patch Phase 1 ont été
revalidées avant le commit autorisé, sans rejouer les audits du profil utilisateur.

```text
ede8111b66e883c8dfe916703a03ba6a8afeece2
docs(session-v2): record restore architecture research
```

Ce commit contient uniquement les seize artefacts Phase 1. Les hooks ont été
désactivés pour cette commande afin que le commit documentaire ne déclenche
pas d'effet externe. Aucun commit Phase 2 n'est effectué.

Worktree : `/home/fy59/Documents/Development/labfy-session-restore-v2`.
Branche : `refactor/session-restore-v2`.
Le dépôt actif reste sur `d41131037fc9aa468350134451cb137e37bfb3e4`, et son diff
suivi garde l'empreinte
`fa6046538b3bf452009993cb79de9c123d54095336240e8942c127885716e2f3`.
Les sources V1 actives restent égales au manifeste archivé.

## 2. Fichiers Phase 2

| Emplacement | Responsabilité expérimentale |
|---|---|
| `prototype/session-v2/model.py` | Arbres purs, Application, slots, opérations typées, politiques de lancement |
| `prototype/session-v2/surfaces.c` | Un processus GTK3, plusieurs top-levels Wayland contrôlés |
| `prototype/session-v2/lab.py` | Compositeur headless, IPC explicite borné, propriété des enfants |
| `prototype/session-v2/engine.py` | Construction neuve, ownership, swaps, vérification, cleanup, focus |
| `prototype/session-v2/guard.py` | Surveillance externe par pidfd, reprise et nettoyage après mort du worker |
| `prototype/session-v2/runtime_suite.py` | Matrice des formes, arrivées, autotiling, floating et performances |
| `prototype/session-v2/crash_suite.py` | Six SIGKILL, sortie normale, état déjà stoppé, expiration |
| `prototype/session-v2/safety_suite.py` | Tests purs, extra/manquante, usurpation et invalidations |
| `prototype/session-v2/firefox_probe.py`, `pages/` | Firefox isolé, pages A/B locales, relances natives et titres synthétiques |
| `prototype/session-v2/validate.py` | Validation consolidée et manifeste de livraison |
| `docs/research/session-v2-phase2/` | Preuves JSON, proposition de schéma, exemple, validation et patch |

Les fichiers Phase 1 sont figés. Les probes importent seulement le laboratoire
Phase 1 ; ils n'importent aucun module de production V1.

## 3–4. Modèle d'arbre et Anchor Plan

Le modèle pur comprend `WorkspaceTree`, `SplitNode`, `WindowSlot` et
`Application`. Un split porte un layout et une liste ordonnée de 2 à 32 enfants
dans le prototype, pas une paire artificielle. Le budget de 256 slots et la
profondeur de 32 sont des bornes expérimentales d'admission, pas une nouvelle
limite produit. Aucun ancien PID, `con_id`, mark ou commande Sway n'y figure.

`compile_plan()` produit une suite immuable d'`Operation` :
`workspace`, `create-anchor`, `set-layout`, `focus-anchor`. Chaque opération
porte `transaction_id`, workspace, anchor/slot, layout éventuel, relation
parent et ordre de création. Les relations des opérations décrivent la
construction ; la position finale vient de l'arbre source. Aucun type
« lancer l'application » n'existe dans cet enum.

Construction top-down en un passage :

1. Créer le premier descendant feuille comme germe du nœud.
2. Définir son layout parent ; pour un sous-arbre, envelopper le germe par split.
3. Créer tous les germes frères dans leur ordre prévu.
4. Développer récursivement les sous-arbres ainsi réservés.

Le runner traduit uniquement les valeurs allowlistées. `stacked` est le nom
dans le modèle/arbre IPC ; la commande Sway est `layout stacking`.
Les critères `con_id` ne ciblent pas directement les workspaces : le layout
racine est appliqué via leur premier anchor. Ce sont deux distinctions locales
vérifiées, pas des hypothèses importées d'i3.

## 5. Identité et propriété des anchors

Un helper GTK3 par transaction possède les surfaces :

```text
labfy-session-v2-anchor-<transaction UUID aléatoire 128 bits>-<slot>
```

Un `app_id` Wayland est déclaratif et usurpable : **le préfixe seul n'autorise
jamais une mutation ou fermeture**. La preuve combine le token exact, le PID
du helper authentiquement lancé par le harness et un pidfd encore vivant.
Le set des identités autorisées est dérivé du plan avant toute création.
Cela permet au guard de retrouver un anchor même si le worker meurt avant
d'enregistrer son `con_id`.

Le helper fixe l'app_id après le mapping GTK, car GTK publie sinon son propre
identifiant. Le runtime teste la propriété réellement visible, pas seulement
la valeur demandée au helper. Un clone d'app_id publié par un autre processus
fait refuser le swap ; il survit au cleanup. Une autre transaction survit même
si son anchor expérimental est hébergé par le même processus.

La menace couverte est la confusion et la concurrence accidentelles. Un client
malveillant ayant les mêmes droits Unix et pouvant injecter dans le helper
n'est pas rendu inoffensif par un token ; aucune frontière de sécurité entre
processus de même UID n'est inventée.

## 6–11. Formes et indépendance de l'arrivée

Notation : H=splith, V=splitv, T=tabbed, S=stacked.

| Forme | Exécutions | Égalité cible/live et anchors finaux=0 |
|---|---:|---|
| A | 4 | PASS |
| H[A,B] | 4 | PASS |
| V[A,B] | 4 | PASS |
| H[A,B,C] | 6 | PASS |
| V[A,B,C] | 6 | PASS |
| V[A,H[B,C]] | 6 | PASS |
| H[A,V[B,C]] | 6 | PASS |
| V[H[A,B],H[C,D]] | 6 | PASS |
| H[V[A,B],V[C,D]] | 6 | PASS |
| V[A,H[B,V[C,D]]] | 6 | PASS |
| V[A,H[B,C,D]] | 6 | PASS |
| T[A,B,C] | 6 | PASS |
| S[A,B,C] | 6 | PASS |
| V[A,T[B,C]] | 6 | PASS |
| H[A,S[B,C]] | 6 | PASS |

Soit **84 exécutions de la matrice principale**. Pour trois feuilles : ABC,
CBA, BAC, BCA, puis deux permutations pseudo-aléatoires déterministes, seeds
19 et 73. Pour quatre feuilles, les permutations couvrent également tous les
slots, sans duplication ni omission. Les seeds peuvent donner la même permutation
qu'un ordre explicite ; pour A et deux feuilles les répétitions sont inévitables.
Il s'agit de 84 exécutions, pas de 84 permutations distinctes.

Chaque ligne runtime conserve cible normalisée, plan typé, ordre d'arrivée,
formes avant/après, échanges avec postconditions, forme finale, focus et
nombre d'ancrages restants. La normalisation retire seulement les splits
mono-enfant. Les nœuds tabbed/stacked ne sont pas aplatis.

Les arités 3 et 10 sont observées réellement, sans conversion en binaire.
Le moteur est général par récursion ; la preuve empirique porte sur les formes,
tailles et états listés. Les ratios précis, fullscreen et scratchpad ne sont
pas revendiqués supportés par ce prototype.

## 12–13. Same-app et cardinalité

Deux tests supplémentaires créent respectivement deux et trois fenêtres avec
le même app_id, le même PID et le titre `TEST_ONLY`, depuis un seul processus.
Les slots sont explicitement `interchangeable`. Un top-level est affecté une
seule fois ; le nombre et la structure sont vérifiés.

```text
SLOT_CARDINALITY=PROVEN
SEMANTIC_WINDOW_IDENTITY=UNPROVEN
```

L'ordre de création connu du harness sert à reproduire l'expérience. Il ne
constitue pas une identité persistante pour un navigateur ou des documents.
L'état PASS de ces lignes signifie restauration structurelle d'interchangeables.

## 14–17. Firefox isolé et verdict d'identité

### Environnement et méthode

Firefox 157 utilise un profil neuf explicitement passé par `--profile`, avec
`--no-remote`, HOME et tous les XDG pertinents privés dans le répertoire du
laboratoire. Le bus D-Bus utilisateur n'est pas utilisé. Aucun chemin sous
`~/.mozilla` ou `~/.config/mozilla` n'est ouvert par le probe. Les préférences
de test, dont `browser.startup.page=3`, sont écrites uniquement dans le nouveau
profil. Aucun fichier sessionstore, historique ou cookie, même synthétique,
n'est lu par le probe.

Deux pages locales A/B sont ouvertes dans deux fenêtres au démarrage initial.
Marionette sert seulement à ouvrir une session d'automatisation et demander
la fermeture globale propre `eAttemptQuit` ; il ne consulte ni contenu, ni URL,
ni liste d'onglets. Les observations sont les métadonnées Sway de top-levels.
Les nouvelles fenêtres et le changement de contexte par WebDriver ont montré
des attentes de focus inadaptées à ce laboratoire Wayland ; le protocole final
utilise les arguments de lancement initiaux, puis aucun URL au relaunch.

Avant chaque fermeture, Sway est effectivement mis en ordre A,B par un échange
synthétique ciblé si nécessaire ; le dernier focus alterne A/B. Une marque est
ajoutée uniquement à une fenêtre Firefox du laboratoire pour mesurer sa perte.
À chaque relance, le navigateur restaure lui-même ses fenêtres. Un abonnement
IPC ouvert avant le lancement mesure l'ordre des événements `new` ; les titres
finaux permettent de légender les seuls contenus synthétiques connus.

### Série retenue : dix cycles

| Cycle | Snapshot Sway avant arrêt | Dernier focus | Création | get_tree / Sway final | Fermeture précédente |
|---:|---|---|---|---|---|
| 1 | A,B | A | A,B | A,B | exit 0 |
| 2 | A,B | B | A,B | A,B | exit 0 |
| 3 | A,B | A | A,B | A,B | exit 0 |
| 4 | A,B | B | A,B | A,B | exit 0 |
| 5 | A,B | A | A,B | A,B | exit 0 |
| 6 | A,B | B | A,B | A,B | exit 0 |
| 7 | A,B | A | A,B | A,B | exit 0 |
| 8 | A,B | B | A,B | A,B | exit 0 |
| 9 | A,B | A | A,B | A,B | exit 0 |
| 10 | A,B | B | A,B | A,B | exit 0 |

Les dix relances comptent deux top-levels, sans erreur du collecteur d'événements,
et la dernière fermeture est également propre. Résultats complets dans
`firefox.json`. Une série exploratoire antérieure sur un autre profil neuf
avait observé B,A ; elle n'est pas comptée dans les dix cycles retenus.
La conclusion valable est **stabilité empirique dans la série retenue**,
pas un contrat général d'ordre des fenêtres.

### Ce que les métadonnées permettent

| Source | Observation / portée | Identité persistante exacte ? |
|---|---|---|
| app_id | `firefox` pour les deux fenêtres | Non, identité d'application |
| class / instance | null sur ces fenêtres Wayland | Non |
| PID | Même processus principal pour les deux, nouvelle exécution au relaunch | Non |
| con_id / ordre de création | Nouveaux IDs ; ordre A,B sur dix cycles | Non |
| get_tree / workspace / position | Décrit le placement actuel, manipulable par Sway | Non |
| marks | Absentes après chaque relance | Non |
| title | Souvent null à l'événement `new`, puis renseigné ; contenu local capable de le changer | Hint seulement |
| identifiant ext-foreign-toplevel | Contrat limité à la durée de mapping du top-level | Non intersession |

Les pages de test changent leur titre vers `TEST_ONLY_SHARED` puis reviennent à
A/B. Un probe d'identité distinct (`firefox-title.json`) compare aussi les
titres complets après restauration native ; il ne lit pas le contenu des pages.
Le suffixe de marque Firefox est lui-même apparu différemment au tout premier
démarrage. Un hash de titre hériterait de ces changements et collisions : il
n'est donc pas promu en identité.

### API coopérative possible, non confondue avec une preuve

Les identifiants `windows.Window.id` sont propres à la session navigateur.
[Documentation Mozilla](https://developer.mozilla.org/en-US/docs/Mozilla/Add-ons/WebExtensions/API/windows/Window).

Une extension peut associer une valeur opaque via
[`sessions.setWindowValue`](https://developer.mozilla.org/en-US/docs/Mozilla/Add-ons/WebExtensions/API/sessions/setWindowValue).
[`sessions.getWindowValue`](https://developer.mozilla.org/en-US/docs/Mozilla/Add-ons/WebExtensions/API/sessions/getWindowValue)
documente sa récupération après fermeture/restauration d'une fenêtre, malgré
un nouvel ID. C'est une piste sérieuse pour une clé applicative sans lecture
d'URL. Cette documentation ne prouve pas à elle seule toute la chaîne
redémarrage Firefox → restauration native → top-level Sway exact.

[`windows.update.titlePreface`](https://developer.mozilla.org/en-US/docs/Mozilla/Add-ons/WebExtensions/API/windows/update)
pourrait exposer temporairement un identifiant contrôlé dans le titre. Il
faudrait démontrer la persistance de la clé, le rattachement au bon top-level,
les fenêtres sans titre, le retrait du préfixe et le consentement, sans lire
la partie titre utilisateur. Aucun addon n'est installé dans cette phase ;
cette piste n'est pas présentée comme implémentée ou garantie.

Le XML installé de `ext-foreign-toplevel-list-v1` (wayland-protocols 1.49)
limite l'identifiant au mapping courant et interdit sa réutilisation après
unmapping. L'appellation « stable identifier » ne signifie pas persistance
après logout. Source primaire :
[wayland-protocols](https://gitlab.freedesktop.org/wayland/wayland-protocols/-/blob/1.49/staging/ext-foreign-toplevel-list/ext-foreign-toplevel-list-v1.xml).

**Verdict : `FIREFOX_WINDOW_IDENTITY=UNPROVEN`,
`NO_GO_FIREFOX_EXACT_IDENTITY`.** Le titre et l'ordre peuvent servir à une
politique best-effort explicitement demandée ; ils ne satisfont pas l'exigence
exacte Netflix en haut / ChatGPT en bas-droite. Aucun changement de cette
exigence n'est supposé.

## 18–20. Autotiling actif / suspendu

Cinq formes sont comparées dans les deux modes : H[A,B,C], profondeur trois,
V[H[A,B],H[C,D]], T[A,B,C] et V[A,T[B,C]].

| Mode | Résultat |
|---|---|
| Actif | H[A,B,C] diverge pendant la construction ; quatre autres formes passent |
| Suspendu | Les cinq formes passent, y compris après reprise et vérification du focus |

Pour le cas divergent, l'exécuteur s'arrête au premier arbre non conforme ;
les phases d'arrivée/swaps suivantes ne sont pas exécutées. Leur absence dans
la trace est intentionnelle, pas un résultat manquant maquillé. Les autres
lignes conservent les formes pendant les anchors, pendant les arrivées,
après swaps et après reprise.

**La suspension est nécessaire** pour garantir les formes couvertes avec ce
helper. Elle est ciblée sur le processus TEST_ONLY possédé ; le processus
autotiling utilisateur n'a reçu aucun signal. Des événements peuvent être
en attente au réveil : une vérification après reprise fait partie du succès.

## 21–24. Guard externe, SIGKILL, orphelins et rollback

### Choix étudiés

| Option | Apport | Décision |
|---|---|---|
| `finally` du worker | Nettoyage sur erreur Python/retour normal | Insuffisant contre SIGKILL |
| Scope/service transitoire systemd | Propriété et limites de processus, possibilité d'un service séparé | Étudié via manuels locaux, aucune unité production créée |
| Watchdog indépendant | Survit à la mort du worker ; échéance monotone | Choisi pour le prototype |
| Superviseur parent | Peut posséder les ressources et la politique de reprise | Le harness possède les enfants ; le guard assure la reprise autonome |
| pidfd | Détection de mort et signaux sans réutilisation de PID | Utilisé pour worker, autotiling et helper anchors |
| parent-death signal seul | Signal à la mort d'un parent | Ne remplace pas une reprise vérifiée ; non retenu seul |

Les manuels `systemd-run(1)` et `systemd.kill(5)` installés ont été examinés.
Un guard placé dans le même groupe de contrôle que le worker pourrait être
tué avec lui par `KillMode=control-group` : une future intégration doit isoler
son cycle de vie. Le prototype sépare les processus et groupes de session,
sans prétendre valider cette intégration systemd future.

### Protocole éprouvé

Le harness lance worker bloqué et guard distinct. Les pidfds lui sont transmis
explicitement. Le guard relève l'état initial, suspend autotiling si nécessaire,
puis publie `guard-ready`. Le worker ne commence qu'après cet acquittement.
Le guard surveille le pidfd du worker avec attente bornée ; une échéance
maximale de 25 s termine un worker bloqué dans cette expérience.

À la mort du worker, le guard envoie SIGCONT **avant** tout accès IPC susceptible
de retarder le nettoyage. Il observe ensuite les anchors de sa transaction,
revalide leur ownership, les ferme par `con_id` explicite et vérifie leur
disparition. Il publie `interrupted`. Aucune dépendance au `finally` du worker.
Un helper déjà stoppé avant l'opération le reste.

### Résultats des neuf tests

| Injection / contrôle | Orphelins observés | Reprise / préservation | Nature du résultat |
|---|---:|---|---|
| SIGKILL après un anchor | 1 | PASS | Nettoyage automatique, aucun swap |
| SIGKILL après tous les anchors | 4 | PASS | Nettoyage automatique, aucun swap |
| SIGKILL après un swap | 4 | PASS | Nettoyage automatique, placement réel partiel |
| SIGKILL après trois swaps | 4 | PASS | Nettoyage automatique, placement réel partiel |
| SIGKILL avant cleanup | 4 | PASS | Fenêtres placées, transaction interrompue |
| SIGKILL pendant cleanup | 3 | PASS | Nettoyage des anchors restants |
| Sortie normale | 0 | PASS | Arbre et focus revérifiés après reprise |
| Helper initialement stoppé | 0 | PASS | Aucun SIGCONT indu ; état T conservé |
| Échéance à 2 s, worker bloqué | 1 | PASS | SIGKILL par guard, reprise et nettoyage |

Les six SIGKILL donnent effectivement un code processus `-9`. Le laboratoire
reste joignable par IPC, toutes les fenêtres réelles sont préservées et le
témoin d'une transaction étrangère reste présent. Le temps mesuré entre
SIGKILL et fin complète du guard est inférieur à 2 s (environ 44 ms sur le
relevé retenu). Le délai maximal de planification de l'OS n'est pas une garantie
temps réel ; 2 s est le seuil de validation local, pas une promesse universelle.

**Pas de rollback ACID.** Avant le premier swap, la restauration de propreté
est complète, mais le helper/applications éventuellement lancés constituent
déjà des effets externes. Après un swap, les fenêtres peuvent rester dans les
espaces cibles et les restantes dans staging. Le guard retire les anchors ; il
ne relance, ne ferme ni ne replace arbitrairement les applications réelles.
Les états partiels sont récupérables opérationnellement, pas rollbackables
automatiquement en un état antérieur exact.

Limites : mort simultanée du guard, panne du noyau/compositeur, inhibition
systemd de groupe et redémarrage complet du guard ne sont pas démontrés.
Un `finally` du guard couvre ses erreurs ordinaires, pas son propre SIGKILL.
La Phase 3 devra matérialiser le propriétaire externe durable choisi ; elle ne
doit pas élargir la garantie prouvée aux domaines de panne non testés.

## 25–27. Sûreté des swaps, extra et manquante

Avant chaque swap, le moteur vérifie : transaction active, anchor unique et
possédé, processus helper épinglé, cible existante et inchangée, app_id compatible
avec le slot, anchor dans le workspace cible, fenêtre réelle dans staging et
absence d'affectation précédente de cette fenêtre. La commande est toujours
`[con_id=<cible>] swap container with con_id <anchor>`, jamais une opération sur
le focus implicite.

Après : nouvelle collecte, cible à la position exacte précédente de l'anchor,
anchor à la position exacte précédente de la cible, identités encore conformes.
Les gardes ne rendent pas atomique l'intervalle entre observation et IPC ; une
course se traduit par une postcondition échouée, jamais par un succès supposé.

Onze scénarios de sûreté runtime passent : extra, manquante, arrivée tardive,
usurpation d'app_id, cleanup avec autre transaction, application incompatible,
workspace cible déplacé, workspace anchor déplacé, anchor absent, fenêtre réelle
absente et transaction inactive. Les fenêtres non possédées restent présentes.

N+1 produit `UNEXPECTED_EXTRA_WINDOW` sans fermeture. N−1 expire de façon bornée
et produit `APPLICATION_WINDOWS_INCOMPLETE`. Le délai court de 200 ms du test
est une fixture ; les délais applicatifs de production ne sont pas calibrés ici.

## 28–31. Espaces, floating, focus et outputs

Le test simultané construit :

```text
TEST_ONLY_WS_A = V[A,H[B,C]]
TEST_ONLY_WS_B = H[D,E]
arrivée = E,D,C,B,A
```

Chaque échange vérifie les workspaces avant/après. Aucun anchor restant et
aucun échange inter-workspace accidentel. Le focus cible A est fixé par la
cible, pas par l'ordre d'arrivée ; il est appliqué après suppression des anchors,
vérification des arbres et application de l'état floating, puis revérifié après
reprise du helper.

La fenêtre floating est traitée séparément : matching synthétique, `floating
enable`, taille 400×240, position (30,40), puis vérification du rectangle.
**Aucun anchor floating n'est nécessaire** dans ce test ; la fenêtre ne participe
pas à l'arbre tiling. Les sorties multiples sont testées seulement par validation
pure de présence/référence et rejet d'output absent.

`MULTI_OUTPUT_PHYSICAL=UNVALIDATED`.

## 32–34. Schéma concret proposé

`session-schema.json` et `session-example.json` proposent :

```text
schema = labfy.sway.session-v2
version = 1
metadata, outputs[], applications[], window_slots[], workspaces[], focus
```

Application : `application_id`, `desktop_entry`, `strategy`,
`expected_windows`, `identity_evidence`, `match.app_id`, `managed_by` facultatif.
Window Slot : `slot_id`, `application_id`, `workspace`, `tree_path`, `state`,
`identity_requirement=exact|best-effort|interchangeable`.

La structure ordonnée des workspaces reste l'autorité de placement. Les chemins
redondants des slots doivent correspondre exactement à cette structure ; toute
contradiction doit être rejetée avant mutation. Le JSON Schema traite la forme ;
unicité inter-listes, cardinalité par application, références, profondeur et
cohérence des chemins nécessitent une validation sémantique séparée. L'exemple
est vérifié sur ces relations, mais aucun loader de production n'est livré.

Pour floating, `tree_path=null`, présence dans `floating_slots`, et rectangle
borné requis par l'adaptateur. Les enums fullscreen/scratchpad anticipent le
format, **pas une capacité du prototype** : ces états restent refusés tant
qu'ils ne sont pas implémentés et prouvés. Une extension de schéma pour le
scratchpad caché et les workspaces entièrement floating est à valider avant
activation de ces capacités.

L'exemple Firefox porte `identity_requirement=exact` et
`identity_evidence=unproven` : syntaxiquement valide, il doit échouer au gate de
capacité exacte. L'identité de lancement Kitty et le desktop entry Limusic de
l'exemple sont des propositions à résoudre, pas une découverte du catalogue
production. Aucun PID/con_id persistant ni commande libre.

## 35. Matrice des stratégies

| Stratégie | Lancement applicatif | Cardinalité / attente | Affectation | Extra / échec | Garantie d'identité |
|---|---|---|---|---|---|
| managed-autostart | 0, propriétaire existant | N annoncé ; attente bornée | Instance gérée prouvée | Extra ou absence = échec | Singleton ou adaptateur prouvé |
| single-window | Au plus 1 ; réutilisation seulement prouvée | Exactement 1 | Un slot | Pas de suppression d'extra | Exacte si correspondance non ambiguë |
| multi-instance | Nombre décidé par Application | N ; chaque ouverture suivie | Token de lancement contrôlé | Fusion/extra/absence = échec | Selon adaptateur, jamais déduite d'un PID seul |
| terminal | N ouvertures de fenêtres autorisées | N top-levels | Token/adaptateur ou interchangeables explicites | Pas de réexécution de commande arbitraire | Enveloppe terminale ; pas reprise implicite de Codex |
| browser-self-restore | Au plus 1 par profil | N top-levels ; attente bornée complète | Exacte seulement avec preuve ; sinon policy explicite | Aucune relance ni suppression bootstrap | Firefox exact actuellement non prouvé |
| unknown | 0 | Rejet avant lancement | Aucune | APPLICATION_UNSUPPORTED | Aucune |

Le prototype teste les politiques pures, sans déployer des lanceurs production.
Lancer plusieurs fenêtres d'un helper ne signifie pas lancer plusieurs
applications. Le compilateur de slots n'a aucun accès au lancement applicatif.

## 36. Transaction recommandée pour la Phase 3

1. Valider snapshot et relations.
2. Valider outputs.
3. Valider stratégies, cardinalités et exigences d'identité.
4. Démarrer le guard externe et obtenir son acquittement.
5. Suspendre le helper interférent si nécessaire, conserver son état initial.
6. Créer workspaces temporaires et anchors ; vérifier la structure neuve.
7. Lancer les Applications selon leurs stratégies, jamais depuis une boucle slots.
8. Attendre de façon bornée.
9. Affecter les fenêtres aux slots selon le niveau d'identité autorisé.
10. Effectuer les swaps ciblés avec pré/postconditions.
11. Retirer uniquement les anchors possédés et attendre leur disparition.
12. Vérifier l'arbre final.
13. Appliquer floating/états pris en charge ; refuser les autres au preflight.
14. Restaurer le focus cible.
15. Reprendre uniquement les helpers suspendus par la tentative.
16. Acquitter puis terminer le guard après libération effective.
17. Revérifier arbre, états, focus et absence d'anchors.
18. Publier succès, sinon échec final explicite.

En cas d'erreur : même propriété et nettoyage borné ; pas de reprise UI requise,
pas de retry aveugle de lancement. En cas de crash : résultat `interrupted`,
reprise par guard et conservation des applications. Un guard ne doit pas être
arrêté avant confirmation de reprise. La variante prototype normale détecte
la fin du worker par pidfd ; le contrôleur valide encore l'arbre après sa sortie.

## 37. Restore Attempt V2

Chemin proposé par cette Phase 2 :
`${XDG_RUNTIME_DIR}/labfy-sway/session-v2-restore-attempt.json`.

```json
{
  "schema": "labfy.sway.session-v2-restore-attempt",
  "version": 1,
  "transaction_id": "opaque-transaction-reference",
  "phase": "final-verification",
  "layout_backend": "anchors-swap",
  "applications_expected": 3,
  "applications_observed": 3,
  "slots_expected": 4,
  "slots_filled": 4,
  "anchors_created": 4,
  "anchors_swapped": 4,
  "anchors_cleaned": 4,
  "helpers_suspended": 1,
  "helpers_resumed": 1,
  "final_tree_verified": true,
  "reason": "SUCCESS"
}
```

Exemple de format, pas résultat d'un restore Firefox exact. Ajouter le niveau
d'identité effectivement vérifié avant un succès sémantique. Publication atomique
0600 sous répertoire 0700 ; pas d'URL, titre utilisateur, token secret,
sessionstore, environnement ou document. La référence de transaction publique
du journal ne doit pas être traitée comme une preuve d'ownership suffisante.
Les fichiers expérimentaux contiennent des titres et IDs **synthétiques** pour
les mesures ; ce n'est pas le contrat de logs production.

## 38. Performances

Mesures indicatives d'un passage local, headless, helper déjà lancé, sans
optimisation. Le JSON runtime conserve les valeurs exactes.

| Fenêtres | Construction | Swaps | Vérifications cumulées | Cleanup | Attente/publication des fenêtres |
|---:|---:|---:|---:|---:|---:|
| 3 | ≈ 85 ms | ≈ 8 ms | ≈ 2 ms | ≈ 23 ms | ≈ 65 ms |
| 5 | ≈ 128 ms | ≈ 16 ms | ≈ 2 ms | ≈ 25 ms | ≈ 109 ms |
| 10 | ≈ 239 ms | ≈ 36 ms | ≈ 2 ms | ≈ 29 ms | ≈ 225 ms |

Les temps excluent le démarrage du compositeur et ne prédisent pas le démarrage
de Firefox réel. Le cleanup mesuré inclut l'attente de disparition, pas seulement
l'acquittement IPC. Le prototype ne constitue pas un benchmark statistique.

## 39. Totaux de validation et limites des comptes

`validation.json` sépare explicitement :

- `evidence_checks` : intégrité Phase 1, syntaxe, schéma, assertions documentaires,
  vérification des résultats et quinze tests purs ; ce ne sont pas des restores.
- `runtime_restore_tests` : 100 exécutions structurelles, dont 99 réussies et
  une divergence attendue du contrôle autotiling actif ; onze scénarios distincts
  de sûreté, pas onze restaurations réussies supplémentaires.
- `crash_tests` : neuf scénarios, dont six SIGKILL injectés, un dépassement de
  délai tuant le worker, et deux contrôles de fonctionnement/état initial.
- `identity_tests` : dix cycles Firefox retenus, un probe dédié de titres après
  relance native, et les deux tests same-app à deux/trois fenêtres.

Les observations initiales dans `smoke.json` précèdent les corrections du helper
GTK, du ciblage workspace et de `stacking`. Elles restent des diagnostics de
développement, exclus des totaux et des gates finaux. Les dernières preuves
runtime ne les réutilisent pas comme succès.

Compilation du helper en C17 avec `-Wall -Wextra -Werror` ; syntaxe Python et
JSON Schema vérifiées. Aucun processus TEST_ONLY ne doit subsister après la
validation finale. Les logs temporaires et profils synthétiques sont conservés
dans les seuls répertoires privés du laboratoire pour diagnostic, sans processus
actif. Ils ne sont ni installés ni inclus dans le snapshot V2 proposé.

## 40–42. Gates et recommandation Phase 3

**GO_ANCHORS_SWAP**, sur les capacités explicitement prouvées : tous les splits
requis, profondeur trois, arité >2, tabbed/stacked testés, permutations, slots
same-app interchangeables, cleanup ciblé, guard indépendant contre mort du
worker, suspension autotiling et vérification finale.

**NO_GO_FIREFOX_EXACT_IDENTITY** : A/B fonctionne empiriquement, mais aucun
identifiant persistant et relié au top-level n'est prouvé. Netflix/ChatGPT exact
ne peut pas être annoncé. L'API coopérative décrite mérite une recherche ciblée
avec consentement ; elle n'est pas implicitement acceptée pour la production.

Après revue, la Phase 3 pourrait construire `session_v2/`, snapshot/checkpoint,
executor, intégration QuickShell et migration, en conservant le refus explicite
des identités exactes non prouvées. Avant sa recette finale : résoudre ou revoir
explicitement le gate Firefox ; ne pas dégrader silencieusement exact en
best-effort. Les tests physiques multi-output et logout/login restent futurs.

## 43–44. Git et contrôle final

Le seul commit créé est celui de Phase 1. Phase 2 reste non commitée dans
`prototype/session-v2/`, `docs/research/session-v2-phase2/` et ce document.
`git diff --check` doit être vide ; les nouveaux fichiers sont aussi contrôlés
individuellement, car Git n'inclut pas les non-suivis dans ce check.
`validation.json` porte leurs empreintes et `phase2.patch` leur diff complet,
sans stage ni écriture du véritable index.

Les modifications de production restent nulles ; le dépôt actif est vérifié
en lecture seule. Aucune revue indépendante ni recette utilisateur réelle
n'est revendiquée par ce compte rendu.

QUICKSHELL_SWAY_SESSION_RESTORE_V2_PHASE2_ANCHORS_SWAP_ENGINE_V1=READY_FOR_REVIEW
