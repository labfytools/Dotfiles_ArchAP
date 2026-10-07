# Restore Plan, Executor et interfaces V1 — STEP19A à STEP19K

## Statut et architecture

**Le planner STEP19A ne restaure jamais.** L'exécution contrôlée appartient
exclusivement au module séparé STEP19B décrit à la fin de ce document.

STEP19A charge un Session Snapshot V1 persistant, observe la session Sway
actuelle avec les quatre lectures STEP18, puis produit un plan JSON. Il ne
lance ni ne tue aucun processus, ne change aucun workspace, ne déplace aucune
fenêtre et n'envoie aucune commande Sway mutatrice. L'exécuteur appartient à
STEP19B ; le Spatial Canvas appartient à STEP20.

```text
snapshot persistant validé + Session Snapshot V1 live validé
        ↓
session_restore.py (fonction pure)
        ↓
labfy.sway.restore-plan / version 1
```

Le point d'entrée reste :

```bash
session_snapshot.py plan <name>
```

`session_snapshot.py` possède le chargement sûr, le verrou partagé, la
validation persistante et la collecte IPC. `session_restore.py` ne possède ni
I/O fichier, ni subprocess, ni API Sway. Il reçoit deux documents normalisés
et réutilise donc sans duplication la classification, la résolution
DesktopEntry et l'inventaire live de STEP18.

## Enveloppe Restore Plan V1

```json
{
  "schema": "labfy.sway.restore-plan",
  "version": 1,
  "read_only": true,
  "execution_supported": false,
  "source_session": "dev",
  "source": {},
  "live": {},
  "policy": {},
  "matches": [],
  "unmatched_source_windows": [],
  "actions": [],
  "diagnostics": {}
}
```

Le planner n'ajoute pas d'heure courante. Les seuls timestamps viennent de ses
entrées. Un même couple snapshot/live produit donc le même plan.

Chaque action contient au minimum :

```text
action_id
action
phase
source_window
snapshot_identity
depends_on[]
```

`depends_on` exprime les chaînes futures, par exemple lancement, placement,
arbre puis focus. Il n'exécute pas ces opérations.

## Inventaire live et identité runtime

`live.windows[]` conserve :

```text
runtime.con_id, runtime.pid, workspace, output
app_id, class, instance, desktop_entry, executable_basename
classification.category, classification.managed_by
floating, fullscreen_mode, scratchpad, focused, title_hint
```

Les PID et `con_id` sont exposés comme observations pour un futur exécuteur
dans la session courante, mais `policy.runtime_identity_fields` est vide. Ils
ne participent jamais au matching persistant : ils changent, et peuvent même
être réutilisés numériquement, après logout ou reboot.

## Matching one-to-one

Une arête snapshot→live n'existe que si une preuve d'identité applicative
existe. Les preuves, par poids décroissant, sont :

1. même DesktopEntry résolue ;
2. même `app_id` ;
3. même classe XWayland/`StartupWMClass` ;
4. même instance ;
5. même basename exécutable compatible.

Deux `app_id` explicites et différentes interdisent un match fondé seulement
sur un basename. La résolution DesktopEntry n'est pas réimplémentée : elle
provient de `resolve_desktop_entry()` STEP18 pour le snapshot comme pour le
live.

Le workspace identique, le même état floating et un `title_hint` identique
servent seulement de départage. Un titre ne crée jamais un candidat et n'est
jamais une identité obligatoire.

Le planner trie globalement toutes les arêtes par preuve, puis applique un
matching one-to-one. Une fenêtre live ne peut satisfaire qu'une fenêtre
sauvegardée. Pour deux Firefox sauvegardées et une live, une seule est
réutilisée ; l'autre reste absente. L'ordre snapshot ne sert qu'au dernier
départage.

## Confiance

```text
exact       DesktopEntry identique + app_id ou classe identique
high        DesktopEntry, app_id ou classe exacte sans preuve combinée
medium      instance ou basename compatible
ambiguous   plusieurs arêtes de meilleur score subsistent
unresolved  aucune preuve suffisante
```

`exact` n'est jamais déduit du PID, du `con_id`, du titre seul ou de la seule
position dans l'arbre.

## Classification et lancement futur

### Applications utilisateur

Une application absente n'est proposée au lancement que si sa DesktopEntry a
été résolue avec confiance STEP18 `exact`. Une identité heuristique ou
absente produit `manual-required` ; aucune ligne de commande n'est inventée.

Le futur backend STEP19B est figé conceptuellement comme :

```json
{
  "backend": "uwsm-app-desktop-entry",
  "argv": ["uwsm", "app", "--", "firefox.desktop"],
  "execute_in_step19a": false
}
```

L'audit de `uwsm 0.27.0` confirme que `uwsm app` accepte un exécutable, un
identifiant DesktopEntry ou son chemin, et lance l'application comme scope ou
service dans une slice graphique. Sa documentation recommande ce mécanisme
pour ne pas accumuler les applications dans l'unité du compositeur. STEP19B
devra donc préférer l'identifiant DesktopEntry via `uwsm app` à `gtk-launch`,
`gio launch` ou un enfant direct de Sway. STEP19A ne l'exécute jamais.

Le lancement ne promet pas de restaurer l'état interne d'un terminal, les
onglets d'un navigateur ou le contenu propre à une application.

### Applications gérées par autostart

Une vue présente est réutilisée normalement. Une vue absente produit
`skip-autostart-managed`, jamais `launch-application`, car `sway-autostart`
possède son lancement. C'est notamment le contrat de `limusic-app` issu de
`exec limusic-app`. STEP19B devra attendre ou demander une intervention au
lieu de créer une double instance.

### Infrastructure et daemons

`session-infrastructure` et `daemon` ne produisent jamais de lancement.
QuickShell, Polkit, autotiling, wlsunset, les services systemd utilisateur et
le listener de transparence restent possédés par leur sous-système. Une
absence inattendue produit `manual-required`.

## Workspaces et outputs

Chaque action conserve `desired_workspace` et `desired_output`. Une fenêtre
live au mauvais endroit produit `reuse-window`, puis `move-to-workspace`, sans
lancement supplémentaire.

Les outputs sont appariés par nom de connecteur. La politique V1 est :

```text
connector name preferred
missing output = deferred-no-fallback
```

