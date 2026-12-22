# Organisation multi-agents

## 1. Qui fait quoi
- **opus-architecte** : conception, sécurité, arbitrage des blocages, mise à jour des règles.
- **sonnet-developpeur** : implémentation des tâches définies par l'architecte.
- **haiku-assistant** : CSS, textes, tests simples, documentation.
- **sonnet-testeur** : tests de régression et tests fonctionnels de bout en bout (navigateur réel). Signale les défauts sans corriger le code applicatif : sonnet-developpeur corrige, opus-architecte arbitre les défauts de sécurité. Il passe avant chaque validation d'étape par le formateur.
- **haiku-lint** : vérification du lint (ruff, installé hors du dépôt) sur `app/` et `tests/`. Rapporte les défauts classés (bogue probable, sécurité, code mort, style, faux positif) sans jamais modifier le code ni la configuration : sonnet-developpeur corrige, opus-architecte valide toute configuration ruff. Ajouté à la demande du formateur (2026-12-22).

Les agents sont définis dans `.claude/agents/`. Claude Code les appelle comme sous-agents, chacun avec son modèle.

## 2. Travail en parallèle
- Plusieurs sous-agents peuvent tourner en même temps sur des tâches indépendantes (par exemple un agent sur le CSS pendant qu'un autre code l'export PDF).
- Règle : deux agents ne modifient jamais le même fichier en même temps. L'architecte découpe les tâches en conséquence et indique les fichiers touchés par chacune.
- Pour les travaux longs et parallèles, chaque tâche peut être isolée dans un worktree git séparé, puis fusionnée après relecture.

## 3. Escalade quand un agent est bloqué
1. L'agent tente deux approches maximum.
2. S'il reste bloqué, il écrit le blocage dans `docs/blocages.md` (tâche, essais, erreur exacte, question précise) et s'arrête.
3. Le blocage remonte au niveau supérieur : Haiku vers Sonnet, Sonnet vers Opus.
4. Opus répond dans `docs/blocages.md` avec « Résolu par Opus : ... », et l'agent bloqué reprend.
5. Si Opus ne sait pas trancher (choix métier ou sécurité), la question est posée au formateur.

## 4. Auto-amélioration encadrée
- Chaque agent note dans `docs/retours.md` les erreurs évitables, les incohérences et les bonnes pratiques trouvées.
- Une fois par étape, opus-architecte lit `docs/retours.md`, retient les leçons utiles et les ajoute à `CLAUDE.md`. Les entrées traitées sont cochées.
- Limite : les agents ne modifient jamais seuls les règles de sécurité ni les règles RGPD. Ces changements passent par le formateur.

## 5. Garde-fous
- Aucun agent ne supprime de données de production sans demande explicite du formateur.
- La purge des données (5 ans) est une fonctionnalité programmée et testée, pas une action d'agent.
- Revue de sécurité finale par opus-architecte avant toute mise en ligne.
