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
- **Résolu par** : Opus (2026-12-06). Résolu par Opus : `Referrer-Policy: same-origin`, une seule valeur pour toutes les réponses, et `Origin: null` toujours refusé.
  - **Décisions** (une ligne de justification chacune) :
    1. `same-origin` plutôt que `strict-origin` ou `strict-origin-when-cross-origin`. → Les trois rétablissent `Origin` sur les POST de même origine ; seule `same-origin` n'envoie **rien** (pas même l'origine) aux autres sites, donc M18 est intégralement préservée.
    2. Pas de politique par chemin. → La politique de la page qui émet le formulaire fixe `Origin` : `no-referrer` sur `/e/...` rendrait impossible le POST du candidat (étape 4), et `same-origin` protège déjà le jeton partout.
    3. `Origin: null` reste refusé. → Il vient d'iframes `sandbox`, de documents `data:` ou de redirections inter-origines ; aucun POST légitime ne le porte sous `same-origin`. `Origin` absent reste accepté (inchangé).
    4. Aucun gabarit ne doit redéfinir la politique (`<meta name="referrer">`, `referrerpolicy`). → Il remplacerait l'en-tête pour le document et recréerait le blocage.
  - **Vérifications Opus** (copie, Chromium via Playwright, en-tête forcé par interception) : `no-referrer` → `Origin: null`, 403 sur `http://localhost:8000` et `http://192.0.2.2:8000` ; `same-origin`, `strict-origin`, `strict-origin-when-cross-origin` → `Origin` exact, 303 sur localhost. Copie lancée avec `url_publique = "http://192.0.2.2:8000"` (IP du conteneur, équivalent de l'URL du QR) : le POST depuis cette origine porte `Origin: http://192.0.2.2:8000` et **passe le contrôle Origin** ; le 403 obtenu sur `/connexion` vient du jeton CSRF (cookie `__Host-csrf` `Secure` non déposé en HTTP hors localhost, attendu, 4.3) : page 403 des gabarits, et non la page minimale du middleware. Le POST candidat (étape 4) n'a pas de cookie (jeton signé, 4.5) : il ne sera pas touché. Fuite M18 depuis `/e/JETON` sous `same-origin` : lien et `location.href` vers un serveur tiers (127.0.0.1:8001) → aucun `Referer`, aucun `Origin` reçus ; formulaire vers le tiers → bloqué par la CSP `form-action 'self'` ; le `Referer` complet n'est envoyé qu'à l'application (feuille de style), qui ne le journalise pas. **Firefox et WebKit : non vérifiés**, navigateurs absents de l'environnement et téléchargement refusé (`playwright install firefox webkit` → échec réseau). La spécification Fetch est la même pour les trois moteurs ; Brave (navigateur du formateur) est un Chromium. Vérification manuelle par le formateur après correction : connexion sur `http://localhost:8000` avec Brave et Safari (Safari : voir aussi la réserve cookie `Secure` de 4.3).
  - **Correction en deux tâches séquentielles** (fichiers disjoints ; T2 après T1, car T2 doit voir le code corrigé) :
  - **T1 — sonnet-developpeur** (fichiers exclusifs : `app/securite/entetes.py`, `tests/securite/test_entetes.py`, nouveau `tests/securite/test_gabarits_referrer.py`) :
    1. `app/securite/entetes.py` : `"Referrer-Policy": "same-origin"`, avec un commentaire d'une ligne : « pas no-referrer : Origin: null sur les POST de formulaire, refusé par le contrôle Origin ; voir conception 4.6 ».
    2. `tests/securite/test_entetes.py` : remplacer l'assertion `no-referrer` par `== "same-origin"` (égalité stricte : `strict-origin*` doit échouer, car il envoie l'origine aux tiers ; `no-referrer` doit échouer, car il casse les formulaires) ; paramétrer sur une page publique, `/e/<jeton>` (404 accepté), une réponse 403 du contrôle Origin et une 404. Garder `test_origin_null_refuse`. Ajouter un test de cohérence : la politique servie n'appartient pas à l'ensemble des politiques qui font envoyer `Origin: null` sur un POST de même origine (`{"no-referrer"}`, constante commentée avec la référence Fetch « serializing a request origin ») **et** un POST portant l'`Origin` exact de `url_publique` passe le middleware.
    3. `tests/securite/test_gabarits_referrer.py` (garde) : aucun fichier de `app/templates/` ne contient `name="referrer"` ni `referrerpolicy` (insensible à la casse) ; affirmer d'abord que la liste des gabarits n'est pas vide.
    - Acceptation T1 : `python3 -m pytest` vert ; mutation `same-origin` → `no-referrer` et → `strict-origin` dans `entetes.py` : chacune fait échouer au moins un test. Relecture Opus (fichier de sécurité).
  - **T2 — sonnet-testeur** (fichiers exclusifs : `tests/e2e/conftest.py`, `tests/e2e/test_connexion_navigateur.py`, `pyproject.toml`, `README.md`) :
    1. `pyproject.toml` : extra `navigateur = ["playwright>=1.63"]` (hors extra `test`) ; marqueur `navigateur` déclaré dans `[tool.pytest.ini_options]`.
    2. `tests/e2e/conftest.py` : `pytest.importorskip("playwright.sync_api")`, saut aussi si `chromium.launch()` échoue (navigateur absent) ; serveur uvicorn réel dans un fil sur `127.0.0.1` (port libre), base temporaire, secrets factices aléatoires, `url_publique = "http://localhost:<port>"`, sans journal d'accès ; fixture `hygiene_sortie` active.
    3. `tests/e2e/test_connexion_navigateur.py` (marqueur `navigateur`) : (a) connexion avec le mot de passe initial → arrivée sur `/formateur/mot-de-passe`, et l'`Origin` du POST observé (`page.on("request")`) vaut l'origine du serveur ; (b) même parcours avec la réponse réécrite en `Referrer-Policy: no-referrer` par interception (`page.route`) → 403 (preuve que le test voit le défaut) ; (c) page `/e/<jeton quelconque>`, lien cliqué vers un petit serveur tiers local → aucun `Referer` reçu par le tiers. WebKit/Firefox paramétrés et sautés s'ils ne se lancent pas.
    4. `README.md` : paragraphe « Tests en navigateur (facultatif) » : `python3 -m pip install -e ".[navigateur]"`, `python3 -m playwright install chromium`, `python3 -m pytest -m navigateur`.
    - Vérifié par Opus dans cet environnement : `pip install "playwright==1.63.*"` puis `PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers` lance Chromium (WebKit et Firefox indisponibles).
    - Acceptation T2 : `python3 -m pytest` vert sans Playwright (tests e2e sautés) ; `python3 -m pytest -m navigateur` vert avec Playwright, tests **exécutés** et non sautés (nombre indiqué dans le rapport) ; sur une copie avec `no-referrer` remis dans `entetes.py`, le test (a) échoue.
  - **Clôture (Opus, 2026-12-06)** : blocage clos, T1 et T2 acceptées.
    - T1 acceptée après corrections de la garde `test_gabarits_referrer.py` (mot `referrer` interdit, tous fichiers de `app/templates/` quelle que soit l'extension). → Mutations rejouées sur copie : `<meta name=referrer>` sans guillemets, `name = "referrer"` avec espaces, casse mixte, `rel="noreferrer"`, `referrerpolicy`, fichier `.jinja` : toutes échouent ; version saine verte.
    - T2 acceptée : `tests/e2e/` couvre (a) `Origin` exact observé sur le POST de connexion puis parcours complet, (b) `no-referrer` forcé par interception → `Origin: null` et 403, (c) aucun `Referer` ni `Origin` reçus par un tiers depuis `/e/<jeton>` (lien et `location.href`). → Exigences de la tâche remplies, plus un test de blocage après 5 échecs.
    - Suite complète : 312 tests verts ; `-m navigateur` avec Chromium : 5 tests exécutés, aucun sauté. Reste à la charge du formateur : vérification manuelle Brave et Safari (voir ci-dessus).

---

- **Tâche** : E3 (routes publiques 36 à 39, `signature.js`), `docs/conception.md` §12.
- **Agent bloqué** : sonnet-developpeur (escaladé à Opus par la session principale).
- **Essais** : suite après E3 : 945 passés, 2 échecs, 0 sauté. Propositions de l'agent : (1) exclure les chemins `/e/` de la garde CSRF ; (2) retirer le contrôle `<script` de `test_gabarits_formulaires.py`, remplacé par `test_gabarits_scripts.py`.
- **Erreur exacte** : (1) `tests/securite/test_dependances.py::test_toute_route_post_authentifiee_verifie_le_csrf` exige `verifier_csrf` (jeton lié à la session) sur tout POST sauf `/connexion` ; la route 38 `POST /e/{jeton}/candidats/{candidat_id}` est publique, sans session, protégée par le CSRF signé `csrf.verifier_emargement` (E8). (2) `test_aucun_contournement_de_l_echappement[public/signer.html]` interdit toute chaîne `<script` ; E12 impose `<script src="/static/js/signature.js" defer></script>`.
- **Question précise** : comment adapter les deux gardes sans y ouvrir de brèche ?
- **Résolu par** : Opus (2026-12-08). Résolu par Opus : ni exclusion par préfixe, ni retrait du contrôle ; les deux gardes sont rendues plus précises, chacune avec son test de cas fautifs et de témoins. Corrections appliquées par Opus dans `tests/securite/test_dependances.py` et `tests/securite/test_gabarits_formulaires.py` uniquement (aucun changement dans `app/`).
  1. Garde CSRF (`test_toute_route_post_verifie_le_csrf`, fonction `fautes_csrf`) : tout POST (sauf `/connexion`) porte `verifier_csrf`, **ou** est sous `/e/` et un espion sur `csrf.verifier_emargement` prouve qu'il l'appelle avec la clé de l'application, le jeton et le candidat de son chemin, pour deux candidats distincts, et qu'un POST sans champ CSRF répond 403 sans rien écrire, alors que jeton, fenêtre et signature sont valides. → Une exclusion par préfixe laisserait passer toute future route `/e/` sans CSRF ; l'espion juge le comportement, pas le nom du chemin.
     - Un paramètre de chemin autre que `jeton` et `candidat_id` fait échouer la garde. → Elle doit alors être étendue, jamais contournée en silence.
     - `test_garde_csrf_fautes_et_temoins` : échoue sur `/e/` sans CSRF, résultat ignoré, clé vide, paramètre inconnu, CSRF signé hors `/e/`, `/formateur` sans `verifier_csrf` ; passe sur une route `/e/` correcte et une route F avec `verifier_csrf`. → Convention CLAUDE.md (toute garde a son test).
  2. Garde d'échappement (`contournements`) : le contrôle `<script` reste ; seule est retirée, avant ce contrôle, la forme exacte `{% block scripts %}<script src="/static/js/<nom>.js" defer></script>{% endblock %}` (sans autre attribut ni contenu) ; `style=` est désormais cherché sans tenir compte de la casse. → `test_gabarits_scripts.py` ne couvre pas strictement le même risque (balise tolérée hors du bloc prévu, sans `defer`, ou `style=` après `/`), donc les deux gardes restent (défense en profondeur).
     - `test_detecteur_de_contournements` (18 cas fautifs, 2 témoins) et `test_la_seule_balise_script_toleree_est_presente` (la tolérance n'est pas vide). → Convention CLAUDE.md.
  - **Mutations** rejouées sur une copie hors dépôt (scratchpad), toutes tuées : CSRF signé non contrôlé, clé vide, candidat constant, nouvelle route `/e/` sans CSRF (application) ; garde revenue à l'exclusion par préfixe ; script en ligne dans le bloc, balise hors du bloc, sans `defer` (gabarit) ; contrôle `<script` retiré, tolérance élargie à `<script[^>]*>.*?</script>` (garde). La mutation « candidat constant » a d'abord survécu (le candidat de test avait l'identifiant 1) : corrigée par deux candidats distincts.
  - **Suite** : `.venv/bin/python -m pytest -p no:warnings -rs` : 950 passés, 0 sauté, 0 échec.
  - **Reste pour R4c** (fichier de E3, non modifié ici) : `test_gabarits_scripts.py` ne détecte ni `<img/onerror="x()">` ni `<p/style="a">` (motifs `\son…=` et `\sstyle=` : le séparateur `/` est accepté par le navigateur). → Remplacer `\s` par `[\s/]` dans `GESTIONNAIRE` et `STYLE_EN_LIGNE`, avec les deux cas dans `test_detecteurs`.
  - **À noter** : un commit automatique (`d562fe5`, « travail intermédiaire non vérifié ») a capturé une version intermédiaire de ces deux fichiers (sans le correctif des deux candidats) ; aucune mutation n'y figure (mutations uniquement sur la copie).

---

- **Tâche** : H5, critère (b) : `aria-label` contextuel sur les liens répétés de `app/templates/formateur/formation.html` (« Détail » et « QR code », lignes 25-26 ; « Modifier », ligne 68).
- **Agent bloqué** : haiku-assistant (escaladé à Opus par la session principale, R4c).
- **Essais** : H5 terminée sur fbf9945 (suite verte : 1032 passés, 0 sauté) sans le critère (b) : `role="region"` posé sur les 4 `.tableau`, README section 6.7 « Émargement des candidats ».
- **Erreur exacte** : la date et le créneau sont dans d'autres `<td>` du même `<tr>` que le lien ; la règle H5 n'autorise un `aria-label` qu'avec une expression déjà présente sur la même ligne et interdit d'en ajouter.
- **Question précise** : autoriser le réagencement des lignes du `<tr>`, ou une autre solution ?
- **Résolu par** : Opus (2026-12-08). Résolu par Opus : ni réagencement, ni nouvelle variable : la règle est élargie au **même `<tr>`** ; l'`aria-label` peut reprendre, à l'identique (mêmes variables, mêmes filtres), une expression déjà présente dans la même ligne de tableau, et rien d'autre ne change. Tâche H5b (haiku-assistant, fichiers exclusifs `formation.html` et `README.md`, `docs/conception.md` §12), en parallèle de C7 (fichiers disjoints).
  - Exemples : `aria-label="Détail du {{ s.demi_journee.date | date_avec_jour }}, {{ s.demi_journee.creneau | creneau }}"`, idem « QR code du … », `aria-label="Modifier {{ ligne.candidat.nom }} {{ ligne.candidat.prenom }}"`. → L'autoéchappement de Jinja2 vaut dans un attribut entre guillemets ; une expression déjà rendue dans la même ligne n'expose aucune donnée nouvelle (page F) ; le réagencement modifierait la structure que les tests et le CSS lisent.
  - Écarté : `aria-labelledby` (il faudrait ajouter des `id` construits, donc de nouvelles expressions) ; texte masqué visuellement (nouvelle classe CSS pendant H4 phase B).

---

- **Tâche** : T5, garde P1 (`tests/securite/test_gabarits_formulaires.py`).
- **Agent bloqué** : sonnet-testeur (à arbitrer par Opus ; pas un défaut de sécurité exploitable).
- **Essais** : garde écrite selon 12.4 (seule exception nominative : `connexion.html`). Elle échoue sur le gabarit réel `app/templates/formateur/mot_de_passe.html` : le champ `mot_de_passe_actuel` porte `autocomplete="current-password"` (les deux autres champs portent `new-password`).
- **Erreur exacte** : `test_champs_de_mot_de_passe_en_new_password[formateur/mot_de_passe.html]` : `assert ['current-password'] == []`.
- **Question précise** : (a) sonnet-developpeur change la valeur en `new-password` (suite à P1 stricte), ou (b) Opus ajoute `formateur/mot_de_passe.html` aux exceptions nominatives en justifiant que la page est fermée au kiosque (états « kiosque » : 303 vers `/formateur/kiosque`) ? La garde n'est ni affaiblie ni désactivée ; elle reste rouge jusqu'à la décision.
