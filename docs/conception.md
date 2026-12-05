# Conception — Application d'émargement (v1)

Rédigé par opus-architecte (étape 1 : conception, aucun code).
Référence : `CLAUDE.md`, `docs/organisation.md`.
Statut : **à valider par le formateur** pour les points listés en section 10.

Convention : chaque décision est suivie de « → » et de sa justification en une ligne.

---

## 0. Principes directeurs

- Simplicité d'abord : une application FastAPI unique, SQLite, rendu serveur Jinja2, JavaScript limité au canvas de signature.
  → Moins de surface d'attaque et maintenance possible par une seule personne.
- Les règles métier sont portées **à la fois** par le serveur et, quand c'est possible, par des contraintes SQL.
  → La base reste cohérente même en cas de bogue applicatif ou de requêtes concurrentes.
- Aucun stockage de donnée personnelle hors de la liste CLAUDE.md (nom, prénom, signature, date, présence).
  → Minimisation RGPD.
- Tout ce qui dépend de l'heure passe par une horloge injectable (`horloge.maintenant()`).
  → Les tests de fenêtre QR, d'expiration de session et de blocage sont déterministes.

---

## 1. Architecture des dossiers

```
formation/
├── CLAUDE.md
├── README.md                     # installation, variables d'environnement, lancement, purge planifiée (Haiku)
├── LICENSE
├── pyproject.toml                # dépendances figées par plage de versions, config pytest
├── .env.exemple                  # NOMS des variables uniquement, aucune valeur secrète
├── .gitignore                    # .env, data/, *.sqlite3, __pycache__, .pytest_cache
├── data/                         # (non versionné) fichier SQLite, droits 600
├── app/
│   ├── __init__.py
│   ├── main.py                   # fabrique create_app() : middlewares, routes, static, templates, purge au démarrage
│   ├── config.py                 # lecture et validation des variables d'environnement (refus de démarrer si invalide)
│   ├── db.py                     # connexion sqlite3 (PRAGMA), init du schéma, transaction, dépendance FastAPI
│   ├── schema.sql                # DDL complet (tables, contraintes, index)
│   ├── horloge.py                # maintenant() en UTC + conversion fuseau local (zoneinfo), remplaçable en test
│   ├── cli.py                    # python -m app.cli : init-formateur, debloquer-connexion, purger
│   ├── securite/
│   │   ├── __init__.py
│   │   ├── mots_de_passe.py      # hachage/vérification argon2id, rehash, hash factice anti-énumération
│   │   ├── sessions.py           # création, lecture, rotation, expiration, suppression des sessions en base
│   │   ├── csrf.py               # jeton synchroniseur (session) + jetons signés HMAC (connexion, émargement)
│   │   ├── limitation.py         # comptage des échecs de connexion, blocage temporaire
│   │   ├── dependances.py        # dépendances FastAPI : formateur_requis, verifier_csrf
│   │   └── entetes.py            # middleware : en-têtes HTTP de sécurité, limite de taille des requêtes, contrôle Origin
│   ├── modeles/                  # accès aux données (SQL paramétré uniquement)
│   │   ├── __init__.py
│   │   ├── formateur.py
│   │   ├── formations.py
│   │   ├── demi_journees.py
│   │   ├── candidats.py
│   │   ├── jetons_qr.py
│   │   └── emargements.py
│   ├── services/                 # logique métier sans HTTP
│   │   ├── __init__.py
│   │   ├── fenetre.py            # calcul de la fenêtre de 60 min d'une demi-journée
│   │   ├── emargement.py         # vérification jeton + fenêtre + appartenance + enregistrement
│   │   ├── signatures.py         # validation et ré-encodage PNG
│   │   ├── qr.py                 # génération du jeton et de l'image QR (SVG)
│   │   ├── pdf.py                # rendu HTML -> PDF des feuilles
│   │   └── purge.py              # suppression des formations de plus de 5 ans + nettoyage technique
│   ├── routes/
│   │   ├── __init__.py
│   │   ├── auth.py               # /connexion, /deconnexion
│   │   ├── tableau_de_bord.py    # /formateur
│   │   ├── formations.py         # /formateur/formations...
│   │   ├── demi_journees.py      # /formateur/demi-journees..., QR
│   │   ├── candidats.py          # /formateur/candidats...
│   │   ├── emargements.py        # /formateur/emargements... (modification, image de signature)
│   │   ├── exports.py            # PDF
│   │   └── public.py             # /e/{jeton}... (émargement candidat)
│   ├── templates/
│   │   ├── base.html             # gabarit commun, aucun script ni style en ligne
│   │   ├── erreur.html           # page d'erreur générique (404, 403, 410, 429)
│   │   ├── connexion.html
│   │   ├── formateur/            # tableau_de_bord, formation, formulaires, demi_journee, qr
│   │   ├── public/               # liste_noms, signer, confirmation, fermee
│   │   └── pdf/                  # feuille_demi_journee.html, feuille_formation.html
│   └── static/
│       ├── css/style.css         # style sobre (Haiku)
│       └── js/signature.js       # canvas tactile/souris -> PNG (seul JS de l'application)
└── tests/
    ├── conftest.py               # app de test, base temporaire, horloge figée, client connecté, helpers CSRF
    ├── test_config.py
    ├── test_db.py                # PRAGMA, contraintes, cascades (couvre schema.sql)
    ├── test_horloge.py
    ├── test_cli.py
    ├── test_main.py              # liste des routes protégées, en-têtes, 404 génériques
    ├── securite/
    │   ├── test_mots_de_passe.py
    │   ├── test_sessions.py
    │   ├── test_csrf.py
    │   ├── test_limitation.py
    │   ├── test_dependances.py
    │   └── test_entetes.py
    ├── modeles/
    │   ├── test_formateur.py  test_formations.py  test_demi_journees.py
    │   ├── test_candidats.py  test_jetons_qr.py   test_emargements.py
    ├── services/
    │   ├── test_fenetre.py  test_emargement.py  test_signatures.py
    │   ├── test_qr.py       test_pdf.py         test_purge.py
    └── routes/
        ├── test_auth.py  test_tableau_de_bord.py  test_formations.py  test_demi_journees.py
        ├── test_candidats.py  test_emargements.py  test_exports.py  test_public.py
```

Décisions :
- Arborescence de tests miroir de `app/`, un fichier `test_<module>.py` par module. → Respect de la convention « un fichier de tests par module » et repérage immédiat.
- Séparation `modeles/` (SQL) / `services/` (règles) / `routes/` (HTTP). → Les règles de sécurité (fenêtre, double signature) sont testables sans HTTP et ne sont écrites qu'une fois.
- Pas de dossier `scripts/` : la purge et l'initialisation passent par `app/cli.py`. → Un seul point d'entrée, qui réutilise la config et la base de l'application.
- `schema.sql` en fichier SQL lisible plutôt que généré. → Les contraintes sont relisibles par Opus d'un coup d'œil.

---

## 2. Modèle de données (SQLite)

### 2.1 Réglages de connexion (dans `db.py`, à chaque connexion)

