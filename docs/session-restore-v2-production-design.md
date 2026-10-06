# Session Restore V2 — contrat backend production, Phase 3A

## Statut et périmètre

Backend candidat implémenté et exercé sur des compositeurs SwayFX TEST_ONLY.
Aucun déploiement, aucun câblage QML, aucun remplacement V1. Ce document définit
le contrat du backend ; le compte rendu et les preuves sont dans
[session-restore-v2-phase3a.md](session-restore-v2-phase3a.md).

Décisions héritées : `GO_ANCHORS_SWAP`, `GO_FIREFOX_EXACT_IDENTITY_BRIDGE`.
`append_layout` reste écarté conformément à la Phase 1. Les prototypes restent
des sources de preuves, jamais des dépendances métier de la production.

## Frontières et modules

La production est dans `quickshell/.config/quickshell/labfy-sway/session_v2/`.
Les deux points d'entrée indépendants sont `session-v2.py` et
`session-v2-native-host.py`. Aucun fichier QML ni module V1 n'est importé.

| Responsabilité | Modules |
| --- | --- |
| Identités, arbre, contrat | `model.py`, `schema.py`, `schema-v1.json`, `errors.py` |
| Collecte et stockage | `snapshot.py`, `storage.py`, `checkpoint.py` |
| Politiques d'application / affectation | `applications.py`, `slots.py` |
| Plan pur et ressources temporaires | `layout.py`, `anchors.py`, `anchor_helper.c` |
| Transaction et récupération externe | `executor.py`, `guard.py` |
| IPC, diagnostic et CLI | `ipc.py`, `observability.py`, `cli.py` |
| Identité Firefox | `firefox_identity.py`, `native_host.py` |

Prérequis : Linux avec pidfd, Python 3.10+, Sway compatible avec les primitives
validées, GTK3 Wayland pour le helper, Firefox 157 pour la recette retenue.
Le helper est compilé en C17 avec `-Wall -Wextra -Werror`. Aucun nouvel API C public
n'est introduit. Les tests importent la production réelle ; seuls leurs fixtures
de compositeur et de fenêtres viennent des laboratoires conservés.

## Schéma persistant

`schema = labfy.sway.session-v2`, `version = 1`.
Tous les champs sont obligatoires et toutes les clés supplémentaires sont
refusées. `schema.py` est l'autorité normative, notamment pour les références,
les chemins d'arbre, les cardinalités et les capacités ; le JSON Schema associé
décrit la structure interopérable, sans remplacer ces contrôles sémantiques.

| Objet | Champs |
| --- | --- |
| Session | `schema`, `version`, `metadata`, `outputs`, `applications`, `window_slots`, `workspaces`, `focus` |
| Metadata | `created_ns`, `sway_session`, `reason` |
| Output | `name` |
| Application | `application_id`, `desktop_entry`, `strategy`, `expected_windows`, `managed_by`, `identity_provider` |
| Window Slot | `slot_id`, `application_id`, `workspace`, `tree_path`, `state`, `identity_requirement`, `identity_evidence` |
| Workspace | `workspace`, `output`, `root` |
| Split | `layout`, `children` |
| Feuille | `slot_id` |
| State | `floating`, `geometry`, `fullscreen`, `scratchpad` |

Une Application possède la politique de lancement ; un Slot ne possède jamais
d'exécutable ou d'arguments. Les dataclasses `WorkspaceTree`, `SplitNode` et
`WindowSlotRef` sont indépendantes de Sway. Ordre, arité et imbrication sont
conservés, sans binarisation. Les wrappers mono-enfant split sont normalisés ;
les conteneurs tabbed/stacked mono-enfant sont refusés à la capture.

L'identité de session Sway est une empreinte du socket et de son instance,
pas un PID. Aucun PID/con_id n'est persistant. Les références exactes Firefox
sont exclusivement :

```json
{
  "identity_requirement": "exact",
  "identity_evidence": {
    "type": "firefox-session-window-uuid",
    "id": "afbb9c6d-f1fe-44c4-a873-c41052e774b6"
  }
}
```

`application-singleton` est autorisé pour une application prouvée à une fenêtre.
Les fenêtres de terminal multiples sont interchangeables, pas sémantiquement
identifiées. `best-effort` est explicite et reste visible dans le rapport ; la
Phase 3A n'utilise pas de titres comme hints et affecte par slot_id/con_id triés.

