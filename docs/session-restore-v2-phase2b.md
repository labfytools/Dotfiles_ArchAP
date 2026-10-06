# QUICKSHELL_SWAY_SESSION_RESTORE_V2_PHASE2B_FIREFOX_WINDOW_IDENTITY_BRIDGE_V1

Recherche et prototypes exclusivement. Aucun Firefox utilisateur, native host
production, changement QuickShell, logout/login réel, changement `.dotfiles` ou
push. Les phases précédentes restent figées.

## Conclusion proposée à la revue

```text
WINDOW_VALUE_CLOSE_RESTORE=PASS
WINDOW_VALUE_FULL_RESTART_RESTORE=PASS
DUPLICATE_TITLE_UUID_IDENTITY=PASS
TITLE_PREFACE_SWAY_CORRELATION=PASS
EXACT_FIREFOX_ANCHORS_SWAP=PASS
GO_FIREFOX_EXACT_IDENTITY_BRIDGE
GO_ANCHORS_SWAP
GO_FIREFOX_EXACT_IDENTITY
MULTI_OUTPUT_PHYSICAL=UNVALIDATED
PRODUCTION_IMPLEMENTATION=NOT_STARTED
```

GO sur Firefox 157.0-1 local, fenêtres normales TEST_ONLY, session native restaurée
et même ID d'extension. Le pont fournit une identité exacte de **fenêtre logique**,
pas une connaissance du contenu Netflix/ChatGPT. Labfy capture l'UUID présente
à chaque position initiale puis remet cette même UUID à cette position. Firefox
reste seul responsable du contenu. La recette réelle Netflix/ChatGPT n'a pas été
effectuée et n'est pas revendiquée.

Le NO-GO Phase 2 est levé par une capacité nouvelle coopérative, pas par une
réinterprétation des anciennes preuves. Sans ce provider, le NO-GO exact reste
applicable. Aucun fallback implicite vers titre, PID ou ordre.

## 1. Commit Phase 2 et isolation

```text
168bedb486231a6be40dc6173165f9883e49cf83
research(session-v2): validate anchors swap engine
```

Seuls les 24 fichiers Phase 2 ont été inclus après revalidation des 78 contrôles
et des gates acquis. Pas de push. Les hooks ont été désactivés pour cette seule
commande documentaire/expérimentale. Aucun commit Phase 2B.

Worktree : `/home/fy59/Documents/Development/labfy-session-restore-v2`, branche
`refactor/session-restore-v2`. Dépôt actif : HEAD
`d41131037fc9aa468350134451cb137e37bfb3e4`, SHA-256 de `git diff --binary HEAD`
inchangé : `fa6046538b3bf452009993cb79de9c123d54095336240e8942c127885716e2f3`.

## 2. APIs Firefox auditées

Audit des schémas et implémentations réellement installés, dans les deux
`omni.ja` de Firefox 157.0-1. Révision source déclarée :
`8eb25af4acf031ab1e06abf1a912275083c820ed`. Empreintes dans
`research/session-v2-phase2b/api-audit.json`.

| API | Permission locale | Usage effectivement testé |
|---|---|---|
| sessions.setWindowValue | sessions | UUID v4 affectée à la fenêtre |
| sessions.getWindowValue | sessions | Lecture de cette seule clé Labfy |
| sessions.removeWindowValue | sessions | Injection contrôlée de valeur absente |
| windows.getAll | Aucune permission supplémentaire | populate=false ; extraction de id seulement |
| windows.update | Aucune permission supplémentaire | titlePreface temporaire puis chaîne vide |
| windows.onCreated | Aucune permission supplémentaire | Attribution aux nouvelles fenêtres |
| windows.onRemoved | Aucune permission supplémentaire | Événement de cycle de vie, ID uniquement |
| runtime.connectNative | nativeMessaging | Canal persistant du pilote expérimental |
| runtime.sendNativeMessage | nativeMessaging | Host one-shot de corrélation |