| Réglage | Valeur | Justification |
|---|---|---|
| `PRAGMA foreign_keys` | `ON` | Désactivé par défaut dans SQLite ; sans lui, aucune cascade ni clé étrangère n'est appliquée. |
| `PRAGMA secure_delete` | `ON` | Les données purgées sont écrasées dans le fichier, pas seulement marquées libres (RGPD). |
| `PRAGMA journal_mode` | `WAL` | Lectures concurrentes pendant une écriture (plusieurs candidats signent en même temps). |
| `PRAGMA busy_timeout` | `5000` | Évite les erreurs « database is locked » lors de signatures simultanées. |
| Tables `STRICT` | oui | Typage strict : un texte ne peut pas être stocké dans une colonne INTEGER. Exige SQLite ≥ 3.37, vérifié au démarrage. |
| `detect_types` | non utilisé | Dates stockées en texte ISO et converties explicitement. → Pas de conversion implicite surprenante. |

Formats : dates `TEXT 'AAAA-MM-JJ'` (heure locale du lieu de formation), heures `TEXT 'HH:MM'`, horodatages techniques `INTEGER` (secondes Unix UTC).
→ Les dates métier sont « murales » (ce que voit le formateur) ; les horodatages techniques n'ont pas d'ambiguïté de fuseau.

### 2.2 Tables métier

```sql
CREATE TABLE formations (
    id          INTEGER PRIMARY KEY,
    nom         TEXT NOT NULL CHECK (length(trim(nom)) BETWEEN 1 AND 200),
    date_debut  TEXT NOT NULL CHECK (date(date_debut) IS date_debut),
    date_fin    TEXT NOT NULL CHECK (date(date_fin) IS date_fin),
    CHECK (date_fin >= date_debut)
) STRICT;
CREATE INDEX idx_formations_date_fin ON formations(date_fin);          -- purge

CREATE TABLE demi_journees (
    id           INTEGER PRIMARY KEY,
    formation_id INTEGER NOT NULL REFERENCES formations(id) ON DELETE CASCADE,
    date         TEXT NOT NULL CHECK (date(date) IS date),
    creneau      TEXT NOT NULL CHECK (creneau IN ('matin', 'apres_midi')),
    heure_debut  TEXT NOT NULL CHECK (heure_debut GLOB '[0-2][0-9]:[0-5][0-9]'
                                      AND heure_debut <= '23:59'),
    UNIQUE (formation_id, date, creneau),   -- une seule demi-journée « matin » par jour et par formation
    UNIQUE (formation_id, id)               -- cible des clés étrangères composites
) STRICT;

CREATE TABLE candidats (
    id           INTEGER PRIMARY KEY,
    formation_id INTEGER NOT NULL REFERENCES formations(id) ON DELETE CASCADE,
    nom          TEXT NOT NULL CHECK (length(trim(nom)) BETWEEN 1 AND 100),
    prenom       TEXT NOT NULL CHECK (length(trim(prenom)) BETWEEN 1 AND 100),
    UNIQUE (formation_id, id)
) STRICT;
CREATE INDEX idx_candidats_formation ON candidats(formation_id, nom, prenom);

CREATE TABLE jetons_qr (
    id              INTEGER PRIMARY KEY,
    demi_journee_id INTEGER NOT NULL UNIQUE REFERENCES demi_journees(id) ON DELETE CASCADE,
    jeton           TEXT NOT NULL UNIQUE CHECK (length(jeton) = 43),   -- token_urlsafe(32)
    cree_le         INTEGER NOT NULL
) STRICT;

CREATE TABLE emargements (
    id              INTEGER PRIMARY KEY,
    formation_id    INTEGER NOT NULL,
    demi_journee_id INTEGER NOT NULL,
    candidat_id     INTEGER NOT NULL,
    signature_png   BLOB NOT NULL CHECK (
                        length(signature_png) BETWEEN 67 AND 102400
                        AND substr(signature_png, 1, 8) = X'89504E470D0A1A0A'),
    UNIQUE (candidat_id, demi_journee_id),                                 -- pas de double signature
    FOREIGN KEY (formation_id, demi_journee_id)
        REFERENCES demi_journees(formation_id, id) ON DELETE CASCADE,
    FOREIGN KEY (formation_id, candidat_id)
        REFERENCES candidats(formation_id, id) ON DELETE CASCADE
) STRICT;
CREATE INDEX idx_emargements_demi_journee ON emargements(demi_journee_id);
```

Décisions :
- **Présence = existence d'une ligne dans `emargements`**, signature obligatoire (`NOT NULL`). → Présence binaire garantie par construction ; une absence est l'absence de ligne, donc une case vide sur la feuille, et il est impossible de « marquer présent » sans signature.
- `UNIQUE (candidat_id, demi_journee_id)`. → La double signature est refusée par la base même en cas de deux requêtes simultanées.
- Clés étrangères composites `(formation_id, …)`. → Un candidat ne peut pas émarger sur une demi-journée d'une autre formation (règle d'appartenance exprimée en contrainte, protège contre la manipulation d'identifiants dans l'URL).
- `CHECK` sur les octets magiques et la taille de la signature. → Dernier filet si la validation applicative est contournée par un bogue.
- **Pas d'horodatage de signature** dans `emargements`. → CLAUDE.md exclut l'heure d'arrivée ; la date vient de la demi-journée (voir point ouvert Q4).
- Table `jetons_qr` séparée, 1-1 avec la demi-journée (`UNIQUE demi_journee_id`). → Permet la régénération d'un jeton compromis sans toucher à la demi-journée.
- Jeton stocké en clair. → Le formateur doit pouvoir réafficher le même QR ; le jeton n'a de valeur que 60 minutes et la base est déjà la donnée la plus sensible (signatures).
- Pas de `UNIQUE (formation_id, nom, prenom)` sur les candidats. → Des homonymes réels existent ; l'application avertit le formateur (point ouvert Q5).
- Contrôle « date de la demi-journée comprise entre date_debut et date_fin » fait côté application (pas de trigger). → Une contrainte inter-tables nécessiterait des triggers, plus difficiles à maintenir ; l'impact d'une incohérence est faible.

### 2.3 Tables techniques (sécurité)

```sql
CREATE TABLE formateur (
    id                INTEGER PRIMARY KEY CHECK (id = 1),   -- compte unique
    identifiant       TEXT NOT NULL UNIQUE CHECK (length(identifiant) BETWEEN 3 AND 64),
    mot_de_passe_hash TEXT NOT NULL CHECK (mot_de_passe_hash LIKE '$argon2id$%')
) STRICT;

CREATE TABLE sessions (
    jeton_hash        TEXT PRIMARY KEY,          -- SHA-256 hex du jeton du cookie, jamais le jeton lui-même
    formateur_id      INTEGER NOT NULL REFERENCES formateur(id) ON DELETE CASCADE,
    csrf              TEXT NOT NULL,             -- jeton CSRF synchroniseur de la session
    cree_le           INTEGER NOT NULL,
    derniere_activite INTEGER NOT NULL,
    expire_le         INTEGER NOT NULL           -- expiration absolue
) STRICT;
CREATE INDEX idx_sessions_expire ON sessions(expire_le);

CREATE TABLE tentatives_connexion (
    id      INTEGER PRIMARY KEY,
    cle     TEXT NOT NULL,       -- 'ip:' || HMAC(IP) ou 'compte:' || HMAC(identifiant normalisé)
    instant INTEGER NOT NULL
) STRICT;
CREATE INDEX idx_tentatives_cle_instant ON tentatives_connexion(cle, instant);
```

