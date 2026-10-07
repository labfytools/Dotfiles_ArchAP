# Phase 3B — déploiement réel, avant recette logout/login

État : `IN_PROGRESS`, attente de préparation du bureau et de confirmation
explicite juste avant logout. Aucun logout ni restore utilisateur exécuté.
La réussite one-click réelle n'est pas encore démontrée.

## Extension utilisateur vérifiée, sans réinstallation

Firefox local `/usr/lib/firefox/firefox`, version 157.0. Le profil actif est
`/home/fy59/.config/mozilla/firefox/v9ybzf14.default-release`, confirmé par le
verrou POSIX `.parentlock` détenu par Firefox (pas par la simple présence du fichier).

```text
FIREFOX_EXTENSION_ID=session-v2@labfy.org
FIREFOX_EXTENSION_VERSION=1.0.0
FIREFOX_EXTENSION_ENABLED=true
FIREFOX_EXTENSION_INSTALL_TYPE=app-profile (persistante)
FIREFOX_EXTENSION_SIGNATURE_STATUS=SIGNEDSTATE_SIGNED (2)
FIREFOX_SIGNED_EXTENSION_INSTALLED=PASS
```

La constante SIGNEDSTATE_SIGNED=2 est vérifiée dans le `AddonManager.sys.mjs`
du Firefox installé. `extensions.json` déclare active=true, userDisabled=false,
appDisabled=false, location=app-profile ; le package contient les signatures
Mozilla RSA/COSE. Le manifeste est sémantiquement identique au candidat Phase 3A,
et `background.js` est identique octet pour octet.

SHA-256 du XPI installé, jamais modifié/recompressé :
`81e91d222a41efc46fae7337201a338da28193c40b807b18ed8d29904c09508f`.
Permissions exactes sessions/nativeMessaging, aucune origine ni content script,
collecte déclarée none. Aucune désactivation/réactivation, mise à jour ou
réinstallation. Pas de lecture de navigation, sessionstore, historique ou cookie.

Le réglage enregistré est déjà `browser.startup.page=3` : aucun changement de
préférence effectué, donc aucun consentement d'activation supplémentaire requis.

## Baseline et préservation

Source Phase 3A initialement propre et vérifiée au HEAD
`d8d40015c2e27a72718bbf2b5e47f1250b3af6ca`.
Production volontairement dirty, HEAD inchangé
`d41131037fc9aa468350134451cb137e37bfb3e4`.

Le [manifeste predeploy](research/session-v2-phase3b/predeploy/manifest.json)
couvre 29 chemins modifiés/non suivis préexistants, le status, les diffs Git de
travail/index et leurs hachages. Trois fichiers existants sont sauvegardés avec
leur chemin et SHA-256 avant toute modification. Le
[delta propre Phase 3B](research/session-v2-phase3b/targeted-integration.diff)
compare précisément ces backups aux fichiers actuels, indépendamment du diff V1.

Fichiers existants modifiés uniquement :

- `Bar.qml` : instanciation du chooser V2 ;
- `controlcenter/ControlCenter.qml` : manager V2, checkpoint via le service V2 unique,
  statut saved et texte d'erreur ;
- `controlcenter/SessionExitGate.qml` : statut de succès paramétrable, valeur
  historique par défaut conservée, valeur saved choisie par le raccordement V2.

Les 26 autres chemins préexistants sont inchangés, suppressions préexistantes
de wallpapers comprises. L'index Git production est inchangé. Aucun commit
production, aucune suppression V1, aucun merge/cherry-pick/stash/reset/restore.

## Déploiement backend et host

