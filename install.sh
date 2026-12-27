#!/usr/bin/env bash
# Remet la configuration en place après une réinstallation d'Arch.
#
#   ./install.sh --simuler   montre ce qui serait fait, ne touche à rien
#   ./install.sh             crée les liens, les icônes et les curseurs
#   ./install.sh --paquets   installe d'abord les paquets (demande sudo)
#
# Relançable sans risque : ce qui est déjà lié est laissé tranquille, et un
# fichier qui gêne est déplacé dans ~/.dotfiles-remplaces, jamais effacé.
set -euo pipefail

repo=$(cd "$(dirname "$(readlink -f "$0")")" && pwd)
cd "$repo"
simuler=false paquets=false
for option in "$@"; do
    case $option in
        --simuler) simuler=true ;;
        --paquets) paquets=true ;;
        -h | --help) sed -n '2,9s/^# \{0,1\}//p' "$0"; exit 0 ;;
        *) echo "Option inconnue : $option (voir --help)" >&2; exit 2 ;;
    esac
done
((EUID != 0)) || { echo "À lancer avec ton compte, pas en root." >&2; exit 1; }

titre() { printf '\n\e[1;38;2;180;190;254m%s\e[0m\n' "$*"; }
alerte() { printf '  ! %s\n' "$*"; rappels+=("$*"); }
rappels=()

# Tout dossier du dépôt est un package Stow, sauf ceux-ci.
packages=()
for dossier in */; do
    case ${dossier%/} in
        build | docs | greetd | icons | reglages | swaylock | system | tests | tools) ;;
        *) packages+=("${dossier%/}") ;;
    esac
done

# Ces dossiers mélangent réglages et données privées (profils, caches, bases).
# Ils doivent exister avant Stow : sinon Stow lie le dossier entier, et les
# programmes écriraient leurs données dans le dépôt, qui est public.
reels=(
    .config/darktable .config/easyeffects .config/GIMP/3.2/themes .config/gtk-4.0
    .config/llama.cpp .config/mozilla/firefox .config/OpenSCAD .config/OrcaSlicer
    .config/xdg-desktop-portal .config/xdg-desktop-portal-termfilechooser .config/yay
    .local/share/applications .local/share/color-schemes .local/share/dbus-1/services
    .local/share/easyeffects .local/share/FreeCAD/v1-1 .local/share/xdg-desktop-portal/portals
)

