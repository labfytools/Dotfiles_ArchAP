#!/usr/bin/env bash
# Thème Limine Catppuccin Mocha Lavender.
# Usage : sudo ./installer.sh            installe
#         sudo ./installer.sh --annuler  remet l'en-tête d'avant
# Seules les lignes AVANT « timeout: » de limine.conf changent.
# Les entrées de démarrage et les snapshots sont recopiés à l'octet près.
set -euo pipefail

boot=${BOOT_DIR:-/boot}
conf=$boot/limine.conf
theme=$boot/limine-theme
ici=$(cd "$(dirname "$(readlink -f "$0")")" && pwd)
[[ -n ${BOOT_DIR-} || $EUID -eq 0 ]] || { echo "À lancer avec sudo." >&2; exit 1; }
[[ $(grep -c '^timeout:' "$conf") == 1 ]] || { echo "limine.conf n'a pas la forme attendue, rien n'est modifié." >&2; exit 1; }

entrees() { sed -n '/^timeout:/,$p' "$1"; }

if [[ ${1-} == --annuler ]]; then
    entete=$theme/entete.avant
    [[ -f $entete ]] || { echo "Pas d'en-tête sauvegardé, rien n'est modifié." >&2; exit 1; }
else
    entete=$ici/entete.conf
    mkdir -p "$theme"
    cp "$ici/fond.jpg" "$ici/police.bin" "$theme/"
    cmp -s "$ici/fond.jpg" "$theme/fond.jpg" && cmp -s "$ici/police.bin" "$theme/police.bin" ||
        { echo "Copie du fond ou de la police ratée, limine.conf n'est pas touché." >&2; exit 1; }
    [[ -f $theme/entete.avant ]] || sed '/^timeout:/,$d' "$conf" >"$theme/entete.avant"
    [[ -f $boot/limine.conf.avant-theme ]] || cp "$conf" "$boot/limine.conf.avant-theme"
fi

neuf=$conf.neuf
avant=$(sha256sum <"$conf")
{ sed '/^timeout:/,$d' "$entete"; entrees "$conf"; } >"$neuf"
if ! cmp -s <(entrees "$conf") <(entrees "$neuf") || [[ $(sha256sum <"$conf") != "$avant" ]]; then
    rm -f "$neuf"
    echo "limine.conf a bougé pendant l'opération, rien n'est modifié. Relance." >&2
    exit 1
fi
sync -f "$neuf"
mv "$neuf" "$conf"
sync -f "$conf"
if [[ ${1-} == --annuler ]]; then
    echo "En-tête d'avant remis."
else
    echo "C'est posé. Entrées de démarrage intactes, copie : $boot/limine.conf.avant-theme"
fi