Si le connecteur sauvegardé est absent, le planner produit
`manual-required(reason=missing-output)` et n'invente ni écran ni fallback. Le
lancement d'une application absente est lui aussi différé dans ce cas.

## Arbre Sway natif

Le planner compare une signature sémantique par vue : layout/orientation du
workspace, chaîne des containers parents, layout/orientation/percent des
parents, branche, index et percent de la fenêtre. Les `container_id` runtime
sont exclus.

Une différence produit `restore-tree-position` avec
`capability=partially-supported`. Sway natif sait déplacer, splitter, choisir
un layout et ajuster des proportions, mais V1 ne prétend pas reconstruire
atomiquement tout arbre arbitraire. STEP19B devra valider ses primitives et
replanifier après l'apparition des fenêtres.

Seul `layout_engine=sway-native` est accepté. `spatial-canvas-v1` reste hors
périmètre jusqu'à STEP20.

## Floating, fullscreen et scratchpad

Une différence live/source produit une intention distincte :

```text
restore-floating
restore-fullscreen
restore-scratchpad-hidden
restore-scratchpad-visible
```

Une fenêtre live présente dans le scratchpad alors que le snapshot ne le
demande pas produit `manual-required`, plutôt qu'une hypothèse destructrice.

## Ordre et focus

Le focus est toujours la dernière phase. Il n'est ajouté que si le focus live
diffère ou si une intention antérieure pourrait le perturber.

```text
1. match-managed  : réutiliser/différer/bloquer
2. launch         : intentions de lancement exactes
3. wait-match     : réservé au rematching STEP19B
4. workspace      : placement workspace/output
5. tree-layout    : arbre Sway natif
6. floating
7. fullscreen
8. scratchpad
9. focus
```

Le validateur refuse une dépendance future, un recul de phase ou une action
après le focus.

## Actions V1 et refus explicites

```text
reuse-window
launch-application
skip-autostart-managed
move-to-workspace
restore-tree-position
restore-floating
restore-fullscreen
restore-scratchpad-hidden
restore-scratchpad-visible
restore-focus
manual-required
```

`manual-required` porte notamment les raisons suivantes :

```text
no-exact-launch-identity
missing-output
non-restorable-category
live-window-unexpected-scratchpad
```

Dire que l'automatisation ne sait pas est préférable à une commande inventée.

## Garanties et limites STEP19A

Le module planner n'importe pas `subprocess`, ne contient pas `swaymsg`, et ne
possède aucune fonction de lancement, d'écriture ou de suppression. Le CLI
n'appelle que :

```text
show_session(name)   # lecture et validation persistante
collect(autostart)   # quatre IPC read-only STEP18
build_restore_plan() # fonction pure
```

Le plan expose :

```text
read_only = true
execution_supported = false
mutating_commands_executed = 0
applications_launched = 0
snapshots_written = 0
```

Le planner n'effectue aucune attente de fenêtre, aucune commande Sway
mutatrice, aucune restauration d'état interne, aucun fallback multi-output,
aucune UI QML et aucun comportement Spatial Canvas.

## Executor V1 — STEP19B

### Frontière d'effets et CLI

`session_restore.py` reste le moteur pur. `session_executor.py` est la seule
frontière autorisée à ouvrir le lock d'exécution et à lancer des argv directs.

```text
Session Snapshot V1 validé
        ↓
Restore Planner pur
        ↓
Restore Plan V1 frais
        ↓
Session Executor V1
        ↓
uwsm app + Sway IPC ciblé
```

La mutation nécessite une intention explicite difficile à déclencher par
accident :

```bash
session_snapshot.py apply <name> --execute
```

`apply <name>` sans `--execute` retourne
`RESTORE_EXECUTION_REQUIRES_EXPLICIT_EXECUTE` sans charger l'exécuteur. Le CLI
n'accepte jamais un fichier Restore Plan comme autorité. Chaque apply exécute
obligatoirement :

```text
load snapshot → collect live → build fresh plan → validate → preflight → execute
```

Le snapshot est hashé avant et après l'opération. Une différence produit un
échec explicite ; l'exécuteur ne possède aucune API d'écriture de snapshot.

Depuis STEP19G, le plan construit avant les lancements n'est plus continué
après leur exécution. Il sert au preflight du target et à déterminer les
cohortes à observer. Une seconde invocation réelle de `build_restore_plan()`
sur un inventaire live frais devient l'autorité des moves, du tree et des
états finaux.

### Capability gate intégrale

Avant le premier lancement ou la première commande Sway, l'exécuteur examine
toutes les actions et la capacité du target canonique. Le sous-ensemble est :

```text
reuse-window             no-op revalidé
launch-application       uwsm app + attente/rematching
await-cohort-window      no-op en attente du rematching global
skip-autostart-managed   no-op explicite, propriétaire inchangé
move-to-workspace        workspace numérique seulement
restore-tree-position    compilation STEP19C après moves et recollecte
restore-floating         enable/disable déterministe
restore-fullscreen       modes 0 et 1 seulement
restore-scratchpad-*     mutations ciblées STEP19C
restore-focus            toujours dernière mutation
```

Ces actions bloquent l'ensemble du plan avec
`RESTORE_BLOCKED_UNSUPPORTED_ACTION` et une liste précise, sans aucune mutation :

```text
manual-required
toute action inconnue
```

Un workspace non numérique et un mode fullscreen non prouvé bloquent eux
aussi le plan. Un matching runtime `ambiguous` reste bloquant au gate final.
Au preflight pré-lancement seulement, STEP19K permet de le qualifier
`deferred-cohort-match` lorsqu'il est prouvé que tous les concurrents de score
égal appartiennent à la même cohorte applicative encore incomplète, sans
contradiction DesktopEntry/app_id/class. Sa confiance individuelle reste
`ambiguous` : aucun match exact ou high n'est inventé. Une fenêtre absente n'a
pas encore de position d'arbre observable ; le planner n'émet donc une
différence `restore-tree-position` que pour une fenêtre déjà matchée. STEP19C
pourra replanifier l'arbre après apparition. STEP19G effectue désormais ce
replan global avant toute mutation de workspace ou de layout.

### Lock privé

