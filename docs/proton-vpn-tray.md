# Proton VPN dans QuickShell

Proton VPN 4.19.1 inscrit son StatusNotifierItem au démarrage, mais ne le
réinscrit pas lorsque le watcher D-Bus de QuickShell change de propriétaire.
Le tunnel peut rester actif alors que l'icône disparaît. Avec le démarrage
minimisé, l'activation Gtk peut aussi masquer immédiatement la fenêtre ;
lancer une nouvelle instance a provoqué un SIGSEGV dans Python 3.14.

Le service utilisateur labfy-proton-vpn-tray écoute les changements de
propriétaire D-Bus, réinscrit uniquement l'icône du processus Proton actif
si elle manque, et ne démarre ni ne redémarre le VPN. Aucun polling périodique.
Le lanceur XDG local utilise le même script : il focalise une fenêtre
existante, ou choisit l'action Montrer/Show du menu Proton, sans lancer
une autre instance. Si le menu est inconnu ou change, il refuse l'action.
Le lanceur ne gère pas les actions réseau. L'autostart Proton reste intact.
Le chemin Exec est adapté à cette installation fy59.

Dépendances : python-dbus, python-gobject, swaymsg, systemd utilisateur.
Installation : lier le fichier desktop du dépôt vers
~/.local/share/applications/proton.vpn.app.gtk.desktop, puis
systemctl --user daemon-reload et systemctl --user enable --now
labfy-proton-vpn-tray.service. Les fichiers sont dans les paquets dotfiles
bin, quickshell et systemd. Le service suit la session Wayland Sway.

Retour arrière : désactiver uniquement labfy-proton-vpn-tray.service
et retirer le lien desktop local ; ne pas arrêter Proton VPN.