Copie exclusive de 23 composants initiaux production (modules, schéma, helper,
deux points d'entrée). Le helper GTK3 est recompilé en C17 avec les mêmes options
et son hash correspond au binaire Phase 3A. Aucun prototype/profil TEST_ONLY
n'est déployé. Les [hachages de déploiement initial](research/session-v2-phase3b/backend-deployment.json)
précèdent les deltas explicites Phase 3B ci-dessous.

Native host de corrélation ajouté exclusivement dans :
`/home/fy59/.config/mozilla/native-messaging-hosts/org.labfy.session_v2_identity.json`.
Le chemin historique `~/.mozilla` est un lien vers `~/.config/mozilla`. La recherche
locale `NativeManifests.sys.mjs` utilise XREUserNativeManifests ; le handshake réel
valide la résolution sur cette installation. Manifest 0600, ID exact allowlisté,
wrapper production, aucune commande Sway mutatrice.

Self-test sur les fenêtres Firefox réelles : handshake PASS, UUID → con_id PASS,
préfixes temporaires retirés PASS. Aucun titre original exporté. Les preuves
sont dans [firefox-and-runtime-audit.json](research/session-v2-phase3b/firefox-and-runtime-audit.json).

## Deltas backend Phase 3B

- Limusic : `limusic.desktop`, app_id `limusic-app`, `managed-autostart`,
  `managed_by=sway-autostart`. Autostart réel et DesktopEntry concordent.
  Aucun argv de lancement Labfy ; zéro lancement même si la fenêtre manque.
- Schéma version 1 : valeur de propriétaire sway-autostart admise, sans changer
  le sens des snapshots existants. Capture et validation du catalogue alignées.
- `startup-status` fournit le résumé non sensible et réclame sous lock.
- `acknowledge-startup --execute --choice new|restored` persiste la décision.
  Restored exige session claimée et transaction exacte avec toutes les
  postconditions du rapport final ; new ne touche aucune fenêtre.
- `restore-status` sans tentative retourne idle/NO_RESTORE_ATTEMPT au lieu d'une
  erreur IO générique.

## Une seule autorité QuickShell

Nouveaux fichiers : `SessionStartupPromptV2.qml`, `controlcenter/SessionManagerV2.qml`,
`sessionui/SessionV2Service.qml`, `sessionui/Protocol.js`, `sessionui/qmldir`.
Le singleton possède un seul Process pour toutes les commandes V2 des barres,
du chooser, du manager et du power menu. Les anciens composants et backends V1
restent sur disque mais ne sont plus instanciés par ces surfaces runtime.

Chooser PanelWindow layer-shell, garde d'armement 750 ms, aucun focus sur
Restore, touches Enter/Space/Escape sans activation. Un clic lance exactement
apply-last --execute. Pas de preview mutateur, bootstrap, resume ou second clic.
Fermeture après succès vérifié puis acknowledgement durable. Échec : uniquement
Détails (Restore Attempt V2) et Nouvelle session, sans relance automatique.

Le menu power reste indépendant. Logout : confirmation → checkpoint V2 saved
→ uwsm stop. Reboot/poweroff : même validation préalable. Échec : Annuler ou
action explicite sans sauvegarder. Aucune commande swaymsg exit.

Le diagnostic IPC `sessionV2 status` est en lecture seule : aucun endpoint ne
permet d'appuyer sur Restore. Il rapporte le backend V2, son activité et le
nombre de chooser affichés.

La session courante a été acquittée avant raccordement. Le service
`quickshell-labfy-sway.service` a été redémarré via systemd uniquement. Journald :
Configuration Loaded. Un unique processus qs du service, zéro chooser courant,
backend idle. Le hot reload ultérieur du diagnostic conserve zéro chooser.

## Validation avant recette

- 27 tests unitaires Python passent sur les modules déployés.
- 1 restore Limusic TEST_ONLY passe sur le vrai moteur, zéro lancement et
  capture du propriétaire sway-autostart.
- 5 scénarios QML avec CLI simulée passent : succès, échec, faux succès
  incomplet, nouvelle session, session déjà claimée.
- 1 scénario QML supplémentaire utilise réellement le backend déployé et un
  checkpoint TEST_ONLY : chooser visible, un apply-last, focus final vérifié,
  acknowledgement et fermeture automatique. Ce n'est pas une recette utilisateur.
- 3 tests métier QtTest du SessionExitGate réel passent (5 lignes PASS avec
  initTestCase/cleanupTestCase), y compris saved, refus des anciens/faux statuts,
  annulation et sortie explicitement demandée sans checkpoint.
- qmllint syntaxique : aucun échec ; compileall Python : PASS ; diff --check : PASS.
- Le [rapport Qt 6](research/session-v2-phase3b/qmllint-qt6.json) conserve les
  avertissements de métadonnées Quickshell (PanelWindow, margins, edges/gravity,
  BluetoothAdapter, QProcess::ExitStatus) et l'import historique inutilisé.
  Aucun diagnostic de type error. Ce n'est pas une revendication de zéro warning
  Qt 6 ; les nouveaux composants concernés chargent et fonctionnent réellement.

La capture réelle à blanc, sans publication de checkpoint, confirme actuellement
une sortie physique et les capacités supportées. Le nombre de fenêtres peut
changer pendant la préparation utilisateur ; seule la dernière capture avant
logout sera le checkpoint de recette. Le [readiness](research/session-v2-phase3b/readiness.json)
conserve le dernier résumé sans titres/URL.

## Point de reprise autorisé

Les gates techniques pre-recipe sont PASS. La suite exige maintenant :

1. L'utilisateur prépare lui-même la disposition qu'il veut restaurer.
2. Vérification des capacités et capture finale, sans titres/URL.
3. Confirmation explicite juste avant le logout réel.
4. Utilisation exclusive du bouton logout QuickShell V2, jamais d'autre commande
   logout lancée en parallèle.
5. Nouveau login, un chooser, un clic Restaurer ; aucune aide supplémentaire.
6. Observation du rapport final puis validation visuelle utilisateur.

La V2 restaure la fenêtre Kitty, pas son processus Codex/shell. Fullscreen,
scratchpad, ratios exacts et multi-output physique restent hors contrat validé.
En cas d'échec réel : ne pas relancer ni réparer le bureau ; collecter le rapport
et les diagnostics filtrés, puis diagnostiquer sans déplacer les fenêtres.

Les worktrees sont désormais volontairement dirty à cause des deltas Phase 3B
autorisés. Ne pas interpréter ces propres changements documentés comme une
divergence initiale : la vérification initiale propre a déjà été faite. Avant
reprise, contrôler les hashes du predeploy et le delta connu, sans réinitialiser.

Rollback si desktop inutilisable : uniquement ces trois fichiers ciblés après
contrôle d'absence de nouveaux edits utilisateur, à partir de predeploy/files,
puis restart du service. Conserver V1 et les données V2 ; aucun rollback effectué.

```text
USER_INTERACTIONS_AFTER_RESTORE_CLICK=NOT_MEASURED
RESTORE_BACKEND_STATUS=NOT_RUN_ON_USER_SESSION
USER_VISUAL_VALIDATION=NOT_RUN
REAL_RECIPE=NOT_RUN
QUICKSHELL_SWAY_SESSION_RESTORE_V2_PHASE3B_DEPLOYMENT_AND_REAL_RECIPE_V1=IN_PROGRESS
```