La documentation officielle décrit la visibilité des valeurs par la seule
extension propriétaire et la conservation close/restore, avec changement possible
de windowId : [setWindowValue](https://developer.mozilla.org/en-US/docs/Mozilla/Add-ons/WebExtensions/API/sessions/setWindowValue),
[getWindowValue](https://developer.mozilla.org/en-US/docs/Mozilla/Add-ons/WebExtensions/API/sessions/getWindowValue),
[removeWindowValue](https://developer.mozilla.org/en-US/docs/Mozilla/Add-ons/WebExtensions/API/sessions/removeWindowValue).
Les vingt redémarrages ci-dessous apportent la preuve runtime supplémentaire.

Les références d'énumération et de cycle de vie sont
[getAll](https://developer.mozilla.org/en-US/docs/Mozilla/Add-ons/WebExtensions/API/windows/getAll),
[onCreated](https://developer.mozilla.org/en-US/docs/Mozilla/Add-ons/WebExtensions/API/windows/onCreated)
et [onRemoved](https://developer.mozilla.org/en-US/docs/Mozilla/Add-ons/WebExtensions/API/windows/onRemoved).
La présence et les permissions ne sont pas inférées de versions historiques :
elles sont aussi extraites des schémas locaux.

## 3. Permissions

Manifest V2 expérimental, background persistant, ID fixe :
`labfy-window-identity-test@labfy.invalid`.

```json
{"permissions": ["sessions", "nativeMessaging"]}
```

Pas de permission `tabs`, host permission, content script, history, cookies,
storage ou management. L'extension ne demande pas de données d'onglets.
`sessions` est une permission large de l'API Firefox ; notre code ne consomme
que les valeurs Labfy et, dans le pilote close/restore, `sessions.restore()` dont
il ignore complètement le retour. Aucun `getRecentlyClosed()`.

## 4. Profil et installation TEST_ONLY

Un nouveau profil explicite et HOME/XDG privés sont créés sous un laboratoire
`/tmp/labfy-session-v2-TEST_ONLY-*`, avec bus de session utilisateur inaccessible.
Toutes les surfaces sont dans un SwayFX headless privé. Firefox est lancé avec
`--no-remote --profile <profil privé> --name TEST_ONLY_FIREFOX`.

Le Firefox système est copié dans ce laboratoire. Ses binaires et `omni.ja`
restent identiques aux originaux ; aucune bibliothèque modifiée, aucun patch de
vérification de signature. Le paquet Arch expose déjà
`MOZ_UNSIGNED_APP_SCOPE=true`. Le XPI de test est placé dans le `browser/extensions`
de cette **copie privée** et activé par les prefs de scope du **profil privé**.
Cela permet une extension réellement présente après restart, sans réinstallation
Marionette à chaque cycle et sans compte de signature externe.

Ce mode d'installation n'est pas une recommandation de distribution production.
La Phase 3 devra traiter signature/installation et consentement normalement.
Le vrai `/usr/lib/firefox` et le vrai HOME Mozilla ne sont pas modifiés.

A est une page HTML locale du worktree ; B est la page HTML synthétique empaquetée
dans le XPI. A est créée seule, son UUID est capturée, puis B est créée par une
opération de test à destination locale fixe. L'oracle A/B vient donc de la
création contrôlée et des UUID, pas d'un classement ultérieur des titres.
Les pages modifient elles-mêmes leurs titres ; aucun script ne lit leur contenu.

## 5–7. Valeurs, close/restore et arrêt complet

Clé : `labfy.session.window_uuid`. Valeur : `crypto.randomUUID()` v4.
Une valeur déjà présente est conservée ; une fenêtre nouvelle reçoit une valeur
neuve. La persistance appartient à Firefox, pas au host ni à QuickShell.

Close/restore : Window A passe de windowId 1 à 31 dans la série retenue ;
`getWindowValue(31, KEY)` retrouve exactement UUID_A. B reste présente. PASS.

Quit/relaunch : fermeture globale propre par Marionette, attente de sortie code 0,
attente de disparition des surfaces, puis **un seul lancement sans URL**.
`browser.startup.page=3` est défini uniquement dans le profil TEST_ONLY.
L'extension démarre normalement et retrouve les UUID existantes. Aucun fichier
sessionstore n'est ouvert par nos scripts ; Firefox utilise naturellement ses
propres mécanismes internes via les APIs autorisées.

## 8. Vingt cycles retenus

Chaque ligne conserve les UUID complètes dans `results.json`, mais aucune URL ni
chaîne de titre. L'ordre des colonnes IDs ci-dessous est B,A, l'ordre runtime
observé, et non l'ordre cible A,B.

| Cycle | Anciens windowIds | Nouveaux windowIds | UUID retrouvées | Cardinalité | Collisions | Manquantes |
|---:|---|---|---|---:|---:|---:|
| 1 | 23,31 | 1,7 | B,A | 2 | 0 | 0 |
| 2 | 1,7 | 1,7 | B,A | 2 | 0 | 0 |
| 3 | 1,7 | 1,7 | B,A | 2 | 0 | 0 |
| 4 | 1,7 | 1,7 | B,A | 2 | 0 | 0 |
| 5 | 1,7 | 1,7 | B,A | 2 | 0 | 0 |
| 6 | 1,7 | 1,7 | B,A | 2 | 0 | 0 |
| 7 | 1,7 | 1,7 | B,A | 2 | 0 | 0 |
| 8 | 1,7 | 1,7 | B,A | 2 | 0 | 0 |
| 9 | 1,7 | 1,7 | B,A | 2 | 0 | 0 |
| 10 | 1,7 | 1,7 | B,A | 2 | 0 | 0 |
| 11 | 1,7 | 1,7 | B,A | 2 | 0 | 0 |
| 12 | 1,7 | 1,7 | B,A | 2 | 0 | 0 |
| 13 | 1,7 | 1,7 | B,A | 2 | 0 | 0 |
| 14 | 1,7 | 1,7 | B,A | 2 | 0 | 0 |
| 15 | 1,7 | 1,7 | B,A | 2 | 0 | 0 |
| 16 | 1,7 | 1,7 | B,A | 2 | 0 | 0 |
| 17 | 1,7 | 1,7 | B,A | 2 | 0 | 0 |
| 18 | 1,7 | 1,7 | B,A | 2 | 0 | 0 |
| 19 | 1,7 | 1,7 | B,A | 2 | 0 | 0 |
| 20 | 1,7 | 1,7 | B,A | 2 | 0 | 0 |

Firefox peut réutiliser les mêmes **nombres** windowId au démarrage suivant.
Ce n'est pas une identité persistante : le premier cycle et le close/restore
démontrent leurs changements, et le pont n'en dépend pas. Les con_id de chaque
cycle sont des observations runtime, jamais des champs du snapshot proposé.

## 9–10. Titres dupliqués et collisions d'UUID

Deux puis trois fenêtres réellement de même PID et de titres égaux sont mappées
vers des con_id distincts ; leurs UUID restent distinctes. Les preuves booléennes
et mappings sont dans `title-cases.json`, sans texte de titre.

Un test séparé échantillonne les titres pendant le mapping, constate leur
changement, puis jette les chaînes ; le mapping reste exact. Aucun hash de titre.

Une collision d'UUID est injectée par `setWindowValue` sur deux fenêtres réelles.
La demande de mapping échoue avant le premier préfixe :
`EXACT_WINDOW_IDENTITY_COLLISION`. Aucun choix arbitraire, aucune fermeture.

## 11–13. titlePreface, corrélation et fallback

Pour chaque fenêtre, l'extension génère un nouveau token aléatoire runtime,
indépendant de l'UUID, applique `[LABFY:<token>] ` avec `windows.update`, demande
la corrélation, puis remet `titlePreface` à `""` dans un `finally`.

Le host exige un préfixe exact, l'app-id de test exact, et **une seule** surface.
Il lit Sway GET_TREE et ne retourne que UUID, con_id, résultat. Le suffixe du
titre n'est ni extrait pour du matching, ni persisté, ni transmis.

Le nettoyage est testé après succès, exception, timeout, host absent et reload du
background avec un préfixe encore présent. Au démarrage, le background efface les
préfixes de ses fenêtres avant de reprendre le protocole.

La documentation de [windows.update](https://developer.mozilla.org/en-US/docs/Mozilla/Add-ons/WebExtensions/API/windows/update)
prévoit `titlePreface`, avec réserve pour certaines fenêtres sans titre. Nos
preuves portent sur les fenêtres normales synthétiques titrées. Une corrélation
absente doit expirer proprement ; pas d'extension silencieuse du support.

`FOCUS_SWAY_CORRELATION=NOT_TESTED_NOT_NEEDED` : le chemin prioritaire passe,
donc aucun fallback focus ni focus churn ajouté.

Un background tué ne peut pas exécuter son finally. Le reload suivant nettoie
effectivement le préfixe dans le test ; une extension définitivement désactivée
au milieu d'un mapping ne bénéficie pas d'une garantie de nettoyage autonome
en temps borné dans ce prototype. Cela doit être traité comme provider interrompu,
jamais comme identité permanente ou succès de restore.

## 14–16. Hosts, protocole et sécurité

Deux hosts **expérimentaux** distincts :

- `labfy_test_identity` : corrélation one-shot, aucun canal de commandes de test ;
- `labfy_test_control` : pilote du laboratoire, fermeture/restauration/injection
  de faute, à exclure entièrement de la production.

Les manifests sont dans le HOME privé de l'enfant, mode 0600, sous un répertoire
privé ; les lanceurs sont 0700. `allowed_extensions` contient seulement l'ID fixe,
sans wildcard. Les chemins IPC sont fixés dans les lanceurs créés par le harness,
jamais reçus dans les messages.

```json
{"op":"map-window","uuid":"<UUID-v4>","runtime_token":"<32-hex>"}
```

```json
{"result":"OK","uuid":"<UUID-v4>","con_id":123}
```

Trois clés exactes en entrée, UUID v4 canonique et token validés, opérations
inconnues et clés supplémentaires refusées, clés JSON dupliquées refusées.
Messages natifs limités à 4096 octets ; header uint32 natif conforme au protocole
Firefox, pas à un format persistant. Lecture encadrée, délais de message/IPC,
réponse tree plafonnée à 4 MiB, retry de corrélation borné à deux secondes.
L'IPC possède aussi un délai global de lecture ; pas de boucle sans fin.

22 tests de sécurité passent : schéma, UUID, token, op, troncature, longueur,
JSON/UTF-8 invalide, socket non TEST_ONLY, doublons JSON, unicité de surface et
vérification du type IPC GET_TREE sur serveur contrôlé. Aucun shell, argv ou
environnement reçu par le host de corrélation. Ses arguments de démarrage viennent
du lanceur privé, pas du protocole de l'extension.

Sources : [Native messaging](https://developer.mozilla.org/en-US/docs/Mozilla/Add-ons/WebExtensions/Native_messaging),
[Native manifests](https://developer.mozilla.org/en-US/docs/Mozilla/Add-ons/WebExtensions/Native_manifests),
[connectNative](https://developer.mozilla.org/en-US/docs/Mozilla/Add-ons/WebExtensions/API/runtime/connectNative),
[sendNativeMessage](https://developer.mozilla.org/en-US/docs/Mozilla/Add-ons/WebExtensions/API/runtime/sendNativeMessage).

Modèle de confiance : extension et host installés volontairement, socket du bon
compositeur, applications non malveillantes. Un titre/app-id Wayland reste
déclaratif ; ce protocole n'est pas une frontière contre un processus local
compromis capable d'observer les tokens puis d'usurper des surfaces. Les ambiguïtés
visibles sont refusées ; aucune résistance cryptographique à ce scénario n'est
revendiquée.

## 17–18. Mapping et identité dans le snapshot

```text
slot exact → UUID persistante de fenêtre → windowId Firefox actuel
          → token éphémère → con_id Sway actuel → swap ciblé
```

Le mapping est bijectif, vérifié avant/après placement. Proposition de delta au
format, sans modification du schéma Phase 2 figé :

```json
{
  "slot_id": "firefox-a",
  "application_id": "firefox",
  "identity_requirement": "exact",
  "identity_evidence": {
    "type": "firefox-session-window-uuid",
    "id": "d61041d6-dc2c-4811-b014-4e17ce303884"
  }
}
```

Ce UUID provient du laboratoire, pas d'un profil utilisateur. Aucun windowId,
con_id, PID, préfixe, titre ou URL dans le snapshot proposé. L'application doit
être associée au bon profil/provider ; le prototype valide un seul profil.

## 19–21. Refus exacts

| Situation | Résultat |
|---|---|
| UUID attendue absente ou remplacée par une valeur nouvelle | EXACT_WINDOW_IDENTITY_MISSING |
| Deux fenêtres annoncent la même UUID | EXACT_WINDOW_IDENTITY_COLLISION |
| Nouvelle fenêtre après capture | UUID neuve puis UNEXPECTED_EXTRA_WINDOW |
| Host absent | FIREFOX_IDENTITY_PROVIDER_UNAVAILABLE |
| Extension effectivement absente | FIREFOX_IDENTITY_PROVIDER_UNAVAILABLE après délai |

L'ensemble des UUID observées doit être comparé à l'ensemble attendu. Une fenêtre
sans valeur peut recevoir une UUID neuve au démarrage ; cela ne reconstitue jamais
l'ancienne identité exacte manquante. Le preflight doit alors refuser.

L'absence d'extension est testée réellement en retirant le XPI de la copie privée
avant un dernier lancement. Aucun événement provider n'arrive dans le délai de
deux secondes du test. Cette désinstallation finale n'est pas suivie d'une preuve
de persistance : Firefox est libre de nettoyer les données de l'extension retirée.

Les politiques `best-effort` restent distinctes et hors implémentation ici.
Elles ne sont utilisées dans aucun test exact.

## 22–23. Redémarrages et restauration automatique

`runtime.reload()` conserve les UUID et rétablit le canal du pilote. Un reload
avec marqueur visible prouve le cleanup de démarrage. Le native host one-shot
est recréé pour les requêtes ; son absence puis son retour ne changent aucune
UUID. Aucun daemon ne détient l'identité persistante.

QuickShell n'est jamais lancé dans le laboratoire. Les cycles complets n'ont
besoin ni de réinstaller l'extension ni de cliquer sur « restaurer Firefox » :
launch once → restauration native → lecture UUID → corrélation par le pont.
Le harness joue seulement le rôle du futur moteur et demande les mappings.

## 24–26. Anchors-swap et ordre inversé

Le moteur Phase 2 est réutilisé **sans modifier ses fichiers figés**.
L'app-id Firefox est explicitement TEST_ONLY, ce qui respecte ses protections.
Le test emploie aussi un vrai Kitty TEST_ONLY.

```text
V[UUID_A, H[Kitty, UUID_B]]
```

Fermer/restaurer A pendant que B reste ouverte inverse l'ordre runtime. Un arrêt
complet supplémentaire conserve ensuite l'ordre de restauration **B,A**. Le tree
Sway d'entrée est vérifié B,A ; si nécessaire le harness le force sur ces seules
surfaces, et ce préconditionnement est distinct du moteur de placement.

Titres identiques, même PID, même app-id : les swaps sont volontairement consommés
B, Kitty, A. Après nettoyage et nouvelle corrélation indépendante :

- UUID_A est dans la feuille supérieure ;
- UUID_B est dans la feuille inférieure droite ;
- Kitty est dans la feuille inférieure gauche ;
- arbre normalisé exact, aucun anchor restant.

La preuve `exact_firefox_anchors_swap` conserve les UUID et positions runtime,
ainsi que les pré/postconditions des trois swaps. Le moteur ne consulte jamais
l'ordre pour choisir la signification d'un slot.

## 27. Privacy

L'extension ne lit ni URL, titre d'onglet, historique, cookies, contenu, ni fichier
de profil. `getAll(populate=false)` est immédiatement réduit aux IDs. Le host
reçoit seulement UUID et token ; il compare le préfixe du titre Sway en mémoire,
sans conserver le titre original. Cette consultation de préfixe est le mécanisme
explicitement testé, pas un matching sur titre sémantique.

Les preuves contiennent UUID, IDs runtime, états, booléens, durées et raisons.
Pas de chaînes de titres ni de données de navigation. Les pages synthétiques
contiennent naturellement leur propre HTML/texte, jamais exporté dans le protocole.
Les logs du laboratoire ne sont pas une proposition de logs production.
Les valeurs persistantes sont uniquement écrites via l'API native Firefox.

## 28. Performances

Mesures indicatives, un passage, en millisecondes ; 0 signifie inférieur à la
résolution observée, pas coût nul. Host Python one-shot lancé par Firefox.

| Fenêtres | Lecture UUID | Application préfixes | Corrélation | Nettoyage | Total indicatif |
|---:|---:|---:|---:|---:|---:|
| 2, probe complémentaire | 0 | 0 | 92 | 1 | 93 |
| 3, même probe | 1 | 1 | 122 | 3 | 127 |
| 5, série principale | 2 | 2 | 215 | 4 | 223 |

Relance Firefox automatique jusqu'au provider prêt : environ 1389 ms dans le
probe complémentaire. Le coût du pont est sensiblement inférieur sur cette
machine, sans extrapolation à tous profils ni benchmark statistique. Les attentes
artificielles du test « titres changeants » sont exclues des temps de phases.

## 29–30. Verdict et recommandation Phase 3

**GO_FIREFOX_EXACT_IDENTITY_BRIDGE**. Tous les gates demandés sont étayés :
persistance full restart, distinction des UUID, titres dupliqués/changeants,
ordre inversé, mapping bijectif, cleanup des chemins testés, privacy, host strict
et placement anchors-swap exact.

Après revue, architecture recommandée : petite WebExtension + petit native
identity bridge + slots exacts V2. Aucun transfert du host de pilotage de test.
L'extension devra être opt-in, installée/signée normalement, conserver un ID
stable, et la restauration native du bon profil devra être consentie.

À spécifier avant production : protocole versionné et handshake du provider,
attente de stabilisation Firefox sans réassignation prématurée, concurrence avec
ouverture/fermeture de fenêtres, isolation multi-profils, timeout et nettoyage
après disparition définitive du background, conflits éventuels avec une autre
extension utilisant titlePreface. Ne pas copier les délais heuristiques de ce
prototype comme contrat produit. Une UUID effacée/perdue doit rester un refus
explicite, pas un prétexte à réutiliser ordre ou titre.

Ce GO ne valide ni session corrompue, ni suppression du profil/de l'extension,
ni crash Firefox brutal, ni navigation privée, ni toutes les fenêtres sans titre,
ni résistance à un client Wayland malveillant. Les upgrades Firefox devront
rejouer les tests. La recette réelle logout/login et multi-output physique reste
future. **Aucune implémentation production n'est autorisée par ce rapport.**

## 31. Validation, fichiers et portée des comptes

Fichiers expérimentaux dans `prototype/firefox-window-identity/` : manifest,
background, host read-only, host de pilotage, pages, harness, tests sécurité,
probe titres, audit des APIs et validateur. Preuves sous
`docs/research/session-v2-phase2b/`.

- Série principale : vingt full restarts, plus un full restart inversé dédié.
- Dix-sept assertions/scénarios complémentaires dans `runtime_checks` ; ces
  assertions ne sont pas dix-sept cycles complets supplémentaires.
- Extension réellement absente : un scénario distinct.
- Probe titres : deux cas, deux et trois fenêtres, avec une relance préparatoire.
- Sécurité : vingt-deux contrôles du parseur et du host, pas vingt-deux restores.
- `evidence_checks` : intégrité, syntaxe, permissions, audit privacy statique,
  lecture des preuves, copies binaires, absence de processus et manifeste.

Les essais exploratoires ne s'ajoutent pas à ces totaux. Une erreur du harness
de désinstallation a été corrigée : le XPI désactivé doit sortir du dossier
scanné, sinon Firefox le supprime. La série finale complète passe après correction.
L'extraction source emploie Info-ZIP, les ZIP optimisés Mozilla n'étant pas lus
directement par `zipfile` Python local. Ce n'est pas un défaut du pont.

`validation.json` sépare ces catégories et contient les SHA-256 ; `phase2b.patch`
capture les nouveaux fichiers sans toucher l'index réel. Les répertoires privés
du laboratoire sont conservés pour diagnostic, sans processus actif. Aucun
profil utilisateur ni contenu utilisateur n'y a été copié.

## 32–33. État Git final

```text
?? docs/research/session-v2-phase2b/
?? docs/session-restore-v2-phase2b.md
?? prototype/firefox-window-identity/
```

`git diff --check` vide ; les fichiers non suivis sont également contrôlés par le
validateur. Aucun changement suivi après le commit Phase 2. Aucune modification
de production, aucun push, aucune revue indépendante revendiquée.

QUICKSHELL_SWAY_SESSION_RESTORE_V2_PHASE2B_FIREFOX_WINDOW_IDENTITY_BRIDGE_V1=READY_FOR_REVIEW
