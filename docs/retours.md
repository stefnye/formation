# Retours

Journal des constats faits par les agents : erreurs évitables, incohérences, bonnes pratiques.

Format d'une entrée :
- [ ] **Constat** : …
- **Conséquence** : …
- **Suggestion** : …

Les entrées traitées par opus-architecte sont cochées ([x]) après mise à jour de `CLAUDE.md`.

---

- [ ] **Constat** : les définitions d'agents sont dans `claude/agents/` au lieu de `.claude/agents/`, alors que `docs/organisation.md` indique `.claude/agents/`.
- **Conséquence** : Claude Code ne détecte pas opus-architecte, sonnet-developpeur et haiku-assistant comme sous-agents ; le choix de modèle par agent n'est pas appliqué automatiquement.
- **Suggestion** : déplacer le dossier (`git mv claude .claude`) après accord du formateur, puis vérifier que les trois agents apparaissent.

- [ ] **Constat** : CLAUDE.md exige un cookie `Secure` et HTTPS « dès la mise en ligne », mais l'application est d'abord locale et les candidats émargent depuis leur téléphone (donc via le réseau, pas via `localhost`).
- **Conséquence** : en local sur HTTP, les signatures circulent en clair sur le Wi-Fi et le cookie formateur `Secure` n'est déposé que via `http://localhost`.
- **Suggestion** : trancher le mode d'accès local (question Q6 de `docs/conception.md`) et, si besoin, ajouter à CLAUDE.md une règle sur HTTPS en local (certificat local).

- [ ] **Constat** : CLAUDE.md liste « date » parmi les données collectées sans préciser s'il s'agit de la date de la demi-journée ou d'un horodatage de signature, et interdit par ailleurs l'heure d'arrivée.
- **Conséquence** : ambiguïté sur le stockage d'un horodatage de signature (preuve vs minimisation).
- **Suggestion** : après réponse du formateur à la question Q4, préciser la règle dans CLAUDE.md (section RGPD).