Un apply détient un `flock(LOCK_EX|LOCK_NB)` sur `.restore.lock` pendant toute
la séquence load/plan/execute/rehash. Le fichier est régulier, ouvert sans
suivre les symlinks et forcé à `0600` dans le répertoire sessions `0700`. Le
fichier peut persister ; la fermeture du FD libère le lock. Aucun daemon ou
scheduler supplémentaire n'est créé.

### DesktopEntry et lancement UWSM

`launch.argv` dans le plan reste purement descriptif et n'est jamais exécuté.
Pour chaque lancement, l'exécuteur vérifie :

```text
action = launch-application
backend = uwsm-app-desktop-entry
classification = user-application
restore_identity.confidence = exact
DesktopEntry ID syntaxiquement bornée
résolution exacte identique dans les sources XDG courantes
```

Il reconstruit ensuite lui-même exactement :

```python
["uwsm", "app", "--", desktop_entry]
```

Il n'utilise ni shell, ni `Sway exec`, ni `gtk-launch`, ni `gio launch`. Comme
`uwsm app` peut rester attaché pendant toute la vie de l'application, le
processus est lancé avec un argv direct, sorties vers `DEVNULL` et une nouvelle
session de processus. Son PID et son exit status ne prouvent jamais le succès.

### Apparition et matching post-launch

L'exécuteur conserve l'inventaire des `con_id` avant lancement, puis poll
`get_tree` via la collecte Session Snapshot V1 pendant au plus 10 secondes.
Seules les nouvelles fenêtres sont candidates. Il réutilise directement
`session_restore.match_windows()` ; il ne possède aucun second matcher.

Une cohorte qui n'atteint pas son nombre cible conduit à
`RESTORE_APPLICATION_WINDOWS_INCOMPLETE`. Un excès de fenêtres compatibles
conduit à `RESTORE_LAUNCH_AMBIGUOUS`. Le PID du processus lancé n'intervient
pas, ce qui couvre aussi une application qui demanderait à une instance
existante de créer plusieurs fenêtres.

### Revalidation runtime et commandes ciblées

Avant chaque mutation, une nouvelle collecte doit retrouver le même `con_id`,
une identité application compatible et un workspace connu. Cela interdit de
cibler silencieusement un `con_id` disparu ou recyclé. Après la commande, une
attente bornée à une seconde relit l'arbre jusqu'à observer la postcondition,
en revalidant l'identité à chaque lecture. Elle absorbe uniquement le délai de
visibilité IPC ; son expiration reste un échec critique.

Les workspaces exécutables sont des chaînes numériques canoniques positives.
Les noms libres restent hors périmètre afin qu'aucun quoting Sway non prouvé
ne devienne une surface d'injection. Un déplacement reconstruit uniquement :

```text
[con_id=<entier validé>] move container to workspace number <entier validé>
```

Floating utilise exclusivement `floating enable` ou `floating disable`.
L'audit de `sway(5)` 1.12.0 prouve `fullscreen enable|disable [global]` : V1
supporte `fullscreen_mode=0` avec `fullscreen disable` et le mode workspace
`fullscreen_mode=1` avec `fullscreen enable`. Le mode global et toute autre
valeur sont bloqués. Aucun état ne recourt à `toggle`.

Le focus utilise `[con_id=<id>] focus`, après la même revalidation, et reste la
dernière mutation. La disparition de la cible ne focalise jamais une autre
fenêtre par défaut.

### Rapport, arrêt et absence de rollback magique

Chaque action du rapport possède `pending`, `success`, `skipped`, `failed` ou
`blocked`, avec un `reason`. L'exécution s'arrête à la première divergence
critique et laisse les actions suivantes `pending`.

Les lancements et mutations Sway ne sont pas transactionnels. Executor V1 ne
promet aucun rollback global : sa politique est un preflight total strict,
des commandes ciblées, une vérification après chaque commande, puis un arrêt
immédiat au premier écart.

### Validation contrôlée STEP19B

La validation réelle utilise exclusivement une Kitty créée pour le test sur
un workspace numérique libre. Le scénario A réutilise la fenêtre existante et
la replace par `con_id`, sans nouveau lancement. Le scénario B ferme seulement
cette fenêtre, lance `kitty.desktop` via UWSM, observe une nouvelle fenêtre,
la rematche et la replace. Le cleanup ferme uniquement le nouveau `con_id`,
supprime uniquement le snapshot de validation et restaure le focus utilisateur
initial lorsqu'il existe encore.

Les fenêtres non marquées `TEST_ONLY` sont comparées avant/après sur
`con_id`, workspace, floating et fullscreen. L'arbre complet, le scratchpad
avancé, le Spatial Canvas et toute UI QML restent hors STEP19B.

## Tree Restore Compiler et scratchpad — STEP19C

### Audit local Sway 1.12 / SwayFX 0.6

L'implémentation STEP19C est fondée sur la documentation réellement installée
et sur des expériences `get_tree` avec des Kitty `TEST_ONLY`, pas sur une
supposition i3. La version validée est :

```text
swayfx version 0.6 (based on sway 1.12.0)
swaymsg version 0.6 (based on sway 1.12.0)
```

`sway(5)` confirme localement :

```text
layout default|splith|splitv|stacking|tabbed
split vertical|horizontal|none|toggle
focus parent|child
move left|right|up|down
move container to mark <mark>
mark --add|--replace [--toggle] <identifier>
unmark [<identifier>]
resize ... px|ppt
move container to scratchpad
scratchpad show
```

L'IPC expose le layout `stacked`, tandis que la commande correspondante est
`layout stacking`. Cette conversion est une table locale fermée. `scratchpad
show` sans critère est cyclique et n'est jamais utilisé ; STEP19C reconstruit
toujours `[con_id=<id>] scratchpad show`.

### Matrice de capacités

