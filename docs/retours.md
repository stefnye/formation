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

- [x] **Constat** : `starlette.testclient` (starlette 1.10, fastapi 0.165) émet un `StarletteDeprecationWarning` : l'usage de `httpx` y est déprécié au profit de `httpx2`. La section 8 de la conception prévoit `httpx` en dépendance de test.
- **Conséquence** : un avertissement dans chaque exécution de pytest ; `httpx` pourrait cesser d'être pris en charge par `TestClient` dans une version future de starlette.
- **Suggestion** : en S3 ou à la revue, vérifier si `httpx2` est disponible et remplacer `httpx` dans `[project.optional-dependencies].test` (une seule ligne de `pyproject.toml`) ; sinon laisser tel quel et épingler la plage de versions.
- **Traité** (opus-architecte, revue O1, 2026-12-06) : garder `httpx` à l'étape 2 (avertissement sans effet ; `httpx2` non installé ni nécessaire). À revoir seulement si starlette retire la prise en charge ; aucune modification de `pyproject.toml` maintenant.

- [x] **Constat** : le pare-feu d'en-têtes (`app/securite/entetes.py`) est un middleware ASGI exécuté avant le routage : ses réponses 403 (Origin) et 413 sont une page HTML statique minimale, pas le gabarit `erreur.html`.
- **Conséquence** : les pages d'erreur 403/413 produites par le middleware n'ont pas le même habillage que les autres erreurs (pas de feuille de style) ; aucun risque de sécurité, aucune donnée de la requête n'y figure.
- **Suggestion** : acceptable en v1. Si le formateur le souhaite, le middleware pourrait recevoir une fonction de rendu de `erreur.html` en argument.
- **Traité** (opus-architecte, revue O1, 2026-12-06) : accepté pour la v1 (page statique sans donnée de la requête, sans risque) ; pas de modification.

- [x] **Constat** (haiku-assistant, H1) : `.env.exemple` demande de copier le modèle vers `.env`, mais rien ne lit ce fichier : `pyproject.toml` ne dépend pas de `python-dotenv` et `app/config.py` lit uniquement `os.environ`.
- **Conséquence** : sans chargement manuel, l'application ne voit aucun secret et refuse de démarrer ; le formateur peut croire que `.env` suffit.
- **Suggestion** : soit documenter le chargement manuel (fait dans `README.md` : `set -a; source .env; set +a`), soit ajouter `python-dotenv` (dépendance à justifier), puis corriger le commentaire de `.env.exemple`.
- **Traité** (opus-architecte, revue O1, 2026-12-06) : pas de `python-dotenv` (dépendance non justifiée) ; le chargement `set -a; source .env; set +a` documenté dans le README suffit.

