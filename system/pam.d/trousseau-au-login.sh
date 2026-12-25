#!/usr/bin/env bash
# Déverrouille le trousseau GNOME « Connexion » à l'ouverture de session greetd.
# Usage : sudo ./trousseau-au-login.sh            installe
#         sudo ./trousseau-au-login.sh --annuler  remet les fichiers d'avant
# Aucun trousseau n'est modifié : seuls /etc/pam.d/greetd et passwd changent.
set -euo pipefail

dir=${PAM_DIR:-/etc/pam.d}
suffix=.avant-trousseau
[[ -n ${PAM_DIR-} || $EUID -eq 0 ]] || { echo "À lancer avec sudo." >&2; exit 1; }

if [[ ${1-} == --annuler ]]; then
    for name in greetd passwd; do
        [[ -f $dir/$name$suffix ]] && cp -p "$dir/$name$suffix" "$dir/$name" && echo "$name : remis comme avant"
    done
    exit 0
fi

[[ -e /usr/lib/security/pam_gnome_keyring.so ]] || { echo "pam_gnome_keyring.so absent." >&2; exit 1; }
grep -qE '^auth[[:space:]]+include[[:space:]]+system-local-login' "$dir/greetd" ||
    { echo "greetd n'a pas la forme attendue, rien n'est modifié." >&2; exit 1; }
[[ -f $dir/passwd ]] || { echo "passwd introuvable, rien n'est modifié." >&2; exit 1; }

tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
for name in greetd passwd; do
    file=$dir/$name
    if grep -q pam_gnome_keyring "$file"; then
        echo "$name : déjà fait"
        continue
    fi
    cp -p "$file" "$file$suffix"
    if [[ $name == greetd ]]; then
        awk '{ print }
             /^auth[[:space:]]+include[[:space:]]+system-local-login/ { print "auth optional pam_gnome_keyring.so" }
             END { print "session optional pam_gnome_keyring.so auto_start" }' "$file" >"$tmp"
    else
        { cat "$file"; echo "password optional pam_gnome_keyring.so"; } >"$tmp"
    fi
    cat "$tmp" >"$file"
    echo "$name : modifié (copie : $name$suffix)"
done