| Élément | Niveau STEP19C | Contrat |
|---|---|---|
| Racine `splith` | `supported-subset` | Container racine homogène, fenêtres toutes matchées |
| Racine `splitv` | `supported-subset` | Même contrat |
| Racine `tabbed` | `supported-subset` | Même contrat, layout final relu |
| Racine `stacked` | `supported-subset` | Commande locale `stacking`, layout IPC `stacked` |
| Ordre des enfants | `supported-subset` | Insertion ciblée après une fenêtre de référence |
| `H[A,V[B,C]]` et symétrique | `supported-subset` | Un seul container imbriqué, deux feuilles, splits orthogonaux |
| Arbre imbriqué arbitraire | `unsupported` | Bloqué avant mutation, jamais aplati silencieusement |
| Proportions `percent` | `unsupported` | Observées mais aucune promesse de restitution V1 |
| Branche floating | `supported-subset` | Préservée, jamais compilée comme enfant tiling |
| Scratchpad caché | `supported-subset` | `move scratchpad` ciblé + relecture V1 |
| Scratchpad visible | `supported-subset` | Workspace cible numérique déjà focalisé + show ciblé |
| Spatial Canvas | `unsupported/out-of-scope` | Aucun comportement `spatial-canvas-v1` |

Cette matrice ne signifie pas « arbitrary Sway tree restore ». Un changement
de style entre des fenêtres directement sous le workspace et un container
racine explicite, plusieurs containers imbriqués, un nesting en tête, des
splits imbriqués redondants ou un arbre live déjà imbriqué hors forme cible
sont refusés.

STEP19G ajoute avant cette matrice une normalisation pure et étroite : un
container `splith` ou `splitv` ayant exactement un enfant est un wrapper
structurel transparent et peut être collapsé. Un `tabbed` ou `stacked`
mono-enfant est conservé. Aucun split multi-enfants n'est aplati, même si son
layout est identique à celui du parent. Ainsi le target réel :

```text
V[H[Firefox#1],H[Kitty,H[Firefox#2]]]
```

devient seulement :

```text
V[Firefox#1,H[Kitty,Firefox#2]]
```

soit la forme déjà supportée `V[A,H[B,C]]`. Le même canonicalizer est appliqué
au live avant comparaison. Les IDs de containers runtime restent exclus de
l'identité et `percent_capability=unsupported` n'émet toujours aucun `resize`.

### Architecture et représentation normalisée

```text
Session Snapshot V1 target
        +
Session Snapshot V1 live frais
        +
matching source_window → runtime con_id
        ↓
session_tree_restore.py (pur)
        ↓
Tree Restore compilation
        ↓
operations[] typées
        ↓
session_executor.py (effets externes)
```

`TreeNode` ne conserve que `kind`, identité de fenêtre sauvegardée, layout,
percent observé et enfants. Il ne prend jamais `container_id`, `con_id` ou PID
sauvegardé comme identité persistante. Le lien live est reconstruit uniquement
depuis le matching frais du planner et le `con_id` observé dans cette session.

Le compilateur valide d'abord toutes les références V1, l'unicité des feuilles,
la branche tiling/floating, les layouts et la forme. Il compare ensuite les
arbres normalisés. Un arbre identique produit zéro opération. Pour le
sous-ensemble supporté, il produit seulement :

```text
set-container-layout
set-split-orientation
move-relative(relation=after)
```

Les opérations scratchpad sont portées par les actions du plan :

```text
move-to-scratchpad
show-scratchpad-window
```

Elles ne sont jamais des chaînes Sway provenant du snapshot. Les enums sont
validés puis traduits par l'exécuteur en argv directs, sans shell.

### Ordre et marks temporaires

`move left/right` n'est pas une primitive d'ordre universelle : sur la version
locale, elle peut extraire une vue d'un container `tabbed` ou `stacked`.
STEP19C utilise donc un mark temporaire uniquement pour `move-relative` :

```text
[reference] mark --add __labfy_restore_<token_hex_aléatoire>
[source]    move container to mark __labfy_restore_<token_hex_aléatoire>
[reference] unmark __labfy_restore_<token_hex_aléatoire>
```

Le préfixe est réservé, le suffixe contient 64 bits aléatoires encodés en hex,
et jusqu'à huit candidats sont comparés à tous les marks live avant création.
Le mark est ajouté uniquement à une fenêtre cible déjà revalidée, n'utilise
jamais `--replace`, et est supprimé dans un `finally`. Son apparition et sa
disparition sont relues. Une fuite produit `RESTORE_TEMPORARY_MARK_LEAK`.

L'ordre cible est construit en gardant le premier enfant comme ancre, puis en
insérant chaque enfant suivant après son prédécesseur cible. Cette règle est
déterministe et fonctionne indépendamment de la direction géométrique du
layout.

### Nesting supporté

Le nesting V1 supporté contient exactement un container interne de deux
fenêtres, précédé d'au moins une feuille, avec orientations orthogonales :

```text
H[A,V[B,C]]
V[A,H[B,C]]
```

Le compilateur remet d'abord l'ordre plat, applique le layout racine, crée le
split interne sur B, puis insère C après B via le mark temporaire. `get_tree`
doit ensuite être exactement égal à la topologie cible normalisée. Un arbre
plus profond ou une transition depuis un arbre live imbriqué non reconnu est
`unsupported-live-nested-tree` et bloque le plan entier.

### Proportions

Sway 1.12 expose `resize ... ppt`, mais les ajustements sont relatifs aux
frères, arrondis par la géométrie disponible et dépendants de l'ordre des
redimensionnements. Les expériences STEP19C ne justifient donc pas une
restitution générale déterministe des `percent`. Le compilateur conserve les
valeurs pour le diagnostic mais publie :

```text
percent_capability = unsupported
```

Aucune commande `resize` n'est émise et le rapport ne prétend pas restaurer
les proportions exactes ou approchées.

### Preflight global et dérive

Avant le premier lancement, le capability gate vérifie toutes les actions,
les identités de lancement, les workspaces/outputs, les modes fullscreen, les
cibles scratchpad et la capacité du target canonique sans consulter le live.
La compilation target/live n'arrive qu'après les moves et une recollecte,
pour ne jamais compiler contre un arbre pré-move périmé. Pour chaque workspace
compilé :

```text
toutes les fenêtres target sont matchées
aucune fenêtre tiling live inattendue n'existe
aucune fenêtre floating ne devient tiling
layout et forme sont dans le sous-ensemble
toutes les opérations sont typées et validées
aucune action manual-required ne subsiste
```

Une seule erreur rend le plan entier `RESTORE_BLOCKED_UNSUPPORTED_ACTION`
avant lancement ou mutation.