Décisions :
- `CHECK (id = 1)` sur `formateur`. → Le « compte unique » de CLAUDE.md est garanti par la base.
- Sessions en base avec hachage du jeton. → Une fuite de la base ne permet pas de reprendre une session active.
- Aucune IP, aucun user-agent dans `sessions`. → Minimisation ; inutile pour un compte unique.
- IP et identifiant **hachés par HMAC** (clé secrète) dans `tentatives_connexion`, conservés 24 h maximum. → Nécessaires au blocage, mais ce sont des données personnelles : on ne garde qu'une empreinte non réversible et de courte durée (écart signalé en section 10).

### 2.4 Purge à 5 ans

- Critère : une formation est supprimée quand `date_fin < (date du jour locale − 5 ans)` ; le seuil est calculé en Python (29 février → 28 février).
  → La règle CLAUDE.md est « 5 ans après la fin de la formation » ; `date_fin` est la seule source de vérité.
- Mécanisme : `DELETE FROM formations WHERE date_fin < ?` dans une transaction ; les cascades suppriment demi-journées, jetons QR, candidats et émargements (signatures comprises).
  → Une seule requête, aucune donnée orpheline possible grâce aux clés étrangères.
- `secure_delete=ON` puis `PRAGMA wal_checkpoint(TRUNCATE)`. → Les octets supprimés ne restent ni dans le fichier principal ni dans le journal WAL.
- Nettoyage technique dans la même commande : sessions expirées, tentatives de plus de 24 h.
- Déclenchement : `python -m app.cli purger` planifié quotidiennement (cron / tâche planifiée), **et** exécution au démarrage de l'application.
  → En usage local, le poste du formateur n'est pas allumé en permanence : la purge au démarrage garantit qu'elle a lieu au moins à chaque utilisation.
- Journal : uniquement le nombre de formations supprimées, jamais de nom. → Logs sans données personnelles.
- Limite : la purge n'atteint pas les sauvegardes éventuelles du fichier SQLite (point ouvert Q8).

---

## 3. Routes

Légende accès : **P** = public ; **Q** = public avec jeton QR valide (fenêtre ouverte) ; **F** = formateur authentifié.
Toutes les routes **F** passent par la dépendance `formateur_requis` ; toute méthode POST passe par `verifier_csrf`.
Méthodes : uniquement GET et POST (formulaires HTML) → pas de JavaScript nécessaire pour PUT/DELETE.

