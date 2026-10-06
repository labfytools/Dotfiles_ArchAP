# Identité Firefox — candidat production non installé

`FIREFOX_EXTENSION_PRODUCTION_INSTALL_STRATEGY=AMO_UNLISTED_SIGNED_XPI_WITH_EXPLICIT_OPT_IN`

Ce répertoire contient le candidat WebExtension, pas une extension installée.
ID fixe : `session-v2@labfy.org`. Native host :
`org.labfy.session_v2_identity`. Permissions : `sessions`, `nativeMessaging`.
Pas de `tabs`, host permission, content script ou lecture de navigation.

## Construction reproductible du contenu XPI

Depuis le worktree isolé :

```sh
python -B tools/build-session-v2.py
```

Sorties dans `build/session-v2/` : XPI **non signé**, backend tar.gz, helper GTK3
C17 compilé et manifeste de hachages. Le contenu du XPI est déterministe ; le
tar.gz est un artefact de construction local, pas une promesse de bit-reproductibilité.
Le script n'installe rien, ne signe rien et ne contacte aucun service distant.
La version Firefox testée est 157. Le manifeste déclare cette version minimale.

## Signature viable, pas de contournement

Firefox Release impose la signature pour une installation distribuée normale.
La voie retenue est l'envoi du candidat à AMO en canal **unlisted**, sa signature
Mozilla, puis une installation locale explicitement consentie de ce XPI signé.
Un compte développeur et les identifiants AMO seront nécessaires à cette étape
future ; ils ne sont ni demandés ni stockés dans le dépôt.

Les sources officielles décrivent la [signature et distribution](https://www.extensionworkshop.com/documentation/publish/signing-and-distribution-overview/)
et l'[auto-distribution signée](https://extensionworkshop.com/documentation/publish/self-distribution/).
La [distribution entreprise](https://extensionworkshop.com/documentation/enterprise/enterprise-distribution/)
peut gérer l'installation via policies mais n'est pas retenue pour contourner
la signature Release. La [procédure d'installation auto-distribuée](https://extensionworkshop.com/documentation/publish/install-self-distributed/)
requiert toujours un artefact approprié au Firefox cible.

**Phase 3B : ne pas activer le provider tant que le XPI signé n'est pas obtenu
et testé sur le Firefox réel avec consentement.** Une stratégie viable existe ;
le package candidat est prêt, mais aucune signature ni certification AMO n'est
revendiquée. La copie Firefox de laboratoire permettant les extensions de test
n'est jamais une stratégie de déploiement utilisateur.

## Native host candidat

`native-host.json.in` est un template non installé. Son `path` doit être remplacé
par le chemin absolu et stable de `session-v2-native-host.py` dans le backend
déployé. `allowed_extensions` contient uniquement l'ID exact ci-dessus.
Sur Linux, l'installation future utilisera l'emplacement officiel de manifestes
Native Messaging du Firefox cible, après validation du packaging installé.
Ne pas copier le host mutateur du laboratoire.

Le host candidat accepte uniquement :

```json
{"op":"map-window","uuid":"afbb9c6d-f1fe-44c4-a873-c41052e774b6","runtime_token":"a8ae249621ad48a795386357f07ccbdac"}
```

Réponse : résultat, UUID et con_id runtime. Une notification sortante `capture`
est émise lorsque le backend pose une demande locale à durée limitée ; ce n'est
pas une commande Sway. Entrées bornées à 4096 octets, clés exactes, aucun shell,
aucun argument arbitraire, GET_TREE uniquement. La sortie standard est réservée
au framing Native Messaging.

## Consentement et données

L'utilisateur doit consentir séparément à l'installation de l'extension/host et
à « Ouvrir les fenêtres et onglets précédents » dans Firefox. La Phase 3A ne
modifie aucune préférence utilisateur. Firefox possède l'état interne ; Labfy
possède seulement l'UUID par fenêtre logique et son placement Sway.

Le préfixe de corrélation est temporaire et non sémantique. Son retrait est tenté
dans tous les chemins exécutables et au redémarrage de l'extension. Pas de
préfixe en idle. Les valeurs persistantes WebExtension sont des UUID ; les
con_id/PID/jetons ne vivent que dans le runtime privé de la session Sway.
L'extension ne lit ni URL, ni onglet, ni historique, ni cookie, ni sessionstore.

Retrait futur : désinstaller l'extension et son manifeste natif après arrêt des
restaurations en cours. Ne pas supprimer les fichiers de profil Firefox pour
« nettoyer » les valeurs de session. Un snapshot exigeant ce provider doit
alors échouer explicitement, pas basculer vers un matching approximatif.