Entre deux mutations d'arbre, l'exécuteur recalcule une empreinte **physique**
contenant le layout du workspace, les wrappers, les layouts et l'ordre des
fenêtres ciblées. Elle reste distincte de l'égalité canonique finale : le
wrapper mono-enfant créé par `split horizontal|vertical` est transparent dans
la cible canonique, mais doit rester observable comme postcondition de la
commande. Une action utilisateur concurrente produit `RESTORE_TREE_DRIFTED`
et la commande suivante n'est pas lancée. Après chaque opération, une nouvelle
empreinte doit devenir visible et le compilateur est relancé contre le live
frais ; enfin il doit produire zéro opération avec une topologie canonique
target/live égale.

### Scratchpad ciblé et isolation utilisateur

Le snapshot V1 distingue :

```text
member=true, visibility=hidden, workspace=null, branch=scratchpad
member=true, visibility=visible, workspace=<numérique>, branch=floating
```

Pour une cible cachée, STEP19C exécute `move scratchpad` si la fenêtre est
hors scratchpad ou visible, puis exige la représentation cachée ci-dessus.
Pour une cible visible, une fenêtre hors scratchpad est d'abord admise, puis
`[con_id=<id>] scratchpad show` est envoyé uniquement à cette fenêtre. Le
workspace numérique cible doit déjà être focalisé au preflight ; sinon le
placement de la vue visible serait ambigu et tout le plan est bloqué.

Les autres fenêtres scratchpad, y compris celles de l'utilisateur, ne sont ni
cyclées ni marquées. Une cible disparue, une identité changée ou un matching
multiple ambigu arrête l'exécution. Cette stratégie reste sûre même avec
plusieurs membres scratchpad, car aucune commande `scratchpad show` globale
n'existe dans l'exécuteur.

## STEP19G — Cohortes applicatives et Executor phasé

### Launch Cohort et launch owner

Une `Launch Cohort` regroupe les fenêtres snapshot d'une même application
restaurable. Sa clé runtime minimale est :

```text
DesktopEntry exacte
+ app_id fort, sinon class/StartupWMClass et instance XWayland pertinente
+ effective_restore_adapter
```

PID, `con_id` et `title_hint` sont exclus. Chaque cohorte possède un unique
`launch_owner`; les autres sources absentes deviennent
`await-cohort-window`. Le titre peut départager une bijection one-to-one mais
ne devient jamais une identité persistante.

Les DesktopEntry XDG conservent désormais `Categories`. La catégorie standard
`WebBrowser` force l'adapter effectif `browser`, y compris pour un ancien
snapshot portant `restore_adapter=generic-desktop`. Cette résolution reste en
mémoire et ne réécrit jamais Session Snapshot V1.

Les politiques bornées sont :

| Adapter effectif | Politique de lancement |
|---|---|
| `browser` | un seul launch initial si la cohorte est incomplète, puis observation et rematching global ; aucune seconde relance automatique |
| `terminal` | un launch par fenêtre encore manquante, suivi chaque fois d'une observation et d'un rematching global, sans dépasser le déficit source |
| `generic-desktop` | un seul launch initial si la cohorte est incomplète ; aucun retry aveugle sans politique démontrée |

Le cas Firefox réel, deux sources `firefox.desktop` avec `app_id=firefox`, est
donc une cohorte de cardinalité cible 2 et produit au plus un appel initial :

```text
uwsm app -- firefox.desktop
```

Après chaque lancement générique, `get_tree` est relu toutes les 100 ms et la
quiet period est de 750 ms. Firefox possède le délai spécifique STEP19O de
15 s et une quiet period de 1,5 s seulement après avoir atteint N fenêtres. Le
moteur appelle ensuite le matcher global existant sur toutes les sources et
toutes les fenêtres live. Un navigateur observé à 1/2 retourne :

```text
RESTORE_BROWSER_WINDOWS_INCOMPLETE
desktop_entry=firefox.desktop
adapter=browser
expected=2
observed=1
bootstrap_windows=1
```

Ce résultat n'est pas un succès et ne peut donc pas produire
`choice=restored`. Le checkpoint automatique demeure disponible.

### Pipeline Executor V2

L'ordre effectif STEP19G est :

```text
load et validate source
→ canonical target capability preflight
→ collect live et matching global initial
→ build launch cohorts
→ launch owners, stabilisation et rematching GLOBAL après chaque observation
→ collect live frais
→ deuxième build_restore_plan()
→ full preflight du plan final, qui ne doit plus contenir de launch
→ move-to-workspace
→ recollect live
→ compile target canonique contre live canonique
→ apply tree et vérifier la topologie canonique finale
→ floating, fullscreen, scratchpad
→ focus en dernier
```

STEP19K sépare explicitement deux gates dans cet ordre :

```text
PRE-LAUNCH PREFLIGHT
  target canonique, output/workspace/fullscreen/scratchpad, DesktopEntry,
  catégories, manual-required et actions inconnues : stricts
  ambiguïté exclusivement intra-cohorte incomplète : deferred-cohort-match

cohort launch → stabilisation → global rematch → fresh plan

FINAL FRESH-PLAN PREFLIGHT
  strict ; aucun nouveau différé
  seule une cohorte complète N/N, sans contradiction et déjà qualifiée
  intra-cohorte peut utiliser complete-cohort-stable-order
```

`complete-cohort-stable-order` autorise une bijection déterministe pour la
topologie mais conserve `confidence=ambiguous`. L'ordre snapshot, l'ordre live,
les hints de workspace/arbre et `title_hint` ne sont que des tiebreakers. Si la
cohorte navigateur reste à 1/2 après son unique launch et son délai browser, le
résultat final est `RESTORE_BROWSER_WINDOWS_INCOMPLETE`. Un excès dont la
bootstrap n'est pas prouvée reste `RESTORE_LAUNCH_AMBIGUOUS` et ne ferme rien.

La compilation ne peut donc pas précéder la stabilisation, le rematching, le
fresh plan, les moves et la recollecte. Le succès exige à la fois les réponses
Sway positives et une recompilation finale sans opération restante, avec
`canonical(target_tree) == canonical(final_live_tree)`. Les traces TEST_ONLY
STEP19M et le code local autotiling 1.9.4 démontrent que ses événements
`WINDOW/new/move` peuvent réécrire `splith/splitv` pendant la reconstruction.
L'exécuteur suspend donc temporairement, par `SIGSTOP`, uniquement le processus
exact `/usr/bin/autotiling` du même `SWAYSOCK` autour de
compile→apply→vérification canonique, puis restaure par `SIGCONT` seulement les
processus qu'il a lui-même suspendus, y compris en erreur. Chaque itération conserve le type d'opération, les
identités source/référence, le workspace, les hashes SHA-256 des fingerprints
physiques avant/après et le résultat de recompilation. Aucun arbre brut ni argv
libre n'entre dans cette trace runtime.

