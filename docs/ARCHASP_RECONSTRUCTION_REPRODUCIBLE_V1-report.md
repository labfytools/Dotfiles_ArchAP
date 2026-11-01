# ARCHASP_RECONSTRUCTION_REPRODUCIBLE_V1 — rapport final

**Verdict : PARTIAL.** Les procédures, les liens Stow, les syntaxes et les
services facultatifs ont été validés à blanc. Aucun démarrage Arch neuf,
installation root, reconstruction QuickShell ni restauration de session réelle
n'a été effectué ; ces résultats ne sont donc pas un PASS physique.

## 1. État initial et branches

- Dotfiles : `main` à `b39ceda4`, en avance d'un commit sur `origin/main` ;
  deux worktrees QuickShell préexistants préservés. Branche de travail
  `codex/archasp-reconstruction-v1`, worktree `/tmp/archasp-dotfiles-v1`.
- Système : `main` à `a15cc5e9` avec modifications préexistantes dans
  `docs/maintenance.md`, `docs/reinstall.md`,
  `rootfs/etc/limine-snapper-sync.conf`, `rootfs/etc/nftables.conf`.
  Branche de travail distincte de même nom, worktree `/tmp/archasp-system-v1`.
  La copie principale et ses changements préexistants sont intacts.
- Le rapport d'audit du 1er novembre concluait PARTIAL. Les contrôles
  `sway --validate` et `systemd-analyze --user verify` ont ensuite réussi
  hors sandbox ; leurs anciens blocages ne sont pas des défauts de config.

## 2. Corrections par lot, fichiers et commits

| Lot | Corrections et fichiers | Commit local |
| --- | --- | --- |
| 1 | Matrice et ordre de reconstruction dans `docs/archasp-session-contract.md`, lien depuis `docs/installation.md`; `arch-system/docs/reinstall.md` pointe vers le même contrat. Aucun snapshot Pacman transformé en manifeste. | Dotfiles `a00b1c6ffeb48dcc5d9148551d8b0ec2ebce5322` ; système `b9cd5a3a8216321fc8926f5953868cc6a8ddd736` |
| 2 | `bin/root/` déplacé vers `admin/root/` ; références mises à jour dans les guides. Chemins utilisateur Sway et unités systemd convertis en `$HOME` ou `%h` selon le contexte ; `docs/installation.md` documente les chemins greetd expérimentaux encore fixes. | `402046f774aac2f5165b0ac3426bc1a5e4d2b1fe` |
| 3 | `tools/build-quickshell-popup-fix` ajoute `--check` et le refus Qt hors 6.12.x ; `bin/.local/bin/labfy-quickshell` refuse un binaire absent. `docs/session-external-install.md` ordonne QuickShell, portails/Yazi et Firefox Session V2 sans données privées. | `a60eefcb73ffc8927e3af1ae3d9ab927be6a8582` |
| 4 | Quatre liens d'activation automatique retirés (3 Trainlog, timer Arch Sentinel) ; conditions d'exécutable ajoutées à Trainlog et Lardon3D mobile ; `docs/systemd.md` détaille déploiement, activation et rollback facultatifs ; `tests/reconstruction_smoke.sh` contrôle HOME neuf, 29 packages et syntaxes. | `a8044353389911acb697f3cd1dc3eee9315684ce` |

Les sources administrateur ont été **déplacées, pas supprimées**. Les quatre
liens d'activation cités ont été retirés du dépôt ; les unités restent suivies.
Aucun projet externe n'a été importé. La validation des liens imbriqués
par `find -L` a été renforcée dans le commit complémentaire
`11a98ff1` du test du lot 4.

## 3. Tests et codes retour

| Contrôle | Code | Résultat et limite |
| --- | ---: | --- |
| `tests/reconstruction_smoke.sh` | 0 | Dry-run et vrai Stow dans HOME jetable : 29 packages, aucun `~/root`, aucun lien cassé, destinations XDG, unités facultatives désactivées, Bash/Zsh, Sway et unités ciblées valides. |
| `git submodule update --init --recursive` dans le worktree | 0 | Quatre sous-modules à leurs commits épinglés ; aucun sous-module du HOME réel changé. |
| `sway --validate --config` sur le worktree | 0 | Syntaxe Sway ; ne prouve pas le login. |
| `systemd-analyze --user verify` des unités facultatives ciblées | 0 | Syntaxe et chemins interprétables ; ne démarre aucun service. |
| Vérification globale des unités suivies | 1 | Signale le masque Mako volontaire et l'exécutable Lardon absent. Ce dernier appartient à un projet facultatif. |
| `./tools/build-quickshell-popup-fix --check` | 0 | Qt 6.12.0 et outils disponibles localement ; aucun build effectué. |
| `--check` avec Qt 6.11.2 simulé | 1 attendu | Refus explicite avant réseau ou installation. |
| Wrapper avec version Qt simulée incompatible | 1 attendu | Refus avant exécution du binaire. |
| `bash tests/run.sh` dans `arch-system` | 0 | 55 scénarios backup, 40 deploy, 45 prepare-disk, 5 audit confinés. ShellCheck absent, donc non exécuté. |
| `git diff --check main..HEAD` dans les deux dépôts | 0 | Aucun défaut d'espaces ou de patch. |