Bornes locales : 256 applications/slots/workspaces/outputs, profondeur et arité
32, JSON 1 MiB, champs d'identifiant ASCII bornés. Les espaces/output aux noms
hors alphabet admis sont refusés plutôt que transformés en commandes. Un
workspace déclaré doit contenir au moins un slot ; les workspaces vides ne sont
pas restaurés. Les ratios exacts ne sont pas persistés dans cette version.

## Capture et checkpoint

La capture lit GET_TREE/GET_OUTPUTS, classe chaque application par le catalogue
de confiance et obtient les UUID Firefox du provider. Elle recontrôle ensuite
identifiants runtime et topologie/focus/géométrie : une capture instable échoue,
elle ne publie pas un mélange de deux états. Une application inconnue est
`APPLICATION_UNSUPPORTED`. Firefox sans provider exact échoue explicitement.

Le stockage est séparé :

```text
${XDG_STATE_HOME:-$HOME/.local/state}/labfy-sway/session-v2/
  automatic/last.json
  sessions/<name>.json
```

Répertoires créés 0700, fichiers 0600 ; liens symboliques refusés, UID et modes
contrôlés, noms sans traversal. Temporaire exclusif dans le même répertoire,
écriture/fsync, relecture/validation, rename atomique, fsync du répertoire.
Un checkpoint invalide laisse l'ancien intact. Les locks sont non bloquants.
Les parents existants ne sont jamais chmodés implicitement.

`checkpoint-last --reason logout|reboot|poweroff --execute` ne fait que publier
le checkpoint. Aucun logout, reboot, UWSM ou action système n'est exécuté par
le backend. Le futur câblage doit attendre ce succès avant l'action système.

## Matrice applicative et lancement

| Stratégie | Lancement | Affectation / échec |
| --- | --- | --- |
| `managed-autostart` | zéro | attente bornée de la cardinalité déclarée |
| `single-window` | au plus un, si absente | singleton, expected_windows doit valoir 1 |
| `terminal` | déficit constaté | slots interchangeables par défaut ; pas de restauration du programme interne |
| `multi-instance` | déficit, uniquement catalogue approuvé | politique explicitement encodée dans le catalogue |
| `browser-self-restore` | un seul si aucune fenêtre présente | Firefox restaure ses fenêtres ; provider exact pour les slots exacts |
| `unknown` | aucun | refus d'automatiser |

Le catalogue livré contient Firefox et Kitty. Ajouter Limusic ou une autre
application exige une entrée de confiance et une recette dédiée ; une session
contenant une application non cataloguée ne sera pas partiellement acceptée.
Les champs desktop_entry ne sont pas interprétés comme un Exec arbitraire.
Tous les argv viennent du code de confiance, jamais du snapshot. Aucun shell.

`N-1` après attente : `APPLICATION_WINDOWS_INCOMPLETE`. `N+1` :
`UNEXPECTED_EXTRA_WINDOW`. Une fenêtre supplémentaire n'est jamais supprimée.
Une instance Firefox déjà présente n'autorise pas un deuxième lancement aveugle.
Les applications lancées survivent à une erreur de restore.

## Plan et moteur anchors-swap

Le compilateur pur produit des opérations typées `workspace`, `create`, `focus`,
`layout` avec transaction, slot, parent/ordre et layout. Aucun fragment de
commande libre ne vient du snapshot. Le runner construit les commandes admises.

Les fenêtres admises sont temporairement placées dans un workspace de staging
propre à la transaction. Le moteur construit une structure neuve d'anchors,
puis remplit cette structure par swaps ciblés. Il ne répare pas un arbre
applicatif existant par des boucles move/split. Un workspace cible contenant une
fenêtre non admise est refusé avant mutation.

Ownership : app_id exact `labfy-v2-anchor-<transaction>-<slot>` + PID du helper
créé par la transaction + pidfd vivant. Le préfixe seul n'autorise rien.
Chaque mutation/kill recolle le tree et revalide la propriété. Un anchor d'une
autre transaction est préservé, même avec le bon préfixe.

Chaque swap vérifie transaction active, anchor possédé, fenêtre cible présente,
PID/app_id cohérents, cible dans le staging, anchor dans le bon workspace. La
postcondition compare les deux positions avant/après. Aucun `swap focused`.
Les anchors déplacés dans le staging sont les seules fenêtres supprimées.
La vérification finale compare la forme canonique exacte, pas seulement N.