La reconstruction est elle-même incrémentale : chaque mutation est suivie
d'une recollecte et d'une recompilation, de sorte qu'une transformation Sway
qui collapse ou matérialise un wrapper invalide les opérations précalculées
suivantes. Pour un layout racine logique, l'exécuteur focalise l'ancre exacte
puis applique directement `layout <layout>` ; il ne remonte pas avec
`focus parent`, car cette remontée ciblerait le parent du workspace et peut
retourner `success` sans modifier la mosaïque. Le container physique racine
unique ainsi créé est un porteur du layout logique, pas une identité runtime.

### Frontière Firefox Session Restore

Labfy restaure les fenêtres, workspaces, mosaïques Sway et états
floating/fullscreen/scratchpad. Firefox Session Restore restaure son état
interne — onglets, historique de fenêtres et `sessionstore`. Labfy ne lit jamais
`sessionstore`, n'automatise pas le bouton Firefox et ne promet pas d'interpréter
les onglets. STEP19O lit exclusivement la préférence allowlistée
`browser.startup.page` du profil actif pour savoir si la restauration native est
active.

L'audit local Firefox 157.0 établit depuis `firefox.js`, `main.js` et
`SessionStartup.sys.mjs` que l'option « Ouvrir les fenêtres et onglets
précédents » est l'entier `browser.startup.page=3` ; le défaut local est `1`.
Le profil est résolu par concordance de `profiles.ini` et `installs.ini`, sans
fallback arbitraire.

Le Gestionnaire expose une configuration one-time explicite :

```text
Firefox
Rouvrir automatiquement les fenêtres précédentes
Nécessaire pour une restauration de session en un seul clic.
[Activer]
```

Le clic explicite publie atomiquement `user_pref("browser.startup.page", 3);`
dans `prefs.js`, uniquement si le profil actif est sûr et non verrouillé. Il
préserve les autres préférences. `apply` et `apply-last` ne modifient jamais ce
réglage. S'il vaut déjà `3`, le backend retourne simplement
`browser_session_auto_restore=enabled`.

STEP19M distingue les fenêtres source du snapshot, les fenêtres bootstrap et
les fenêtres historiques matchées. L'inventaire live pris immédiatement avant
`uwsm app -- firefox.desktop` est comparé au premier état stabilisé ; les
nouveaux `con_id` compatibles sont enregistrés uniquement dans Restore Attempt
V1. Ils ne deviennent jamais automatiquement `firefox#1` ou `firefox#2` et ne
sont jamais écrits dans le Session Snapshot.

Après l'unique `uwsm app -- firefox.desktop`, la stabilisation Firefox attend
jusqu'à 15 s. Une signature ayant atteint N doit rester inchangée 1,5 s ; une
signature sous N consomme le délai complet afin de ne pas conclure trop tôt à
1/N. À 1/N, Labfy termine en échec sans second launch. Une vue n'est
`browser-bootstrap-extra` que
si son `con_id` appartient au bootstrap set, que les N sources sont matchées
one-to-one aux N autres vues, que le bootstrap n'est utilisé par aucun match et
qu'aucune autre vue compatible ne reste ambiguë. Sinon le restore bloque et ne
ferme rien.

Si l'extra est prouvé, l'exécuteur refait immédiatement la preuve dans la même
tentative puis émet seulement `[con_id=<bootstrap>] kill` ; PID, `pkill`,
`killall` et la fenêtre focalisée sont exclus. Après disparition ciblée, il
recollecte, exige N/N, reconstruit un plan frais, puis seulement applique moves
et tree. Aucune confirmation supplémentaire n'est demandée.
Dans le cas direct 2/2, les deux nouveaux `con_id` peuvent appartenir au
bootstrap set mais sont tous deux utilisés par les matches source : aucun
cleanup n'existe.

Les anciennes commandes STEP19M `resume-last` et
`cleanup-browser-bootstrap` restent des primitives internes de diagnostic et
de compatibilité de tests ; aucune surface QML ne les expose.

### Limite non transactionnelle

Les commandes Sway restent non transactionnelles. STEP19C maximise la sûreté
par preflight intégral, revalidation avant chaque commande, postcondition après
chaque mutation, marks nettoyés et arrêt au premier écart. Il ne promet ni
rollback global, ni restauration d'un arbre arbitraire, ni reconstruction des
proportions, ni UI. `spatial-canvas-v1` demeure entièrement hors périmètre.

## STEP19I — Observabilité des tentatives de restauration

Chaque `apply` ou `apply-last` validé publie, sous le restore lock existant, un
rapport éphémère unique :

```text
${XDG_RUNTIME_DIR}/labfy-sway/last-restore-attempt.json
schema  = labfy.sway.restore-attempt
version = 1
directory = 0700
file      = 0600
```

Le document est runtime-only et disparaît avec la connexion. Il n'est jamais
copié dans `XDG_STATE_HOME`, `sessions/` ou `automatic/`. Sa publication
réutilise le primitive atomique STEP18 : temporaire exclusif `0600`, écriture
complète, `fsync`, relecture et validation du JSON, `rename`, puis `fsync` du
répertoire. Une interruption brutale peut légitimement laisser
`status=running`; aucun succès ou échec n'est alors inventé.

La première publication intervient après validation de la source et avant la
première observation susceptible de conduire à une mutation. Les transitions
de phases enregistrent uniquement les frontières effectivement atteintes :
validation source, collecte et matching initiaux, cohortes, preflight du target
canonique, capability gate, relance/stabilisation/rematching, plan frais,
workspace, tree, floating, fullscreen, scratchpad, focus et vérification
finale. L'observateur n'entre dans aucune décision du planner ou de
l'exécuteur ; absent, il est un no-op. Les tests A/B exigent les mêmes launches,
matches, opérations tree et statuts avec ou sans observateur.