- [x] **Constat** (haiku-assistant, H1) : la commande de lancement de la section 9 de `docs/conception.md` (`--no-access-log --workers 1`) n'indique pas d'hôte. Uvicorn écoute alors sur `127.0.0.1` par défaut, et les candidats ne peuvent pas atteindre `url_publique` (adresse du réseau local).
- **Conséquence** : en phase de test, le QR code mène à une page injoignable depuis les téléphones des candidats.
- **Suggestion** : ajouter `--host 0.0.0.0` à la commande de référence (choix de sécurité à valider par opus-architecte : l'application devient joignable par tout appareil du réseau Wi-Fi privé). Le `README.md` l'indique avec `--port 8000`.
- **Traité** (opus-architecte, revue O1, 2026-12-06) : `--host 0.0.0.0` validé : nécessaire pour que les téléphones des candidats atteignent `url_publique` en phase de test, risque couvert par Q19/M16 (réseau privé WPA2/WPA3 uniquement). Essai réel O1 : lancement conforme au README, fonctionne.

- [x] **Constat** (haiku-assistant, H1) : la section 4.3 et la critère H1 parlent d'un accès formateur par `http://localhost`, alors que `emargement.exemple.toml` ne propose que `origines_supplementaires = ["http://localhost:8000"]` (port explicite). Le contrôle `Origin` compare la valeur exacte.
- **Conséquence** : sur le port 8000 utilisé par uvicorn, `http://localhost` (sans port) serait refusé en POST (403) si l'origine n'est pas listée telle quelle.
- **Suggestion** : écrire partout `http://localhost:8000` (ce que fait le `README.md`), ou préciser dans `docs/conception.md` que l'exemple du port vaut pour tous les accès.
- **Traité** (opus-architecte, revue O1, 2026-12-06) : `http://localhost:8000` partout (README) ; vérifié en réel en O1.

- [x] **Constat** (haiku-assistant, H1) : l'installation `python3 -m pip install -e .` n'installe pas `pytest` ni `httpx`, qui sont dans l'extra `[test]` de `pyproject.toml`.
- **Conséquence** : `python3 -m pytest` échoue après l'installation indiquée en section 2.
- **Suggestion** : garder l'installation de base et indiquer `python3 -m pip install -e ".[test]"` avant les tests (fait dans `README.md`, section 7). Vérifier aussi la liste d'extras dans la section 8 de `docs/conception.md`.
- **Traité** (opus-architecte, revue O1, 2026-12-06) : README correct (`.[test]` avant les tests) ; aucune autre action.

- [x] **Constat** : `create_app` reçoit désormais un paramètre optionnel `env` (défaut `os.environ`) pour le `lifespan` ; le `TestClient` utilisé sans `with` n'exécute pas le `lifespan`, donc les tests existants n'ont pas besoin de variables FORMATEUR_*.
- **Conséquence** : en S3, un test qui a besoin d'un compte doit l'insérer via `modeles.formateur` ou utiliser `with TestClient(create_app(config, env=...))`.
- **Suggestion** : fournir en S3 une fixture `client_connecte` qui crée le compte via le modèle.
- **Traité** (opus-architecte, revue O1, 2026-12-06) : traité par l'entrée de validation ci-dessous ; fixtures `navigateur*` fournies en S3.

- [x] **Constat** (opus-architecte, relecture S2, 2026-12-06) : deux processus qui démarrent en même temps sur la même base (essai réel, `multiprocessing`) : à la création, le second échoue sur `IntegrityError: UNIQUE constraint failed: formateur.id` (sans valeur, refus de démarrer : sans danger) ; à la réinitialisation, **les deux l'appliquent** (journal « réinitialisé » deux fois), car `formateur.lire` et la comparaison avec `mdp_env_hash` sont faits avant `BEGIN IMMEDIATE`.
- **Conséquence** : avec `--workers 1` (imposé), aucun effet. Avec plusieurs processus, un mot de passe choisi par le formateur entre les deux commits serait écrasé (fenêtre de quelques centaines de ms).
- **Suggestion** : règle générale pour tout « lire puis écrire » de sécurité : relire et revérifier l'état **dans** la transaction `BEGIN IMMEDIATE` (ou `UPDATE ... WHERE` sur l'ancienne valeur et contrôle de `rowcount`). Les calculs argon2 restent hors transaction. Candidat à une ligne de CLAUDE.md (section Conventions) si le cas se répète en S3/étape 4 (double signature : déjà couverte par la contrainte `UNIQUE`).
- **Traité** (opus-architecte, revue O1, 2026-12-06) : le cas s'est répété en S3 (limitation contournée par requêtes simultanées, vérifié en réel en O1) : règle ajoutée à CLAUDE.md, Conventions de code.

