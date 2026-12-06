# Blocages

Journal des blocages rencontrés par les agents.

Format d'une entrée :
- **Tâche** : …
- **Agent bloqué** : haiku-assistant / sonnet-developpeur
- **Essais** : …
- **Erreur exacte** : …
- **Question précise** : …
- **Résolu par** : (Sonnet ou Opus), avec la réponse. Une entrée non résolue reste sans réponse.

---

- **Tâche** : test manuel de l'étape 2 par le formateur (connexion initiale sur macOS, navigateur Brave).
- **Agent bloqué** : session principale (coordination), signalé par le formateur.
- **Essais** : 1) accès par `http://192.168.99.253:8000` → 403 (attendu : cookie `Secure` non conservé en HTTP hors localhost). 2) accès par `http://localhost:8000` avec `origines_supplementaires = ["http://localhost:8000"]` → toujours 403. Reproduit avec Chromium (Playwright) sur une copie : le cookie `__Host-csrf` est bien envoyé, mais l'en-tête envoyé est `Origin: null`.
- **Erreur exacte** : page « Erreur 403 / Accès refusé. » produite par `EntetesSecuriteMiddleware` (contrôle Origin). Cause : `Referrer-Policy: no-referrer` (§4.6) ; selon la spécification Fetch, un POST de formulaire sous `no-referrer` porte `Origin: null`, refusé par la liste blanche. Les tests (TestClient) envoient un `Origin` explicite et ne l'ont pas détecté. Essai sur la copie avec `Referrer-Policy: same-origin` : `Origin: http://localhost:8000` envoyé, connexion → 303 vers `/formateur/mot-de-passe`.
- **Question précise** : quelle politique retenir (`same-origin`, `strict-origin`, autre) en préservant la mesure M18 (le jeton QR des URL `/e/...` ne doit fuir vers aucun site tiers), et faut-il un test en navigateur réel ?
- **Résolu par** :