Le rapport est une projection allowlistée. Il peut contenir `source_window`,
`snapshot_identity`, `desktop_entry`, `app_id`, workspace/output, type et
statut d'action, code d'erreur et compteurs. Il ne contient jamais titre,
URL, contenu de terminal, argv applicatif, environnement, cookie, token,
profil, document ni snapshot brut. `RESTORE_BLOCKED_UNSUPPORTED_ACTION`
conserve la liste exacte des findings du capability gate. Une cohorte
incomplète conserve seulement `desktop_entry`, adapter et compteurs
expected/observed/missing. Une erreur tree conserve phase, workspace lorsqu'il
est démontrable et capacité du target, sans recopier l'arbre.

Une ambiguïté `deferred-cohort-match` n'est jamais publiée comme action
`blocked` et n'entre pas dans `blocking[]`. Les nouveaux rapports la projettent
aussi dans l'allowlist optionnelle `events[]` avec
`phase=initial-global-match`, `event=deferred-cohort-match`, identités de
snapshot/cohorte et cardinalités bornées ; l'absence de ce champ reste valide
pour relire un rapport V1 antérieur. Les phases
`initial-global-match`, `cohort-launch`, `cohort-stabilization`,
`global-rematch` et `fresh-plan` rendent son traitement observable sans créer
de succès intermédiaire. Si l'ambiguïté subsiste au gate final hors de la
résolution bornée d'une cohorte complète, elle redevient un blocker terminal
`ambiguous-runtime-match` précis.

STEP19M étend V1 de façon backward-compatible avec les champs optionnels
`runtime` et `tree_iterations`. `runtime` conserve seulement identité de
cohorte, `desktop_entry`, adapter, compteurs, phase et `bootstrap_con_ids`.
`events[]` accepte aussi `browser-bootstrap-created`,
`browser-internal-recovery-required`, `browser-bootstrap-extra`,
`browser-bootstrap-cleanup-confirmed` et `browser-bootstrap-cleanup-complete`.
Ces projections restent sans titre, URL, contenu Firefox, PID ou arbre brut et
disparaissent naturellement avec `${XDG_RUNTIME_DIR}`.

La commande read-only :

```bash
session_snapshot.py restore-status
```

valide schema/version et retourne le rapport ; elle retourne
`{"available": false}` sans créer de répertoire lorsque le fichier est absent.
À la terminaison, le backend envoie aussi une seule ligne synthétique à
journald (`status`, code `reason`, `phase`) sans payload. Le Startup Chooser et
le Session Manager consomment la même projection sûre retournée avec le
rapport d'exécution : message contextualisé, puis bloc `Détails` explicitement
ouvert par l'utilisateur et limité à code, phase et reason.

## STEP19D — Gestionnaire graphique QuickShell

Le Control Center expose une page dédiée sous la page système `Session`. La
page système et ses commandes de verrouillage, veille, déconnexion UWSM,
redémarrage et extinction restent distinctes. La navigation du gestionnaire
est `Sessions → Détail → Aperçu` et chaque retour remonte d'un niveau.

Le QML reste une frontière d'interface. Il appelle exclusivement
`session_snapshot.py` avec les commandes publiques `list`, `show`, `save`,
`delete`, `plan` et `apply <name> --execute`. Le chemin déployé est résolu par
`$XDG_CONFIG_HOME/quickshell/labfy-sway/session/session_snapshot.py`, avec le
repli XDG standard `$HOME/.config/...`. Aucun chemin utilisateur ou chemin de
checkout n'est figé dans le QML.

Un unique `Process` asynchrone sérialise les opérations. Ses commandes sont
toujours des tableaux argv directs ; aucun shell, aucune interpolation de nom
de session et aucune commande Sway ne sont accessibles à l'UI. `stdout` JSON
et `stderr` diagnostic sont collectés séparément. Un résultat n'est accepté
que si le processus termine avec succès et si le JSON attendu est entier et
structurellement cohérent. Pendant `save`, `delete` ou `apply`, les autres
mutations restent désactivées.

`plan` est un aperçu strictement read-only. Au clic `Restaurer`, `apply
--execute` recharge le snapshot, observe un live frais, reconstruit le plan et
refait le preflight : le QML n'exécute jamais les actions du plan et ne peut
pas transformer un ancien aperçu en autorisation. Les limites sur l'état
interne des applications et les proportions de splits sont affichées dans
l'aperçu.

Dans le gestionnaire de sessions nommées, toutes les mutations restent la
conséquence immédiate d'une action utilisateur confirmée. STEP19G ajoute une
section visuellement et techniquement distincte `Dernière session automatique`
seulement lorsque `startup-status` indique un checkpoint disponible et non
acknowledged. Elle appelle `plan-last` et `apply-last --execute`; elle n'est
jamais insérée dans le modèle `list`, n'offre aucune suppression et ne change
pas les identités des sessions nommées.
Pour cette session automatique seulement, le gestionnaire écrit ensuite
`choice=restored` après un rapport executor `status=success`. Ce rapport n'est
émis qu'après la vérification canonique finale ; fenêtre manquante, extra non
prouvée, kill refusé ou postcondition échouée n'acquittent rien.

## STEP19E — Dernière session et choix explicite au démarrage

### Stockage séparé et enveloppe

La dernière session automatique n'est jamais un nom de session utilisateur et
n'apparaît donc jamais dans `session_snapshot.py list`. Elle utilise :

```text
${XDG_STATE_HOME:-$HOME/.local/state}/labfy-sway/automatic/
├── .automatic.lock  0600
└── last-session.json 0600
```

Le répertoire `automatic/` est `0700`, ouvert sans suivre de lien symbolique.
Le document est publié par le primitive atomique STEP18 : temporaire `0600`
sur le même filesystem, écriture complète, `fsync`, relecture bornée,
validation, `rename` atomique et `fsync` du répertoire. Le verrou sérialise les
lectures et remplacements. Un échec avant le rename conserve l'ancien
checkpoint.

`last-session.json` est une enveloppe dédiée et non une extension arbitraire
du schéma Session Snapshot V1 :

```json
{
  "schema": "labfy.sway.last-session",
  "version": 1,
  "source_session_key": "<sha256>",
  "reason": "logout",
  "captured_at": "2026-10-06T07:12:00.000Z",
  "snapshot": {}
}
```

