# Application d'émargement et d'évaluation de formation

## Contexte
Application web pour un formateur indépendant qui forme plusieurs personnes.
- Les candidats émargent par demi-journée, en signant manuellement sur leur propre appareil, après avoir scanné un QR code ; à défaut (pas de téléphone, retard), en signature assistée : le candidat signe lui-même sur l'appareil du formateur authentifié.
- Le formateur gère les sessions, les candidats et les émargements, et exporte les feuilles en PDF.
- L'évaluation de la formation (questionnaire de satisfaction, version 2) est décrite dans `docs/evaluation.md`.
- Application locale pour le moment, destinée à être accessible depuis Internet plus tard.
- Interface uniquement en français, style sobre.

## Périmètre actuel (version 1)
1. Authentification du formateur (compte unique, identifiant et mot de passe), avec page de changement du mot de passe dans l'application.
2. Gestion des formations : nom, dates précises, sauvegardées.
3. Gestion des demi-journées par formation : date, matin ou après-midi, heure de début.
4. Gestion des candidats : saisie manuelle (nom, prénom), rattachés à une formation.
5. Génération d'un QR code unique par demi-journée.
6. Émargement candidat : après scan, le candidat choisit son nom dans la liste, puis signe à la main (canvas tactile ou souris). Signature assistée : un candidat sans téléphone ou retardataire signe lui-même sur l'appareil du formateur authentifié (mode verrouillé « kiosque »).
7. Modification des émargements par le formateur, sans historique des modifications.
8. Export PDF des feuilles d'émargement (par formation et par demi-journée), avec en-tête paramétrable depuis l'application (nom du formateur, organisme, numéro de déclaration d'activité, logo, cachet, case de signature du formateur).
9. Purge automatique des données 5 ans après la fin de la formation, par une tâche interne à l'application (au démarrage puis chaque jour).

Hors périmètre v1 : import CSV, multi-formateurs, signature électronique qualifiée.

## Périmètre version 2 : évaluation (accord du formateur, 2026-12-24, Q56 à Q73 ; détail dans `docs/evaluation.md`)
1. Un questionnaire de satisfaction par formation, figé sur le modèle du formateur, versionné (version 1).
2. Réponse non nominative : le nom du candidat sert seulement à empêcher une seconde réponse ; il n'est jamais enregistré avec les réponses.
3. Accès candidat par un QR d'évaluation propre à la formation (jeton distinct de ceux des demi-journées), affiché en salle par le formateur.
4. Côté formateur : page « Évaluation » de la formation (QR, état ouvert ou clos, nombre de réponses), clôture, synthèse et réponses après clôture, suppression d'une réponse entière, export PDF (synthèse et fiches) et CSV.
5. Mention d'information propre à l'évaluation, sur la page du questionnaire.
6. Purge : réponses et participations supprimées avec la formation, par la purge existante.
7. Migration n° 4 du schéma, atteinte par les deux chemins (base neuve, base n° 3).

Hors périmètre v2 : évaluation à froid, envoi de courriels, kiosque d'évaluation, saisie des réponses papier par le formateur, questionnaire paramétrable.

## Règles métier
- Un candidat ne peut émarger qu'une seule fois par demi-journée.
- Un candidat ne répond qu'une fois au questionnaire d'évaluation de sa formation ; sa réponse n'est pas modifiable.
- L'évaluation est ouverte de l'heure de début de la dernière demi-journée jusqu'à la fin du dernier jour de la formation ; le formateur peut la clore plus tôt, définitivement.
- Le formateur ne voit le contenu des réponses qu'après la clôture, ni la liste de ceux qui ont répondu, à aucun moment (accord du formateur, 2026-12-25).
- La présence est binaire : présent ou absent. Pas d'heure d'arrivée ou de départ.
- Le QR code d'une demi-journée est valable 60 minutes à partir de l'heure de début de cette demi-journée, prolongées d'une tolérance configurable (0 à 30 minutes, 0 par défaut). Après ce délai, il n'est plus accepté.
- Signature assistée : possible de l'heure de début de la demi-journée jusqu'à la fin du dernier jour de la formation, sur l'appareil du formateur authentifié ; le candidat signe lui-même. Le mode (QR ou assisté) et l'heure réelle de signature figurent sur la feuille.
- Une absence reste une case vide sur la feuille, jamais barrée ni signée à la place du candidat.
- Un matin commence avant 13:00, un après-midi à 12:00 ou plus tard (de 12:00 à 12:59, les deux sont admis), contrôlé à l'ajout et à la modification d'une demi-journée ; une demi-journée déjà émargée n'est plus modifiable (date, créneau, heure de début) ni supprimable (accord du formateur, 2026-12-15).

## Sécurité (prioritaire, à relire avant chaque modification de l'authentification ou des routes)
- Mots de passe formateur hachés avec argon2 ou bcrypt. Jamais en clair, jamais dans le code ni dans les logs.
- Limitation des tentatives de connexion (par exemple 5 échecs puis blocage temporaire).
- Sessions : cookie HttpOnly, Secure, SameSite=Strict, expiration automatique.
- Protection CSRF sur toutes les routes qui modifient des données.
- Jetons QR : aléatoires (au moins 128 bits, module `secrets`), uniques par demi-journée, vérifiés côté serveur à chaque signature.
- Contrôle serveur : un candidat ne peut pas signer hors fenêtre temporelle du QR (seule exception : la signature assistée, dans sa plage définie dans les règles métier), ni deux fois pour la même demi-journée, quel que soit le mode. De même, une réponse d'évaluation n'est acceptée que si l'évaluation est ouverte et non close, et une seule fois par candidat (accord du formateur, 2026-12-25).
- Les listes publiques n'affichent que les noms, jamais les signatures des autres candidats.
- Toutes les entrées sont validées et les requêtes SQL sont paramétrées (aucune concaténation).
- Les signatures sont des images PNG contrôlées en taille et en format, stockées en base, jamais exécutées.
- Échappement systématique des données affichées (prévention XSS).
- Secrets (clé de session, mot de passe initial) uniquement dans des variables d'environnement, jamais dans le dépôt.
- HTTPS obligatoire dès la mise en ligne.
- Logs sans données personnelles.
- Tout champ de mot de passe d'une page atteignable depuis un appareil confié à un candidat (kiosque) porte `autocomplete="new-password"` ; le formulaire de connexion n'est jamais servi à une session kiosque (accord du formateur, 2026-12-14).
- Le journal d'accès est écrit par l'application : méthode, chemin masqué (jeton QR et segments longs), statut, durée ; jamais d'IP, de chaîne de requête ni d'en-tête. Le journal d'accès du serveur est désactivé par l'application elle-même, pas seulement par une option de lancement (accord du formateur, 2026-12-14).
- Les images envoyées par le formateur (logo, cachet) sont acceptées en PNG ou JPEG seulement, contrôlées en taille et en dimensions avant tout décodage, ré-encodées sans métadonnées et stockées en base ; elles ne sont jamais servies sous leur nom ni leur type d'origine (accord du formateur, 2026-12-15).
- Les réponses à l'évaluation ne contiennent aucune référence à un candidat, aucune date et aucun ordre d'insertion ; la participation est enregistrée séparément, dans la même transaction (accord du formateur, 2026-12-24, Q70).
- Jeton d'évaluation : mêmes exigences que le jeton QR, distinct de lui (accord du formateur, 2026-12-24, Q70).
- Les textes libres sont validés (longueur, caractères de contrôle et de direction refusés), échappés à l'affichage et dans le PDF, et neutralisés dans le CSV (formules) (accord du formateur, 2026-12-24, Q70).

## Conformité RGPD / CNIL
- Données collectées sur les candidats : nom, prénom, signature, date et heure de signature, présence, mode d'émargement (QR ou assisté). Aucun autre champ. (Le nom du formateur et son organisme sont stockés pour l'en-tête des feuilles : données du responsable de traitement, pas des candidats.)
- Évaluation (version 2) : le fait qu'un candidat a répondu (participation), et ses réponses au questionnaire, non rattachées à son nom. Aucun autre champ (accord du formateur, 2026-12-24, Q70).
- Durée de conservation : 5 ans après la fin de la formation, puis suppression automatique (tâche de purge interne à l'application, au démarrage puis chaque jour).
- La durée et sa justification doivent figurer dans le registre des traitements (rappel au formateur, hors code).
- Une mention d'information (données, finalité, durée, droits, à qui s'adresser) est affichée aux candidats au moment de la collecte, sur la liste publique et sur la liste du kiosque (accord du formateur, 2026-12-14).
- Une mention d'information propre à l'évaluation est affichée en tête du questionnaire (accord du formateur, 2026-12-24, Q70).
- Le nom du formateur, l'organisme et le contact pour les données personnelles sont aussi affichés aux candidats sous la mention d'information ; le logo, le cachet, le numéro de déclaration d'activité et le contact sont des données du responsable de traitement, non purgées avec les formations et supprimables depuis les paramètres (accord du formateur, 2026-12-15).
- La purge est faite par l'application elle-même ; aucun réglage ne la désactive ni ne la retarde. Une formation est supprimée le premier jour où sa date de fin a plus de 5 ans (heure de Paris), avec ses demi-journées, QR, candidats, émargements et signatures, et son évaluation (participations et réponses) (accord du formateur, 2026-12-25), octets effacés du fichier ; les paramètres et images du responsable de traitement ne sont pas purgés. Les copies hors application (PDF exportés, sauvegardes, copie avant mise à jour) ont une durée bornée, indiquée au registre (accord du formateur, 2026-12-17).

