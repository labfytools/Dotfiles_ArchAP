<p align="center">
  <img src="docs/assets/banner.png" alt="ArchASP Dotfiles" width="100%">
</p>

<h1 align="center">ArchASP Dotfiles</h1>

<p align="center">
  Mon poste Arch Linux : SwayFX, une barre QuickShell maison et Catppuccin Mocha Lavender,<br>
  déployés avec GNU Stow.
</p>

<p align="center">
  <img alt="Arch Linux" src="https://img.shields.io/badge/Arch_Linux-rolling-b4befe?style=flat-square&logo=archlinux&logoColor=white&labelColor=1e1e2e">
  <img alt="SwayFX sur Wayland" src="https://img.shields.io/badge/Wayland-SwayFX-b4befe?style=flat-square&labelColor=1e1e2e">
  <img alt="Barre QuickShell" src="https://img.shields.io/badge/barre-QuickShell-b4befe?style=flat-square&labelColor=1e1e2e">
  <img alt="Thème Catppuccin Mocha" src="https://img.shields.io/badge/thème-Catppuccin_Mocha-b4befe?style=flat-square&labelColor=1e1e2e">
  <img alt="Déploiement GNU Stow" src="https://img.shields.io/badge/déploiement-GNU_Stow-b4befe?style=flat-square&labelColor=1e1e2e">
</p>

<p align="center">
  <a href="#aperçu">Aperçu</a> ·
  <a href="#ce-que-ça-fait">Ce que ça fait</a> ·
  <a href="#composants">Composants</a> ·
  <a href="#raccourcis">Raccourcis</a> ·
  <a href="#installation">Installation</a> ·
  <a href="#documentation">Documentation</a>
</p>

<p align="center">
  <img src="docs/assets/screenshots/quickshell-desktop.png" alt="Bureau SwayFX avec la barre QuickShell en haut et trois terminaux Kitty en mosaïque" width="100%">
</p>

## Aperçu

<table>
  <tr>
    <td width="50%"><img src="docs/assets/screenshots/quickshell-workspaces.png" alt="Vue d'ensemble des dix workspaces, avec les miniatures des fenêtres"></td>
    <td width="50%"><img src="docs/assets/screenshots/quickshell-applications.png" alt="Menu Applications avec recherche, catégories et favoris"></td>
  </tr>
  <tr>
    <td align="center"><sub><b>Vue d'ensemble</b> : miniatures, navigation au clavier, déplacement des fenêtres</sub></td>
    <td align="center"><sub><b>Applications</b> : recherche, catégories et favoris</sub></td>
  </tr>
  <tr>
    <td><img src="docs/assets/screenshots/quickshell-control-center.png" alt="Réglages rapides : réseau, volume, luminosité, profil d'énergie"></td>
    <td><img src="docs/assets/screenshots/quickshell-updates.png" alt="Update Center : état des paquets Arch et AUR, maintenance et annonces"></td>
  </tr>
  <tr>
    <td align="center"><sub><b>Réglages rapides</b> : réseau, son, luminosité, énergie, veille</sub></td>
    <td align="center"><sub><b>Update Center</b> : paquets Arch et AUR, maintenance, annonces</sub></td>
  </tr>
</table>

<sub>Captures du 27 décembre 2026, prises dans une session Sway isolée : le Wi-Fi, le
Bluetooth et le son y sont donc affichés comme indisponibles.</sub>

## Ce que ça fait

- **Une barre complète, écrite en QML.** Workspaces, fenêtres ouvertes, calendrier,
  notifications, presse-papiers, moniteur système, supports amovibles et impression.
- **Les mises à jour depuis la barre.** L'Update Center liste les paquets Arch et AUR,
  puis lance la mise à jour dans une fenêtre avec progression et petit terminal.
- **Un verrouillage maison.** `labfy-lock` utilise le protocole de verrouillage Wayland
  et PAM ; il se déclenche après cinq minutes et avant la mise en veille.
- **Un thème cohérent.** Un seul réglage d'apparence pilote le fond d'écran, la variante
  Catppuccin, la lumière nocturne et les applications synchronisées.
- **Une journée prête au login.** Sway ouvre les programmes de travail sur leurs
  workspaces et range un terminal et Claude dans le scratchpad.
- **Yazi comme sélecteur de fichiers**, branché sur le portail XDG.

## Composants

```mermaid
flowchart LR
    G[greetd + tuigreet] --> U[UWSM] --> S[SwayFX]
    S --> Q[QuickShell]
    Q --> B[Barre, menus, notifications]
    Q --> L[labfy-lock]
    S --> K[Kitty + Zsh]
```