`reason` vaut exclusivement `logout`, `reboot`, `poweroff` ou `test`. Le champ
`snapshot` est délégué à l'unique `validate_snapshot()` Session Snapshot V1.
Il ne reçoit ni `session_name`, ni `created_at`, ni `updated_at` : chaque
checkpoint automatique est une nouvelle session logique, pas la mise à jour
d'une sauvegarde nommée.

### Identité et acknowledgement de session

La clé de session est le SHA-256 d'un JSON canonique contenant :

```text
/proc/sys/kernel/random/boot_id
XDG_SESSION_ID
SWAYSOCK
```

Elle reste donc stable après un redémarrage de QuickShell, mais change avec
une nouvelle connexion Sway et avec un nouveau boot même si un identifiant de
session était réutilisé. Un checkpoint dont `source_session_key` égale la clé
courante n'est jamais proposé ; cela couvre un checkpoint de test et une
sortie qui échouerait après une capture réussie.

Après `Nouvelle session`, ou seulement après une restauration réussie, le
backend publie atomiquement :

```text
${XDG_RUNTIME_DIR}/labfy-sway/startup-choice.json 0600
```

Le répertoire est `0700`. Le marqueur `labfy.sway.startup-choice` V1 contient
la clé courante, `choice=new|restored` et `handled_at`. `startup-status`
supprime le prompt lors de tout redémarrage QuickShell dans cette même session.
Un marqueur portant une autre clé n'empêche pas une nouvelle connexion de
proposer le dernier checkpoint.

### Checkpoint avant les sorties du Control Center

Après la confirmation utilisateur, les trois flux sont strictement :

```text
checkpoint-last --reason logout   → succès → uwsm stop
checkpoint-last --reason reboot   → succès → systemctl reboot
checkpoint-last --reason poweroff → succès → systemctl poweroff
```

Le checkpoint collecte Sway avant la commande de sortie afin que
`get_outputs`, `get_workspaces` et `get_tree` soient encore disponibles. Si le
backend échoue, aucune commande de sortie n'est lancée. Le Control Center
affiche `Impossible de sauvegarder la session actuelle.` et propose `Annuler`
ou l'action explicite `Quitter/Redémarrer/Éteindre sans sauvegarder`. Il n'y a
ni retry infini ni sortie silencieuse. `Verrouiller` et `Veille` ne capturent
rien, puisque la session graphique continue.

La garantie V1 couvre uniquement les sorties initiées depuis
`QuickShell → Control Center → Session`. Un `uwsm stop`, `systemctl reboot` ou
`systemctl poweroff` lancé ailleurs ne garantit pas un nouveau checkpoint ;
aucun hook systemd de shutdown ni nouveau sous-système n'est introduit.

### Chooser de démarrage

`SessionStartupPrompt.qml` est un `PanelWindow` layer-shell unique sur l'écran
de la barre primaire. Après une temporisation UI bornée de 350 ms, il appelle
`startup-status` une fois, lorsque QuickShell et l'IPC Sway ont pu devenir
disponibles. Un échec de status est fail-open : il est journalisé, le popup
reste fermé et ni QuickShell ni Sway ne sont arrêtés.

Sans checkpoint, avec un checkpoint de la session courante ou avec un marqueur
runtime de cette session, `prompt=false`. Avec un checkpoint valide provenant
d'une session précédente, le popup affiche le nombre de fenêtres et espaces,
l'heure de capture et les boutons `Restaurer` et `Nouvelle session`. Il ne
contient aucun countdown et n'exécute aucun choix par défaut.

Après le status, `plan-last` charge et valide l'enveloppe, collecte un live et
réutilise exactement Restore Planner V1. Le popup n'en montre que les comptes
de réutilisation et lancement. Le plan reste read-only et ne devient jamais
une autorité d'exécution.

Le clic `Nouvelle session` écrit `choice=new`, ferme le popup et ne supprime
pas `last-session.json`. Il ne sauvegarde, ne restaure et ne ferme aucune
fenêtre. Le clic `Restaurer` est l'unique événement qui construit :

```bash
session_snapshot.py apply-last --execute
```

`apply-last` recharge l'enveloppe, extrait et valide le snapshot, collecte un
live frais, reconstruit un plan frais, exécute le preflight intégral puis
délègue à l'unique `session_executor.py`. Il réutilise le matcher du planner,
le compilateur d'arbre, le resolver DesktopEntry et l'executor existants. Le
plan affiché à l'ouverture n'est jamais exécuté. Une copie en mémoire reçoit
seulement l'identité technique `metadata.session_name=automatic-last-session`
requise par Restore Planner V1 ; ce champ n'est jamais republié dans
`last-session.json`.

Pendant apply, les deux boutons sont désactivés et le popup affiche
`Restauration en cours…`. Un succès est suivi de `choice=restored`, puis de
`Session restaurée` et d'une fermeture brève. Un refus ou échec n'écrit pas ce
choix et laisse `Nouvelle session` disponible, avec les codes stables tels que
`RESTORE_TREE_DRIFTED`, `RESTORE_LAUNCH_TIMEOUT`,
`RESTORE_LAUNCH_AMBIGUOUS` et `RESTORE_BLOCKED_UNSUPPORTED_ACTION` traduits en
message utilisateur.

Tout échec affiche une seule issue :

```text
Impossible de restaurer complètement la session.
[Détails]
[Nouvelle session]
```

Il n'existe plus de voie `Continuer sur le bureau`, `Reprendre la restauration`
ou cleanup navigateur manuel. Le rapport Restore Attempt conserve le diagnostic
technique borné. Après le clic `Restaurer`, le gate UX est
`USER_INTERACTIONS_AFTER_RESTORE_CLICK=0`.

Une enveloppe ou un snapshot corrompu ne peut atteindre ni planner ni
executor. Le popup affiche `La session précédente ne peut pas être restaurée.`
et seulement `Ouvrir une nouvelle session`, qui permet d'écrire le marqueur et
d'éviter toute boucle au redémarrage de QuickShell.

`limusic-app` conserve sa classification
`autostart-managed-application/managed_by=sway-autostart`. Le chooser n'a
aucune voie de lancement propre : le planner/executor existant reste seul
autoritaire et ne crée pas une seconde Limusic.
