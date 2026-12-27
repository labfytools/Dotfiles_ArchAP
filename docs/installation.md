# Installation

Ce guide déploie la couche utilisateur depuis un clone neuf. Il n'installe pas
Arch Linux, ne modifie pas `/etc` et ne restaure pas les données.
Pour une reconstruction complète, commencer par [Recovery](recovery.md).

## 1. Prérequis

- une installation ArchASP dont la couche système est prête ;
- un compte utilisateur et un `$HOME` sauvegardé avant tout remplacement ;
- Git, GNU Stow et Bash ;
- un accès au dépôt Forgejo ou au miroir GitHub ;
- les paquets examinés dans les inventaires de `.assets/`.

Vérifier les outils avant de continuer :

```bash
git --version
stow --version
bash --version
```

## 2. Cloner

Forgejo est l'upstream principal :

```bash
git clone --recurse-submodules \
  ssh://git@git.labfytools.com:2223/fy59/Dotfiles_ArchAP.git \
  "$HOME/.dotfiles"
cd "$HOME/.dotfiles"
```

Le miroir public peut servir de source de récupération :

```bash
git clone --recurse-submodules \
  https://github.com/labfytools/Dotfiles_ArchAP.git \
  "$HOME/.dotfiles"
cd "$HOME/.dotfiles"
```

Pour restaurer le snapshot stable plutôt que `main` :

```bash
git switch 0.1.0
```

## 3. Vérifier les sous-modules

```bash
git submodule update --init --recursive
git submodule status --recursive
```

Une ligne commençant par `-` indique un sous-module non initialisé ; une ligne
commençant par `+` indique un commit différent de celui épinglé.

## 4. Lancer l'installation

```bash
./install.sh --simuler    # montre les conflits et les packages, sans rien changer
./install.sh              # liens Stow, icônes, curseurs
./install.sh --paquets    # la même chose, après les paquets Pacman et AUR
```

Tout dossier à la racine est un package Stow, sauf ceux que `install.sh` exclut.
Un nouveau package est donc pris en compte sans autre changement.

Le script :

- installe avec `--paquets` les listes de `.assets/`, signale les paquets disparus
  et compile QuickShell, `labfy-slurp` et `labfy-wlthumbs` ;
- déplace dans `~/.dotfiles-remplaces/<date>/` chaque fichier qui gêne Stow ;
- crée comme vrais dossiers ceux qui mélangent réglages et données privées
  (`~/.config/mozilla`, `~/.config/easyeffects`...). Sans cela, Stow lierait le
  dossier entier et les programmes écriraient leurs données dans le dépôt ;
- pose les liens, puis les icônes et les curseurs ;
- remet les réglages de darktable et d'OrcaSlicer s'ils n'existent pas. Ce sont des
  copies : après un changement, lancer `sauver-reglages`, puis commiter. La base
  `library.db` de darktable, qui décrit les photos, n'est pas dans le dépôt.

Certains programmes remplacent leur fichier au lieu de l'écrire, ce qui casse le
lien (`mimeapps.list` par exemple). `stow --no` le montre comme un conflit : copier
alors la version récente dans le dépôt, puis relancer `./install.sh`.

## 5. Ce qui demande les droits root

- `system/pam.d/labfy-lock` dans `/etc/pam.d/labfy-lock`, **avant le premier
  verrouillage** : voir [la procédure PAM](../system/pam.d/README.md) ;
- `/usr/local/sbin/batlimit-set` : voir `bin/root/README.md` ;
- l'écran de connexion et le reste de `/etc` : dépôt `arch-system` ;
- le thème du menu Limine, facultatif : `system/limine/installer.sh`.

Le sélecteur de fichiers Yazi demande le backend décrit dans
[`portal/README.md`](../portal/README.md).

## 6. Recharger systemd user

Les liens d'activation versionnés dans le package `systemd` expriment les
unités utilisateur attendues. Recharger et vérifier avant tout démarrage :

```bash
systemctl --user daemon-reload
systemd-analyze --user verify \
  "$HOME"/.config/systemd/user/*.service \
  "$HOME"/.config/systemd/user/*.timer
systemctl --user --failed
systemctl --user is-enabled quickshell-labfy-sway.service labfy-quickshell-updates.timer
systemctl --user is-active quickshell-labfy-sway.service labfy-quickshell-updates.timer
```

Si les liens `*.wants/` ne sont pas déjà en place sur la machine cible,
activer les unités avec `systemctl --user enable quickshell-labfy-sway.service
labfy-quickshell-updates.timer`. Dans une session SwayFX déjà ouverte, les
démarrer avec `systemctl --user start quickshell-labfy-sway.service
labfy-quickshell-updates.timer`. Le démarrage suivant est assuré par
`wayland-session@sway.desktop.target` et `timers.target`.

Certaines unités dépendent de projets externes. Ne les démarrer que lorsque
leurs chemins et configurations locales existent ; voir [`systemd.md`](systemd.md).

## 7. Valider

```bash
git status --short
git submodule status --recursive
find "$HOME/.config" -xtype l -print
systemctl --user --failed
sway --validate --config "$HOME/.config/sway/config"
```

La dernière commande nécessite Sway installé. Un lien cassé ou une unité en
échec doit être diagnostiqué avant de considérer la restauration terminée.
