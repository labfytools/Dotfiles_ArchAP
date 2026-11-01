# Contrat de reconstruction de la session ArchASP V1

Ce contrat complète [l'installation utilisateur](installation.md) et la
réinstallation système dans `arch-system/docs/reinstall.md`.
Les exports Pacman et AUR des deux dépôts sont des observations datées, jamais
une transaction d'installation. Valider la provenance et la version disponibles
sur la machine cible avant chaque installation. Les projets, profils Firefox,
secrets et données sont restaurés séparément.

## Ordre et matrice de capacités

`pacman -Si NOM` confirme un paquet des dépôts configurés ; `pacman -Q NOM`
confirme l'installation. Pour un paquet AUR, examiner le PKGBUILD, sa révision,
sa source et ses dépendances avant `makepkg` en utilisateur ordinaire. Une
commande d'installation ci-dessous est une étape future sur une cible neuve,
pas une action à exécuter sur ArchASP pendant cette mission.

| Phase | Capacité et rôle | Source / contrainte | Vérification ciblée |
| --- | --- | --- | --- |
| 1 | `git`, `stow`, `bash`, `python`, `zsh` : clone et déploiement | officiels ; sous-modules Git requis | `git --version; stow --version; bash --version; python --version; zsh --version` |
| 1 | `systemd`, `dbus`, `polkit` : session et autorisation | socle officiel ; un seul agent graphique, fourni par QuickShell | `systemctl --version; busctl --version; pacman -Q polkit` |
| 2 | `greetd`, `tuigreet`, `uwsm` : login | dépôts/AUR selon `pacman -Si` et PKGBUILD ; configuration root choisie | `command -v greetd tuigreet uwsm`; comparer `/etc/greetd/config.toml` au modèle choisi |
| 2 | `swayfx`, `scenefx`, `wayland`, `wlroots` : compositeur | SwayFX 0.6 local/foreign depuis source vérifiée ; SceneFX par paquet disponible ; ne pas substituer Sway standard | `sway --version; pacman -Q swayfx scenefx`; `sway --validate --config ~/.config/sway/config` en session de test |
| 2 | `xdg-desktop-portal`, `xdg-desktop-portal-wlr`, `xdg-desktop-portal-gtk` : interfaces Wayland | paquets officiels | `pacman -Q xdg-desktop-portal xdg-desktop-portal-wlr xdg-desktop-portal-gtk`; vérifier `portals.conf` |
| 2 | `kitty`, `yazi`, `jq` : terminal et FileChooser | officiels ; backend termfilechooser externe épinglé, phase 3 | `command -v kitty yazi jq`; voir `portal/README.md` |
| 2 | `firefox`, `neovim`, `tmux`, `starship`, `atuin`, `fzf`, `bat`, `eza` : applications de base | officiels ou source vérifiée selon disponibilité ; plugins Neovim et sous-modules hors paquets | `command -v firefox nvim tmux starship atuin fzf bat eza` |
| 2 | `gtklock`, `swayidle`, `playerctl`, PAM `labfy-lock` : verrouillage | paquets vérifiés ; fichier PAM installé par root avant premier verrouillage | `command -v gtklock swayidle playerctl`; `test -r /etc/pam.d/labfy-lock` |
| 2 | `tlp`, `batlimit-set` : limite ASUS | paquet TLP + helper root de `admin/root` | `command -v tlp`; `test -x /usr/local/sbin/batlimit-set` |
| 3 | Qt6 et QuickShell : UI, notifications, agent Polkit | Qt 6.12.x pour le correctif popup épinglé ; build privé Qt exact, jamais copié entre versions | `pkg-config --modversion Qt6Core`; `labfy-quickshell --version`; voir `tools/build-quickshell-popup-fix` |
| 3 | `xdg-desktop-portal-termfilechooser` : FileChooser Yazi | build utilisateur externe au commit épinglé du `portal/README.md` | tester les trois fichiers installés décrits dans ce guide |
| 3 | `gnome-keyring` : route Secret | paquet et service utilisateur ; aucune copie des clés | `pacman -Q gnome-keyring`; vérifier `portals.conf` |
| 3 | `ttf-jetbrains-mono-nerd`, thèmes Tela/Bibata : glyphes et apparence | paquets officiels/AUR vérifiés ; variante GTK privée facultative | `fc-match 'JetBrainsMono Nerd Font'`; `test -d /usr/share/icons/Tela-circle-purple-dark` |
| 4 | extension Session V2, native host, webapps Firefox | build/installation externes ; IDs et profil propres à la cible | voir `firefox-extension/session-v2/README.md` ; tester en profil vierge |
| 4 | Trainlog, Lardon3D, Labfy Investigation, Arch Sentinel | projets et rollouts facultatifs hors Git ; activation explicite après vérification | voir `docs/systemd.md` ; `systemctl --user cat NOM.service` |

Le routage attendu est `FileChooser=termfilechooser`, `ScreenCast=wlr`,
`Screenshot=wlr`, `Secret=gnome-keyring`, puis `default=gtk`. Les services
système de greetd, TLP, réseau, Polkit et impression éventuelle sont choisis
et activés par l'opérateur root sur la cible, selon `arch-system`. Ne pas
activer un deuxième agent Polkit, serveur de notifications ou gestionnaire de
session. Les fichiers PAM, limites ASUS, boot, réseau et services système
nécessitent root ; ce dépôt n'y écrit pas.

## Séquence vérifiable sur cible neuve

1. Installer Arch minimal et valider disque, boot, réseau et compte selon
   `arch-system/docs/reinstall.md`. Conserver une entrée de secours.
2. Installer les paquets officiels par capacité, puis SwayFX/SceneFX et les
   éléments AUR ou locaux après revue de source. Vérifier chaque ligne de la
   matrice. Préparer greetd/UWSM, PAM et helper ASUS avec root.
3. Cloner les dotfiles avec sous-modules, exécuter le dry-run Stow et déployer
   les 29 packages. Vérifier les liens et les unités sans démarrer la session.
4. Construire QuickShell contre le Qt présent, installer le backend portail,
   puis contrôler les routes et les unités. Ne démarrer aucun service externe
   facultatif avant sa procédure de déploiement.
5. Préparer Firefox Session V2 et les webapps dans un profil de test, sans
   réutiliser un profil personnel. Valider les exécutables et configurations.
6. Sur une **machine de test**, ouvrir greetd → UWSM → SwayFX et vérifier
   compositeur, barre, notifications, Polkit, portail, verrou et restauration.
   Les contrôles statiques sur ArchASP ne prouvent pas cette dernière étape.

Rollback : conserver les versions de paquets et les fichiers système candidats
avant déploiement root ; pour la couche utilisateur, retirer les liens Stow de
la cible de test, revenir au commit précédent des dépôts, puis redéployer.
Ne jamais remplacer des données, profils ou secrets par cette procédure.