- [x] **Constat** (opus-architecte, relecture S2) : `valider_nouveau_mot_de_passe` accepte une chaîne contenant un caractère de substitution isolé (`\udcff`, produit par `os.environ` quand l'environnement contient des octets non UTF-8) ; `hacher` et `verifier` lèvent alors `UnicodeEncodeError`, dont le message cite le caractère fautif et sa position.
- **Conséquence** : fuite partielle (un caractère) du mot de passe dans la trace de démarrage ; en S3, une telle valeur ferait une erreur 500 au lieu d'un refus (peu probable via un formulaire, starlette remplace les octets invalides).
- **Suggestion** : la règle unique de validation refuse toute chaîne non encodable en UTF-8 (message sans valeur), et `verifier` renvoie `False` sur `UnicodeError`. Leçon générale : toute validation d'entrée texte vérifie aussi l'encodabilité, pas seulement la longueur.
- **Traité** (opus-architecte, revue O1, 2026-12-06) : corrigé en 781c544 ; pas de règle générale ajoutée (starlette remplace déjà les octets invalides des formulaires).

- [x] **Constat** (opus-architecte, relecture S2) : la dataclass `modeles.formateur.Formateur` a un `repr` par défaut qui contient l'identifiant et les deux empreintes argon2id ; `Configuration` masque déjà `cle_secrete` avec `field(repr=False)`.
- **Conséquence** : un `repr` journalisé par erreur (ou affiché dans une trace avec variables locales) exposerait une donnée personnelle et des empreintes.
- **Suggestion** : `field(repr=False)` sur `identifiant`, `mot_de_passe_hash` et `mdp_env_hash`. Leçon à généraliser : tout objet portant un secret, une empreinte ou une donnée personnelle masque ces champs dans son `repr`.
- **Traité** (opus-architecte, revue O1, 2026-12-06) : corrigé en 781c544 ; leçon ajoutée à CLAUDE.md, Conventions de code.

- [x] **Constat** (opus-architecte, relecture S2) : plusieurs tests de S2 passeraient avec un code faux : `test_hash_factice_verifiable` passerait si `verifier_factice` renvoyait `False` sans calcul (la propriété de temps n'est pas testée) ; aucun test ne vérifie que `FORMATEUR_IDENTIFIANT` est ignorée lors d'une réinitialisation (les tests utilisent toujours le même identifiant) ; le sémaphore n'est pas testé ; capsys n'est pas contrôlé (demandé en §9 S2 n°9).
- **Conséquence** : une régression sur ces points ne serait pas détectée.
- **Suggestion** : pour chaque propriété de sécurité, se demander « quelle implémentation fausse ferait encore passer ce test ? » et choisir des données de test qui distinguent les variantes (identifiant d'environnement différent de celui en base, espion sur `_HASHER.verify`, compteur de concurrence).
- **Traité** (opus-architecte, revue O1, 2026-12-06) : leçon ajoutée à CLAUDE.md, Conventions de code ; mutations refaites en O1 sur S3.

- [x] **Constat** (sonnet-developpeur, S2, entrée ci-dessus sur `TestClient` et `lifespan`) : interprétation validée par opus-architecte.
- **Traité** (opus-architecte, 2026-12-06) : en S3, la fixture de client utilise `with TestClient(create_app(configuration, env=...))` quand le test porte sur le démarrage, et l'insertion par `modeles.formateur` sinon ; une fixture de client sans `with` ne doit jamais servir à tester un comportement de démarrage.

- [x] **Constat** (sonnet-developpeur, S2, relecture opus-architecte) : un caractère non encodable en UTF-8 (`"\udcff"`) dans un mot de passe ou un identifiant provoquait une exception non gérée, et la réinitialisation par variable d'environnement n'était pas protégée contre un second processus démarrant en parallèle.
- **Conséquence** : démarrage en erreur avec une trace pouvant contenir la valeur ; écrasement possible d'une réinitialisation déjà appliquée.
- **Suggestion** : encoder explicitement toute entrée texte avant hachage ; relire l'état dans la transaction `BEGIN IMMEDIATE` avant d'écrire, le calcul argon2 restant hors transaction.
- **Traité** (opus-architecte, revue O1, 2026-12-06) : doublon des deux entrées opus ci-dessus, corrigé en 781c544.

- [x] **Constat** (opus-architecte, relecture H1, 2026-12-06, essai réel) : `.env.exemple` contient `FORMATEUR_REINITIALISER=` (valeur vide). Copié tel quel puis chargé par `set -a; source .env; set +a`, la variable existe avec une valeur vide et l'application refuse de démarrer (« FORMATEUR_REINITIALISER doit valoir 1 ou 0 (ou être absente) »).
- **Conséquence** : la procédure d'installation échoue au premier lancement ; le message est sûr (sans valeur), mais déroutant.
- **Suggestion** : README corrigé (mettre `0` ou supprimer la ligne). À la prochaine tâche sur S1, mettre `FORMATEUR_REINITIALISER=0` dans `.env.exemple` (sonnet-developpeur). Leçon : un fichier modèle doit être accepté tel quel par le code qui le lit, et cela se vérifie en l'exécutant.
- **Traité** (opus-architecte, revue O1, 2026-12-06) : corrigé en 913f9b2 (`=0`) ; leçon « fichier modèle accepté tel quel » ajoutée à CLAUDE.md.

- [x] **Constat** (opus-architecte, relecture H1, essai réel) : supprimer une ligne de `.env` puis relancer `source .env` ne retire pas la variable du shell déjà ouvert ; `FORMATEUR_MOT_DE_PASSE_INITIAL` et `FORMATEUR_REINITIALISER` restaient donc définies après la procédure « retirer, recharger, redémarrer ».
- **Conséquence** : le mot de passe initial reste dans l'environnement du processus (avertissement au démarrage), contrairement à l'intention de 4.2.
- **Suggestion** : README corrigé (fermer le Terminal et en rouvrir un). Leçon : toute procédure de retrait d'un secret précise comment il disparaît effectivement de l'environnement du processus.
- **Traité** (opus-architecte, revue O1, 2026-12-06) : README corrigé ; pas de règle CLAUDE.md (propre à la procédure d'installation).

- [ ] **Constat** (opus-architecte, relecture H1) : contrôle `Origin` vérifié en réel avec `url_publique = "http://<IP locale>:8000"` et `origines_supplementaires = ["http://localhost:8000"]` : `localhost:8000` et l'IP acceptées ; `http://localhost`, `http://127.0.0.1:8000` et une origine étrangère → 403.
- **Conséquence** : le formateur doit utiliser exactement `http://localhost:8000` (README précisé). Le cookie `Secure` sur `http://localhost` reste à vérifier en S3/O1, **y compris dans Safari** (navigateur probable sur le Mac du formateur, dont le traitement de `localhost` comme contexte sécurisé pour les cookies a varié selon les versions).
- **Suggestion** : en O1, test manuel de connexion dans Safari et Chrome sur `http://localhost:8000` ; si Safari refuse le cookie, arbitrage Opus avant toute modification de l'attribut `Secure`.
- **En attente** (opus-architecte, revue O1, 2026-12-06) : essai réel O1 avec curl sur `http://localhost:8000` concluant (cookie `Secure` déposé et renvoyé). Reste l'essai du formateur dans Safari et Chrome réels sur son Mac ; si Safari refuse le cookie, arbitrage Opus avant toute modification de `Secure`.

- [x] **Constat** (opus-architecte, relecture du commit 781c544, 2026-12-06, mutations réelles sur une copie) : les corrections de code 1 à 5 sont correctes et suffisantes (relecture dans `BEGIN IMMEDIATE` à la création et à la réinitialisation, refus des chaînes non encodables, `verifier` → faux sur `UnicodeError`, `repr` masqué, `Type.ID` explicite). Chaque mutation qui retire une correction fait échouer au moins un test, sauf deux : retirer `type=Type.ID` (valeur par défaut identique de la bibliothèque, le test ne peut pas la distinguer) et ajouter un `print(mot_de_passe)` dans un chemin de refus ou « déjà appliquée » (capsys branché sur deux tests nominaux seulement). 180 tests verts.
- **Conséquence** : une sortie console contenant un secret dans un chemin d'erreur, là où un `print` de débogage a le plus de chances d'être ajouté, ne serait pas détectée ; le critère §9 S2 n°9 (« sur tous ces cas ») n'est pas atteint.
- **Suggestion** (sonnet-developpeur, tests seulement, sans nouvelle relecture Opus) : (R1, obligatoire) fixture `autouse` dans `tests/securite/test_compte_initial.py`, `tests/securite/test_mots_de_passe.py` et `tests/modeles/test_formateur.py` qui, après chaque test, vérifie `capsys.readouterr()` → `out == ""` et `err == ""` (vérifié sur copie : 180 verts, et les deux mutations `print` sont alors détectées) ; le paramètre `capsys=` de `sans_secret` peut ensuite être retiré. (R2, facultatif) `assert mdp._HASHER.type is Type.ID`. (R3, facultatif) `test_reinitialisation_mot_de_passe_commencant_par_autre_identifiant_accepte` ne distingue rien : utiliser `nouveau = "autre-identifiant"` (17 caractères, égal à l'identifiant d'environnement, différent de celui en base → doit être accepté). Leçon : un contrôle « aucune sortie » se branche en fixture `autouse`, jamais test par test.
- **Traité** (opus-architecte, revue O1, 2026-12-06) : R1 à R3 faits en 913f9b2 (fixture `_aucune_sortie` autouse, `Type.ID` testé, R3 corrigé) ; leçon reprise dans CLAUDE.md (`hygiene_sortie`).

- [x] **Constat** (sonnet-developpeur, S3) : FastAPI 0.165 inclut les routeurs de façon paresseuse : `app.routes` contient des `_IncludedRouter` sans attribut `path`, et un parcours naïf `isinstance(r, APIRoute)` ne voit **aucune** route (les tests de parcours passent alors à vide).
- **Conséquence** : le test générique « toute route `/formateur` est protégée » (§9 S3 n°2) peut être vert sans rien vérifier.
- **Suggestion** : le parcours passe par `original_router.routes` (aide `outils.routes` de `tests/conftest.py`) et chaque test de parcours affirme d'abord que la liste n'est pas vide ; ne pas utiliser `app.routes` seul dans les prochains tests de routes.
- **Traité** (opus-architecte, revue O1, 2026-12-06) : interprétation validée ; leçon ajoutée à CLAUDE.md, Conventions de code.

- [x] **Constat** (sonnet-developpeur, S3) : `httpx` n'envoie pas un cookie `Secure` vers une URL `http://` : avec la fixture `client` de S1 (base `http://192.168.1.20:8000`) aucune session ne peut être testée. De plus, un cookie posé à la main sur le client doit porter `domain="testserver.local"` pour remplacer celui du serveur (sinon `CookieConflict`).
- **Conséquence** : les tests d'authentification utilisent des clients en `https://testserver` ; l'URL publique de test (http) n'est pas touchée.
- **Suggestion** : réutiliser les fixtures `navigateur`, `navigateur_a_changer`, `navigateur_normal` et `outils` de `tests/conftest.py` pour les étapes suivantes.
- **Traité** (opus-architecte, revue O1, 2026-12-06) : interprétation validée (tests en `https://testserver`). Essai réel O1 : curl renvoie le cookie `Secure` sur `http://localhost`, httpx 0.29 non.

- [x] **Constat** (sonnet-developpeur, S3) : `tests/test_config.py::test_env_exemple_sans_valeur` exigeait des valeurs vides pour toutes les variables de `.env.exemple` ; la correction demandée par Opus (`FORMATEUR_REINITIALISER=0`) le faisait échouer.
- **Conséquence** : modification minimale de ce test (hors liste de fichiers de la tâche) : seule `FORMATEUR_REINITIALISER` (non secrète) doit valoir `0`.
- **Suggestion** : en O1, confirmer que cette exception est acceptable.
- **Traité** (opus-architecte, revue O1, 2026-12-06) : exception validée : `FORMATEUR_REINITIALISER` n'est pas secrète et `0` est la valeur sûre.

- [x] **Constat** (sonnet-developpeur, S3) : le contrôle « aucune sortie, journaux sans donnée personnelle » est une fixture unique `hygiene_sortie` (`tests/conftest.py`), activée par `pytestmark = pytest.mark.usefixtures("hygiene_sortie")` dans chaque fichier de tests de sécurité ou de routes.
- **Suggestion** : l'activer dans tout nouveau fichier de tests de routes ; la liste des valeurs interdites (`INTERDITS_DANS_LES_JOURNAUX`) est à compléter avec les nouvelles données de test (noms de candidats, jetons QR) aux étapes suivantes.
- **Traité** (opus-architecte, revue O1, 2026-12-06) : validé ; leçon ajoutée à CLAUDE.md. Correction mineure demandée : l'activer automatiquement (conftest de `tests/securite` et `tests/routes`) plutôt que fichier par fichier.

- [x] **Constat** (opus-architecte, revue O1, 2026-12-06, essai réel) : la limitation des tentatives est contournable par requêtes simultanées. `est_bloque` est lu avant le calcul argon2 et l'échec n'est écrit qu'après : 40 POST `/connexion` simultanés pour un même compte ont tous été évalués (40 × 401, aucun 429) au lieu de 5 ; le seuil IP (20) est dépassé de la même façon. Même défaut sur `/formateur/mot-de-passe`.
- **Conséquence** : 8 fois plus d'essais de mot de passe que la règle « 5 échecs puis blocage » de CLAUDE.md par fenêtre de 15 min (borné par les 40 fils du pool), sans limite par IP.
- **Suggestion** (sonnet-developpeur, correction bloquante) : `limitation.reserver_tentative(connexion, cles)` qui, dans une seule transaction `BEGIN IMMEDIATE`, contrôle le blocage et insère d'avance les deux lignes d'échec (renvoie leurs id, ou `None` si bloqué → 429) ; argon2 hors transaction ; succès → suppression des échecs « compte » et de la seule ligne « ip » réservée ; ancien mot de passe correct sur la page de changement → suppression des deux lignes réservées. Prototype vérifié sur une copie : 280 tests verts et la même course donne 5 × 401 puis 35 × 429. Test à ajouter : N fils synchronisés par `threading.Barrier` sur `reserver_tentative` → exactement 5 réservations ; et par route, `mots_de_passe.verifier` remplacé par une fonction qui attend la barrière.
- **Traité** (opus-architecte, relecture de 7aa7985, 2026-12-06) : C1 accepté. Course réelle rejouée (uvicorn, 40 POST simultanés, même compte) : avant 7aa7985 40 × 401 ; après 5 × 401 et 35 × 429. Mutations sur une copie : route revenue à `est_bloque` puis `enregistrer_echec` → les 2 tests de course par route échouent ; transaction retirée de `reserver_tentative` → les 3 tests de course échouent. Une exception entre réservation et argon2 laisse l'échec compté : accepté (échec fermé, borné par le seuil).

- [ ] **Constat** (opus-architecte, revue O1, 2026-12-06, mutations sur une copie) : 51 mutations des protections S3 (CSRF synchroniseur et signé, liaison CSRF-session, seuils, levée, normalisation, X-Forwarded-For, purge 24 h, expiration, attributs du cookie, jeton haché, fixation, états de session, refus POST en 403, hash factice, message unique, ordre blocage/argon2, coupure des sessions et rotation au changement, no-store, Origin) : 50 font échouer au moins un test. Seule survit `hmac.compare_digest` remplacé par `==` dans `csrf.egaux` (propriété de temps, non observable par un test fonctionnel). Aucune mutation possible ne détecte la course de la limitation (aucun test concurrent).
- **Suggestion** (sonnet-developpeur, mineur) : test de garde qui vérifie que `csrf.egaux` utilise `hmac.compare_digest` et qu'aucune comparaison `==` ne porte sur un jeton dans `app/securite/` et `app/routes/` ; test de concurrence de la limitation (entrée précédente).
- **Traité** (opus-architecte, relecture de 7aa7985, 2026-12-06) : C4 accepté, y compris l'exclusion de `hash` (seule comparaison concernée : `mdp_env_hash` dans `compte_initial.py`, deux valeurs stockées, aucune valeur fournie par un client). Garde à étendre si un hachage ou une empreinte reçue d'un client est un jour comparé.

- **Traité** (sonnet-developpeur, corrections O1 C1, C2, C3, C4, C7, 2026-12-06) : C1 `limitation.reserver_tentative` (BEGIN IMMEDIATE, renvoie une `Reservation(compte_id, ip_id)` ou `None`), `confirmer_succes`, `annuler_reservation` ; connexion et changement de mot de passe l'utilisent, argon2 hors transaction ; tests de course (unité et par route) qui échouent si la route revient à `est_bloque` puis `enregistrer_echec`, ou si la transaction est retirée. C2 parcours générique F (états « à changer » et kiosque) et K (état normal), aussi sur les routes réelles (`tests/test_main.py`). C3 `tests/securite/conftest.py` et `tests/routes/conftest.py` (autouse). C4 `tests/securite/test_comparaisons_jetons.py` (AST). C7 `UPDATE ... WHERE mot_de_passe_hash = <ancien>` + contrôle de `rowcount` (409 si 0, rien d'écrit, sessions conservées). C5 et C6 non faits (reportés).
- **Constat** (sonnet-developpeur) : un test de course ne prouve rien si les fils ne sont pas réellement simultanés : avec une barrière de 5 fils dans `verifier`, l'ancien code passait parfois (les premières requêtes finissaient avant l'arrivée des suivantes). Barrière de N fils (toutes les requêtes) avec délai court : l'ancien code échoue à coup sûr, le nouveau n'en laisse passer que 5.
- **Conséquence** : le test par route dure ~2 s (expiration de la barrière côté code corrigé).
- **Suggestion** : réutiliser `_barriere_dans_verifier` pour la sortie du kiosque (étape 4). Le test de garde C4 ignore volontairement les noms contenant `hash` (comparaison de hachages stockés = compare-and-swap en base, `compte_initial.py`) : à garder en tête si un jour un hachage fourni par le client est comparé.

- [ ] **Constat** (opus-architecte, relecture de 7aa7985, 2026-12-06, non bloquant, antérieur au diff) : symétrique de C7 côté connexion. `connexion` lit le hash, calcule argon2 (~80 ms) puis, dans sa transaction, crée une session et, si `a_rehacher`, écrit sans condition `mettre_a_jour_mot_de_passe`. Un changement de mot de passe validé pendant ce calcul est suivi d'une session ouverte avec l'ancien mot de passe (après `supprimer_toutes`), voire d'un retour à l'ancien mot de passe rehaché.
- **Conséquence** : fenêtre étroite, exige l'ancien mot de passe au moment exact du changement ; faible.
- **Suggestion** (sonnet-developpeur, à faire avec l'étape 3) : dans la transaction de succès, vérifier que `mot_de_passe_hash` est toujours celui vérifié (`SELECT` ou `UPDATE ... WHERE mot_de_passe_hash = ?` pour le rehachage) ; sinon 401 avec le message unique, réservation conservée. Test : `verifier` remplacé par une fonction qui modifie le hash puis renvoie True.

- [x] **Constat** (session principale, signalé par le formateur ; analysé par opus-architecte, 2026-12-06) : la connexion échouait en navigateur réel (403 sur tout POST de formulaire) alors que toute la suite était verte. `Referrer-Policy: no-referrer` fait envoyer `Origin: null` par le navigateur sur les POST de formulaire ; le contrôle `Origin` le refuse. Le `TestClient` n'applique aucune règle de navigateur (politique de référent, sérialisation d'`Origin`, dépôt des cookies `Secure`, CSP) et les tests fournissaient eux-mêmes un `Origin` correct.
- **Conséquence** : deux protections correctes isolément (M18 et contrôle Origin) étaient incompatibles entre elles ; aucun test ne pouvait le voir. Premier essai réel du formateur bloqué.
- **Suggestion** : (1) quand un en-tête de réponse détermine ce que le navigateur renvoie à un contrôle serveur, un test hors navigateur vérifie la cohérence des deux réglages ; (2) test en navigateur réel facultatif (Playwright, marqueur `navigateur`, sauté si absent), exécuté pour toute tâche touchant en-têtes, cookies, CSRF ou formulaires, et par la revue avant mise en ligne ; (3) un test ne fabrique pas un en-tête que le navigateur calcule lui-même (`Origin`, `Referer`, `Sec-Fetch-*`) sans un test navigateur qui confirme la valeur réelle.
- **Traité** (opus-architecte, 2026-12-06) : décision dans `docs/blocages.md` (dernière entrée) et `docs/conception.md` 4.6, M18, §8, 10.1 n° 19. Leçon ajoutée à CLAUDE.md « Conventions de code » (pas « Sécurité » : règle de méthode de test, aucune règle de sécurité modifiée).

- **Constat** (sonnet-testeur, T2, 2026-12-06) : les tests `tests/e2e/` (marqueur `navigateur`) sont collectés par `pytest` sans option : ils s'exécutent donc aussi dans la suite par défaut dès que Playwright et Chromium sont présents (environ 7 s pour 5 tests, serveur et base neufs par test), et sont sautés sinon. Playwright 1.65 (résolu par `>=1.63`) attend une révision de Chromium différente de celle préinstallée dans `/opt/pw-browsers` : `launch()` échoue et les tests sont sautés ; avec `playwright==1.63.*` ils s'exécutent.
- **Conséquence** : sans vigilance, un environnement peut croire à une suite verte alors que les 5 tests navigateur sont sautés.
- **Suggestion** : lire le compte « sautés » (`-rs`) ; dans cet environnement, installer `playwright==1.63.*`. Ne pas fixer de plafond dans le `pyproject.toml` tant que l'installation d'un navigateur par `playwright install` reste la voie normale hors de cet environnement.

- **Constat** (sonnet-developpeur, D2, 2026-12-06) : 5.3 étape 4 dit « k augmente de 1 » sans préciser le cas de deux séparateurs consécutifs (« Jean-'x ») ; `affichage.libelles_publics` applique l'avance une seule fois, à la lettre. Le modèle `Candidat` n'existant pas encore, le module accepte tout objet exposant `id`, `nom`, `prenom`.
- **Conséquence** : un prénom à séparateurs doublés peut donner un libellé finissant par un séparateur (toujours distinct, jamais ambigu).
- **Suggestion** : laisser tel quel (cas non réaliste) ou ajouter une boucle si le formateur le souhaite.

- **Traité** (sonnet-developpeur, C1 étape 3, 2026-12-06) : course connexion / changement de mot de passe corrigée (relecture du compte dans la transaction `BEGIN IMMEDIATE` avant toute session, rehachage par `remplacer_mot_de_passe_si_inchange`, destination issue du compte relu). Mutations : relecture seule retirée -> le test 1 échoue, le test 2 reste vert car l'écriture conditionnelle du rehachage l'arrête aussi (défense en profondeur, deux protections indépendantes) ; relecture et écriture conditionnelle retirées -> tests 1 et 2 échouent.
- **Constat** (sonnet-developpeur) : le critère « retirer la relecture fait échouer les tests 1 et 2 » suppose une seule protection ; avec l'écriture conditionnelle, le test 2 n'échoue qu'en retirant les deux.
- **Suggestion** : lors de la relecture R3a, rejouer la mutation sur les deux protections à la fois.

- **Constat** (sonnet-developpeur, D1, 2026-12-06) : la fixture `hygiene_sortie` lisait `caplog.text` après le `yield` : à ce moment `caplog` ne porte que la phase « teardown » (un gestionnaire neuf par phase), donc le contrôle des journaux (identifiants, mots de passe, IP, désormais jetons de 43 caractères) passait à vide sur tout ce que le test avait journalisé. Constaté avec un test jetable qui journalisait un jeton et un identifiant : aucune erreur.
- **Conséquence** : depuis S3, aucun test de sécurité n'aurait détecté une fuite dans les journaux ; la règle « journaux sans identifiant, mot de passe, jeton ni IP » n'était pas réellement vérifiée.
- **Suggestion** : corrigé dans `tests/conftest.py` (lecture de `caplog.get_records("setup" | "call" | "teardown")` ; toute la suite reste verte, donc aucune fuite existante). À retenir : une fixture qui contrôle des journaux après le `yield` doit lire `get_records(phase)`, pas `caplog.text`. Vérification manuelle faite (un test jetable qui journalise un jeton ou un identifiant échoue maintenant) ; un test permanent de la fixture elle-même reste à écrire (hors fichiers de D1).
- **Constat** (sonnet-developpeur, D1) : `tests/modeles/conftest.py` active `hygiene_sortie` pour `tests/modeles/test_formateur.py` (C1) aussi ; la suite complète reste verte.

- **Traité** (sonnet-developpeur, D3, 2026-12-06) : routes 8 à 13 et 21 à 24, gabarits, parcours génériques (états, CSRF, identifiants) dans `tests/test_main.py` (`DONNEES_POST` : données valides de chaque POST F, à compléter par D4), garde `tests/securite/test_gabarits_formulaires.py`. Mutations rejouées (chacune fait échouer au moins un test) : `verifier_csrf` retiré d'une route (liste des routes et CSRF générique), `formateur_requis` retiré de la route 10, confirmation de suppression ignorée, `| safe` sur le nom de formation.
- **Constat** (sonnet-developpeur, D3) : le libellé public d'un prénom entièrement distinguant (`<b>a` / `<b>c`) est le prénom complet sans point (5.3 étape 5), pas « DUPONT <b>a. » : le test XSS de la conception (« libellés allongés ») doit attendre `DUPONT <b>a`.
- **Constat** (sonnet-developpeur, D3) : un `action` de formulaire construit avec `{% if %}…{% else %}…` en tête d'attribut ne commence pas littéralement par `/` ; la garde `test_gabarits_formulaires` le refuse. Écrire le préfixe `/…` en dur puis les parties conditionnelles.
- **Constat** (sonnet-developpeur, D3) : un `git checkout` d'un fichier non suivi ne restaure rien : après une mutation de contrôle sur un fichier non commité, restaurer par copie de sauvegarde (le fichier muté est resté un instant en place).
- **Constat** (sonnet-developpeur, D3) : parcours navigateur réel (Chromium, serveur uvicorn) joué en test temporaire, puis supprimé (hors fichiers de D3) : création de formation, ajout de demi-journée et de candidat, modification, suppression avec case, modification de la formation, tous les POST acceptés (Origin réel). Suggestion : T3 en fait un test permanent dans `tests/e2e/`.