| # | Méthode | Chemin | Rôle | Accès | CSRF | Étape 2 |
|---|---|---|---|---|---|---|
| 1 | GET | `/` | Redirige vers `/formateur` (ou `/connexion`) | P | — | ✔ |
| 2 | GET | `/connexion` | Formulaire de connexion | P | (émet le jeton) | ✔ |
| 3 | POST | `/connexion` | Vérifie identifiant/mot de passe, limitation, crée la session | P | oui (signé) | ✔ |
| 4 | POST | `/deconnexion` | Supprime la session en base et le cookie | F | oui | ✔ |
| 5 | GET | `/formateur` | Tableau de bord : liste des formations | F | — | ✔ (page minimale) |
| 6 | GET | `/formateur/formations/nouvelle` | Formulaire de création | F | — | |
| 7 | POST | `/formateur/formations` | Crée une formation | F | oui | |
| 8 | GET | `/formateur/formations/{id}` | Détail : demi-journées, candidats | F | — | |
| 9 | GET | `/formateur/formations/{id}/modifier` | Formulaire de modification | F | — | |
| 10 | POST | `/formateur/formations/{id}/modifier` | Enregistre la modification | F | oui | |
| 11 | POST | `/formateur/formations/{id}/supprimer` | Supprime la formation (cascade), avec confirmation | F | oui | |
| 12 | POST | `/formateur/formations/{id}/demi-journees` | Ajoute une demi-journée (crée son jeton QR) | F | oui | |
| 13 | GET | `/formateur/demi-journees/{id}` | Détail : liste présents/absents | F | — | |
| 14 | GET | `/formateur/demi-journees/{id}/modifier` | Formulaire | F | — | |
| 15 | POST | `/formateur/demi-journees/{id}/modifier` | Enregistre | F | oui | |
| 16 | POST | `/formateur/demi-journees/{id}/supprimer` | Supprime (cascade émargements et jeton) | F | oui | |
| 17 | GET | `/formateur/demi-journees/{id}/qr` | Page d'affichage du QR (grand format + URL + horaires de validité) | F | — | |
| 18 | GET | `/formateur/demi-journees/{id}/qr.svg` | Image SVG du QR | F | — | |
| 19 | POST | `/formateur/demi-journees/{id}/qr/regenerer` | Remplace le jeton (l'ancien QR devient invalide) | F | oui | |
| 20 | POST | `/formateur/formations/{id}/candidats` | Ajoute un candidat (nom, prénom) | F | oui | |
| 21 | GET | `/formateur/candidats/{id}/modifier` | Formulaire | F | — | |
| 22 | POST | `/formateur/candidats/{id}/modifier` | Enregistre | F | oui | |
| 23 | POST | `/formateur/candidats/{id}/supprimer` | Supprime le candidat (cascade émargements) | F | oui | |
| 24 | POST | `/formateur/emargements/{id}/supprimer` | « Marquer absent » : supprime l'émargement | F | oui | |
| 25 | GET | `/formateur/emargements/{id}/signature.png` | Image de la signature (formateur uniquement) | F | — | |
| 26 | GET | `/formateur/demi-journees/{id}/candidats/{cid}/signature-assistee` | **Sous réserve Q2** : le candidat signe sur l'appareil du formateur | F | — | |
| 27 | POST | `/formateur/demi-journees/{id}/candidats/{cid}/signature-assistee` | **Sous réserve Q2** : enregistre cette signature | F | oui | |
| 28 | GET | `/formateur/demi-journees/{id}/feuille.pdf` | Export PDF d'une demi-journée | F | — | |
| 29 | GET | `/formateur/formations/{id}/feuilles.pdf` | Export PDF de toute la formation | F | — | |
| 30 | GET | `/e/{jeton}` | Liste des **noms** de la formation (si fenêtre ouverte), sinon page « émargement fermé » sans noms | Q | — | |
| 31 | GET | `/e/{jeton}/candidats/{cid}` | Page de signature (canvas) pour ce nom | Q | (émet le jeton) | |
| 32 | POST | `/e/{jeton}/candidats/{cid}` | Enregistre la signature (contrôles serveur complets) | Q | oui (signé) | |
| 33 | GET | `/e/{jeton}/confirmation` | Confirmation « émargement enregistré » (sans signature, sans nom) | Q | — | |
| 34 | GET | `/static/...` | CSS et `signature.js` | P | — | ✔ (montage) |

Décisions :
- Préfixe `/formateur` pour tout l'espace protégé + test automatique qui parcourt `app.routes` et vérifie que chaque route sous `/formateur` refuse une requête non authentifiée. → Répond à la consigne « vérifier la liste des routes protégées » de façon exécutable.
- Préfixe court `/e/{jeton}` pour le public. → QR moins dense, plus facile à scanner.
- Suppressions et modifications en POST uniquement, jamais en GET. → Un lien piégé ou un préchargement de navigateur ne peut rien modifier.
- Accès non authentifié à une route **F** : GET → 303 vers `/connexion` ; POST → 403. → Ergonomie pour la navigation, refus net pour les actions.
- Jeton inconnu sur `/e/...` : 404 générique identique à n'importe quelle URL inexistante. → Pas d'oracle sur l'existence d'un jeton.
- Pas de route de documentation automatique : `docs_url=None, redoc_url=None, openapi_url=None`. → Ne pas exposer la carte des routes une fois en ligne.
- Pas de route web de changement de mot de passe en v1 : passage par `python -m app.cli init-formateur --reinitialiser`. → Fonction rarement utilisée, la garder hors du web réduit la surface d'attaque (écart signalé, Q10).

---

## 4. Authentification et premier mot de passe

### 4.1 Hachage
- **argon2id** via `argon2-cffi`, `PasswordHasher()` avec les paramètres par défaut de la bibliothèque (profil RFC 9106 « faible mémoire » : `time_cost=3`, `memory_cost=65536` KiB, `parallelism=4`, `hash_len=32`, `salt_len=16`), paramètres repris explicitement dans le code.
  → Algorithme recommandé par l'OWASP et la RFC 9106 ; paramètres explicites pour qu'une montée de version de la bibliothèque ne les change pas silencieusement.
- `check_needs_rehash` après chaque connexion réussie, et re-hachage si nécessaire. → Permet de durcir les paramètres plus tard sans action du formateur.
- Identifiant inconnu : vérification contre un **hash factice** pré-calculé. → Temps de réponse identique, pas d'énumération par chronométrage.
- Au plus 2 vérifications argon2 simultanées (sémaphore). → 64 Mio par vérification : sans limite, un flot de connexions épuise la mémoire.
- Longueur du mot de passe : 12 à 256 caractères, refusé sinon par la CLI. → Robustesse minimale et borne contre les entrées géantes.

### 4.2 Premier mot de passe : commande CLI qui lit des variables d'environnement
- `python -m app.cli init-formateur` lit `FORMATEUR_IDENTIFIANT` et `FORMATEUR_MOT_DE_PASSE_INITIAL`, hache et enregistre le compte ; refuse si un compte existe déjà, sauf avec `--reinitialiser` (qui supprime aussi toutes les sessions).
  → Conforme à CLAUDE.md (secret dans une variable d'environnement), action explicite et ponctuelle : la variable n'a pas besoin d'être présente dans l'environnement du serveur web en fonctionnement.
- Le serveur ne crée **jamais** de compte automatiquement au démarrage ; s'il n'y a pas de compte, `/connexion` affiche « Aucun compte configuré, voir le README ».
  → Évite qu'une variable oubliée dans l'environnement du serveur réinitialise le mot de passe à chaque redémarrage.
- La CLI n'affiche ni ne journalise le mot de passe ; elle rappelle de supprimer la variable après usage.
- `python -m app.cli debloquer-connexion` vide `tentatives_connexion`. → Recours si un attaquant provoque le blocage volontaire du compte unique.

### 4.3 Sessions : session en base, cookie opaque
- Cookie `__Host-session` contenant un jeton aléatoire `secrets.token_urlsafe(32)` (256 bits) ; en base seulement son SHA-256.
  → Choix « session en base » plutôt que cookie signé : déconnexion et expiration réellement effectives côté serveur (un cookie signé volé reste valide jusqu'à expiration), réinitialisation du mot de passe qui coupe toutes les sessions, aucune donnée dans le cookie.
- Attributs : `HttpOnly; Secure; SameSite=Strict; Path=/; Max-Age=28800`, préfixe `__Host-` (interdit `Domain`, impose `Secure` et `Path=/`).
  → Exigences CLAUDE.md, et le préfixe empêche un sous-domaine ou une page HTTP d'écraser le cookie.
- Expiration : **30 min d'inactivité** et **8 h absolues** (contrôlées en base ; `derniere_activite` mise à jour au plus une fois par minute).
  → Une journée de formation tient dans 8 h ; 30 min limite l'exposition d'un poste laissé ouvert (Q9).
- Rotation : un nouveau jeton est **toujours** créé à la connexion ; tout cookie présent avant la connexion est ignoré et sa session supprimée.
  → Empêche la fixation de session.
- Déconnexion : suppression de la ligne en base + cookie expiré.
- Conséquence de `Secure` : en local, le formateur doit accéder à l'interface par `http://localhost` (contexte sûr pour les navigateurs) ou en HTTPS ; via `http://192.168.x.x`, le cookie n'est pas déposé (point ouvert Q6).

### 4.4 Limitation des tentatives
- Par **compte** (HMAC de l'identifiant saisi, normalisé en minuscules) : 5 échecs en 15 min → blocage jusqu'à 15 min après le 5ᵉ échec.
- Par **IP** (HMAC de l'IP) : 20 échecs en 15 min → blocage 15 min.
  → Le seuil par compte suit CLAUDE.md ; le seuil par IP arrête une attaque qui varie les identifiants.
- Pendant un blocage, même le bon mot de passe est refusé (HTTP 429, message générique « Trop de tentatives, réessayez plus tard »), sans calcul argon2.
  → Sinon le blocage ne protège rien ; et on économise le coût du hachage.
- Les identifiants inexistants comptent comme des échecs. → Pas de différence de comportement exploitable pour l'énumération.
- Succès : suppression des échecs de la clé « compte » (pas de la clé IP).
- Stockage en base (`tentatives_connexion`). → Survit à un redémarrage et fonctionne avec plusieurs processus, contrairement à un compteur en mémoire.
- IP : `request.client.host` ; `X-Forwarded-For` n'est pris en compte que si `EMARGEMENT_PROXY_DE_CONFIANCE=1`. → Sinon un attaquant contourne la limitation en forgeant l'en-tête.
- Risque assumé : un attaquant peut bloquer le compte unique en continu (déni de service ciblé) ; recours : `debloquer-connexion`.

### 4.5 CSRF
Deux mécanismes, sans bibliothèque tierce (`hmac`, `secrets`, `hashlib` de la bibliothèque standard) :
1. **Jeton synchroniseur** pour toutes les routes **F** : un jeton aléatoire (256 bits) par session, stocké dans `sessions.csrf`, inséré en champ caché `csrf` de chaque formulaire, comparé par `hmac.compare_digest`.
   → Méthode de référence de l'OWASP quand il existe un état serveur ; on a déjà la table des sessions.
2. **Jeton signé HMAC** pour les formulaires sans session :
   - `/connexion` : « double soumission signée » : cookie `__Host-csrf` aléatoire (SameSite=Strict, 1 h) + champ = HMAC(clé, valeur du cookie).
     → Protège contre la connexion forcée (login CSRF) sans créer de session avant authentification.
   - `/e/{jeton}/candidats/{cid}` : champ = `expiration.HMAC(clé, "emargement|jeton|cid|expiration")`, expiration = fin de fenêtre.
     → Les candidats n'ont pas de cookie (cf. Q6, HTTP en local) ; le jeton est lié au QR et au candidat, donc non réutilisable ailleurs.
- En complément sur toute requête POST : si l'en-tête `Origin` est présent et différent de l'origine de `EMARGEMENT_URL_BASE`, refus 403. → Défense en profondeur peu coûteuse.
- Refus CSRF : 403 avec page d'erreur générique, aucune modification effectuée.

### 4.6 En-têtes HTTP de sécurité (middleware `entetes.py`, toutes les réponses)

| En-tête | Valeur | Justification |
|---|---|---|
| `Content-Security-Policy` | `default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'` | Bloque l'exécution de scripts injectés (XSS) ; aucun script ni style en ligne autorisé. |
| `X-Content-Type-Options` | `nosniff` | Empêche d'interpréter une image comme du HTML/JS. |
| `X-Frame-Options` | `DENY` | Anti-clickjacking pour navigateurs anciens. |
| `Referrer-Policy` | `no-referrer` | Le jeton QR est dans l'URL : il ne doit fuir vers aucun site. |
| `Permissions-Policy` | `camera=(), microphone=(), geolocation=()` | Aucune API sensible n'est nécessaire. |
| `Cross-Origin-Opener-Policy` | `same-origin` | Isolation de la fenêtre. |
| `Cache-Control` | `no-store` sur `/formateur/*`, `/e/*`, `/connexion` | Pas de page avec noms ou signatures dans le cache d'un appareil partagé. |
| `Strict-Transport-Security` | `max-age=31536000` si `EMARGEMENT_HSTS=1` | Activé seulement une fois HTTPS en place, sinon bloque l'accès local. |

- Limite de taille des requêtes : 512 Kio (413 au-delà), contrôlée sur `Content-Length` **et** sur le flux réel. → Une signature valide fait au plus 100 Kio ; tout le reste est abusif.
- Jinja2 avec `autoescape=True` pour tous les gabarits, filtre `|safe` interdit. → Échappement systématique (XSS).

### 4.7 Configuration (variables d'environnement)

| Variable | Rôle | Contrôle au démarrage |
|---|---|---|
| `EMARGEMENT_CLE_SECRETE` | Clé HMAC (CSRF signés, empreintes d'IP/identifiant) | Obligatoire, ≥ 32 octets, sinon refus de démarrer |
| `EMARGEMENT_URL_BASE` | URL publique utilisée dans les QR et le contrôle `Origin` | Obligatoire, schéma http/https |
| `EMARGEMENT_BDD` | Chemin du fichier SQLite | Défaut `data/emargement.sqlite3` |
| `EMARGEMENT_FUSEAU` | Fuseau IANA du lieu de formation | Défaut `Europe/Paris`, validé par `zoneinfo` |
| `EMARGEMENT_PROXY_DE_CONFIANCE` | Lire `X-Forwarded-For` | Défaut `0` |
| `EMARGEMENT_HSTS` | Activer HSTS | Défaut `0` |
| `FORMATEUR_IDENTIFIANT`, `FORMATEUR_MOT_DE_PASSE_INITIAL` | Lues **uniquement** par `init-formateur` | — |

→ Aucun secret dans le dépôt ; `.env.exemple` ne contient que les noms ; `.env` est ignoré par git.
- Journal d'accès d'uvicorn désactivé (`--no-access-log`), remplacé par un journal applicatif qui masque le segment `/e/{jeton}`. → Le journal par défaut écrirait les jetons QR dans les logs.

---

## 5. Jetons QR et fenêtre temporelle

- Génération : `secrets.token_urlsafe(32)` → 256 bits d'aléa, 43 caractères ; au-delà du minimum de 128 bits, pour un coût nul.
- Unicité : `UNIQUE (jeton)` et `UNIQUE (demi_journee_id)` ; en cas (théorique) de collision, nouvelle génération. → Un jeton = une demi-journée, garanti par la base.
- Création : dans la même transaction que la demi-journée. → Pas de demi-journée sans QR.
- Régénération par le formateur (route 19) : l'ancien jeton cesse immédiatement d'être accepté. → Réponse à un QR diffusé hors de la salle.
- Contenu du QR : `{EMARGEMENT_URL_BASE}/e/{jeton}`, image SVG produite par `qrcode` (correction d'erreur M). → SVG net à toutes tailles, sans dépendance d'image supplémentaire.
- **Vérification serveur à chaque requête `/e/...`, et de façon décisive au POST** : jeton existant → fenêtre ouverte → candidat appartenant à la formation de la demi-journée → CSRF signé valide → signature valide → insertion (`UNIQUE` en dernier rempart, conflit → 409 « déjà émargé »).
  → L'ordre évite de traiter une image avant d'avoir vérifié l'autorisation.
- **Fenêtre** : `[début, début + 60 min[` où `début = date + heure_debut` interprétées dans `EMARGEMENT_FUSEAU`, converties en UTC, comparées à `horloge.maintenant()` en UTC.
  → **Hypothèse CLAUDE.md « la fenêtre commence à l'heure de début » toujours à confirmer** (Q1) ; la durée et un éventuel décalage d'ouverture sont des constantes de `services/fenetre.py`, faciles à changer.
- Fuseau : `zoneinfo` (bibliothèque standard) ; changements d'heure gérés automatiquement ; heure ambiguë au passage à l'heure d'hiver (entre 2 h et 3 h) résolue avec `fold=0`. → Cas sans intérêt pratique pour une formation, mais comportement défini.
- Horloge du serveur : doit être synchronisée (NTP), rappelé dans le README. → La fenêtre repose entièrement sur l'heure du serveur, jamais sur celle du téléphone.
- Hors fenêtre : page « Émargement fermé » (avant ou après), **sans la liste des noms**, statut 403. → La liste des noms n'est visible que pendant les 60 minutes.
- Le formateur voit sur la page QR l'heure d'ouverture et de fermeture. → Évite les surprises en salle.

---

## 6. Signatures

- Côté client (`static/js/signature.js`) : canvas de taille interne fixe **600 × 200 px** (indépendante de la densité de l'écran), événements pointeur (tactile + souris), bouton « Effacer », envoi de `canvas.toDataURL("image/png")` dans un champ caché `signature`.
  → Taille fixe = validation serveur simple ; Pointer Events couvre tactile et souris avec un seul code.
- Côté serveur (`services/signatures.py`), dans l'ordre :
  1. Préfixe exact `data:image/png;base64,` ; décodage `base64.b64decode(..., validate=True)`.
  2. Taille décodée ≤ 100 Kio.
  3. Octets magiques PNG `89 50 4E 47 0D 0A 1A 0A`.
  4. `PIL.Image.MAX_IMAGE_PIXELS` abaissé (≈ 1 million) ; ouverture, `format == "PNG"`, dimensions entre 100 × 50 et 1200 × 400, `verify()`, puis réouverture et `load()` complet.
     → Rejette les fichiers tronqués, polyglottes et les « bombes de décompression ».
  5. Signature non vide : au moins 0,2 % de pixels non transparents (seuil à ajuster en test).
     → Évite l'envoi d'une case vide considérée comme « présent ».
  6. **Ré-encodage** : conversion en niveaux de gris avec transparence (`LA`), sauvegarde PNG neuve sans métadonnées ; c'est cette image qui est stockée.
     → Supprime tout bloc ancillaire ou contenu caché ; seuls des pixels sont conservés.
- Stockage : `BLOB` dans `emargements.signature_png` (contrainte `CHECK` taille + octets magiques). → Exigence CLAUDE.md ; la purge supprime la signature avec le reste.
- Rendu :
  - interface formateur : route 25, `Content-Type: image/png`, `nosniff`, `no-store`, `Content-Disposition: inline` ; jamais de rendu dans une page publique.
  - PDF : image injectée en `data:image/png;base64,...` dans le gabarit PDF rendu côté serveur (WeasyPrint sans accès réseau : `url_fetcher` refusant toute URL externe).
    → Le PDF ne dépend d'aucune ressource extérieure et ne peut pas être détourné pour faire des requêtes.
- La signature n'est jamais renvoyée au candidat après envoi (la page de confirmation n'affiche rien de personnel).

---

## 7. Modèle de menaces

| # | Menace | Impact | Mesure(s) | Test(s) associé(s) |
|---|---|---|---|---|
| M1 | Force brute / bourrage d'identifiants sur `/connexion` | Prise de contrôle de toutes les données | argon2id ; 5 échecs/compte et 20/IP sur 15 min → blocage 15 min ; mot de passe ≥ 12 caractères | `test_limitation`, `routes/test_auth` : 5 échecs puis 429 même avec le bon mot de passe ; déblocage après 15 min (horloge simulée) ; blocage par IP en variant les identifiants |
| M2 | Vol de session (XSS, réseau, poste partagé) | Accès formateur | Cookie `HttpOnly`, `Secure`, `SameSite=Strict`, `__Host-` ; CSP ; expiration 30 min / 8 h ; `no-store` ; hachage du jeton en base | `test_sessions` : attributs du cookie, base ne contient pas le jeton, session expirée refusée, cookie réutilisé après déconnexion refusé |
| M3 | Fixation de session | Accès formateur | Nouveau jeton à chaque connexion, cookie antérieur ignoré et supprimé | `test_sessions` : cookie forgé avant connexion ≠ cookie après, ancien jeton inutilisable |
| M4 | CSRF | Modification/suppression de données à l'insu du formateur ; signature forcée | Jeton synchroniseur (F), jetons HMAC signés (connexion, émargement), SameSite=Strict, contrôle `Origin`, POST uniquement pour les modifications | `test_csrf` + pour chaque route POST : sans jeton → 403, jeton faux → 403, jeton d'une autre session → 403, `Origin` étranger → 403 ; aucune modification en base |
| M5 | XSS (nom de candidat ou de formation piégé) | Vol de session, défiguration, PDF piégé | Autoescape Jinja2, pas de `|safe`, CSP sans `unsafe-inline`, JS en fichier statique uniquement | Candidat nommé `<script>alert(1)</script>` : apparaît échappé sur toutes les pages et dans le HTML du PDF ; en-tête CSP présent |
| M6 | Injection SQL | Lecture/suppression de toute la base | `sqlite3` avec paramètres `?` uniquement ; revue Opus ; test de garde | Nom `Robert'); DROP TABLE candidats;--` stocké tel quel ; test qui recherche les `execute(f"`, `%` ou `+` dans les appels SQL de `app/` |
| M7 | Rejeu/partage du QR hors fenêtre (photo envoyée, QR d'hier) | Émargement frauduleux hors présence | Fenêtre de 60 min vérifiée au POST avec l'heure serveur ; régénération possible ; liste des noms masquée hors fenêtre | `test_fenetre`, `test_public` : 1 min avant → refus ; à 0 et 59 min 59 s → accepté ; à 60 min → refus ; ancien jeton après régénération → 404 |
| M8 | Double signature | Fausse donnée de présence | Contrôle serveur + `UNIQUE (candidat_id, demi_journee_id)` | Deuxième POST → 409 et une seule ligne ; insertion SQL directe en double → `IntegrityError` |
| M9 | Usurpation : un candidat signe pour un autre (présent ou absent), y compris à distance avec une photo du QR | Feuille d'émargement fausse | **Partiellement mitigée seulement** : fenêtre courte ; le vrai candidat qui tente de signer voit « déjà émargé » et alerte le formateur ; le formateur compare le nombre de signatures aux présents et peut supprimer un émargement. **Non mitigé** : rien n'empêche techniquement quelqu'un de choisir un autre nom pendant la fenêtre. QR tournant, identification individuelle ou géolocalisation sont hors périmètre v1 (Q3) | Test : la tentative sur un nom déjà émargé renvoie 409 sans révéler la signature |
| M10 | Fuite des signatures via les pages publiques | Atteinte aux données personnelles, réutilisation de signatures | Pages publiques : noms uniquement ; image de signature servie seulement sur route F ; confirmation sans contenu ; pas d'indication « a signé » dans la liste | `test_public` : les réponses `/e/...` ne contiennent ni `data:image`, ni `signature.png`, ni octets PNG ; route 25 sans session → refus |
| M11 | Upload malveillant (fichier non PNG, polyglotte, bombe, image énorme) | Exécution de code via bibliothèque d'image, saturation | Décodage base64 strict, taille, octets magiques, Pillow avec limite de pixels, `verify()` + `load()`, ré-encodage, `CHECK` SQL ; jamais servi autrement qu'en `image/png` + `nosniff` | `test_signatures` : JPEG, GIF, SVG, HTML, PNG tronqué, PNG 10000×10000, PNG > 100 Kio, base64 invalide, image vide → tous refusés |
| M12 | Énumération (comptes, jetons, candidats, identifiants numériques) | Préparation d'attaques, fuite de noms | Message et temps identiques pour identifiant inconnu/mot de passe faux ; jetons 256 bits ; 404 générique ; clés étrangères composites (un `cid` d'une autre formation est rejeté) ; noms visibles seulement avec jeton et pendant la fenêtre | Identifiant inconnu vs mot de passe faux : même statut et même corps ; `/e/{jeton}/candidats/{cid_autre_formation}` → 404 ; jeton aléatoire → 404 |
| M13 | Fuite de secrets (clé, mot de passe initial, base) | Compromission complète | Variables d'environnement uniquement ; `.env` et `data/` ignorés par git ; refus de démarrer sans clé suffisante ; aucun secret dans les logs ; fichier SQLite en droits 600 | `test_config` : clé absente/courte → erreur ; test qui vérifie que `.gitignore` contient `.env` et `data/` ; caplog ne contient ni mot de passe ni clé |
| M14 | Logs contenant des données personnelles ou des jetons | Non-conformité RGPD, fuite de jetons | Journal d'accès uvicorn désactivé ; journal applicatif sans nom, prénom, identifiant, IP en clair ni jeton ; purge journalise un nombre | caplog pendant connexion, émargement, purge : absence du nom, du prénom, de l'identifiant, du mot de passe, du jeton |
| M15 | Déni de service basique | Émargement impossible pendant la fenêtre | Limite de 512 Kio par requête ; sémaphore argon2 ; limitation des connexions ; Pillow borné ; en ligne : limitation de débit au niveau du proxy inverse (hors code) | Requête de 1 Mio → 413 ; `Content-Length` mensonger → 413 |
| M16 | Absence de HTTPS | Interception du cookie, des signatures, du mot de passe | Cookie `Secure` ; HTTPS obligatoire à la mise en ligne (proxy inverse avec TLS) ; HSTS activable ; en local voir Q6 | Test : cookie porte `Secure` ; HSTS présent quand activé |
| M17 | Clickjacking | Actions formateur détournées | `frame-ancestors 'none'`, `X-Frame-Options: DENY` | `test_entetes` |
| M18 | Fuite du jeton QR par l'en-tête Referer | Utilisation du QR par un tiers | `Referrer-Policy: no-referrer`, aucune ressource externe | `test_entetes` |
| M19 | Données conservées au-delà de 5 ans | Non-conformité RGPD | Purge en cascade quotidienne et au démarrage, `secure_delete` | `test_purge` : formation terminée il y a 5 ans + 1 jour supprimée avec candidats/émargements ; à 5 ans − 1 jour conservée ; 29 février |
| M20 | Accès d'un candidat à l'interface formateur | Accès aux signatures | Toutes les routes `/formateur/*` protégées par dépendance commune | `test_main` : parcours automatique de `app.routes` |

---

## 8. Dépendances

| Bibliothèque | Usage | Justification |
|---|---|---|
| `fastapi` | Framework web | Imposé par la stack CLAUDE.md. |
| `uvicorn` (sans extras `[standard]`) | Serveur ASGI | Nécessaire pour lancer FastAPI ; les extras (uvloop, watchfiles…) n'apportent rien ici. |
| `jinja2` | Gabarits HTML et PDF | Imposé par la stack ; autoescape. |
| `python-multipart` | Lecture des formulaires | Requis par FastAPI pour `Form(...)`. |
| `argon2-cffi` | Hachage argon2id | Imposé par la règle de sécurité ; implémentation de référence. |
| `qrcode` | Génération du QR (SVG) | Imposé par la stack. |
| `pillow` | Validation et ré-encodage des PNG | Seul moyen fiable de décoder et vérifier une image ; déjà requis par WeasyPrint. |
| `weasyprint` | Export PDF | Réutilise les gabarits Jinja2/CSS (moins de code que ReportLab) ; nécessite Pango installé sur le système (README, Q7). |
| `tzdata` (uniquement sous Windows) | Base des fuseaux pour `zoneinfo` | Windows n'en fournit pas ; inutile sous Linux/macOS. |
| `pytest` (dev) | Tests | Imposé par la stack. |
| `httpx` (dev) | `TestClient` de FastAPI | Requis par le client de test. |

Non retenus : SQLAlchemy (`sqlite3` paramétré suffit pour 8 tables et garde le SQL lisible pour la revue), bibliothèques CSRF/sessions tierces (mécanismes courts, mieux maîtrisés en stdlib), `python-dotenv` (le lancement documenté exporte les variables), `pydantic-settings` (une fonction de lecture suffit).

Versions : Python ≥ 3.11 ; plages de versions dans `pyproject.toml` ; vérification de SQLite ≥ 3.37 au démarrage.

---

## 9. Découpage de l'étape 2 (socle + authentification)

Exécution **séquentielle** des tâches S1 → S2 → S3 (elles partagent `main.py`, `conftest.py`). H1 peut tourner en parallèle de S2/S3 car elle ne touche aucun fichier commun.
Relecture Opus obligatoire après S2 et S3 (authentification, sessions).

### S1 — Socle : configuration, base, application minimale (sonnet-developpeur)
Fichiers : `pyproject.toml`, `.gitignore`, `.env.exemple`, `app/__init__.py`, `app/config.py`, `app/horloge.py`, `app/db.py`, `app/schema.sql` (**toutes** les tables de la section 2), `app/modeles/__init__.py`, `app/modeles/formateur.py`, `app/securite/__init__.py`, `app/securite/entetes.py`, `app/main.py`, `app/templates/base.html`, `app/templates/erreur.html`, `tests/conftest.py`, `tests/test_config.py`, `tests/test_horloge.py`, `tests/test_db.py`, `tests/securite/test_entetes.py`, `tests/modeles/test_formateur.py`.
Critères d'acceptation :
- `create_app()` refuse de démarrer si `EMARGEMENT_CLE_SECRETE` absente ou < 32 octets, ou `EMARGEMENT_URL_BASE` invalide.
- Chaque connexion SQLite a `foreign_keys=ON`, `secure_delete=ON`, WAL, `busy_timeout` ; schéma créé idempotent.
- Toutes les contraintes de la section 2 sont actives (tests : CHECK, UNIQUE, composites, cascades, `formateur.id = 1`).
- En-têtes de la section 4.6 sur toutes les réponses ; limite 512 Kio ; `docs_url/openapi_url` désactivés.
- Aucun secret dans le dépôt ; `.env` et `data/` dans `.gitignore`.
Tests : `test_db` (`PRAGMA foreign_keys` = 1, double émargement → `IntegrityError`, candidat d'une autre formation → `IntegrityError`, suppression d'une formation → cascade complète, signature non PNG → `IntegrityError`, second formateur → `IntegrityError`) ; `test_entetes` (CSP, nosniff, frame, referrer, 413) ; `test_config`.

### S2 — Mots de passe et CLI (sonnet-developpeur)
Fichiers : `app/securite/mots_de_passe.py`, `app/cli.py` (sous-commandes `init-formateur`, `debloquer-connexion` ; `purger` réservée pour plus tard), `app/modeles/formateur.py` (si compléments), `tests/securite/test_mots_de_passe.py`, `tests/test_cli.py`.
Critères d'acceptation :
- Hash commençant par `$argon2id$`, paramètres explicites, `check_needs_rehash` utilisé.
- `init-formateur` lit uniquement les variables d'environnement, refuse un mot de passe < 12 caractères, refuse d'écraser un compte existant sans `--reinitialiser`, qui supprime alors toutes les sessions.
- Aucune sortie console ni log ne contient le mot de passe.
- Hash factice disponible pour les identifiants inconnus.
Tests : hachage/vérification, mauvais mot de passe → faux, rehash, CLI sans variable → erreur, CLI deux fois → refus, `--reinitialiser` → nouvelles sessions invalidées, caplog/capsys sans mot de passe.

### S3 — Sessions, CSRF, limitation, routes d'authentification (sonnet-developpeur)
Fichiers : `app/securite/sessions.py`, `app/securite/csrf.py`, `app/securite/limitation.py`, `app/securite/dependances.py`, `app/routes/__init__.py`, `app/routes/auth.py`, `app/routes/tableau_de_bord.py`, `app/templates/connexion.html`, `app/templates/formateur/tableau_de_bord.html` (minimal), `app/main.py` (enregistrement des routes), `tests/conftest.py` (client connecté, helper CSRF), tests correspondants : `tests/securite/test_sessions.py`, `test_csrf.py`, `test_limitation.py`, `test_dependances.py`, `tests/routes/test_auth.py`, `tests/routes/test_tableau_de_bord.py`, `tests/test_main.py`.
Critères d'acceptation : sections 4.3 à 4.5 respectées à la lettre ; message d'échec unique « Identifiant ou mot de passe incorrect » ; journal sans donnée personnelle.
**Tests de sécurité attendus** :
1. GET `/formateur` sans cookie → 303 vers `/connexion` ; POST `/deconnexion` sans cookie → 403.
2. Test générique : toute route de `app.routes` commençant par `/formateur` refuse une requête non authentifiée (GET → 303, POST → 403).
3. Mauvais mot de passe → échec générique, aucun cookie `__Host-session`.
4. Identifiant inconnu → même statut et même corps que le mauvais mot de passe.
5. 5 échecs → 6ᵉ tentative refusée (429) **même avec le bon mot de passe** ; acceptée 15 min plus tard (horloge simulée).
6. 20 échecs depuis une même IP avec identifiants variés → blocage IP ; `X-Forwarded-For` ignoré sans proxy de confiance.
7. Une connexion réussie réinitialise le compteur « compte » (pas le compteur IP).
8. POST `/connexion` sans jeton CSRF, avec jeton faux, ou sans cookie `__Host-csrf` → 403.
9. POST `/deconnexion` connecté mais sans jeton CSRF / jeton d'une autre session → 403 et session toujours valide.
10. POST avec `Origin: https://evil.example` → 403.
11. Cookie de session : `HttpOnly`, `Secure`, `SameSite=Strict`, `Path=/`, sans `Domain`, nom `__Host-session`.
12. La table `sessions` ne contient pas le jeton du cookie (seulement son SHA-256).
13. Fixation : un cookie présent avant connexion n'est pas réutilisé ; nouveau jeton différent.
14. Inactivité > 30 min → session refusée ; durée > 8 h malgré activité → refusée.
15. Après déconnexion, réutilisation de l'ancien cookie → refusée.
16. `/connexion` et `/formateur` portent `Cache-Control: no-store`.
17. caplog sur tout le parcours : ni identifiant, ni mot de passe, ni jeton, ni IP en clair.
18. `debloquer-connexion` lève le blocage.

### H1 — Style et README initial (haiku-assistant, en parallèle de S2/S3)
Fichiers : `app/static/css/style.css`, `README.md` (installation, variables de la section 4.7, `init-formateur`, lancement avec `--no-access-log`, rappel registre des traitements, synchronisation NTP).
Critères : aucune dépendance CSS externe, aucun style en ligne (CSP), aucune valeur secrète dans le README.
Interdit : tout fichier de `app/securite/`, `app/routes/`, `app/cli.py`.

### Revue O1 — opus-architecte
Relecture de S1–S3 contre les sections 4 et 7, exécution des tests, vérification de la liste des routes protégées, mise à jour de `docs/retours.md`.

(Étape 3 et suivantes, pour information : formations/demi-journées/candidats + QR ; émargement public + signatures ; modification des émargements ; PDF ; purge + CLI `purger`.)

---

## 10. Points ouverts et écarts

### 10.1 Écarts ou ajouts par rapport à CLAUDE.md (à valider)
1. **Tables techniques** `formateur`, `sessions`, `tentatives_connexion` en plus des tables métier. → Nécessaires aux exigences de sécurité ; ne contiennent aucune donnée de candidat.
2. **Empreinte HMAC de l'IP** (et de l'identifiant saisi) conservée 24 h pour la limitation des tentatives. → Donnée personnelle indirecte, minimisée ; à mentionner au registre des traitements.
3. **Pas d'horodatage de signature** : la « date » collectée est celle de la demi-journée. → Interprétation stricte de « pas d'heure d'arrivée » (Q4).
4. **Signature ré-encodée** : le PNG stocké n'est pas l'octet-pour-octet envoyé par le téléphone. → Sécurité ; à confirmer si une valeur probante est attendue.
5. **Purge exécutée aussi au démarrage** en plus de la planification. → Fiabilité en usage local.
6. **`secure_delete`** et vidage du WAL lors de la purge. → Au-delà du texte de CLAUDE.md, dans son esprit.
7. **Commandes CLI** `init-formateur`, `debloquer-connexion`, `purger` ; pas de changement de mot de passe par le web.
8. **CSRF sur la route publique d'émargement** par jeton signé (sans cookie). → Les candidats n'ont pas de session.
9. **Liste des noms masquée hors fenêtre** et page publique sans statut « a signé ». → Plus restrictif que CLAUDE.md.
10. **Cookie `Secure`** : en local, l'interface formateur n'est accessible que via `http://localhost` ou en HTTPS.
11. **Dépendances hors liste CLAUDE.md** : `pillow`, `python-multipart`, `httpx` (dev), `tzdata` (Windows). `sqlite3` choisi plutôt que SQLAlchemy (les deux étaient permis).
12. **Journal d'accès uvicorn désactivé** pour ne pas journaliser les jetons QR.
13. **Limite de 512 Kio** par requête et limitation de concurrence argon2.
14. **Route « signature assistée »** (26-27) proposée mais **non retenue tant que Q2 n'est pas tranchée**.
15. **Pas de `UNIQUE` nom/prénom** par formation (homonymes autorisés, avertissement).
16. Organisation : les définitions d'agents sont dans `claude/agents/` alors que `docs/organisation.md` indique `.claude/agents/` (noté dans `docs/retours.md`).

### 10.2 Questions pour le formateur
- **Q1 — Fenêtre** : confirmez-vous que la fenêtre de 60 min commence exactement à l'heure de début ? Souhaitez-vous une ouverture anticipée (par ex. 15 min avant) ou une tolérance pour un formulaire commencé avant la fermeture ?
- **Q2 — Candidat sans téléphone ou retardataire** : que faire hors fenêtre ou sans appareil ? Options : (a) signature sur votre appareil depuis l'interface formateur, sans contrainte horaire ; (b) absent, point final ; (c) autre. La v1 actuelle ne permet aucune présence sans signature du candidat.
- **Q3 — Usurpation** : acceptez-vous le risque qu'une personne disposant du QR signe pour une autre pendant la fenêtre (contrôle visuel en salle par vous) ? Des mesures plus fortes (QR qui change toutes les 30 s, accès réseau limité à la salle) seraient hors v1.
- **Q4 — Heure de signature** : faut-il enregistrer l'heure exacte de signature comme preuve (ce qui s'apparente à une heure d'arrivée, exclue par CLAUDE.md) ? Proposition par défaut : non.
- **Q5 — Homonymes** : deux candidats de même nom et prénom dans une formation sont-ils possibles ? Si oui, comment les distinguer sur la liste publique sans ajouter de donnée personnelle ?
- **Q6 — Fonctionnement local** : comment les candidats accèdent-ils à l'application en local (Wi-Fi du poste du formateur ? réseau du centre ?). Sans HTTPS, les signatures circulent en clair sur le Wi-Fi : souhaitez-vous un certificat local dès la v1 ?
- **Q7 — Poste du formateur** : quel système (Windows, macOS, Linux) ? WeasyPrint demande l'installation de Pango, plus délicate sous Windows ; ReportLab serait l'alternative.
- **Q8 — Sauvegardes** : sauvegardez-vous le fichier de base ? Si oui, la purge à 5 ans doit aussi s'appliquer aux sauvegardes (procédure à documenter).
- **Q9 — Durée de session** : 30 min d'inactivité et 8 h maximum vous conviennent-elles ?
- **Q10 — Mot de passe** : un changement de mot de passe en ligne de commande vous suffit-il, ou faut-il une page web ?
- **Q11 — Feuille PDF** : mentions attendues (intitulé, dates, lieu, nom du formateur, organisme, financeur…) ? Une page par demi-journée ou un tableau candidats × demi-journées ? Le lieu ou le nom du formateur ne sont pas dans le modèle actuel (ce ne sont pas des données de candidats, mais ce sont des champs nouveaux).
- **Q12 — Fuseau** : toutes les formations ont-elles lieu en France métropolitaine (`Europe/Paris`) ?
- **Q13 — Suppression manuelle** : vous pouvez supprimer une formation avant 5 ans (route 11). Est-ce souhaité, ou la suppression doit-elle être réservée à la purge ?
