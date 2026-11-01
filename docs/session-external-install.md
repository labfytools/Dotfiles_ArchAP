# Composants externes de la session

Cette procédure prépare une cible neuve. Elle ne remplace aucun binaire en
cours d'utilisation sur ArchASP. Exécuter les vérifications dans l'ordre.

## QuickShell popup Qt 6.12

Le script [`build-quickshell-popup-fix`](../tools/build-quickshell-popup-fix)
fixe QuickShell v0.3.2, CLI11 v2.5.0 et leurs SHA-256. Sa construction locale
exige Qt 6.12.x et les en-têtes privés de **la même version** que le runtime,
ainsi que les dépendances Qt6/Wayland de QuickShell, CMake, Ninja, patch,
meson éventuel et les outils de téléchargement. Sur la cible, installer ces
paquets depuis leurs sources contrôlées, puis :

```sh
pkg-config --modversion Qt6Core
./tools/build-quickshell-popup-fix --check
./tools/build-quickshell-popup-fix
cat "$HOME/.local/opt/quickshell-qt612-popup/qt-build-version"
labfy-quickshell --version
systemd-analyze --user verify "$HOME/.config/systemd/user/quickshell-labfy-sway.service"
```

`--check` échoue avant téléchargement si Qt n'est pas 6.12.x ou si un outil de
build manque. Le wrapper refuse à l'exécution toute différence exacte entre
Qt et `qt-build-version`, ainsi qu'un binaire absent. Le build installe dans
`~/.local/opt/quickshell-qt612-popup` : le lancer uniquement sur cible sans
session graphique active ou après avoir conservé une copie de ce préfixe.
Après validation dans une session de test, activer l'unité liée à la cible
UWSM. En cas de régression, arrêter l'unité sur la cible de test, restaurer le
préfixe précédent compatible Qt ou revenir au paquet compatible ; ne pas
réutiliser un préfixe compilé contre un autre Qt.

## Portails et Yazi

Installer les paquets officiels `xdg-desktop-portal`, `-wlr`, `-gtk`, `kitty`,
`yazi`, `jq` puis le backend externe épinglé suivant
[`portal/README.md`](../portal/README.md). Contrôler ses trois fichiers
installés sous `~/.local`, et les cinq routes de
`~/.config/xdg-desktop-portal/portals.conf`. Tester FileChooser dans un profil
et un dossier jetables ; tester ScreenCast/Screenshot seulement dans la
session de test. `Secret=gnome-keyring` exige le paquet et son service ; ne
copier aucune clé. Ne recharger aucun portail de la session active.

## Firefox Session V2

Le [contrat de l'extension](../firefox-extension/session-v2/README.md) conserve
l'ID `session-v2@labfy.org`. Construire et tester le XPI non signé dans un
profil de test, installer son native host et rendre le manifeste local selon
ce guide, vérifier sa permission `0600`, puis installer une extension **signée
Mozilla** de même ID pour usage permanent. Le dépôt ne contient ni signature
ni profil privé. Créer les webapps et leurs identifiants sur la cible, comparer
les IDs aux raccourcis Sway et au catalogue Session V2, puis valider la
restauration uniquement dans une session de test. Un ID ou profil absent
rend le raccourci facultatif ; ne pas importer cookies, sessions ou UUID du
poste actuel. Le rollback retire l'extension et son manifeste de la cible de
test et restaure les versions précédentes conservées du host.
