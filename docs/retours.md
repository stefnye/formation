# Retours

Journal des constats faits par les agents : erreurs évitables, incohérences, bonnes pratiques.

Format d'une entrée :
- [ ] **Constat** : …
- **Conséquence** : …
- **Suggestion** : …

Les entrées traitées par opus-architecte sont cochées ([x]) après mise à jour de `CLAUDE.md`.

---

- [x] **Constat** : les définitions d'agents sont dans `claude/agents/` au lieu de `.claude/agents/`, alors que `docs/organisation.md` indique `.claude/agents/`.
- **Conséquence** : Claude Code ne détecte pas opus-architecte, sonnet-developpeur et haiku-assistant comme sous-agents ; le choix de modèle par agent n'est pas appliqué automatiquement.
- **Suggestion** : déplacer le dossier (`git mv claude .claude`) après accord du formateur, puis vérifier que les trois agents apparaissent.
- **Traité** (opus-architecte, 2026-12-05) : dossier renommé en `.claude/agents/` par le formateur (commit « rename folder claude ») ; les trois définitions y sont présentes. Écart retiré de `docs/conception.md`.

- [x] **Constat** : CLAUDE.md exige un cookie `Secure` et HTTPS « dès la mise en ligne », mais l'application est d'abord locale et les candidats émargent depuis leur téléphone (donc via le réseau, pas via `localhost`).
- **Conséquence** : en local sur HTTP, les signatures circulent en clair sur le Wi-Fi et le cookie formateur `Secure` n'est déposé que via `http://localhost`.
- **Suggestion** : trancher le mode d'accès local (question Q6 de `docs/conception.md`) et, si besoin, ajouter à CLAUDE.md une règle sur HTTPS en local (certificat local).
- **Traité** (opus-architecte, 2026-12-05) : Q6 tranchée par le formateur : en phase de test, le formateur utilise `http://localhost` sur le poste qui exécute l'application (cookie `Secure` déposé, règle inchangée) ; les candidats passent par le réseau local en HTTP ; HTTPS à la mise en ligne. Aucune règle ajoutée à CLAUDE.md. Risque résiduel (signatures en clair sur le réseau local) noté en M16 et question Q19 de `docs/conception.md`.

- [x] **Constat** : CLAUDE.md liste « date » parmi les données collectées sans préciser s'il s'agit de la date de la demi-journée ou d'un horodatage de signature, et interdit par ailleurs l'heure d'arrivée.
- **Conséquence** : ambiguïté sur le stockage d'un horodatage de signature (preuve vs minimisation).
- **Suggestion** : après réponse du formateur à la question Q4, préciser la règle dans CLAUDE.md (section RGPD).
- **Traité** (opus-architecte, 2026-12-05) : Q4 tranchée, accord explicite du formateur : la ligne « Données collectées » de CLAUDE.md devient « nom, prénom, signature, date et heure de signature, présence ». Colonne `emargements.signe_le` (heure fixée par le serveur, non exploitée comme heure d'arrivée).

- [x] **Constat** : plusieurs décisions du formateur (révision 2 de `docs/conception.md`) contredisent la lettre de CLAUDE.md : mode d'émargement enregistré (« Aucun autre champ »), signature assistée hors fenêtre (« ne peut pas signer hors fenêtre temporelle »), « Hypothèse à confirmer » sur le début de fenêtre alors qu'elle est confirmée, tolérance de fenêtre, purge par tâche interne au lieu d'une « commande de purge planifiée ».
- **Conséquence** : un agent qui lit seulement CLAUDE.md pourrait refuser ou « corriger » le mode assisté, la colonne `mode` ou la purge interne.
- **Suggestion** : obtenir l'accord du formateur (question Q17 de `docs/conception.md`), puis mettre à jour les sections Règles métier, Périmètre, Sécurité et RGPD de CLAUDE.md. En attendant, `docs/conception.md` section 10.1 (écarts ⚠) fait foi.
- **Traité** (opus-architecte, 2026-12-05) : accord explicite du formateur (Q17). CLAUDE.md mis à jour : périmètre (points 1, 6, 8, 9 : page de changement de mot de passe, signature assistée en mode kiosque, en-tête PDF paramétrable, purge par tâche interne), règles métier (fenêtre QR confirmée + tolérance 0 à 30 min, nouvelle règle de signature assistée jusqu'à la fin de la formation), sécurité (« contrôle serveur » : exception unique de la signature assistée, double signature refusée quel que soit le mode), RGPD (mode d'émargement ajouté aux données collectées ; tâche de purge interne). Toutes les autres règles inchangées. Les écarts ⚠ sont retirés de `docs/conception.md` (révision 3, section 10.1).

- [ ] **Constat** : `starlette.testclient` (starlette 1.10, fastapi 0.165) émet un `StarletteDeprecationWarning` : l'usage de `httpx` y est déprécié au profit de `httpx2`. La section 8 de la conception prévoit `httpx` en dépendance de test.
- **Conséquence** : un avertissement dans chaque exécution de pytest ; `httpx` pourrait cesser d'être pris en charge par `TestClient` dans une version future de starlette.
- **Suggestion** : en S3 ou à la revue, vérifier si `httpx2` est disponible et remplacer `httpx` dans `[project.optional-dependencies].test` (une seule ligne de `pyproject.toml`) ; sinon laisser tel quel et épingler la plage de versions.

- [ ] **Constat** : le pare-feu d'en-têtes (`app/securite/entetes.py`) est un middleware ASGI exécuté avant le routage : ses réponses 403 (Origin) et 413 sont une page HTML statique minimale, pas le gabarit `erreur.html`.
- **Conséquence** : les pages d'erreur 403/413 produites par le middleware n'ont pas le même habillage que les autres erreurs (pas de feuille de style) ; aucun risque de sécurité, aucune donnée de la requête n'y figure.
- **Suggestion** : acceptable en v1. Si le formateur le souhaite, le middleware pourrait recevoir une fonction de rendu de `erreur.html` en argument.
