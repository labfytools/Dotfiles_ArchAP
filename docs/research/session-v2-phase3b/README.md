# Preuves Phase 3B et reprise

Voir [rapport Phase 3B](../../session-restore-v2-phase3b.md).

- `predeploy/` : état Git initial, hashes des 29 chemins et backups exacts des
  trois fichiers production existants touchés ; permissions privées.
- `backend-deployment.json` : copie initiale exclusive du candidat Phase 3A.
- `firefox-and-runtime-audit.json` : signature/identité du package utilisateur,
  self-test du provider, nettoyage et identification non mutatrice d'autotiling.
- `limusic-test-only.json` : moteur production, application synthétique, zéro launch.
- `ui-test-only.json` : 5 scénarios à CLI simulée + 1 backend réel, tous TEST_ONLY.
- `qmllint-qt6.json` : diagnostics statiques conservés, warnings documentés.
- `targeted-integration.diff` : delta Phase 3B seul par rapport aux backups.
- `readiness.json` : invariants de préservation, hashes production, gates et état
  d'attente de préparation/consentement utilisateur. Aucun vrai logout exécuté.

Les scripts de capture/déploiement initial sont **one-shot** et refusent les
écrasements ; ne pas les rejouer comme une procédure de mise à jour.
`final_checks.py` peut refaire les contrôles et une capture à blanc (corrélation
Firefox temporaire), sans publier de checkpoint ni restaurer des fenêtres.

Ne pas committer ce répertoire en bloc sans revoir les preuves predeploy de
configuration utilisateur. Aucun commit n'a été créé dans la production.
