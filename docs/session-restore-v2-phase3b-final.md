# Session Restore V2 — résultat final Phase 3B

Recette réelle du 7 octobre 2026, confirmée par l’utilisateur : « parfaitement parfait ».

```text
REAL_RECIPE=PASS
RESTORE_BACKEND_STATUS=success
USER_INTERACTIONS_AFTER_RESTORE_CLICK=0
USER_VISUAL_VALIDATION=PASS
final_tree_verified=true
final_focus_verified=true
anchors_remaining=0
helpers_suspended=1
helpers_resumed=1
backend=v2
busy=false
transaction_active=false
```

Cinq fenêtres sur cinq et trois applications sur trois restaurées : trois fenêtres
Firefox avec identité exacte, une fenêtre Kitty, Limusic via managed-autostart,
propriétaire sway-autostart. Aucun lancement Limusic par Labfy.

Architecture finale : un singleton QuickShell sérialise checkpoint, chooser et
manager. Logout passe par checkpoint V2 puis uwsm stop ; reboot/poweroff par
checkpoint puis systemd. Un seul chooser au login, un clic Restaurer, vérification
de l’arbre et du focus, acquittement durable. Le moteur emploie ancres et swaps ;
le guard possède la suspension/reprise autotiling et le nettoyage des ancres.
Firefox possède son état interne ; extension et native host fournissent l’identité.
Le host reste limité à la corrélation, sans commande Sway mutatrice.

Le package installé reste signé, actif, version 1.0.0 ; sources comparées au
package, sans réinstallation ni changement de permissions ou de préférence.
SHA-256 du package Firefox installé :
`81e91d222a41efc46fae7337201a338da28193c40b807b18ed8d29904c09508f`.

Versions observées :

```text
firefox 157.0-1
swayfx 0.6-1
quickshell 0.3.1-1
autotiling 1.9.4-1
python 3.14.7-1
qt6-declarative 6.11.2-2
gtk3 1:3.24.52-1
```

Limites : contenu et processus terminal non restaurés ; ratios exacts non
restaurés ; fullscreen et scratchpad non pris en charge ; multi-output physique
non validé ; provider Firefox candidat actuel limité au profil supporté.

Cette archive locale conserve les preuves Phase 3B et les sources V1 retirées.
Elle ne doit pas être fusionnée ni publiée en bloc dans le dépôt public.
La preuve visuelle est externe ; les postconditions backend proviennent du
rapport de la recette, sans nouvelle restauration ni déplacement de fenêtre.