## Stack technique proposée
- Backend : Python 3 et FastAPI.
- Base de données : SQLite (fichier local), avec un accès via SQLAlchemy ou sqlite3 paramétré.
- Templates : Jinja2, HTML et CSS simple, JavaScript minimal (canvas de signature).
- PDF : WeasyPrint ou ReportLab.
- QR codes : bibliothèque `qrcode`.
- Tests : pytest, avec au moins des tests de sécurité (accès non autorisé, QR expiré, double signature, CSRF).

## Répartition des modèles (agents)
- **Opus** : conception, modèle de menaces, revue de sécurité avant chaque mise en ligne, validation des règles RGPD.
- **Sonnet** : développement principal (modèles de données, routes, logique d'émargement, pages, signature, export PDF, purge).
- **Haiku** : CSS sobre, textes français, tests unitaires simples, documentation d'installation (README).
- **Sonnet testeur** (`sonnet-testeur`) : tests de régression et tests fonctionnels de bout en bout en navigateur réel, avant chaque validation d'étape et après chaque correction. Ne modifie pas le code applicatif.
- **Haiku lint** (`haiku-lint`) : vérification du lint avec ruff (installé hors du dépôt), rapport classé des défauts. Ne modifie ni le code, ni la configuration, ni les dépendances (accord du formateur, 2026-12-22).

Règle de travail : Opus valide la conception avant que Sonnet ne code la partie authentification et émargement. Haiku ne touche pas aux fichiers de sécurité sans relecture d'Opus.

## Conventions de code
- Code et commentaires en français pour les noms métier, en anglais pour les noms techniques courants.
- Un fichier de tests par module, aucune dépendance non justifiée.
- Pas de fonctionnalité hors périmètre (v1 et v2) sans accord explicite du formateur.
- Avant de terminer une tâche : lancer les tests, vérifier la liste des routes protégées, mettre à jour le README si l'installation change.
- Tout « vérifier puis écrire » de sécurité (compteur de tentatives, état du compte, session) est atomique : contrôle et écriture dans la même transaction `BEGIN IMMEDIATE`, ou réservation enregistrée avant le calcul coûteux (argon2) ; jamais un contrôle suivi d'une écriture séparée. → Deux cas réels : réinitialisation appliquée deux fois (S2), limitation contournée par 40 requêtes simultanées (S3).
- Tout objet portant un secret, une empreinte ou une donnée personnelle masque ces champs dans son `repr` (`field(repr=False)`). → Une trace ou un journal ne doit jamais les exposer.
- Chaque test de sécurité doit échouer si la protection qu'il vise est retirée : se demander « quelle implémentation fausse ferait encore passer ce test ? » et choisir des données qui distinguent les variantes. → Plusieurs tests S2 passaient avec un code faux ; la relecture Opus le contrôle par mutation.
- Tout fichier de tests de sécurité ou de routes active la fixture `hygiene_sortie` (aucune sortie console, journaux sans identifiant, mot de passe, jeton ni IP) ; la liste `INTERDITS_DANS_LES_JOURNAUX` est complétée avec chaque nouvelle donnée de test. → Un `print` de débogage dans un chemin d'erreur doit être détecté.
- Tout test qui parcourt les routes passe par l'aide `outils.routes` de `tests/conftest.py` et affirme d'abord que la liste n'est pas vide. → FastAPI inclut les routeurs paresseusement : un parcours de `app.routes` seul passe à vide.
- Un fichier modèle (`.env.exemple`, `emargement.exemple.toml`) est accepté tel quel par le code qui le lit, et un test le vérifie. → Échec réel au premier lancement avec `FORMATEUR_REINITIALISER=` vide.
- Un test ne fabrique pas un en-tête que le navigateur calcule lui-même (`Origin`, `Referer`, cookies `Secure`) sans vérification en navigateur réel : toute tâche qui touche les en-têtes de réponse, les cookies, le CSRF ou un formulaire lance `python3 -m pytest -m navigateur` (Playwright facultatif) et ajoute un test hors navigateur de cohérence entre l'en-tête servi et le contrôle serveur qui en dépend. → Blocage réel : `Referrer-Policy: no-referrer` faisait envoyer `Origin: null`, toute connexion refusée, suite entièrement verte.
- Toute garde de test (fixture de contrôle comme `hygiene_sortie`, garde AST, parcours générique) a son propre test qui la fait échouer sur un cas fautif connu et passer sur un témoin (pytester pour une fixture) ; une fixture qui contrôle les journaux après le `yield` lit `caplog.get_records(phase)` des trois phases, jamais `caplog.text`, et aucun test ne relève le niveau d'un journal (`at_level("WARNING")`) là où elle est active. → `hygiene_sortie` a contrôlé des journaux vides de S3 à D1, suite verte ; `hygiene_e2e` avait le même défaut.
- Quand deux protections se recouvrent (défense en profondeur), chacune a un test qui échoue quand on la retire seule ; si aucun scénario réel ne les sépare, un test structurel (espion) garde la seconde, et le rapport cite les mutations équivalentes. → C1 : l'écriture conditionnelle du rehachage pouvait redevenir inconditionnelle sans qu'aucun test échoue.

- Les mutations de contrôle se rejouent uniquement sur une copie hors dépôt (scratchpad), jamais dans l'arbre de travail ; un essai « ancien code » vise le dernier commit vérifié (hash cité dans le rapport), jamais `~1`. → D4 : un commit intermédiaire a capturé une mutation (`regenerer_qr` sans régénération) ; T3 : `96ec1fe~1`, « travail intermédiaire », contenait déjà la correction.
- Sur chaque copie de mutation, la version non mutée (témoin) est lancée d'abord et son résultat lu avant d'interpréter un échec ; une assertion sur une ressource statique accepte 200 ou 304 (accord du formateur, 2026-12-15). → T6 : la feuille de style revalidée par Chromium répondait 304, d'où une série de faux échecs sur le code correct, dans la copie seulement.
- Tout rapport de tests cite le nombre de tests exécutés et sautés (`-rs`, sans `-q` ajouté : `addopts` en porte déjà un, et `-qq` supprime la ligne de résumé) ; un test sauté n'est jamais compté comme vert (accord du formateur, 2026-12-17) ; `-rs` au minimum, et un script de mutation ou un rapport qui doit nommer les échecs emploie `-rfEs` (un `-r` remplace le `fE` par défaut de pytest) (accord du formateur, 2026-12-25). → Les tests navigateur se sautent seuls si Chromium ne se lance pas ; X1b et H10 : un `-q` ajouté masquait les nombres ; M16 : `-rs` seul n'affichait plus les lignes `FAILED` ni `ERROR`.
- À chaque revue d'étape, chaque test listé dans la colonne « Test(s) associé(s) » des menaces touchées (`docs/conception.md` §7) est retrouvé dans la suite (fichier cité) ou signalé manquant. → R3c : la garde M6 (SQL construit) n'existait pas alors que l'étape 3 introduisait des requêtes en f-chaîne.
- Chaque branche d'un détecteur (garde AST, motif, parcours) a un témoin fautif qui ne passe que par elle : retirer cette branche seule fait échouer le test de la garde. → C6b : la clause « import relatif » de la garde d'écriture n'était exercée par aucun témoin (le témoin voisin passait par une autre branche).
- Tout refus ajouté à une route d'authentification ou d'accès a aussi ses tests de non-blocage : session expirée, cookie invalide, démesuré ou absent → comportement normal, et le formateur peut toujours se reconnecter. → C7 : le refus de `/connexion` en kiosque n'avait que des tests de refus ; le cas « cookie kiosque expiré » n'a été vérifié qu'à la relecture.
- Une protection qui dépend d'une option de lancement ou d'un état global modifiable (option du serveur, filtre `warnings`, niveau ou état d'un journal) est assurée par le code de l'application lui-même ; sinon elle est documentée comme non fiable, et le test vise la protection effective. → R4a : `--no-access-log` seul empêchait uvicorn d'écrire le jeton QR et l'IP ; le filtre `DecompressionBombWarning` est retiré par pytest.
- Un test ne lance jamais `asyncio.run` dans le fil principal : il joue la coroutine dans un fil neuf qui a sa propre boucle, ou par `client.portal.call` s'il a un `TestClient` ouvert (accord du formateur, 2026-12-17). → P2 : la fixture Playwright de session laisse une boucle active ; 9 tests verts seuls échouaient en suite complète.
- Un test qui vise un effet différé (point de contrôle, vidage, nettoyage, cache) se place dans la condition où rien d'autre ne le produit à sa place (par exemple une connexion voisine ouverte, qui empêche le point de contrôle de fermeture) ; la mutation qui retire l'effet est rejouée et doit le faire échouer (accord du formateur, 2026-12-17). → T10 : sans connexion voisine, la fermeture de la dernière connexion vidait le journal et la purge sans point de contrôle passait.
- Tout commit se fait par chemins explicites : `git add <liste>` puis `git commit -m "…" -- <liste>`, jamais `git commit` seul (l'index est partagé entre agents). Une copie de mutation est créée puis vérifiée avant la première modification (fichier témoin présent, module `app` importé depuis la copie et non depuis le dépôt) ; le script s'arrête si la vérification échoue (accord du formateur, 2026-12-22) ; la vérification est faite par la commande même qui joue les tests (`python -m pytest`, jamais le binaire `pytest`, qui importe le dépôt par l'installation éditable) (accord du formateur, 2026-12-24). → c4e0062 (« M6 ») a embarqué le travail de M2 déjà indexé ; M8 a muté `app/db.py` dans l'arbre de travail, faute de copie (`rsync` absent) ; R7f : `.venv/bin/pytest` lancé dans une copie importait `app` du dépôt.
- Une correction de déni de service est acceptée sur la mesure du scénario qui l'a révélée, rejouée sur le code corrigé et sur l'ancien code (même script, mêmes paramètres) ; une constante de sécurité que les tests remplacent a un test de sa valeur et un test sans remplacement (accord du formateur, 2026-12-22). → R7a : M1 conforme à sa fiche, émargement toujours bloqué 16 s par un flot de connexions ; délai de 30 s non détecté (m1b).
- Une borne de concurrence (places, sémaphore, file d'attente) n'est prise qu'une fois la requête entièrement reçue, lue avec un délai total et une taille maximale ; sinon des clients qui n'envoient rien la tiennent sans rien coûter. Toute borne de ce type a un test « corps jamais envoyé » et un test « corps envoyé goutte à goutte », et sa mesure L4 les rejoue sur un vrai serveur (accord du formateur, 2026-12-22). → R7b : 4 connexions sans corps bloquaient sans limite la connexion, le changement de mot de passe et la sortie du kiosque (M1b).
- Le témoin pytester d'une garde de test vit dans un fichier où cette garde n'est pas automatique (comme `tests/test_hygiene_sortie.py`) ; aucun test ne neutralise une garde par `caplog.clear()` ou `capsys.readouterr()` (accord du formateur, 2026-12-23). → R7c : dans `tests/securite/`, le `caplog.clear()` du témoin de M3c efface aussi une fuite réelle journalisée avant lui (mutation c07 survivante).
- La mesure L4 d'un flot place le client témoin sur une connexion séparée de celle des attaquants, sur une machine sans autre suite de tests en cours, et cite l'ancien code mesuré par le même script, qui doit rester dégradé ; une mesure à client partagé n'est qu'une borne supérieure (accord du formateur, 2026-12-23). → R7c : pics de 2,27 s attribués à M1c, dus à la file du client httpx partagé et à la charge ; avec un client séparé, 0,10 s au plus contre 2,3 à 3,2 s pour cbdbe48.
- Tout `noqa`, dans `app/` comme dans `tests/`, nomme la règle et porte sa raison sur la ligne (`# noqa: CODE - raison`) (accord du formateur, 2026-12-23). → LINT-3 : deux `noqa: BLE001` nus dans les tests, dont une capture de `BaseException`.
- Un chemin exempté d'une protection (contrôle d'hôte, CSRF, salle d'attente) a un test qui montre que sa réponse ne dépend pas de l'entrée que la protection contrôle (accord du formateur, 2026-12-23). → R7c : `/sante` pouvait renvoyer l'hôte reçu sans qu'aucun test échoue (h08).
- Un cookie nouveau dont dépend une protection (préfixe `__Host-`, `Secure`, `SameSite`) a un test e2e permanent qui vérifie que le navigateur réel le conserve, le renvoie et ne l'expose pas au script ; un essai jetable ne suffit pas (accord du formateur, 2026-12-24). → R7d : `__Host-appareil` (M9) vérifié par un seul essai jetable ; un attribut refusé par le navigateur rendrait la fonction inopérante, suite verte.
- Une exemption de limitation (appareil reconnu, liste d'adresses) a son propre compteur, et ni ses échecs ni ses succès ne modifient les compteurs qu'elle exempte ; un test le vérifie dans les deux sens (un tiers reste bloqué après un succès exempté, l'exempté qui échoue ne bloque pas les autres) (accord du formateur, 2026-12-24). → R7d : un succès par l'appareil reconnu rendait 5 essais à l'attaquant ; un candidat au kiosque bloquait tous les autres appareils.
- Une assertion « rien n'est écrit » ou « rien n'est compté » porte sur tout l'état concerné (toute la table), pas sur la seule partie que le chemin attendu écrirait ; quand une fixture change d'état (cookie, session, réglage), les assertions négatives des tests qui l'utilisent sont relues (accord du formateur, 2026-12-24). → R7e : des assertions « compteur du compte vide » du kiosque étaient devenues vraies à vide quand le client de la fixture est devenu un appareil reconnu (M9).
- Une limite posée aussi par le frontal (taille du corps, délais) y est réglée au-dessus de celle de l'application, qui seule répond avec sa page française ; un test borne les deux valeurs (accord du formateur, 2026-12-24). Une limite que seul le frontal pose (délai de lecture du corps sur une route sans salle d'attente) est un écart : l'application pose la sienne, plus courte, et un essai à travers le frontal le vérifie route par route (accord du formateur, 2026-12-24). → M12 : `max_size 512KiB` et `read_body 10s` dans Caddy remplaçaient les pages 413 et 408 par des réponses vides. ; M10 (P3) : signature envoyée en plus de 15 s, réponse 499 vide de Caddy, que `handle_errors` n'attrape pas.
- Un tableau de messages du README (code, texte, que faire) nomme pour chaque texte la condition qui le produit et le composant qui répond (middleware, route, frontal), relevés dans le code, ordre des middlewares compris ; un essai rejoue chaque ligne (accord du formateur, 2026-12-25). → M10b (E2, E3) : un 413 au-delà de 512 Kio servi par le middleware extérieur avant la salle d'attente, un 403 du jeton de formulaire distinct de celui de l'origine ; R7i : la ligne M15 du §7 restée aux valeurs d'avant la vague C.
- Une commande du README qui applique un réglage est rejouée sur un service déjà en marche, après une modification réelle du fichier (en place et par remplacement), avec un effet observable (statut, page) ; un service neuf ne prouve rien (accord du formateur, 2026-12-24). → M10 (D1) : `docker compose up -d` ne relit pas `emargement.toml` ; la consigne venait d'une fiche d'Opus et de M7.
- Un fichier de dépendances figées (`contraintes*.txt`) est vérifié pour chaque plateforme d'installation que le README annonce (`pip download --platform <étiquette> --python-version <version> --only-binary=:all: --require-hashes --no-deps -r <fichier>`), à chaque mise à jour ; le README nomme ces plateformes et seulement elles (accord du formateur, 2026-12-24). → R7g : `argon2-cffi-bindings` 26.2.0 sans roue Intel pour macOS, installation impossible sur un Mac Intel, suite entièrement verte sous Linux.
- Un agent ne modifie que les fichiers de sa tâche : s'il doit en toucher un autre, il s'arrête et le signale avant dans `docs/blocages.md`, jamais après coup. → E5 a modifié une garde hors de sa liste ; en parallèle, deux agents auraient écrit le même fichier.
- Un point hors liste qui ne bloque pas le reste de la tâche est signalé dans `docs/blocages.md` avant toute modification, puis laissé de côté ; l'agent termine les parties de sa liste qui n'en dépendent pas et le rappelle dans son rapport ; il s'arrête si le reste en dépend (accord du formateur, 2026-12-22). → M3 : HSTS et liste des interdits signalés, reste de la tâche livré sans fichier hors liste.
- Un défaut constaté en navigateur est rapporté avec l'URL, l'ordre exact des actions, l'état de l'onglet (ouvert avant ou après l'action) et les événements effectivement reçus ; il est rejoué sur un parcours neuf avant tout correctif, et un comportement propre à l'émulation n'est pas un défaut. → H4 : faux « déjà émargé » (onglet ouvert avant la signature) ; T4 : clic supprimé par Chromium après un tracé tactile CDP trop rapide.
- Un essai jetable (test, script, page) vit hors du dépôt (scratchpad, `--rootdir`), jamais sous `tests/` ; tout commit, intermédiaire compris (y compris ceux qu'exige le hook d'arrêt), ajoute nommément les fichiers de sa tâche (`git add <liste>`), jamais `git commit -a` ni `git add -A` tant qu'un autre agent travaille dans l'arbre (accord du formateur, 2026-12-17). → b346f5c (« X2c ») a embarqué l'essai jetable et le travail en cours de X1b.
- Une donnée de test qui vise une fuite a la forme réelle la plus courante (photo de téléphone : JPEG sans densité JFIF, EXIF complet), pas seulement une forme qui porte la donnée sensible ; et elle n'est pas fabriquée par une bibliothèque qui journalise ce qu'elle écrit (octets écrits à la main) (accord du formateur, 2026-12-17). → R5b : `dpi=(300, 300)` masquait la journalisation de l'EXIF par Pillow à l'ouverture ; T8 : Pillow journalise en DEBUG l'EXIF qu'il écrit.
- Tout refus qu'un usage normal peut provoquer (fichier trop lourd, champ invalide) dit quoi faire et offre un chemin de retour ; une page d'erreur du middleware ne reprend aucune donnée de la requête et ne choisit son texte que parmi des constantes (accord du formateur, 2026-12-17). → T8 : une photo de cachet de plus de 512 Kio menait à une page 413 sans limite ni lien (corrigé par C9).

Organisation des agents, escalade et journal : voir docs/organisation.md.