| Rôle | Outils |
| --- | --- |
| Session | greetd, tuigreet, UWSM, SwayFX |
| Interface | QuickShell, Wofi en secours |
| Verrouillage et veille | labfy-lock, swayidle |
| Terminal | Kitty, Zsh, Starship, Atuin, Tmux |
| Fichiers et recherche | Yazi, FZF, Zoxide, Eza, Bat |
| Édition | Neovim |
| Presse-papiers | Cliphist |
| Apparence | Catppuccin Mocha, accent Lavender, icônes Tela Circle |

Le détail est dans [Desktop](docs/desktop.md) et [Shell](docs/shell.md).

## Raccourcis

`Mod` est la touche Super (Windows).

| Touches | Action |
| --- | --- |
| `Mod+Entrée` | Terminal |
| `Mod+M` | Menu Applications |
| `Mod+W` | Vue d'ensemble des workspaces |
| `Mod+Alt+V` | Historique du presse-papiers |
| `Mod+Alt+Entrée` | Terminal du scratchpad |
| `Mod+Alt+O` | Verrouiller |
| `Impr` | Capturer une zone (`Ctrl+Impr` pour l'annoter) |

La liste complète est dans [`sway/.config/sway/bind`](sway/.config/sway/bind).

## Installation

Après une réinstallation d'Arch, avec Git installé et un compte utilisateur :

```bash
git clone --recurse-submodules \
  https://github.com/labfytools/Dotfiles_ArchAP.git "$HOME/.dotfiles"
cd "$HOME/.dotfiles"

./install.sh --simuler    # montre ce qui serait fait
./install.sh --paquets    # installe les paquets, puis la configuration
```

Sans `--paquets`, le script ne pose que les liens Stow, les icônes et les curseurs.
Il se relance sans risque, et déplace les fichiers gênants dans
`~/.dotfiles-remplaces` au lieu de les effacer. À la fin, il affiche ce qui reste
à faire à la main.

Le dépôt remet la **configuration**, pas les données : clés SSH et GPG, mots de
passe, comptes et documents viennent d'une sauvegarde. Voir
[Reconstruction](docs/recovery.md).

> [!WARNING]
> Ces dotfiles décrivent **ma** machine : certains chemins, unités et services
> n'ont de sens que chez moi. Pour t'en inspirer, prends un package à la fois et
> lis-le avant de le déployer.

## Organisation

Chaque dossier est un package Stow qui reproduit son emplacement sous `$HOME`,
sauf ceux-ci :

| Dossier | Contenu |
| --- | --- |
| `docs/` | Documentation et captures |
| `.assets/` | Inventaires des paquets et des services de la machine |
| `reglages/` | Copies de darktable et OrcaSlicer, mises à jour par la commande `sauver-reglages` |
| `system/` | Fichiers destinés à `/etc`, à installer à la main |
| `greetd/`, `swaylock/` | Écran de connexion, et ancien verrouillage gardé pour mémoire |
| `tests/`, `tools/` | Tests ; `tools/check.sh --headless` ajoute ceux qui ouvrent un Sway invisible |

Le reste du système (installation, boot, stockage, réseau, services root) vit dans
[`arch-system`](https://git.labfytools.com/fy59/arch-system).

## Documentation

| Guide | Sujet |
| --- | --- |
| [Index](docs/README.md) | Toute la documentation |
| [Architecture](docs/architecture.md) | Ce qui appartient au dépôt, et ce qui n'y va pas |
| [Installation](docs/installation.md) | Clone neuf, sous-modules, Stow, vérifications |
| [Desktop](docs/desktop.md) | Session, Sway et composants Wayland |
| [QuickShell](quickshell/.config/quickshell/labfy-sway/README.md) | La barre et ses modules |
| [Sélecteur de fichiers](portal/README.md) | Portail XDG, Yazi et Kitty |
| [Shell](docs/shell.md) | Zsh, outils interactifs et scripts |
| [systemd](docs/systemd.md) | Unités utilisateur |
| [Paquets](docs/packages.md) | Inventaires Pacman et AUR |
| [Reconstruction](docs/recovery.md) | Repartir après la perte du disque |
| [Sécurité](docs/security.md) | Secrets exclus et règles de publication |

## Dépôts et versions

Le développement se fait sur [Forgejo](https://git.labfytools.com/fy59/Dotfiles_ArchAP) ;
[GitHub](https://github.com/labfytools/Dotfiles_ArchAP) en est le miroir public.
La branche `main` est la version courante. `0.1.0` est un instantané figé de la
première version documentée.

## Licence

Aucune licence n'est déclarée pour l'instant : aucun droit de réutilisation n'est
accordé implicitement. Les thèmes et plugins tiers gardent leur propre licence.