## Pipeline et modèle d'échec

1. Valider schéma, outputs, politiques et provider déclaré.
2. Créer transaction et rapport ; prendre le lock runtime.
3. Démarrer helper anchors et guard externe ; vérifier puis suspendre autotiling.
4. Mettre les fenêtres admises en staging et construire la structure neuve.
5. Lancer par Application et attendre la cardinalité, au plus 30 s par défaut (60 s maximum).
6. Résoudre les identités, affecter les slots, revalider les cibles.
7. Swaps ciblés ; suppression des seuls anchors possédés.
8. Vérifier l'arbre ; appliquer floating supporté ; vérifier output/état/identité.
9. Focus ciblé en dernier, après arbre et état.
10. Demander la reprise au guard, puis revérifier arbre, identités et focus.
11. Publier succès durable runtime ; seulement ensuite terminer le guard.

La présence effective du provider est établie après lancement Firefox par une
requête fraîche ; `available()` ne peut être exigé avant que Firefox démarre.
Aucun fallback exact → ordre/titre/V1. Codes notamment :
`EXACT_WINDOW_IDENTITY_MISSING`, `EXACT_WINDOW_IDENTITY_COLLISION`,
`FIREFOX_IDENTITY_PROVIDER_UNAVAILABLE`, `UNEXPECTED_EXTRA_WINDOW`.

**La transaction n'est pas ACID.** Après un crash post-swap, les applications
peuvent rester dans le nouveau layout ou le staging. Le contrat est : aucune
suppression de fenêtre applicative, récupération des helpers, nettoyage des
ressources possédées et diagnostic. Pas de promesse de retour au layout initial.

## Guard, ownership et SIGKILL

Processus watchdog externe détaché, sans service installé. Il hérite des pidfd
engine/anchor/autotiling, du writer privé du helper et du lock de transaction.
Le canal privé utilise SOCK_SEQPACKET et un ACK de suspension. Le processus
tué n'est jamais l'unique détenteur de la responsabilité de reprise.

Autotiling : UID, exécutable Python, chemin de script installé et SWAYSOCK exacts
sont revalidés avant signal via pidfd. Maximum huit helpers. État initial T/t :
ni suspendu par Labfy ni repris par Labfy. Un helper lancé avec un wrapper ou un
interpréteur différent n'est pas implicitement reconnu ; la recette Phase 3B
doit confirmer le mode de lancement réel, faute de quoi ne pas déployer.

SIGKILL/EOF worker : reprise des helpers dus, cleanup des anchors exacts,
rapport `interrupted`. Deadline externe 120 s : arrêt du seul worker possédé
puis récupération. L'ACK `resume` laisse le guard vivant jusqu'au succès final,
ce qui couvre aussi la mort entre reprise et publication du résultat.
Une identité de helper invalide bloque son signal, mais n'empêche pas de tenter
les autres reprises ; l'échec global est explicite.

La perte simultanée guard/compositeur, un SIGKILL du guard lui-même ou une panne
machine restent hors garantie. Après disparition du helper GTK ses surfaces
disparaissent ; on ne recherche jamais des orphelins par préfixe pour les tuer.
Les PIDFD détenus et l'app_id transactionnel permettent un cleanup tant que le
guard est vivant ; ensuite les restes ambigus sont diagnostiqués, pas supprimés.

## Identité Firefox, confidentialité et sécurité

Interface `IdentityProvider.available/capture/resolve/verify`. Le moteur ignore
les détails WebExtension. L'extension coopérative stocke une UUID v4 par fenêtre
dans `sessions.setWindowValue`. Firefox demeure seul responsable de la
restauration interne ; Labfy n'ouvre ni sessionstore, ni historique, ni onglets.

Pendant une demande fraîche du backend : fenêtre Firefox → UUID → préfixe
runtime aléatoire → GET_TREE du host → con_id → retrait immédiat du préfixe.
Le titre sémantique n'est ni exporté ni persisté. Aucune corrélation par focus.
L'extension ne lit pas les URL/titres d'onglet et utilise `populate:false`.