if $paquets; then
    titre "Paquets officiels"
    mapfile -t voulus < <(grep -v '^#' .assets/pkglist-pacman.txt)
    if $simuler; then
        echo "  ${#voulus[@]} paquets officiels, $(wc -l <.assets/pkglist-aur.txt) de l'AUR"
    else
        sudo pacman -Syu --needed git stow base-devel
        mapfile -t connus < <(comm -12 <(printf '%s\n' "${voulus[@]}" | sort -u) <(pacman -Slq | sort -u))
        mapfile -t perdus < <(comm -23 <(printf '%s\n' "${voulus[@]}" | sort -u) <(pacman -Slq | sort -u))
        sudo pacman -S --needed "${connus[@]}"
        ((${#perdus[@]} == 0)) || alerte "Absents des dépôts : ${perdus[*]}"

        titre "Paquets AUR"
        if ! command -v yay >/dev/null; then
            tmp=$(mktemp -d)
            git clone --depth 1 https://aur.archlinux.org/yay.git "$tmp/yay"
            (cd "$tmp/yay" && makepkg -si)
            rm -rf "$tmp"
        fi
        while read -r paquet; do
            yay -S --needed "$paquet" </dev/tty || alerte "AUR, à revoir : $paquet"
        done <.assets/pkglist-aur.txt
    fi
fi

command -v stow >/dev/null || { echo "Stow manque : sudo pacman -S stow, ou relance avec --paquets." >&2; exit 1; }

titre "Plugins Zsh et Tmux"
if $simuler; then
    git submodule status --recursive || true
else
    git submodule update --init --recursive || alerte "Plugins non téléchargés : git submodule update --init --recursive"
fi

titre "Fichiers déjà présents"
remplaces=$HOME/.dotfiles-remplaces/$(date +%Y%m%d-%H%M%S)
nombre=0
ecarter() {
    nombre=$((nombre + 1))
    printf '  %s\n' "~/${1#"$HOME"/}"
    $simuler && return
    mkdir -p "$(dirname "$remplaces/${1#"$HOME"/}")"
    mv -- "$1" "$remplaces/${1#"$HOME"/}"
}
declare -A vus=()
for package in "${packages[@]}"; do
    while IFS= read -r -d '' fichier; do
        chemin=$HOME reste=$fichier
        while :; do
            element=${reste%%/*}
            chemin=$chemin/$element
            [[ $reste == */* ]] && { reste=${reste#*/}; dernier=false; } || dernier=true
            [[ -z ${vus[$chemin]-} ]] || break
            if [[ -L $chemin ]]; then
                # Un lien relatif vers le dépôt est à Stow, le reste gêne.
                if [[ $(readlink "$chemin") == /* || $(readlink -m "$chemin") != "$repo"/* ]]; then
                    ecarter "$chemin"
                fi
                vus[$chemin]=1
                break
            elif [[ -e $chemin ]] && { $dernier || [[ ! -d $chemin ]]; }; then
                ecarter "$chemin"
                vus[$chemin]=1
                break
            fi
            $dernier && break
        done
    done < <(cd "$package" && find . \( -name __pycache__ -o -path ./root -o -path ./integration \
        -o -path './README*' -o -name .stow-local-ignore \) -prune -o \( -type f -o -type l \) -printf '%P\0')
done
if ((nombre == 0)); then
    echo "  Rien ne gêne."
elif ! $simuler; then
    echo "  $nombre élément(s) déplacé(s) dans $remplaces"
fi

titre "Liens Stow (${#packages[@]} packages)"
if $simuler; then
    printf '  %s\n' "${packages[*]}"
    titre "Simulation terminée, rien n'a changé."
    exit 0
fi
for dossier in "${reels[@]}"; do mkdir -p "$HOME/$dossier"; done
stow --restow --dir="$repo" --target="$HOME" "${packages[@]}"
echo "  Faits."

titre "darktable et OrcaSlicer"
# Copies faites par sauver-reglages : posées seulement si rien n'existe encore.
poser() {
    [[ ! -e $HOME/.config/$1 ]] || { echo "  ~/.config/$1 existe, laissé tel quel."; return 0; }
    mkdir -p "$(dirname "$HOME/.config/$1")"
    if [[ -f reglages/$1.zst ]]; then
        zstd -dq "reglages/$1.zst" -o "$HOME/.config/$1"
    else
        cp "reglages/$1" "$HOME/.config/$1"
    fi
    echo "  ~/.config/$1"
}
for reglage in darktable/{darktablerc,darktablerc-common,shortcutsrc,data.db} OrcaSlicer/OrcaSlicer.conf; do
    poser "$reglage"
done

titre "Icônes et curseurs"
icones=$HOME/.local/share/icons
mkdir -p "$icones"
if [[ ! -e $icones/Tela-circle-catppuccin-lavender ]]; then
    "$repo/bin/.local/bin/tela-catppuccin" || alerte "Icônes à refaire : tela-catppuccin"
fi
if [[ ! -e $icones/catppuccin-mocha-lavender-cursors ]]; then
    archive=$(mktemp --suffix=.zip)
    if curl -fsSL -o "$archive" https://github.com/catppuccin/cursors/releases/download/v2.0.0/catppuccin-mocha-lavender-cursors.zip; then
        bsdtar -xf "$archive" -C "$icones"
    else
        alerte "Curseurs non téléchargés : relance ./install.sh"
    fi
    rm -f "$archive"
fi
if [[ ! -e $HOME/.icons/default/index.theme ]]; then
    mkdir -p "$HOME/.icons/default"
    printf '[Icon Theme]\nInherits=catppuccin-mocha-lavender-cursors\n' >"$HOME/.icons/default/index.theme"
fi
echo "  Prêts."

titre "Thème Firefox"
profils=0
for profil in "$HOME"/.config/mozilla/firefox/*.default*/; do
    [[ -d $profil ]] || continue
    profils=$((profils + 1))
    [[ -e $profil/chrome ]] || ln -s "$HOME/.config/mozilla/firefox/firefox-themes" "$profil/chrome"
done
if ((profils)); then
    echo "  Lié à $profils profil(s)."
else
    alerte "Firefox : ouvre-le une fois, relance ./install.sh, puis mets toolkit.legacyUserProfileCustomizations.stylesheets à true dans about:config"
fi

if $paquets; then
    titre "Programmes compilés ici"
    sudo pacman -S --needed --asdeps cmake go meson ninja
    [[ -x $HOME/.local/opt/quickshell-qt612-popup/bin/quickshell ]] || tools/build-quickshell-popup-fix ||
        alerte "Barre : tools/build-quickshell-popup-fix a échoué, et la barre ne démarre pas sans lui"
    [[ -x $HOME/.local/libexec/labfy-slurp ]] || tools/build-slurp-keymap-guard ||
        alerte "Captures d'écran : tools/build-slurp-keymap-guard a échoué"
    [[ -x $HOME/.local/libexec/labfy-wlthumbs ]] || tools/build-labfy-wlthumbs.sh ||
        alerte "Miniatures : tools/build-labfy-wlthumbs.sh a échoué"
fi

if [[ -S ${XDG_RUNTIME_DIR:-/nonexistent}/systemd/private && $HOME == "$(getent passwd "$EUID" | cut -d: -f6)" ]]; then
    systemctl --user daemon-reload
fi

titre "Il reste à faire à la main"
cat <<'FIN'
  - Verrouillage, à faire AVANT le premier Super+Alt+O :
      sudo install -m 644 ~/.dotfiles/system/pam.d/labfy-lock /etc/pam.d/labfy-lock
  - Écran de connexion et reste du système : dépôt arch-system.
  - Sélecteur de fichiers Yazi : portal/README.md.
  - Clés USB et cartes SD sous /mnt/usb :
      sudo ln -sfnT "/run/media/$USER" /mnt/usb
  - Menu de démarrage (facultatif) : sudo ~/.dotfiles/system/limine/installer.sh
  - Ce qui n'est jamais dans le dépôt : clés SSH et GPG, mots de passe,
    comptes (Firefox, Thunderbird, Nextcloud, gh), données dans ~/Garage.
  Ensuite, déconnecte-toi et reconnecte-toi.
FIN
for rappel in "${rappels[@]}"; do printf '  ! %s\n' "$rappel"; done
