#!/usr/bin/env bash
set -euo pipefail
# WHY: a fresh HOME exposes Stow destinations hidden by the current session.
# CONTRACT: only a private temporary HOME is modified; no user service starts.
repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
test_home=$(mktemp -d "${TMPDIR:-/tmp}/archasp-reconstruction.XXXXXX")
trap 'rm -rf -- "$test_home"' EXIT
packages=(
  atuin bat bin btop cliphist eza fastfetch fzf gtk-3.0 gtklock
  hyprwhspr kitty mako nvim portal qt5ct qt6ct quickshell starship
  sway systemd themes tmux uwsm wallpapers wofi yazi ytmusic-tui zsh
)
[[ ${#packages[@]} -eq 29 ]]
for package in "${packages[@]}"; do [[ -d "$repo/$package" ]]; done
# INVARIANT: documentation and deployment share the exact package set.
for package in "${packages[@]}"; do
    grep -Eq "(^|[[:space:]])${package}([[:space:]]|$)" "$repo/docs/installation.md"
done
stow --no --dir="$repo" --target="$test_home" "${packages[@]}" >/dev/null
stow --dir="$repo" --target="$test_home" "${packages[@]}"
[[ ! -e "$test_home/root" && ! -L "$test_home/root" ]]
[[ -e "$test_home/.config/sway/config" ]]
[[ -e "$test_home/.config/systemd/user/quickshell-labfy-sway.service" ]]
[[ -e "$test_home/.config/xdg-desktop-portal/portals.conf" ]]
[[ -L "$test_home/.zshrc" ]]
[[ -z $(find -L "$test_home" -type l -print -quit) ]]
for service in trainlog-btd trainlog-syncd trainlog-web; do
    [[ ! -e "$test_home/.config/systemd/user/default.target.wants/$service.service" ]]
done
[[ ! -e "$test_home/.config/systemd/user/timers.target.wants/arch-sentinel-sample.timer" ]]
bash -n "$repo/tools/build-quickshell-popup-fix" "$repo/bin/.local/bin/labfy-quickshell"
zsh -n "$repo/zsh/.zshrc" "$repo/zsh/.zshenv"
systemd-analyze --user verify "$repo"/systemd/.config/systemd/user/trainlog-*.service \
    "$repo/systemd/.config/systemd/user/lardon3d-mobile.service"
if command -v sway >/dev/null; then
    sway --validate --config "$repo/sway/.config/sway/config" >/dev/null 2>&1
fi
printf 'PASS: 29 packages, isolated HOME, XDG, optional units, syntax.\n'