Le premier essai de `reconstruction_smoke.sh` a échoué sur une assertion trop
stricte concernant le pliage de répertoires par Stow ; l'assertion a été
corrigée et le test relancé avec succès. Un fichier de version Qt simulé avait
été créé dans le worktree via un lien Stow du HOME jetable ; ce seul fichier a
été identifié puis retiré. Les worktrees finaux sont propres.

## 4. Sécurité et dépendances externes

Aucun service actif n'a été redémarré/rechargé, aucun paquet installé, aucun
fichier `/etc` ou donnée privée modifié. Aucun push. Les sources greetd de
migration expérimentale gardent des chemins `/home/fy59` et des empreintes
liées à ce compte ; elles ne font pas partie des 29 packages Stow et demandent
une adaptation/revalidation distincte sur autre HOME.

Restent externes : source et build SwayFX/SceneFX selon dépôt cible ; build
QuickShell v0.3.2 contre Qt exact ; backend termfilechooser épinglé ; XPI signé
Mozilla et native host Session V2 ; profils et IDs webapp créés sur cible ;
rollouts Trainlog, projets Lardon3D/Labfy Investigation/Arch Sentinel ; thème
GTK local divergent et données privées. Les copies indépendantes de ces données
n'ont pas été vérifiées. Les listes historiques Pacman/AUR restent des indices,
non une installation garantie.

## 5. Opérations root et intervention future

Sur la **cible neuve seulement**, l'opérateur doit choisir disque/boot, politique
Secure Boot et réseau selon `arch-system/docs/reinstall.md`, installer les
paquets vérifiés, configurer greetd/UWSM et services système, poser PAM
`labfy-lock` et le helper ASUS root, puis valider leurs permissions. La
reconstruction de QuickShell et du backend portail demande une source et des
dépendances disponibles ; leur installation n'a pas été effectuée ici. Les
services facultatifs ne sont activés qu'après restauration de leur projet.
Un essai de login, verrouillage, portails, Firefox et restauration Session V2
exige une machine ou session de test distincte.

## 6. Reconstruction finale et rollback

1. Suivre `arch-system/docs/reinstall.md` pour Arch minimal, boot, réseau et
   compte ; vérifier chaque jalon sans importer automatiquement les exports.
2. Installer les capacités dans l'ordre de
   `docs/archasp-session-contract.md`, y compris SwayFX, SceneFX, greetd,
   UWSM, portails, Qt et applications de base ; vérifier chaque ligne.
3. Déployer PAM et helper ASUS par root sur cible, puis cloner les dotfiles
   avec quatre sous-modules. Exécuter `tests/reconstruction_smoke.sh` et le
   dry-run Stow, puis déployer les 29 packages.
4. Suivre `docs/session-external-install.md` pour QuickShell, FileChooser et
   Firefox. Vérifier les versions Qt exactes et les routes de portail.
5. Restaurer séparément projets et données privées depuis copies contrôlées ;
   activer les services facultatifs un par un selon `docs/systemd.md`.
6. Sur cible de test, valider greetd → UWSM → SwayFX, QuickShell, Polkit,
   notifications, portails, verrou et Session V2. Aucun de ces essais de
   démarrage n'a été réalisé dans cette mission.

Retour arrière Git : les branches principales n'ont pas été changées. Dans les
worktrees dédiés, revenir au commit précédent **sans écraser les changements
préexistants** ; sur une cible neuve, retirer les liens via `stow --delete`
avec la même liste de 29 packages après inspection, puis redéployer le commit
retenu. Pour les fichiers root ou builds externes, garder et restaurer les
versions précédentes après vérification de compatibilité. Les liens Trainlog
et Arch Sentinel ne doivent être réactivés qu'après disponibilité du projet.

**Verdict final : PARTIAL** pour la reconstruction physique ; la
reconstruction déclarative et les validations isolées ci-dessus passent.