Le host candidat est différent du host de laboratoire. Une seule opération
entrante : `map-window`, clés exactes `op/uuid/runtime_token`, message ≤4096
octets, UUID/token stricts, clés JSON dupliquées refusées, aucun argv reçu,
aucun shell. GET_TREE uniquement pour corrélation, résultat unique obligatoire.
Manifest allowlist exact `session-v2@labfy.org`, aucun wildcard.

Un canal local privé transmet seulement des observations runtime dans
`$XDG_RUNTIME_DIR/labfy-sway/session-v2/firefox/<sway-session>/`. La requête a un
bail borné ; en idle le host ne déclenche aucun préfixe. Les observations doivent
être postérieures à la demande, avoir moins de 3 s, et provenir d'un publisher
UID/starttime/pidfd vivant. Elles contiennent des PID/con_id **runtime seulement**,
jamais dans le snapshot. Un provider unique/profil est admis ; plusieurs profils
sont explicitement unsupported. Les fichiers périmés sont collectés par le host.

Timeout provider 6 s ; corrélation 2 s ; framing natif 5 s ; IPC Sway 3 s et
4 MiB maximum. L'extension retire le préfixe dans finally, après erreur et
timeout ; son démarrage nettoie les préfixes résiduels. Une mort simultanée de
Firefox/extension ne peut évidemment pas exécuter finally : récupération au
prochain démarrage, pas d'identité permanente fondée sur le préfixe.

Limite de confiance : le même UID peut déjà contrôler Sway et les fichiers de
session. Le provider n'est pas un mécanisme d'authentification contre du code
malveillant exécuté sous le même UID. La signature Firefox authentifiera le
package ; elle ne remplace pas les validations runtime.

## Capacités

| Capacité | Phase 3A |
| --- | --- |
| splith/splitv n-aires, profondeur ≥3 | validé runtime |
| tabbed/stacked et imbrication | validé runtime ; mono-enfant à la capture refusé |
| multi-workspace | validé runtime |
| multi-output | règles unitaires ; `MULTI_OUTPUT_PHYSICAL=UNVALIDATED` |
| floating | hors arbre tiling, géométrie absolue contrôlée ; refus si les contraintes client empêchent l'égalité |
| fullscreen/scratchpad | `capability=unsupported` |
| focus | ciblé après arbre/état, contrôlé après reprise helper |
| ratios exacts | non restaurés |
| contenu terminal / programme Codex | non restauré |
| Firefox exact | UUID persistante, provider requis ; un profil normal |
| Limusic/autres apps | entrée de catalogue et recette encore requises |

## CLI et observabilité

Lecture : `list`, `show <name>`, `plan <name>`, `restore-status`,
`analyze-v1-migration <path>`. Exécution explicite : `capture --stdout --execute`,
`save <name> --execute`, `delete <name> --execute`, `apply <name> --execute`,
`checkpoint-last --reason logout --execute`, `apply-last --execute`.
La capture demande aussi --execute car la corrélation Firefox modifie brièvement
titlePreface. Les commandes peuvent créer leurs répertoires privés de support.

`startup-status` compare checkpoint et session Sway. `--execute` réclame le
marqueur une fois sous lock ; le redémarrage de QuickShell dans la même session
ne réclame pas de nouveau chooser. Aucun chooser n'est implémenté en Phase 3A.

`$XDG_RUNTIME_DIR/labfy-sway/session-v2-restore-attempt.json`, 0600, publication
atomique : schema/version/transaction_id, phase/status/reason, compteurs
applications/slots/anchors/helpers, providers, UUID/con_id résolus, niveau
d'identité, arbre/focus vérifiés et timings. Schéma fermé ; pas de titre, URL,
argv, environnement, document, cookie ou texte d'exception externe.

## Coexistence, migration et Phase 3B

Aucun fallback V2→V1. Stockage et schéma distincts ; V1 inchangée.
`analyze-v1-migration` ne convertit rien : `migratable`, `needs exact identity`
ou `unsupported`. Même `migratable` n'autorise aucune écriture automatique.

Le plan de déploiement est soumis à revue séparée : signature AMO unlisted,
opt-in explicite pour installation et restauration native Firefox, catalogue
applicatif réel (dont Limusic), vérification des chemins exécutables/helpers,
déploiement atomique des candidats, puis branchement QuickShell/checkpoint/UWSM
et recette logout/login autorisée. Aucun de ces actes n'a été effectué ici.
Voir [installation Firefox](../firefox-extension/session-v2/README.md).
