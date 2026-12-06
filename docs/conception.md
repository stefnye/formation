# Conception — Application d'émargement (v1)

Rédigé par opus-architecte (étape 1 : conception, aucun code).
Référence : `CLAUDE.md`, `docs/organisation.md`.
Révision 2 (2026-12-05) : intègre les réponses du formateur aux questions Q1 à Q13 et aux points de clarification A, C, D, G (poste de test : macOS ; production : VPS Linux sans terminal).
Révision 3 (2026-12-05) : intègre les réponses Q14 (réinitialisation par l'environnement), Q15 (signature assistée jusqu'à la fin de la formation), Q16 (allongement du prénom en cas d'homonymie), Q17 (CLAUDE.md mis à jour avec l'accord du formateur), Q18 (en-tête PDF paramétrable depuis l'application), Q19 (phase de test sur réseau privé).
Statut : **validé pour l'étape 2** ; seule la question Q8 (sauvegardes) reste ouverte et ne bloque pas l'étape 2.

Convention : chaque décision est suivie de « → » et de sa justification en une ligne.

---

## 0. Principes directeurs

- Simplicité d'abord : une application FastAPI unique, SQLite, rendu serveur Jinja2, JavaScript limité au canvas de signature.
  → Moins de surface d'attaque et maintenance possible par une seule personne.
- Les règles métier sont portées **à la fois** par le serveur et, quand c'est possible, par des contraintes SQL.
  → La base reste cohérente même en cas de bogue applicatif ou de requêtes concurrentes.
- Données personnelles des candidats limitées à la liste CLAUDE.md : nom, prénom, signature, date et heure de signature, présence, mode d'émargement (QR ou assisté, justifié en 2.2).
  → Minimisation RGPD. Seule autre donnée personnelle stockée : le nom du formateur lui-même (en-tête PDF, 2.5).
- Tout ce qui dépend de l'heure passe par une horloge injectable (`horloge.maintenant()`).
  → Les tests de fenêtre QR, d'expiration de session, de blocage et de purge sont déterministes.
- **Aucune dépendance à un terminal** pour faire fonctionner l'application : création du compte, réinitialisation du mot de passe oublié (variables d'environnement lues au démarrage), purge, levée des blocages et changement de mot de passe se font dans l'application elle-même.
  → L'hébergement final (VPS) n'offre pas d'accès terminal (réponse Q10 / C).
- Séparation stricte : **secrets** en variables d'environnement uniquement ; **paramètres non secrets** dans un fichier de configuration TOML.
  → Exigence CLAUDE.md pour les secrets ; le fichier rend la mise en ligne réglable sans toucher au code (réponse Q6 / D).

---

## 1. Architecture des dossiers

```
formation/
├── CLAUDE.md
├── README.md                     # installation, configuration, premier démarrage, lancement (Haiku)
├── LICENSE
├── pyproject.toml                # dépendances figées par plage de versions, config pytest
├── .env.exemple                  # NOMS des variables d'environnement uniquement, aucune valeur secrète
├── emargement.exemple.toml       # exemple VERSIONNÉ du fichier de configuration (valeurs par défaut commentées)
├── .gitignore                    # .env, emargement.toml, data/, *.sqlite3, __pycache__, .pytest_cache
├── data/                         # (non versionné) fichier SQLite, droits 600
├── app/
│   ├── __init__.py
│   ├── main.py                   # fabrique create_app() : config, création du compte, purge au démarrage, tâche quotidienne, middlewares, routes
│   ├── config.py                 # lecture et validation : variables d'environnement (secrets) + fichier TOML (paramètres)
│   ├── db.py                     # connexion sqlite3 (PRAGMA), init/migration du schéma (user_version), transaction, dépendance FastAPI
│   ├── schema.sql                # DDL complet (tables, contraintes, index)
│   ├── horloge.py                # maintenant() en UTC + conversion Europe/Paris (zoneinfo), remplaçable en test
│   ├── securite/
│   │   ├── __init__.py
│   │   ├── mots_de_passe.py      # hachage/vérification argon2id, rehash, hash factice, règles de longueur
│   │   ├── compte_initial.py     # création du compte au premier démarrage + réinitialisation unique (FORMATEUR_REINITIALISER)
│   │   ├── sessions.py           # création, lecture, rotation, expiration, état (normal / mot de passe à changer / kiosque)
│   │   ├── csrf.py               # jeton synchroniseur (session) + jetons signés HMAC (connexion, émargement public)
│   │   ├── limitation.py         # comptage des échecs (connexion, ancien mot de passe, sortie kiosque), blocage temporaire
│   │   ├── dependances.py        # dépendances FastAPI : formateur_requis, kiosque_requis, verifier_csrf
│   │   └── entetes.py            # middleware : en-têtes HTTP de sécurité, limite de taille, contrôle Origin
│   ├── modeles/                  # accès aux données (SQL paramétré uniquement)
│   │   ├── __init__.py
│   │   ├── formateur.py
│   │   ├── formations.py
│   │   ├── demi_journees.py
│   │   ├── candidats.py
│   │   ├── jetons_qr.py
│   │   ├── emargements.py
│   │   └── parametres.py         # ligne unique des paramètres de l'en-tête PDF
│   ├── services/                 # logique métier sans HTTP
│   │   ├── __init__.py
│   │   ├── fenetre.py            # fenêtre QR (60 min + tolérance) et plage du mode assisté (jusqu'à la fin de la formation)
│   │   ├── emargement.py         # contrôles + enregistrement, pour les deux modes (QR, assisté)
│   │   ├── affichage.py          # libellés publics « NOM P. » avec allongement du prénom en cas d'homonymie (5.3)
│   │   ├── signatures.py         # validation et ré-encodage PNG
│   │   ├── qr.py                 # génération du jeton et de l'image QR (SVG)
│   │   ├── pdf.py                # construction des feuilles PDF avec ReportLab (tableau, images de signature)
│   │   └── purge.py              # purge à 5 ans, nettoyage technique, calcul des dates de rappel
│   ├── routes/
│   │   ├── __init__.py
│   │   ├── auth.py               # /connexion, /deconnexion, /formateur/mot-de-passe
│   │   ├── tableau_de_bord.py    # /formateur (+ bandeau de rappel de purge)
│   │   ├── formations.py         # /formateur/formations...
│   │   ├── demi_journees.py      # /formateur/demi-journees..., QR
│   │   ├── candidats.py          # /formateur/candidats...
│   │   ├── emargements.py        # /formateur/emargements... (marquer absent, image de signature)
│   │   ├── kiosque.py            # /formateur/kiosque... (signature assistée)
│   │   ├── exports.py            # PDF
│   │   ├── parametres.py         # /formateur/parametres (en-tête PDF)
│   │   └── public.py             # /e/{jeton}... (émargement candidat par QR)
│   ├── templates/
│   │   ├── base.html             # gabarit commun formateur, aucun script ni style en ligne
│   │   ├── base_sans_navigation.html  # gabarit public et kiosque : aucun lien vers l'espace formateur
│   │   ├── erreur.html           # page d'erreur générique (404, 403, 409, 410, 429)
│   │   ├── connexion.html
│   │   ├── formateur/            # tableau_de_bord, mot_de_passe, parametres, formation, formulaires, demi_journee, qr
│   │   ├── kiosque/              # liste_noms, signer, confirmation, sortie
│   │   └── public/               # liste_noms, signer, confirmation, fermee
│   └── static/
│       ├── css/style.css         # style sobre (Haiku)
│       └── js/signature.js       # canvas tactile/souris -> PNG (seul JS de l'application)
└── tests/
    ├── conftest.py               # app de test, base temporaire, config TOML temporaire, horloge figée, client connecté, helpers CSRF
    ├── test_config.py
    ├── test_db.py                # PRAGMA, contraintes, cascades, migration (couvre schema.sql)
    ├── test_horloge.py
    ├── test_main.py              # liste des routes protégées, en-têtes, 404 génériques, refus de démarrer
    ├── securite/
    │   ├── test_mots_de_passe.py  test_compte_initial.py  test_sessions.py
    │   ├── test_csrf.py           test_limitation.py      test_dependances.py
    │   └── test_entetes.py
    ├── modeles/
    │   ├── test_formateur.py  test_formations.py  test_demi_journees.py
    │   ├── test_candidats.py  test_jetons_qr.py   test_emargements.py  test_parametres.py
    ├── services/
    │   ├── test_fenetre.py  test_emargement.py  test_affichage.py  test_signatures.py
    │   ├── test_qr.py       test_pdf.py         test_purge.py
    └── routes/
        ├── test_auth.py  test_tableau_de_bord.py  test_formations.py  test_demi_journees.py
        ├── test_candidats.py  test_emargements.py  test_kiosque.py  test_exports.py  test_public.py
        └── test_parametres.py
```

Décisions :
- Arborescence de tests miroir de `app/`, un fichier `test_<module>.py` par module. → Respect de la convention « un fichier de tests par module ».
- Séparation `modeles/` (SQL) / `services/` (règles) / `routes/` (HTTP). → Les règles de sécurité (fenêtre, double signature, plage du mode assisté) sont testables sans HTTP et écrites une seule fois.
- **Pas de CLI en v1** (`app/cli.py` supprimé de la conception). → Plus rien n'en dépend (compte créé au démarrage, purge interne, blocages qui expirent seuls) et l'hébergement n'a pas de terminal : un point d'entrée de moins à sécuriser et tester.
- `schema.sql` en fichier SQL lisible plutôt que généré. → Les contraintes sont relisibles par Opus d'un coup d'œil.
- Deux gabarits de base (`base.html` avec navigation, `base_sans_navigation.html` sans). → Les pages publiques et kiosque ne peuvent pas hériter par erreur d'un lien vers l'espace formateur.

---

## 2. Modèle de données (SQLite)

### 2.1 Réglages de connexion (dans `db.py`, à chaque connexion)

| Réglage | Valeur | Justification |
|---|---|---|
| `PRAGMA foreign_keys` | `ON` | Désactivé par défaut dans SQLite ; sans lui, aucune cascade ni clé étrangère n'est appliquée. |
| `PRAGMA secure_delete` | `ON` | Les données purgées sont écrasées dans le fichier, pas seulement marquées libres (RGPD). |
| `PRAGMA journal_mode` | `WAL` | Lectures concurrentes pendant une écriture (plusieurs candidats signent en même temps). |
| `PRAGMA busy_timeout` | `5000` | Évite les erreurs « database is locked » lors de signatures simultanées. |
| `PRAGMA user_version` | numéro de version du schéma | Les données vivent 5 ans : toute évolution du schéma passe par une migration numérotée, appliquée au démarrage dans une transaction. |
| Tables `STRICT` | oui | Typage strict. Exige SQLite ≥ 3.37, vérifié au démarrage. |
| `detect_types` | non utilisé | Dates stockées en texte ISO et converties explicitement. → Pas de conversion implicite surprenante. |

Formats : dates `TEXT 'AAAA-MM-JJ'` (heure murale Europe/Paris), heures `TEXT 'HH:MM'`, horodatages `INTEGER` (secondes Unix UTC), convertis en Europe/Paris à l'affichage.
→ Les dates métier sont « murales » (ce que voit le formateur) ; les horodatages n'ont pas d'ambiguïté de fuseau.

### 2.2 Tables métier

```sql
CREATE TABLE formations (
    id          INTEGER PRIMARY KEY,
    nom         TEXT NOT NULL CHECK (length(trim(nom)) BETWEEN 1 AND 200),
    date_debut  TEXT NOT NULL CHECK (date(date_debut) IS date_debut),
    date_fin    TEXT NOT NULL CHECK (date(date_fin) IS date_fin),
    CHECK (date_fin >= date_debut)
) STRICT;
CREATE INDEX idx_formations_date_fin ON formations(date_fin);          -- purge et rappel

CREATE TABLE demi_journees (
    id           INTEGER PRIMARY KEY,
    formation_id INTEGER NOT NULL REFERENCES formations(id) ON DELETE CASCADE,
    date         TEXT NOT NULL CHECK (date(date) IS date),
    creneau      TEXT NOT NULL CHECK (creneau IN ('matin', 'apres_midi')),
    heure_debut  TEXT NOT NULL CHECK (heure_debut GLOB '[0-2][0-9]:[0-5][0-9]'
                                      AND heure_debut <= '23:59'),
    UNIQUE (formation_id, date, creneau),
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
    signe_le        INTEGER NOT NULL CHECK (signe_le > 0),             -- heure exacte de signature (UTC)
    mode            TEXT NOT NULL CHECK (mode IN ('qr', 'assiste')),   -- mode d'émargement
    UNIQUE (candidat_id, demi_journee_id),                             -- pas de double signature
    FOREIGN KEY (formation_id, demi_journee_id)
        REFERENCES demi_journees(formation_id, id) ON DELETE CASCADE,
    FOREIGN KEY (formation_id, candidat_id)
        REFERENCES candidats(formation_id, id) ON DELETE CASCADE
) STRICT;
CREATE INDEX idx_emargements_demi_journee ON emargements(demi_journee_id);
```

Décisions :
- **Présence = existence d'une ligne dans `emargements`**, signature obligatoire (`NOT NULL`). → Présence binaire par construction ; une absence est l'absence de ligne, donc une case vide sur la feuille ; impossible de « marquer présent » sans signature.
- `UNIQUE (candidat_id, demi_journee_id)`. → La double signature est refusée par la base, y compris entre le mode QR et le mode assisté et en cas de requêtes simultanées.
- Clés étrangères composites `(formation_id, …)`. → Un candidat ne peut pas émarger sur une demi-journée d'une autre formation, même en manipulant les identifiants.
- `CHECK` sur les octets magiques et la taille de la signature. → Dernier filet si la validation applicative est contournée par un bogue.
- **`signe_le` : heure exacte de signature**, fixée par le serveur (`horloge.maintenant()`), jamais fournie par le client. → Réponse Q4 (CLAUDE.md mis à jour) ; preuve de l'acte de signature. Elle n'est **pas** exploitée comme heure d'arrivée (aucun calcul de retard, présence toujours binaire).
- **`mode` : `qr` ou `assiste`**. → Donnée de preuve : elle explique pourquoi une signature peut être postérieure à la fenêtre QR, voire à la demi-journée (mode assisté, 5.2) et indique dans quelles conditions de contrôle la signature a été recueillie (téléphone du candidat avec jeton, ou appareil du formateur sous sa surveillance). Inscrite dans CLAUDE.md (données collectées) avec l'accord du formateur (Q17) ; à mentionner au registre des traitements.
- Table `jetons_qr` séparée, 1-1 avec la demi-journée. → Permet la régénération d'un jeton compromis.
- Jeton stocké en clair. → Le formateur doit pouvoir réafficher le même QR ; le jeton n'a de valeur que pendant la fenêtre et la base contient déjà des données plus sensibles (signatures).
- Pas de `UNIQUE (formation_id, nom, prenom)`. → Homonymes autorisés (réponse Q5) ; les libellés publics sont départagés automatiquement et le formateur est averti des homonymes complets (voir 5.3).
- Contrôle « date de la demi-journée comprise entre date_debut et date_fin » côté application. → Une contrainte inter-tables nécessiterait des triggers ; impact d'une incohérence faible.
- **Verrouillage après émargement** (côté application) : une demi-journée ayant au moins un émargement ne peut plus changer de date, de créneau ni d'heure de début, et ne peut plus être supprimée ; un candidat ayant au moins un émargement ne peut plus être supprimé (son nom et prénom restent corrigeables). → Réponse Q13 (pas de suppression manuelle des données) : on peut corriger une erreur de saisie, jamais faire disparaître ou déplacer une signature recueillie.

### 2.3 Tables techniques (sécurité)

```sql
CREATE TABLE formateur (
    id                INTEGER PRIMARY KEY CHECK (id = 1),   -- compte unique
    identifiant       TEXT NOT NULL UNIQUE CHECK (length(identifiant) BETWEEN 3 AND 64),
    mot_de_passe_hash TEXT NOT NULL CHECK (mot_de_passe_hash LIKE '$argon2id$%'),
    doit_changer_mdp  INTEGER NOT NULL DEFAULT 1 CHECK (doit_changer_mdp IN (0, 1)),
    mdp_env_hash      TEXT NOT NULL CHECK (mdp_env_hash LIKE '$argon2id$%')
                      -- empreinte argon2id du DERNIER mot de passe appliqué depuis l'environnement
                      -- (création ou réinitialisation) : empêche de le réappliquer (4.2)
) STRICT;

CREATE TABLE sessions (
    jeton_hash        TEXT PRIMARY KEY,          -- SHA-256 hex du jeton du cookie, jamais le jeton lui-même
    formateur_id      INTEGER NOT NULL REFERENCES formateur(id) ON DELETE CASCADE,
    csrf              TEXT NOT NULL,             -- jeton CSRF synchroniseur de la session
    cree_le           INTEGER NOT NULL,
    derniere_activite INTEGER NOT NULL,
    expire_le         INTEGER NOT NULL,          -- expiration absolue
    kiosque_demi_journee_id INTEGER              -- NULL = mode normal ; sinon session verrouillée en mode assisté
        REFERENCES demi_journees(id) ON DELETE CASCADE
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
- `doit_changer_mdp` à 1 par défaut. → Tout compte créé ou réinitialisé depuis l'environnement doit changer son mot de passe avant tout accès (4.2).
- `mdp_env_hash` : empreinte **argon2id** (sel aléatoire), pas un HMAC. → Elle reste valable si `EMARGEMENT_CLE_SECRETE` change, et une fuite de la base ne révèle pas le mot de passe d'environnement (même protection que `mot_de_passe_hash`).
- Sessions en base avec hachage du jeton. → Une fuite de la base ne permet pas de reprendre une session active.
- `kiosque_demi_journee_id` dans la session, `ON DELETE CASCADE`. → Le verrouillage kiosque est un état **serveur** (pas un simple affichage) ; si la demi-journée disparaît (purge), la session est supprimée : elle ne retombe jamais en mode normal sans mot de passe.
- Aucune IP, aucun user-agent dans `sessions`. → Minimisation ; inutile pour un compte unique.
- IP et identifiant **hachés par HMAC** dans `tentatives_connexion`, conservés 24 h maximum. → Nécessaires au blocage, mais données personnelles : empreinte non réversible et de courte durée (écart 10.1).

### 2.4 Purge à 5 ans et rappel

- Critère : une formation est supprimée quand `date_fin < (date du jour Europe/Paris − 5 ans)` ; seuil calculé en Python (29 février → 28 février).
  → Règle CLAUDE.md « 5 ans après la fin de la formation » ; `date_fin` est la seule source de vérité.
- Date de suppression affichée : `date_fin + 5 ans + 1 jour` (même fonction que le critère). → Le rappel et la purge ne peuvent pas diverger.
- Mécanisme : `DELETE FROM formations WHERE date_fin < ?` dans une transaction ; les cascades suppriment demi-journées, jetons QR, candidats, émargements (signatures comprises) et les sessions kiosque liées.
- `secure_delete=ON` puis `PRAGMA wal_checkpoint(TRUNCATE)`. → Les octets supprimés ne restent ni dans le fichier principal ni dans le journal WAL.
- Nettoyage technique dans la même fonction : sessions expirées, tentatives de plus de 24 h.
- **Déclenchement interne, sans cron** (réponse Q10 / C) :
  - au démarrage de l'application (dans le `lifespan`), avant d'accepter des requêtes ;
  - puis par une tâche `asyncio` interne qui se réveille toutes les heures et lance la purge si la date Europe/Paris a changé depuis la dernière exécution.
  → Le VPS n'a pas de terminal ni de cron accessible ; la purge au démarrage couvre aussi un poste local éteint la nuit. La purge est idempotente : deux exécutions (plusieurs processus) sont sans danger. Lancement recommandé avec un seul processus (`--workers 1`), suffisant pour SQLite.
- En cas d'erreur de purge : journalisation de l'erreur (sans donnée personnelle), nouvelle tentative à l'heure suivante, l'application continue de servir. → Une purge en échec ne doit pas empêcher l'émargement, mais ne doit pas être silencieuse.
- **Rappel (réponse Q13)** : bandeau sur le tableau de bord pour chaque formation dont la suppression aura lieu dans moins de `purge.rappel_jours` jours (défaut 30) : « La formation … sera supprimée automatiquement le JJ/MM/AAAA. Exportez ses feuilles d'émargement si nécessaire. » Pas de bouton de suppression ni de report.
- **Pas de suppression manuelle d'une formation** (réponse Q13) : la route de suppression est retirée ; une erreur de saisie se corrige par modification.
- Journal : uniquement le nombre de formations supprimées, jamais de nom. → Logs sans données personnelles.
- **Sauvegardes (Q8, reportées)** : hors étape 2. Contrainte de conception pour plus tard : toute sauvegarde du fichier SQLite doit avoir une durée de conservation bornée (rotation) afin qu'une donnée purgée disparaisse aussi des sauvegardes dans un délai connu, mentionné au registre des traitements.
- La table `parametres` (2.5) n'est pas concernée par la purge. → Elle ne contient aucune donnée de candidat ni de formation.

### 2.5 Paramètres de l'en-tête PDF (réponse Q18)

```sql
CREATE TABLE parametres (
    id                       INTEGER PRIMARY KEY CHECK (id = 1),   -- une seule ligne
    nom_formateur            TEXT NOT NULL DEFAULT '' CHECK (length(nom_formateur) <= 120),
    organisme                TEXT NOT NULL DEFAULT '' CHECK (length(organisme) <= 200),
    case_signature_formateur INTEGER NOT NULL DEFAULT 1 CHECK (case_signature_formateur IN (0, 1))
) STRICT;
INSERT OR IGNORE INTO parametres (id) VALUES (1);   -- ligne créée avec le schéma
```

Décisions :
- **Table à une ligne** (`CHECK (id = 1)`), créée avec le schéma. → Modifiable depuis le site, sans terminal ni fichier ; une lecture sans cas « ligne absente ».
- **Dans le schéma dès S1** (`user_version = 1`), alors que la page et l'usage relèvent de l'étape PDF (5). → Une table de plus ne coûte rien ; l'ajouter plus tard imposerait une migration n° 2 à écrire et tester, sur une base qui vit 5 ans.
- Pas dans le fichier TOML. → Le formateur veut les modifier depuis le site (Q18) ; le TOML reste réservé aux réglages techniques de mise en ligne.
- Champs vides autorisés : la ligne correspondante est alors omise de l'en-tête. → Pas de valeur fictive imprimée.
- **`nom_formateur` est une donnée personnelle**, celle du responsable de traitement lui-même, saisie par lui pour figurer sur ses propres feuilles. → Base légale évidente (intérêt légitime / obligation de justifier la formation) ; non purgée avec les formations (indépendante d'elles), modifiable ou effaçable à tout moment par le formateur sur la page de paramètres ; à mentionner au registre. L'organisme est en principe une personne morale (sauf entreprise individuelle portant le nom du formateur : même traitement).
- **Case de signature du formateur = case vide** imprimée en bas de chaque feuille (« Signature du formateur : »), signée à la main après impression. Pas de signature du formateur tracée et stockée. → Option la plus simple (aucune image, aucun canvas, aucune route d'envoi de plus) et la plus honnête : une signature stockée serait apposée automatiquement sur toute feuille exportée, par quiconque accède à la session, sans acte du formateur ; elle ajouterait aussi une donnée personnelle et une surface d'attaque (upload). Le booléen permet de retirer la case si un financeur ne la demande pas.

---

## 3. Routes

Légende accès :
- **P** = public ; **Q** = public avec jeton QR valide (fenêtre ouverte) ;
- **F** = formateur authentifié, session en mode normal ;
- **M** = formateur authentifié, y compris si le mot de passe doit être changé ;
- **K** = formateur authentifié, session verrouillée en mode kiosque.

Règles d'état de session, appliquées par la dépendance commune `formateur_requis` (une seule fonction, testée de façon exhaustive) :

| État de la session | Routes autorisées | Toute autre route `/formateur/*` |
|---|---|---|
| Aucune / expirée | aucune | GET → 303 `/connexion` ; POST → 403 |
| Mot de passe à changer | routes **M** et `/deconnexion` | GET → 303 `/formateur/mot-de-passe` ; POST → 403 |
| Kiosque | routes **K** et `/deconnexion` | GET → 303 `/formateur/kiosque` ; POST → 403 |
| Normal | routes **F** et **M** et `/deconnexion` | (routes **K** : GET → 303 `/formateur`) |

Toute méthode POST passe par `verifier_csrf`. Méthodes : uniquement GET et POST (formulaires HTML).

| # | Méthode | Chemin | Rôle | Accès | CSRF | Étape 2 |
|---|---|---|---|---|---|---|
| 1 | GET | `/` | Redirige vers `/formateur` (ou `/connexion`) | P | — | ✔ |
| 2 | GET | `/connexion` | Formulaire de connexion | P | (émet le jeton) | ✔ |
| 3 | POST | `/connexion` | Vérifie identifiant/mot de passe, limitation, crée la session | P | oui (signé) | ✔ |
| 4 | POST | `/deconnexion` | Supprime la session en base et le cookie (quitte aussi le kiosque) | F, M, K | oui | ✔ |
| 5 | GET | `/formateur/mot-de-passe` | Formulaire « Changer mon mot de passe » | M | — | ✔ |
| 6 | POST | `/formateur/mot-de-passe` | Change le mot de passe, invalide les autres sessions | M | oui | ✔ |
| 7 | GET | `/formateur` | Tableau de bord : formations, bandeau de rappel de purge | F | — | ✔ (page minimale, bandeau à l'étape purge) |
| 8 | GET | `/formateur/formations/nouvelle` | Formulaire de création | F | — | |
| 9 | POST | `/formateur/formations` | Crée une formation | F | oui | |
| 10 | GET | `/formateur/formations/{id}` | Détail : demi-journées, candidats | F | — | |
| 11 | GET | `/formateur/formations/{id}/modifier` | Formulaire de modification | F | — | |
| 12 | POST | `/formateur/formations/{id}/modifier` | Enregistre la modification | F | oui | |
| 13 | POST | `/formateur/formations/{id}/demi-journees` | Ajoute une demi-journée (crée son jeton QR) | F | oui | |
| 14 | GET | `/formateur/demi-journees/{id}` | Détail : présents/absents, heure et mode | F | — | |
| 15 | GET | `/formateur/demi-journees/{id}/modifier` | Formulaire | F | — | |
| 16 | POST | `/formateur/demi-journees/{id}/modifier` | Enregistre (refus si émargements et date/créneau/heure modifiés) | F | oui | |
| 17 | POST | `/formateur/demi-journees/{id}/supprimer` | Supprime **seulement si aucun émargement** | F | oui | |
| 18 | GET | `/formateur/demi-journees/{id}/qr` | Page QR (grand format, URL, heures d'ouverture et de fermeture) | F | — | |
| 19 | GET | `/formateur/demi-journees/{id}/qr.svg` | Image SVG du QR | F | — | |
| 20 | POST | `/formateur/demi-journees/{id}/qr/regenerer` | Remplace le jeton (l'ancien QR devient invalide) | F | oui | |
| 21 | POST | `/formateur/formations/{id}/candidats` | Ajoute un candidat (avertit en cas d'homonyme complet, 5.3) | F | oui | |
| 22 | GET | `/formateur/candidats/{id}/modifier` | Formulaire | F | — | |
| 23 | POST | `/formateur/candidats/{id}/modifier` | Enregistre | F | oui | |
| 24 | POST | `/formateur/candidats/{id}/supprimer` | Supprime **seulement si aucun émargement** | F | oui | |
| 25 | POST | `/formateur/emargements/{id}/supprimer` | « Marquer absent » : supprime l'émargement | F | oui | |
| 26 | GET | `/formateur/emargements/{id}/signature.png` | Image de la signature | F | — | |
| 27 | POST | `/formateur/demi-journees/{id}/kiosque` | Entre en mode assisté pour cette demi-journée | F | oui | |
| 28 | GET | `/formateur/kiosque` | Liste « NOM P. » de la formation (sans navigation) | K | — | |
| 29 | GET | `/formateur/kiosque/candidats/{cid}` | Page de signature (canvas) | K | — | |
| 30 | POST | `/formateur/kiosque/candidats/{cid}` | Enregistre la signature, mode `assiste` | K | oui | |
| 31 | GET | `/formateur/kiosque/confirmation` | « Émargement enregistré », retour à la liste | K | — | |
| 32 | GET | `/formateur/kiosque/sortie` | Formulaire de sortie : mot de passe formateur | K | — | |
| 33 | POST | `/formateur/kiosque/sortie` | Vérifie le mot de passe, quitte le kiosque, nouvelle session | K | oui | |
| 34 | GET | `/formateur/demi-journees/{id}/feuille.pdf` | Export PDF d'une demi-journée | F | — | |
| 35 | GET | `/formateur/formations/{id}/feuilles.pdf` | Export PDF de toute la formation | F | — | |
| 36 | GET | `/e/{jeton}` | Liste « NOM P. » (si fenêtre ouverte), sinon « émargement fermé » sans noms | Q | — | |
| 37 | GET | `/e/{jeton}/candidats/{cid}` | Page de signature (canvas) | Q | (émet le jeton) | |
| 38 | POST | `/e/{jeton}/candidats/{cid}` | Enregistre la signature, mode `qr` (contrôles serveur complets) | Q | oui (signé) | |
| 39 | GET | `/e/{jeton}/confirmation` | Confirmation (sans signature, sans nom) | Q | — | |
| 40 | GET | `/static/...` | CSS et `signature.js` | P | — | ✔ (montage) |
| 41 | GET | `/formateur/parametres` | Formulaire « Paramètres des feuilles PDF » (nom du formateur, organisme, case de signature) | F | — | |
| 42 | POST | `/formateur/parametres` | Enregistre les paramètres (validation 6.2) | F | oui | |

Décisions :
- Préfixe `/formateur` pour tout l'espace protégé, **kiosque compris**, + test automatique qui parcourt `app.routes` et vérifie, pour chaque route sous `/formateur`, le comportement attendu dans chacun des quatre états de session. → Rend exécutable la consigne « vérifier la liste des routes protégées ».
- Préfixe court `/e/{jeton}` pour le public. → QR moins dense, plus facile à scanner.
- Modifications en POST uniquement. → Un lien piégé ou un préchargement ne peut rien modifier.
- Jeton inconnu sur `/e/...` : 404 générique. → Pas d'oracle sur l'existence d'un jeton.
- Pas de documentation automatique (`docs_url=None, redoc_url=None, openapi_url=None`). → Ne pas exposer la carte des routes.
- **Route de suppression d'une formation retirée** (réponse Q13). → Seule la purge à 5 ans supprime une formation.
- **Seules les routes 30 et 38 créent un émargement**, toutes deux via `services/emargement.py`. → Un seul chemin d'écriture à relire ; le formateur n'a aucune route pour « marquer présent ».
- **Page « Changer mon mot de passe » dès l'étape 2** (routes 5-6). → Changement obligatoire à la première connexion et aucun terminal sur l'hébergement.
- **Paramètres PDF en routes F** (41-42), pas M ni K. → Un compte au mot de passe à changer ou un appareil en kiosque ne doit modifier aucune donnée ; mis en œuvre à l'étape 5 avec l'export PDF.

---

## 4. Authentification et premier mot de passe

### 4.1 Hachage
- **argon2id** via `argon2-cffi`, `PasswordHasher()` avec paramètres explicites (profil RFC 9106 « faible mémoire » : `time_cost=3`, `memory_cost=65536` KiB, `parallelism=4`, `hash_len=32`, `salt_len=16`).
  → Algorithme recommandé par l'OWASP et la RFC 9106 ; paramètres explicites pour qu'une montée de version ne les change pas silencieusement.
- `check_needs_rehash` après chaque connexion réussie. → Durcissement possible plus tard sans action du formateur.
- Identifiant inconnu : vérification contre un **hash factice** pré-calculé. → Temps de réponse identique, pas d'énumération.
- Au plus 2 vérifications argon2 simultanées (sémaphore). → 64 Mio par vérification : sans limite, un flot de requêtes épuise la mémoire.
- Règles du mot de passe (une seule fonction `valider_nouveau_mot_de_passe`, utilisée au démarrage et dans la page de changement) : 12 à 256 caractères, différent de l'identifiant. → Robustesse minimale, borne contre les entrées géantes, règle unique.

### 4.2 Compte formateur : création au premier démarrage, réinitialisation, changement obligatoire

**Création au démarrage** (`securite/compte_initial.py`, appelé dans le `lifespan` avant d'accepter des requêtes) :
- Si la table `formateur` est **vide** : lecture de `FORMATEUR_IDENTIFIANT` et `FORMATEUR_MOT_DE_PASSE_INITIAL` ; validation (identifiant 3–64 caractères, mot de passe selon 4.1) ; hachage ; insertion avec `doit_changer_mdp = 1` et `mdp_env_hash` = empreinte argon2id du mot de passe initial (calculée séparément, autre sel). Journal : « Compte formateur créé » (sans identifiant). `FORMATEUR_REINITIALISER` est alors sans effet (avertissement s'il vaut `1`).
- Si la table est vide et qu'une variable manque ou est invalide : **refus de démarrer** avec un message clair nommant la variable et la règle non respectée, **jamais sa valeur**. → Aucun état intermédiaire « application sans compte » exposé sur Internet.
- Si un compte **existe** et que `FORMATEUR_REINITIALISER` est absente ou vaut `0` : `FORMATEUR_IDENTIFIANT` et `FORMATEUR_MOT_DE_PASSE_INITIAL` **ne sont pas lues** (ni comparées, ni utilisées). Si `FORMATEUR_MOT_DE_PASSE_INITIAL` est encore présente, avertissement au démarrage : « La variable FORMATEUR_MOT_DE_PASSE_INITIAL est toujours définie : retirez-la de la configuration de l'hébergement. » → Un redémarrage ordinaire ne réinitialise jamais le mot de passe, et le formateur est incité à retirer le secret devenu inutile.
- `FORMATEUR_REINITIALISER` : valeurs admises `1`, `0` ou absente ; toute autre valeur (`oui`, `true`…) → **refus de démarrer** (message nommant la variable, sans valeur). → Une faute de frappe ne doit ni ignorer silencieusement une demande de réinitialisation, ni en déclencher une.

**Réinitialisation du mot de passe oublié (réponse Q14, mécanisme révisable plus tard)** — même fichier `compte_initial.py`, même moment (`lifespan`, avant toute requête) :
- Déclencheur : compte existant **et** `FORMATEUR_REINITIALISER=1`. Le formateur renseigne dans le panneau de l'hébergeur `FORMATEUR_REINITIALISER=1` et un **nouveau** `FORMATEUR_MOT_DE_PASSE_INITIAL`, puis redémarre l'application. L'identifiant n'est pas modifié (`FORMATEUR_IDENTIFIANT` est ignorée).
- `FORMATEUR_MOT_DE_PASSE_INITIAL` absente ou invalide (règles 4.1, comparée à l'identifiant existant) → **refus de démarrer**, message sans valeur.
- **Garantie « une seule fois »** : l'application vérifie (argon2) la valeur de `FORMATEUR_MOT_DE_PASSE_INITIAL` contre `formateur.mdp_env_hash`, l'empreinte du dernier mot de passe appliqué depuis l'environnement (création ou réinitialisation précédente).
  - **Correspondance** → déjà appliqué : **aucune modification** (ni hash, ni sessions, ni `doit_changer_mdp`) ; avertissement « Réinitialisation déjà appliquée : retirez FORMATEUR_REINITIALISER et FORMATEUR_MOT_DE_PASSE_INITIAL de la configuration. » → Tant que les variables restent en place, chaque redémarrage est sans effet ; le formateur qui a déjà changé son mot de passe n'est pas renvoyé au mot de passe d'environnement.
  - **Pas de correspondance** → application, dans **une seule transaction** : `mot_de_passe_hash` = hash du nouveau mot de passe, `mdp_env_hash` = empreinte de ce même mot de passe (autre sel), `doit_changer_mdp = 1`, **suppression de toutes les sessions** (y compris kiosque) et des tentatives de la clé « compte » (le blocage en cours est levé, pas le blocage IP). Journal : « Mot de passe formateur réinitialisé depuis l'environnement » (sans identifiant ni valeur).
  - L'empreinte est stockée en base et non dans un fichier ou une variable. → Elle survit aux redémarrages et suit la base (une restauration de sauvegarde antérieure peut réappliquer un mot de passe d'environnement : effet sans danger, il est connu du formateur et doit être changé).
  - Conséquence assumée : un mot de passe de réinitialisation **ne peut pas être réutilisé** pour une réinitialisation suivante (il serait vu comme déjà appliqué). Le README impose un nouveau mot de passe aléatoire à chaque réinitialisation et le message de démarrage l'explique.
- Ensuite : parcours identique à la première connexion (connexion avec le mot de passe d'environnement, changement obligatoire), puis retrait des deux variables.
- Pas de vérification de `FORMATEUR_REINITIALISER` après le démarrage, pas de route web de réinitialisation. → Seul quelqu'un qui contrôle la configuration de l'hébergement peut déclencher la réinitialisation ; aucune surface nouvelle exposée sur Internet.

**Changement obligatoire** :
- Tant que `doit_changer_mdp = 1`, la session est dans l'état « mot de passe à changer » (tableau section 3) : seules la page de changement et la déconnexion sont accessibles.
- Page « Changer mon mot de passe » (routes 5-6), utilisable aussi plus tard à tout moment : champs ancien mot de passe, nouveau, confirmation ; CSRF synchroniseur.
- Contrôles serveur, dans l'ordre : CSRF → blocage en cours pour le compte (429) → vérification argon2 de l'ancien (un échec **compte comme un échec de connexion** pour la limitation) → confirmation identique → règles 4.1 → nouveau ≠ ancien.
  → Un tiers ayant volé une session ne peut ni changer le mot de passe sans le connaître, ni l'essayer en boucle.
- Succès, dans une transaction : nouveau hash, `doit_changer_mdp = 0`, **suppression de toutes les sessions** du formateur (y compris la courante), puis création d'une nouvelle session (nouveau cookie) ; message « Mot de passe modifié ».
  → Toute session ouverte avec l'ancien mot de passe (éventuellement par un tiers) est coupée ; la rotation empêche la réutilisation de l'ancien cookie.
- Messages d'erreur génériques pour l'ancien mot de passe (« Mot de passe actuel incorrect ») ; aucun mot de passe journalisé.

**Risque du mot de passe initial en variable d'environnement** (menace M23) :
- Risque : la valeur reste visible dans le panneau de l'hébergeur, l'environnement du processus, d'éventuels journaux de déploiement ou copies de configuration ; quiconque la lit avant la première connexion peut se connecter et changer le mot de passe à la place du formateur.
- Mesures : changement **forcé** à la première connexion (la valeur devient inutile dès ce moment) ; la variable n'est **plus lue** une fois le compte créé ; avertissement au démarrage tant qu'elle est présente ; README : mot de passe initial long et aléatoire, première connexion immédiatement après le premier démarrage, puis retrait de la variable.
- Risque résiduel : fenêtre entre le premier démarrage et la première connexion ; si le formateur ne peut pas se connecter avec le mot de passe initial lors de sa première connexion, il doit considérer le compte comme compromis et appliquer la réinitialisation ci-dessus avec un nouveau mot de passe. Risques propres à la réinitialisation : menace M25.

### 4.3 Sessions : session en base, cookie opaque
- Cookie `__Host-session` contenant un jeton `secrets.token_urlsafe(32)` (256 bits) ; en base seulement son SHA-256.
  → Déconnexion et expiration réellement effectives côté serveur, coupure de toutes les sessions au changement de mot de passe, aucune donnée dans le cookie.
- Attributs : `HttpOnly; Secure; SameSite=Strict; Path=/; Max-Age=<durée max>`, préfixe `__Host-`.
  → Exigences CLAUDE.md ; le préfixe empêche un sous-domaine ou une page HTTP d'écraser le cookie.
- Expiration (réponse Q9, valeurs configurables et bornées, voir 4.7) : **30 min d'inactivité** et **8 h absolues** ; contrôle en base ; `derniere_activite` mise à jour au plus une fois par minute.
- **Mode kiosque** (appareil du formateur entre les mains de candidats) : inactivité ramenée à `kiosque_inactivite_minutes` (défaut 10). Une session kiosque expirée (inactivité ou durée max) est **supprimée** : retour à `/connexion`, jamais à l'interface formateur. → Un appareil oublié en mode assisté ne reste pas ouvert longtemps, et l'expiration ne lève jamais le verrouillage.
- Rotation : nouveau jeton à chaque connexion, au changement de mot de passe et à la sortie du kiosque ; tout cookie antérieur est ignoré et sa session supprimée. → Empêche la fixation de session.
- Déconnexion : suppression de la ligne en base + cookie expiré.
- **Accès local (réponse Q6)** : en phase de test, le formateur utilise l'ordinateur qui exécute l'application, via `http://localhost` (contexte considéré comme sûr par les navigateurs : le cookie `Secure` y est déposé). La règle `Secure` n'est pas modifiée. Les candidats accèdent par le réseau local à l'URL publique du fichier de configuration ; ils n'ont pas de cookie. Conséquence : le mode assisté s'utilise sur ce même ordinateur en phase de test (une tablette passant par `http://192.168.x.x` ne recevrait pas le cookie). Le poste de test étant sous macOS, vérification manuelle obligatoire à l'étape 2 avec le navigateur réel du formateur : certaines versions de Safari ne déposent pas les cookies `Secure` sur `http://localhost` ; si c'est le cas, utiliser Firefox ou Chrome pour l'interface formateur (la règle `Secure` n'est pas assouplie).
- **Réseau de la phase de test (réponse Q19)** : la phase de test se déroule sur un **réseau privé** (Wi-Fi WPA2/WPA3 du formateur, jamais un réseau public ou partagé). Le passage des candidats en HTTP sur ce réseau est un risque **accepté pour la phase de test uniquement** (M16) ; HTTPS est obligatoire avant toute mise en ligne, et la revue de sécurité finale le vérifie.

### 4.4 Limitation des tentatives
- Par **compte** (HMAC de l'identifiant saisi, normalisé en minuscules) : 5 échecs en 15 min → blocage jusqu'à 15 min après le 5ᵉ échec.
- Par **IP** (HMAC de l'IP) : 20 échecs en 15 min → blocage 15 min.
  → Seuil par compte conforme à CLAUDE.md ; seuil par IP contre une attaque qui varie les identifiants.
- Comptent comme échecs « compte » : connexion échouée, ancien mot de passe faux (page de changement), mot de passe faux à la sortie du kiosque. → Trois portes vers le même secret, un seul compteur.
- Pendant un blocage, même le bon mot de passe est refusé (HTTP 429, message générique), sans calcul argon2.
- Les identifiants inexistants comptent comme des échecs. → Pas de différence exploitable.
- Succès : suppression des échecs de la clé « compte » (pas de la clé IP).
- Stockage en base. → Survit à un redémarrage, fonctionne avec plusieurs processus.
- **Levée automatique** : le blocage cesse seul à expiration, sans aucune commande. → Hébergement sans terminal (réponse C). Une réinitialisation (4.2) lève aussi le blocage « compte », pas le blocage IP.
- Seuils et durées **non configurables** (constantes du code). → Ce sont des règles de sécurité : le fichier de configuration ne doit pas pouvoir les affaiblir.
- IP : `request.client.host` ; `X-Forwarded-For` lu uniquement si `application.proxy_de_confiance = true`.
- Risque assumé : un attaquant peut bloquer le compte unique en continu (déni de service ciblé). Sans terminal, le recours est d'attendre l'expiration ; une fois en ligne, limitation de débit au niveau du proxy inverse (hors code).

### 4.5 CSRF
Deux mécanismes, sans bibliothèque tierce (`hmac`, `secrets`, `hashlib`) :
1. **Jeton synchroniseur** pour toutes les routes **F**, **M** et **K** : un jeton aléatoire (256 bits) par session, stocké dans `sessions.csrf`, champ caché `csrf`, comparé par `hmac.compare_digest`. Renouvelé à chaque rotation de session.
2. **Jeton signé HMAC** pour les formulaires sans session :
   - `/connexion` : double soumission signée (cookie `__Host-csrf` aléatoire, SameSite=Strict, 1 h + champ = HMAC(clé, valeur du cookie)). → Protège contre la connexion forcée.
   - `/e/{jeton}/candidats/{cid}` : champ = `expiration.HMAC(clé, "emargement|jeton|cid|expiration")`, expiration = fin de fenêtre (tolérance comprise). → Les candidats n'ont pas de cookie ; jeton lié au QR et au candidat.
- Contrôle `Origin` sur toute requête POST : si l'en-tête est présent et ne figure pas dans la liste des origines autorisées (origine de `application.url_publique` + `application.origines_supplementaires`), refus 403. → Défense en profondeur ; la liste supplémentaire permet `http://localhost:8000` pour le formateur pendant que les QR pointent vers l'adresse du réseau local.
- `Origin: null` reste refusé (absent de la liste blanche). → Il provient d'iframes `sandbox`, de documents `data:` ou de redirections inter-origines : l'accepter ouvrirait une voie de contournement. Un POST légitime ne le porte pas tant que `Referrer-Policy` vaut `same-origin` (4.6) ; un en-tête `Origin` absent reste accepté (le jeton CSRF reste la protection principale).
- Aucune page ne redéfinit la politique de référent (`<meta name="referrer">`, attribut `referrerpolicy`). → Elle remplacerait l'en-tête pour le document et pourrait de nouveau produire `Origin: null`.
- Refus CSRF : 403 avec page d'erreur générique, aucune modification.

### 4.6 En-têtes HTTP de sécurité (middleware `entetes.py`, toutes les réponses)

| En-tête | Valeur | Justification |
|---|---|---|
| `Content-Security-Policy` | `default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'` | Bloque les scripts injectés ; `data:` en image uniquement pour l'aperçu du canvas si nécessaire. |
| `X-Content-Type-Options` | `nosniff` | Empêche d'interpréter une image comme du HTML/JS. |
| `X-Frame-Options` | `DENY` | Anti-clickjacking pour navigateurs anciens. |
| `Referrer-Policy` | `same-origin` (une seule valeur, toutes les réponses, aucune variante par chemin) | Le jeton QR est dans l'URL : aucun `Referer` vers un autre site (même partiel, contrairement à `strict-origin`). `no-referrer` est exclu : selon la spécification Fetch, un POST de formulaire émis par une page sous `no-referrer` porte `Origin: null`, refusé par le contrôle `Origin` (blocage du 2026-12-06, voir `docs/blocages.md`). Une politique propre à `/e/` est exclue pour la même raison : la politique de la page qui émet le formulaire s'applique, le POST du candidat serait refusé. |
| `Permissions-Policy` | `camera=(), microphone=(), geolocation=()` | Aucune API sensible n'est nécessaire. |
| `Cross-Origin-Opener-Policy` | `same-origin` | Isolation de la fenêtre. |
| `Cache-Control` | `no-store` sur `/formateur/*`, `/e/*`, `/connexion` | Pas de page avec noms ou signatures dans le cache ; exclut aussi la plupart des navigateurs du cache « retour arrière » (utile en mode kiosque). |
| `Strict-Transport-Security` | `max-age=31536000` si `application.hsts = true` | Activé seulement une fois HTTPS en place. |

- Limite de taille des requêtes : 512 Kio (413 au-delà), contrôlée sur `Content-Length` **et** sur le flux réel.
- Jinja2 avec `autoescape=True`, filtre `|safe` interdit. → Échappement systématique (XSS).

### 4.7 Configuration

**Secrets : variables d'environnement uniquement** (jamais dans le fichier TOML ni dans le dépôt)

| Variable | Rôle | Contrôle au démarrage |
|---|---|---|
| `EMARGEMENT_CLE_SECRETE` | Clé HMAC (CSRF signés, empreintes d'IP/identifiant) | Obligatoire, ≥ 32 octets, sinon refus de démarrer |
| `FORMATEUR_IDENTIFIANT` | Identifiant du compte à créer | Lue **uniquement** si aucun compte n'existe ; obligatoire dans ce cas |
| `FORMATEUR_MOT_DE_PASSE_INITIAL` | Mot de passe initial ou de réinitialisation (à changer à la connexion suivante) | Lue si aucun compte n'existe ou si `FORMATEUR_REINITIALISER=1` ; obligatoire et validée dans ces cas ; sinon avertissement si encore présente |
| `FORMATEUR_REINITIALISER` | Demande de réinitialisation unique du mot de passe (4.2) ; non secrète mais liée au secret ci-dessus, donc avec lui dans l'environnement | `1`, `0` ou absente, sinon refus de démarrer ; avertissement tant qu'elle vaut `1` après application |
| `EMARGEMENT_CONFIG` | Chemin du fichier de configuration (non secret) | Défaut `./emargement.toml` |

**Paramètres non secrets : fichier TOML** lu avec `tomllib` (bibliothèque standard, Python ≥ 3.11).
- Emplacement : `emargement.exemple.toml` **versionné** à la racine (valeurs par défaut, commentaires en français) ; le fichier réel `emargement.toml` est **hors dépôt** (`.gitignore`), à côté de l'application en local, et à un chemin indiqué par `EMARGEMENT_CONFIG` sur l'hébergement.
- Fichier absent, illisible, clé inconnue, type incorrect ou valeur hors bornes → **refus de démarrer** avec un message nommant la clé fautive. → Une faute de frappe ne doit pas faire retomber silencieusement sur une valeur par défaut.
- Toute clé dont le nom évoque un secret (`cle`, `secret`, `mot_de_passe`, `token`) est refusée. → Empêche d'y placer un secret par erreur.
- Bornes : elles empêchent le fichier d'affaiblir la sécurité (par exemple une session de 30 jours).

| Section.clé | Rôle | Défaut | Bornes |
|---|---|---|---|
| `application.url_publique` | URL de base des QR (`{url}/e/{jeton}`) et origine autorisée principale | aucun (obligatoire) | schéma `http` ou `https`, sans chemin ni paramètres |
| `application.origines_supplementaires` | Autres origines acceptées par le contrôle `Origin` (ex. `http://localhost:8000`) | `[]` | liste d'origines valides |
| `application.proxy_de_confiance` | Lire `X-Forwarded-For` | `false` | booléen |
| `application.hsts` | Activer HSTS | `false` | booléen ; refusé si `url_publique` n'est pas en `https` |
| `base.chemin` | Fichier SQLite | `data/emargement.sqlite3` | chemin |
| `emargement.tolerance_qr_minutes` | Prolonge la fenêtre QR de 60 min (Q1) | `0` | 0 à 30 |
| `sessions.inactivite_minutes` | Expiration par inactivité (Q9) | `30` | 5 à 120 |
| `sessions.duree_max_heures` | Expiration absolue (Q9) | `8` | 1 à 12 |
| `sessions.kiosque_inactivite_minutes` | Inactivité en mode kiosque | `10` | 2 à 30, et ≤ `inactivite_minutes` |
| `purge.rappel_jours` | Délai du bandeau de rappel avant suppression (Q13) | `30` | 1 à 180 |

Non configurables (constantes du code) : durée de la fenêtre QR (60 min, règle CLAUDE.md), conservation de 5 ans, seuils de limitation, fuseau `Europe/Paris` (réponse Q12), tailles maximales des signatures et des requêtes. → Ce sont des règles métier, de sécurité ou RGPD : elles ne changent que par décision explicite et modification relue du code.

- `.env.exemple` ne contient que les noms des variables ; `.env` et `emargement.toml` sont ignorés par git.
- Journal d'accès d'uvicorn désactivé (`--no-access-log`), remplacé par un journal applicatif qui masque le segment `/e/{jeton}`. → Le journal par défaut écrirait les jetons QR.

---

## 5. Émargement : QR, fenêtre et mode assisté

### 5.1 Jetons QR et fenêtre temporelle
- Génération : `secrets.token_urlsafe(32)` → 256 bits d'aléa, 43 caractères.
- Unicité : `UNIQUE (jeton)` et `UNIQUE (demi_journee_id)` ; collision théorique → nouvelle génération.
- Création dans la même transaction que la demi-journée. → Pas de demi-journée sans QR.
- Régénération par le formateur (route 20) : l'ancien jeton cesse immédiatement d'être accepté.
- Contenu du QR : `{application.url_publique}/e/{jeton}`, SVG produit par `qrcode` (correction d'erreur M).
- **Vérification serveur à chaque requête `/e/...`, décisive au POST** : jeton existant → fenêtre ouverte → candidat de la formation de la demi-journée → CSRF signé valide → signature valide → insertion avec `signe_le = maintenant`, `mode = 'qr'` (`UNIQUE` en dernier rempart, conflit → 409 « déjà émargé »).
- **Fenêtre (réponse Q1)** : `[début, début + 60 min + tolérance[`, où `début = date + heure_debut` en Europe/Paris, converti en UTC et comparé à `horloge.maintenant()`. La fenêtre **commence à l'heure de début** (confirmé par le formateur). `tolérance = emargement.tolerance_qr_minutes` (défaut 0).
- Fuseau : `zoneinfo`, fixé à `Europe/Paris` ; heure ambiguë au changement d'heure résolue avec `fold=0`.
- Horloge du serveur synchronisée (NTP), rappelé dans le README. → La fenêtre repose sur l'heure du serveur, jamais sur celle du téléphone.
- Hors fenêtre : page « Émargement fermé », **sans la liste des noms**, statut 403.
- Page QR du formateur : heures d'ouverture et de fermeture (tolérance comprise).

### 5.2 Mode assisté (« signature assistée », kiosque)

Usage (réponses Q2 et Q15) : un candidat sans téléphone, retardataire après la fermeture du QR, ou dont l'oubli est constaté un autre jour, **signe lui-même** sur l'appareil du formateur.

Principes :
- Réservé au formateur authentifié, session en mode normal ; entrée par POST avec CSRF (route 27) depuis la page de la demi-journée.
- **Plage autorisée (réponse Q15)** : `[début de la demi-journée, lendemain de date_fin de la formation à 00:00[` en Europe/Paris, c'est-à-dire de l'heure de début de la demi-journée jusqu'à la fin (23:59:59) du dernier jour de la formation, indépendamment de la fenêtre QR. Bornes constantes du code (non configurables). Contrôle à l'entrée (route 27) **et** à chaque POST de signature (route 30), par la fonction unique `fenetre.plage_assistee_ouverte(demi_journee, formation, maintenant)`.
  → Borne basse : jamais avant l'heure de début, donc aucune pré-signature d'une séance qui n'a pas eu lieu. Borne haute : le candidat doit signer lui-même sur l'appareil du formateur, ce qui suppose sa présence physique, normalement acquise seulement pendant la formation ; la fin de la formation est une borne objective, déjà connue de l'application, qui couvre l'oubli constaté le lendemain ou en fin de formation, et interdit de recueillir des signatures des semaines plus tard. Un nombre de jours fixe (N) serait arbitraire et dépasserait la fin d'une formation courte.
- Signature un autre jour que la demi-journée : l'heure **réelle** est enregistrée (`signe_le`, serveur) et imprimée avec le mode « Assisté » sur la feuille (6.2) : la feuille ne prétend jamais qu'une signature a été recueillie pendant la séance.
- Modification de `date_fin` : permise tant qu'elle reste ≥ la dernière demi-journée (contrôle existant). Repousser `date_fin` prolonge la plage ; c'est visible sur la feuille (dates de la formation et date réelle de signature) : risque noté en M22.
- Mêmes contrôles que le mode QR, hors fenêtre QR (remplacée par la plage ci-dessus) : candidat de la formation, CSRF synchroniseur, validation de l'image, double signature refusée (`UNIQUE`, 409). Insertion avec `signe_le = maintenant`, `mode = 'assiste'`.
- **Le formateur ne signe jamais à la place du candidat** : l'application n'offre aucun moyen d'enregistrer une présence sans un tracé fait sur le canvas (pas de « marquer présent », pas d'import d'image, pas de copie d'une signature existante) ; le mode et l'heure figurent sur la feuille PDF. C'est le candidat qui trace : règle de conduite rappelée sur la page d'entrée du mode (« Remettez l'appareil au candidat, il signe lui-même »). La technique ne peut pas prouver qui tient le stylet (même limite que le papier) : risque résiduel M22.

Verrouillage (« mode kiosque ») :
- À l'entrée, `sessions.kiosque_demi_journee_id` est renseigné. Dès lors, **côté serveur**, toute route `/formateur/*` autre que les routes **K** et `/deconnexion` est refusée (GET → 303 vers `/formateur/kiosque`, POST → 403). → Même si le candidat tape une URL, utilise le bouton « retour » ou ouvre un nouvel onglet, aucune donnée de l'espace formateur n'est servie.
- Pages kiosque sur `base_sans_navigation.html` : aucun lien, menu ni nom du formateur ; seulement la liste « NOM P. » de la formation, le canvas, la confirmation, et un petit lien « Sortie formateur ».
- La liste kiosque n'indique pas qui a déjà signé (comme la liste publique) ; une tentative sur un nom déjà émargé renvoie « déjà émargé ».
- Après chaque signature : page de confirmation sans signature ni nom, puis retour à la liste pour le candidat suivant.
- **Sortie** (routes 32-33) : ressaisie du **mot de passe formateur** ; vérification argon2 ; un échec compte dans la limitation « compte » (4.4), 5 échecs → blocage 15 min (le kiosque reste verrouillé pendant ce temps). Succès : la session kiosque est supprimée et une **nouvelle session** normale est créée (rotation, nouveau CSRF), retour à la page de la demi-journée.
- La déconnexion (route 4) reste possible depuis le kiosque : elle retire tout accès, il faut ensuite se reconnecter avec le mot de passe. → Équivalente à une sortie, jamais une élévation.
- Inactivité kiosque : `sessions.kiosque_inactivite_minutes` (défaut 10) ; expiration → session supprimée, retour à `/connexion` (4.3).
- Limites hors du contrôle de l'application : barre d'adresse, autres onglets déjà ouverts, historique du navigateur. Mesures : refus serveur ci-dessus, `Cache-Control: no-store` ; README : fermer les autres onglets avant d'entrer en mode assisté ; sur tablette, utiliser l'épinglage d'écran (Android) ou l'Accès guidé (iPad).
- En phase de test, le mode assisté s'utilise sur l'ordinateur qui exécute l'application (`http://localhost`, voir 4.3).

### 5.3 Affichage des noms (réponses Q5 et Q16)
- Listes publique et kiosque : **« NOM P. »** par défaut = nom en majuscules + initiale du prénom + point (prénom composé « Jean-Pierre » → « J. ») ; tri par nom, prénom, identifiant. Fonction unique `services/affichage.libelles_publics(candidats) -> dict[id, str]`, calculée sur **tous** les candidats de la formation (pas seulement ceux affichés), résultat échappé par Jinja2.
- **Allongement en cas d'homonymie (Q16)**, algorithme exact :
  1. Normalisation pour la **comparaison** uniquement : `cle_nom = sans_accents(nom.strip()).casefold()` ; prénom découpé en caractères après `unicodedata.normalize("NFC", prenom.strip())`, et chaque caractère `ch` comparé via `n(ch) = sans_accents(ch).casefold()` (comparaison caractère par caractère, pour que les positions restent alignées sur le prénom affiché). `sans_accents` = décomposition NFD puis retrait des marques combinantes.
  2. Pour un candidat `c`, `S(c)` = autres candidats de la formation ayant la même `cle_nom` et un prénom **différent** après normalisation.
  3. `k(c)` = plus petit `k ≥ 1` tel que, pour tout `o` de `S(c)`, les `k` premiers caractères normalisés de `c` diffèrent de ceux de `o` (un prénom plus court que `k` est comparé en entier). `k` existe toujours car les prénoms normalisés diffèrent.
  4. Si le `k`-ième caractère affiché est une espace, un tiret ou une apostrophe, `k` augmente de 1 (pas de « Jean-. »).
  5. Affichage : `NOM` en majuscules + espace + les `k` premiers caractères du prénom (casse saisie) + « . » ; si `k ≥ longueur du prénom`, prénom complet **sans** point.
  Exemples : Jean / Jacques DUPONT → « DUPONT Je. » / « DUPONT Ja. » (plus court préfixe distinguant : 2 lettres ; l'exemple « Jea. » / « Jac. » de la question allait une lettre plus loin que nécessaire) ; Jean / Jeanne → « DUPONT Jean » / « DUPONT Jeann. » ; Jean-Pierre / Jean-Paul → « DUPONT Jean-Pi. » / « DUPONT Jean-Pa. » ; sans homonyme → « MARTIN C. ».
  → Le libellé reste le plus court possible (minimisation de ce qui est exposé publiquement) tout en étant distinct ; la comparaison sans accents ni casse évite deux lignes visuellement presque identiques (« É. » / « E. »).
- **Homonymes complets** (même nom et même prénom après normalisation) : prénom affiché **complet**, suivi d'un numéro d'ordre « (1) », « (2) »… attribué par identifiant croissant (ordre d'ajout). Ex. « DUPONT Jean (1) » / « DUPONT Jean (2) ». À l'ajout ou à la modification créant un homonyme complet, le formateur voit un avertissement : « Deux candidats portent le même nom : indiquez à chacun son numéro dans la liste, ou faites-les signer en mode assisté. » L'interface formateur affiche aussi ce numéro à côté du nom complet. Le PDF ne l'imprime pas (nom et prénom complets, deux lignes exactes).
  → Aucun autre champ n'est collecté (RGPD) ; le numéro est dérivé de l'ordre d'ajout, n'est pas une donnée sur la personne, et garantit des lignes distinctes. Alternatives écartées : lignes identiques (le candidat choisit au hasard et peut signer à la place de l'autre) ; champ libre de distinction (donnée supplémentaire interdite).
- Un ajout ou une modification de candidat peut changer le libellé des autres (ex. l'ajout de Jacques allonge « DUPONT J. » en « DUPONT Je. »). → Libellés recalculés à chaque affichage, jamais stockés.
- Interface formateur et PDF : nom et prénom complets.

---

## 6. Signatures et feuilles PDF

### 6.1 Signatures
- Côté client (`static/js/signature.js`, commun au mode QR et au mode assisté) : canvas de taille interne fixe **600 × 200 px**, Pointer Events (tactile + souris), bouton « Effacer », envoi de `canvas.toDataURL("image/png")` dans un champ caché `signature`.
- Côté serveur (`services/signatures.py`), dans l'ordre :
  1. Préfixe exact `data:image/png;base64,` ; `base64.b64decode(..., validate=True)`.
  2. Taille décodée ≤ 100 Kio.
  3. Octets magiques PNG.
  4. `PIL.Image.MAX_IMAGE_PIXELS` abaissé (≈ 1 million) ; `format == "PNG"`, dimensions entre 100 × 50 et 1200 × 400, `verify()`, réouverture et `load()` complet.
  5. Signature non vide : au moins 0,2 % de pixels non transparents (seuil à ajuster en test).
  6. **Ré-encodage** en niveaux de gris avec transparence (`LA`), PNG neuf sans métadonnées ; c'est cette image qui est stockée.
- Stockage : `BLOB` dans `emargements.signature_png`. La purge la supprime avec le reste.
- Rendu dans l'interface formateur : route 26, `image/png`, `nosniff`, `no-store`, `inline` ; jamais dans une page publique ni kiosque.
- La signature n'est jamais renvoyée au candidat après envoi.

### 6.2 Feuilles PDF (réponse Q11 / A)
- Une feuille par demi-journée ; l'export d'une formation enchaîne les feuilles de ses demi-journées par ordre chronologique (une nouvelle page par demi-journée).
- En-tête : nom du formateur et organisme (s'ils sont renseignés, table `parametres`, 2.5), intitulé de la formation, dates de la formation, date de la demi-journée, créneau (matin / après-midi), heure de début.
- Tableau classique, une ligne par candidat de la formation (tri nom, prénom) :

| Nom | Prénom | Date et heure d'émargement | Mode | Signature |
|---|---|---|---|---|
| DUPONT | Jean | 12/01/2027 09:07 | QR | (image) |
| MARTIN | Claire | | | |

- Absent = cellules « date et heure », « mode » et « signature » **vides** : jamais barrées, jamais remplies. → Règle CLAUDE.md.
- Colonne **Mode** (« QR » / « Assisté ») retenue. → Explique au lecteur de la feuille (financeur, contrôleur) pourquoi une heure peut être postérieure à la fenêtre QR ; c'est la valeur probante de la donnée `mode`.
- La colonne « Date et heure d'émargement » porte toujours la **date complète** et l'heure réelle de signature, même si elle diffère de la date de la demi-journée (signature assistée un autre jour, Q15). Légende sous le tableau, sur chaque feuille : « QR : signature tracée par le candidat sur son appareil pendant l'ouverture du QR. Assisté : signature tracée par le candidat lui-même sur l'appareil du formateur ; la date et l'heure indiquées sont celles de la signature réelle. » → La feuille reste honnête sur le moment de la signature.
- Si `case_signature_formateur = 1` : cadre vide en bas de chaque feuille, intitulé « Signature du formateur : », à signer à la main après impression (2.5).
- **Page de paramètres** (routes 41-42, `routes/parametres.py`, gabarit `formateur/parametres.html`) : formulaire avec CSRF synchroniseur ; validation serveur : `nom_formateur` ≤ 120 caractères et `organisme` ≤ 200 après `strip()`, vides permis, caractères de contrôle (U+0000–U+001F, U+007F) refusés ; `case_signature_formateur` = case à cocher (présente → 1, absente → 0, toute autre valeur → 400) ; `UPDATE parametres … WHERE id = 1` paramétré ; erreur → formulaire réaffiché avec message, aucune modification ; succès → 303 vers la page avec « Paramètres enregistrés ». Valeurs réaffichées échappées (Jinja2) et passées par `escape` dans le PDF comme les autres textes.
- Heure affichée en Europe/Paris, au format `JJ/MM/AAAA HH:MM`.
- **Bibliothèque : ReportLab** (réponse Q7). → Aucune dépendance système (WeasyPrint exige Pango via Homebrew sur macOS et via le gestionnaire de paquets sur le serveur, impossible à installer sur un hébergement sans terminal) ; ReportLab s'installe par `pip` seul sur macOS comme sur le VPS.
- Construction dans `services/pdf.py` avec `platypus` (`SimpleDocTemplate`, `Table`, `Image`), format A4 paysage ; pas de gabarit HTML pour le PDF.
- **Échappement** : tout texte venant de la base (nom de formation, nom, prénom, nom du formateur, organisme) passe par `xml.sax.saxutils.escape` avant d'entrer dans un `Paragraph`, ou est placé en texte brut dans les cellules. → Le mini-balisage de `Paragraph` interpréterait sinon `<b>`, `<a href>`, `<img src>` contenus dans un nom (injection dans le PDF, lecture de fichier local par `<img>`).
- Signatures incluses (choix du formateur) : l'image PNG stockée est passée en mémoire (`io.BytesIO`) à `reportlab.platypus.Image`, à taille fixe dans la cellule. → PDF autonome, aucun accès fichier ni réseau.
- Réponse PDF : `Cache-Control: no-store`, `Content-Disposition: attachment` avec un nom de fichier sans nom de personne (ex. `emargement-formation-12-2027-01-12-matin.pdf`). → Le nom de fichier se retrouve dans les téléchargements et journaux du poste.

---

## 7. Modèle de menaces

| # | Menace | Impact | Mesure(s) | Test(s) associé(s) |
|---|---|---|---|---|
| M1 | Force brute / bourrage d'identifiants (connexion, page de changement, sortie kiosque) | Prise de contrôle de toutes les données | argon2id ; 5 échecs/compte et 20/IP sur 15 min → blocage 15 min ; compteur commun aux trois portes ; mot de passe ≥ 12 caractères | `test_limitation`, `test_auth` : 5 échecs puis 429 même avec le bon mot de passe ; levée seule après 15 min (horloge simulée) ; échecs à la sortie kiosque et à l'ancien mot de passe comptés |
| M2 | Vol de session (XSS, réseau, poste partagé, appareil confié à un candidat) | Accès formateur | Cookie `HttpOnly`, `Secure`, `SameSite=Strict`, `__Host-` ; CSP ; expiration 30 min / 8 h, 10 min en kiosque ; `no-store` ; hachage du jeton en base ; rotation au changement de mot de passe et à la sortie kiosque | `test_sessions` : attributs du cookie, jeton absent de la base, sessions expirées refusées, cookie réutilisé après déconnexion refusé |
| M3 | Fixation de session | Accès formateur | Nouveau jeton à chaque connexion, changement de mot de passe, sortie kiosque | `test_sessions` |
| M4 | CSRF | Modification à l'insu du formateur ; signature forcée ; entrée forcée en kiosque | Jeton synchroniseur (F, M, K), jetons HMAC signés (connexion, émargement public), SameSite=Strict, contrôle `Origin` sur liste blanche, POST uniquement | Pour chaque route POST : sans jeton / jeton faux / jeton d'une autre session / `Origin` étranger → 403 et aucune modification ; origine supplémentaire configurée acceptée |
| M5 | XSS / injection de balisage (nom piégé, paramètres PDF) | Vol de session, PDF piégé | Autoescape, pas de `|safe`, CSP sans `unsafe-inline`, JS en fichier statique ; échappement XML de tout texte placé dans un `Paragraph` ReportLab (y compris nom du formateur et organisme) | Candidat `<script>alert(1)</script>` échappé partout (liste « NOM P. », kiosque, libellés allongés) ; candidat ou organisme `<img src="/etc/passwd"/>` et `<b>X</b>` → texte littéral dans le PDF, aucune erreur ni image |
| M6 | Injection SQL | Lecture/suppression de la base | Paramètres `?` uniquement ; revue Opus ; test de garde | Nom `Robert'); DROP TABLE candidats;--` stocké tel quel ; recherche des `execute(f"`, `%` ou `+` dans les appels SQL |
| M7 | Rejeu/partage du QR hors fenêtre | Émargement frauduleux hors présence | Fenêtre 60 min + tolérance vérifiée au POST avec l'heure serveur ; régénération ; noms masqués hors fenêtre | `test_fenetre`, `test_public` : 1 min avant → refus ; 0 et 60 min + tolérance − 1 s → accepté ; 60 min + tolérance → refus ; tolérance 0 et 15 ; ancien jeton après régénération → 404 |
| M8 | Double signature | Fausse donnée | Contrôle serveur + `UNIQUE (candidat_id, demi_journee_id)`, commun aux deux modes | Deuxième POST → 409 ; QR puis assisté → 409 ; insertion SQL directe → `IntegrityError` |
| M9 | Usurpation : une personne disposant du QR signe pour une autre pendant la fenêtre | Feuille d'émargement fausse | **Risque accepté par le formateur (réponse Q3)**. Atténuations : fenêtre courte ; le vrai candidat voit « déjà émargé » et alerte le formateur ; contrôle visuel en salle ; le formateur peut « marquer absent » puis faire signer le vrai candidat en mode assisté. QR tournant, identification individuelle, géolocalisation : hors v1 | Tentative sur un nom déjà émargé → 409 sans révéler la signature |
| M10 | Fuite des signatures via les pages publiques ou kiosque | Atteinte aux données, réutilisation | Pages publiques et kiosque : « NOM P. » uniquement ; image servie seulement sur route F ; confirmation sans contenu | Réponses `/e/...` et `/formateur/kiosque...` sans `data:image` (hors canvas vide), sans `signature.png`, sans octets PNG, sans prénom complet |
| M11 | Upload malveillant | Exécution de code, saturation | Base64 strict, taille, octets magiques, Pillow borné, `verify()` + `load()`, ré-encodage, `CHECK` SQL | `test_signatures` : JPEG, GIF, SVG, HTML, PNG tronqué, 10000×10000, > 100 Kio, base64 invalide, image vide → refusés |
| M12 | Énumération | Préparation d'attaques, fuite de noms | Message/temps identiques ; jetons 256 bits ; 404 générique ; clés composites ; noms visibles seulement avec jeton pendant la fenêtre, ou en kiosque | Identifiant inconnu vs mot de passe faux identiques ; `cid` d'une autre formation → 404 (QR et kiosque) |
| M13 | Fuite de secrets | Compromission complète | Secrets en variables d'environnement uniquement ; fichier TOML refusant les clés de type secret ; `.env`, `emargement.toml`, `data/` ignorés par git ; aucun secret journalisé ; SQLite en droits 600 | `test_config` : clé absente/courte → refus ; clé `secret` dans le TOML → refus ; `.gitignore` vérifié ; caplog sans mot de passe ni clé |
| M14 | Logs contenant des données personnelles ou des jetons | Non-conformité RGPD | Journal d'accès uvicorn désactivé ; journal applicatif sans nom, prénom, identifiant, IP ni jeton | caplog pendant connexion, changement de mot de passe, émargement QR et assisté, purge |
| M15 | Déni de service basique | Émargement impossible | 512 Kio par requête ; sémaphore argon2 ; limitation ; Pillow borné ; en ligne : limitation de débit au proxy inverse | Requête de 1 Mio → 413 ; `Content-Length` mensonger → 413 |
| M16 | Absence de HTTPS | Interception du cookie, des signatures, du mot de passe | Cookie `Secure` (formateur via `http://localhost` en test) ; HTTPS obligatoire à la mise en ligne ; HSTS activable. **Risque accepté pour la phase de test uniquement (réponse Q19)** : sur le réseau privé (WPA2/WPA3) du formateur, les signatures des candidats circulent en clair ; jamais sur un réseau public ; HTTPS vérifié par la revue finale avant mise en ligne | Cookie porte `Secure` ; HSTS présent quand activé, refusé sans `https` |
| M17 | Clickjacking | Actions détournées | `frame-ancestors 'none'`, `X-Frame-Options: DENY` | `test_entetes` |
| M18 | Fuite du jeton QR par Referer | Utilisation du QR par un tiers | `Referrer-Policy: same-origin` (aucun `Referer` hors de l'origine ; `no-referrer` exclu, voir 4.6) ; CSP sans ressource externe et `form-action 'self'` ; le `Referer` complet (jeton compris) n'est envoyé qu'à l'application elle-même, qui ne le journalise jamais (M14) | `test_entetes` : valeur exactement `same-origin` sur toutes les réponses (dont `/e/...`, 403, 404) ; test de garde : aucun gabarit ne contient `<meta name="referrer"` ni `referrerpolicy` ; test navigateur facultatif (`tests/e2e/`, marqueur `navigateur`) : connexion réelle en Chromium et aucun `Referer` reçu par un serveur tiers depuis `/e/...`. Vérifié à la main le 2026-12-06 (Chromium) : lien et `location` vers un tiers sans `Referer`, formulaire vers un tiers bloqué par la CSP |
| M19 | Données conservées au-delà de 5 ans | Non-conformité RGPD | Purge interne au démarrage + quotidienne, `secure_delete`, rappel 30 jours avant ; sauvegardes à borner (Q8) | `test_purge` : 5 ans + 1 jour supprimée, 5 ans − 1 jour conservée, 29 février ; tâche relancée au changement de date ; bandeau affiché à J−30, pas à J−31 |
| M20 | Accès d'un candidat à l'interface formateur (hors kiosque) | Accès aux signatures | Toutes les routes `/formateur/*` protégées par dépendance commune | `test_main` : parcours automatique de `app.routes` dans les quatre états de session |
| M21 | **Candidat qui sort du mode kiosque** (URL tapée, retour arrière, nouvel onglet, expiration) | Accès aux noms complets, signatures, exports, réglages | Verrouillage serveur dans la session ; pages sans navigation ; sortie par mot de passe compté dans la limitation ; rotation de session à la sortie ; expiration kiosque → suppression de session, jamais retour au mode normal ; `no-store` ; recommandations README (onglets, épinglage d'écran) | `test_kiosque` : en kiosque, chaque route `/formateur/*` non K → 303/403 ; mauvais mot de passe → reste en kiosque, échec compté ; 5 échecs → 429 ; bon mot de passe → nouveau cookie, ancien refusé ; inactivité 10 min → `/connexion` ; demi-journée purgée → session supprimée |
| M22 | **Signature tracée par le formateur à la place du candidat, ou recueillie après coup** (fraude ou soupçon) | Feuille fausse, perte de valeur probante | Aucune route de présence sans tracé ; seules les routes 30 et 38 insèrent un émargement ; mode assisté borné à `[début de la demi-journée, fin du dernier jour de la formation]` ; date et heure réelles + mode imprimés sur la feuille, avec légende. **Risques résiduels** : impossible de prouver techniquement qui tient le stylet (comme sur papier) ; repousser `date_fin` prolonge la plage, mais reste visible sur la feuille (dates de formation vs date de signature) | Test de garde : `INSERT INTO emargements` présent uniquement dans `modeles/emargements.py`, appelé uniquement par `services/emargement.py` ; `test_fenetre` : 1 s avant le début → refus, début → accepté, un jour ultérieur de la formation → accepté, `date_fin` 23:59:59 → accepté, lendemain de `date_fin` 00:00 → refus (entrée et POST) ; PDF : signature assistée un autre jour → date complète et « Assisté » |
| M23 | **Mot de passe initial resté en variable d'environnement** | Prise de contrôle du compte avant ou après la première connexion | Changement forcé à la première connexion ; variable non lue une fois le compte créé ; avertissement au démarrage ; recommandation de la retirer | `test_compte_initial` : compte existant + variables différentes, sans `FORMATEUR_REINITIALISER` → compte inchangé, avertissement sans valeur ; `test_auth` : session « à changer » limitée aux routes M |
| M24 | Configuration non secrète erronée ou affaiblie | Sécurité affaiblie, QR pointant vers une mauvaise adresse | Validation stricte du TOML (clés inconnues, types, bornes), règles de sécurité non configurables ; URL publique affichée sur la page QR | `test_config` : clé inconnue, valeur hors bornes, `hsts` sans `https` → refus de démarrer |
| M25 | **Réinitialisation du mot de passe par l'environnement** détournée ou réappliquée | Prise de contrôle du compte ; retour involontaire à un ancien mot de passe | Déclenchement seulement par `FORMATEUR_REINITIALISER=1` au démarrage (aucune route web) ; appliquée **une seule fois** par mot de passe (empreinte argon2id `mdp_env_hash`) ; changement forcé ; toutes les sessions coupées ; journal « réinitialisé » sans donnée ; avertissement à chaque démarrage tant que les variables restent ; valeur invalide → refus de démarrer. **Risques résiduels** : quiconque peut modifier l'environnement et redémarrer l'application prend le compte (il contrôle déjà l'hébergement et le fichier SQLite : pas de capacité nouvelle ; README : authentification forte sur le compte de l'hébergeur) ; même fenêtre que M23 entre le redémarrage et la connexion du formateur ; un mot de passe de réinitialisation déjà utilisé n'est jamais réappliqué (voulu, signalé au démarrage) ; restauration d'une ancienne base avec les variables en place → réapplication sans danger | `test_compte_initial` : réinitialisation appliquée (hash, `doit_changer_mdp = 1`, sessions et tentatives « compte » supprimées) ; second démarrage identique → rien ne change ; après changement de mot de passe par le formateur, redémarrage avec les mêmes variables → mot de passe du formateur conservé ; valeur `oui` → refus ; mot de passe absent/trop court → refus sans valeur dans le message ; caplog sans secret |

---

## 8. Dépendances

| Bibliothèque | Usage | Justification |
|---|---|---|
| `fastapi` | Framework web | Imposé par la stack CLAUDE.md. |
| `uvicorn` (sans extras `[standard]`) | Serveur ASGI | Nécessaire pour lancer FastAPI. |
| `jinja2` | Gabarits HTML et PDF | Imposé par la stack ; autoescape. |
| `python-multipart` | Lecture des formulaires | Requis par FastAPI pour `Form(...)`. |
| `argon2-cffi` | Hachage argon2id | Imposé par la règle de sécurité. |
| `qrcode` | Génération du QR (SVG) | Imposé par la stack. |
| `pillow` | Validation et ré-encodage des PNG | Seul moyen fiable de vérifier une image ; aussi utilisé par ReportLab pour les images. |
| `reportlab` | Export PDF | Aucune dépendance système : s'installe par `pip` sur macOS (test) et sur un VPS Linux sans terminal (production). |
| `pytest` (dev) | Tests | Imposé par la stack. |
| `httpx` (dev) | `TestClient` de FastAPI | Requis par le client de test. |
| `playwright` (extra facultatif `navigateur`, hors `test`) | Tests en navigateur réel, marqueur `navigateur`, ignorés si le module ou le navigateur est absent | Le client de test n'applique ni `Referrer-Policy`, ni les règles d'envoi d'`Origin`, ni le dépôt des cookies `Secure` : un blocage réel (2026-12-06, `Origin: null`) est passé inaperçu. Jamais requis pour installer ni pour `python3 -m pytest` ; tests dans `tests/e2e/` (sonnet-testeur) ; exécutés quand une tâche touche les en-têtes, les cookies, le CSRF ou un formulaire, et par la revue Opus avant mise en ligne. |

Non retenus : WeasyPrint (dépendance système Pango, voir 6.2), `tzdata` (macOS et Linux fournissent la base des fuseaux à `zoneinfo`), SQLAlchemy (`sqlite3` paramétré suffit), bibliothèques CSRF/sessions tierces, `python-dotenv`, `pydantic-settings`, bibliothèque TOML tierce (`tomllib` est dans la bibliothèque standard), planificateur de tâches tiers (une boucle `asyncio` suffit pour une purge quotidienne).

Versions : Python ≥ 3.11 (requis par `tomllib`) ; sur macOS, le Python système peut être plus ancien : installation via Homebrew (`brew install python`) ou python.org, commandes en `python3` ; vérification de SQLite ≥ 3.37 au démarrage.

---

## 9. Découpage de l'étape 2 (socle + authentification)

Exécution **séquentielle** S1 → S2 → S3 (fichiers partagés : `main.py`, `conftest.py`, `modeles/formateur.py`). H1 en parallèle de S2/S3 (aucun fichier commun : H1 ne touche que `app/static/css/style.css` et `README.md`, qu'aucune tâche S ne modifie).
Relecture Opus obligatoire après S2 et S3 (authentification). Chaque tâche se termine par `python3 -m pytest` vert ; un blocage suit `docs/organisation.md` §3.
Plus aucune tâche ne dépend d'une CLI : `init-formateur` et `debloquer-connexion` sont supprimés.

| Tâche | Agent | Dépend de | En parallèle de | Fichiers modifiés (exclusifs pendant la tâche) |
|---|---|---|---|---|
| S1 | sonnet-developpeur | — | rien | liste S1 |
| S2 | sonnet-developpeur | S1 | H1 | liste S2 |
| S3 | sonnet-developpeur | S2 relu par Opus | H1 | liste S3 |
| H1 | haiku-assistant | S1 (noms des variables, gabarits de base existants) | S2, S3 | `app/static/css/style.css`, `README.md` |

### S1 — Socle : configuration, base, application minimale (sonnet-developpeur)
Fichiers : `pyproject.toml`, `.gitignore`, `.env.exemple` (noms seulement : `EMARGEMENT_CLE_SECRETE`, `FORMATEUR_IDENTIFIANT`, `FORMATEUR_MOT_DE_PASSE_INITIAL`, `FORMATEUR_REINITIALISER`, `EMARGEMENT_CONFIG`), `emargement.exemple.toml`, `app/__init__.py`, `app/config.py`, `app/horloge.py`, `app/db.py`, `app/schema.sql` (**toutes** les tables de la section 2, colonnes `signe_le`, `mode`, `doit_changer_mdp`, `mdp_env_hash`, `kiosque_demi_journee_id` comprises, et la table `parametres` avec sa ligne unique, 2.5), `app/modeles/__init__.py`, `app/modeles/formateur.py`, `app/securite/__init__.py`, `app/securite/entetes.py`, `app/main.py`, `app/templates/base.html`, `app/templates/base_sans_navigation.html`, `app/templates/erreur.html`, `tests/conftest.py`, `tests/test_config.py`, `tests/test_horloge.py`, `tests/test_db.py`, `tests/securite/test_entetes.py`, `tests/modeles/test_formateur.py`.
Critères d'acceptation :
- `config.py` : secrets lus uniquement dans l'environnement ; paramètres lus dans le TOML (`EMARGEMENT_CONFIG` ou `./emargement.toml`) avec `tomllib` ; refus de démarrer (message nommant la clé ou la variable, jamais une valeur) si clé secrète absente ou < 32 octets, fichier absent, clé inconnue, clé de type secret, type ou bornes invalides (tableau 4.7), `hsts` sans `https`.
- `emargement.exemple.toml` contient toutes les clés du tableau 4.7 avec leur défaut et un commentaire ; il est accepté tel quel par `config.py` une fois `url_publique` renseignée.
- Chaque connexion SQLite a `foreign_keys=ON`, `secure_delete=ON`, WAL, `busy_timeout` ; schéma créé de façon idempotente ; `user_version` = 1.
- Toutes les contraintes de la section 2 sont actives ; la ligne `parametres` (id 1) existe après création du schéma, y compris après une seconde initialisation (idempotence).
- `modeles/formateur.py` : lecture du compte, insertion, mise à jour du hash et de `doit_changer_mdp`, mise à jour de `mdp_env_hash` ; SQL paramétré uniquement. Pas de `modeles/parametres.py` à cette étape (étape 5).
- En-têtes de la section 4.6 ; limite 512 Kio ; contrôle `Origin` sur la liste blanche ; `docs_url/openapi_url` désactivés.
- `horloge.py` : fuseau constant `Europe/Paris`.
- Aucun secret dans le dépôt.
Tests : `test_db` (`foreign_keys` = 1, double émargement → `IntegrityError`, candidat d'une autre formation → `IntegrityError`, cascade complète, signature non PNG → `IntegrityError`, `mode` hors liste → `IntegrityError`, `signe_le` absent → `IntegrityError`, second formateur → `IntegrityError`, `mdp_env_hash` non argon2id → `IntegrityError`, suppression d'une demi-journée → sessions kiosque liées supprimées, `parametres` : ligne id 1 présente avec valeurs par défaut, insertion d'une ligne id 2 → `IntegrityError`, `nom_formateur` de 121 caractères → `IntegrityError`) ; `test_entetes` (CSP, nosniff, frame, referrer `same-origin`, 413, `Origin` étranger → 403, origine supplémentaire → acceptée) ; `test_config` (cas de refus ci-dessus, fichier exemple valide).

### S2 — Mots de passe, création du compte et réinitialisation au démarrage (sonnet-developpeur)
Fichiers : `app/securite/mots_de_passe.py`, `app/securite/compte_initial.py`, `app/main.py` (appel dans le `lifespan`), `app/modeles/formateur.py` (si compléments), `tests/securite/test_mots_de_passe.py`, `tests/securite/test_compte_initial.py`, `tests/modeles/test_formateur.py` (si compléments).
La réinitialisation (Q14) est incluse dans S2. → Même fichier et mêmes tests que la création ; éviter de rouvrir plus tard un fichier de sécurité déjà relu.
Critères d'acceptation :
- Hash `$argon2id$`, paramètres explicites, `check_needs_rehash` disponible ; hash factice ; `valider_nouveau_mot_de_passe` (12–256, ≠ identifiant).
- Base sans compte + variables valides → compte créé, `doit_changer_mdp = 1`, `mdp_env_hash` vérifie le mot de passe initial.
- Base sans compte + variable absente ou invalide → l'application refuse de démarrer avec un message clair, sans la valeur.
- Compte existant → variables jamais lues pour modifier le compte ; avertissement (nom de variable seulement) si `FORMATEUR_MOT_DE_PASSE_INITIAL` est définie.
- Réinitialisation conforme à 4.2 à la lettre : valeurs admises de `FORMATEUR_REINITIALISER`, garantie « une seule fois » par `mdp_env_hash`, transaction unique (hash, empreinte, `doit_changer_mdp = 1`, suppression de toutes les sessions et des tentatives `compte:`), messages et journal sans valeur.
- Aucune sortie ni log ne contient le mot de passe ni l'identifiant.
**Tests de sécurité attendus** :
1. Hachage/vérification, mauvais mot de passe → faux, rehash ; hash factice vérifiable sans exception.
2. Les trois cas de démarrage ci-dessus ; deux démarrages successifs sans `FORMATEUR_REINITIALISER` avec un mot de passe initial différent → hash inchangé.
3. Compte existant + `FORMATEUR_REINITIALISER=1` + nouveau mot de passe valide → connexion possible (vérification argon2) avec le nouveau, plus avec l'ancien ; `doit_changer_mdp = 1` ; sessions (dont une kiosque) supprimées ; tentatives `compte:` supprimées, tentatives `ip:` conservées.
4. Même démarrage répété (mêmes variables) → aucune modification : hash identique, une session créée entre les deux démarrages toujours présente ; avertissement « déjà appliquée ».
5. Après réinitialisation puis changement du mot de passe (simulé par le modèle, `doit_changer_mdp = 0`), redémarrage avec les mêmes variables → mot de passe du formateur et `doit_changer_mdp = 0` conservés.
6. `FORMATEUR_REINITIALISER=oui` (ou `true`, chaîne vide comprise si présente) → refus de démarrer ; `=1` sans `FORMATEUR_MOT_DE_PASSE_INITIAL`, ou avec 11 caractères, ou égal à l'identifiant → refus de démarrer ; le message nomme la variable, jamais la valeur.
7. Base vide + `FORMATEUR_REINITIALISER=1` + variables de création valides → compte créé normalement, avertissement.
8. Erreur simulée au milieu de la réinitialisation → aucune modification partielle (transaction).
9. caplog/capsys sur tous ces cas : ni mot de passe, ni identifiant, ni empreinte.

### S3 — Sessions, CSRF, limitation, connexion, changement de mot de passe (sonnet-developpeur)
Fichiers : `app/securite/sessions.py`, `app/securite/csrf.py`, `app/securite/limitation.py`, `app/securite/dependances.py`, `app/routes/__init__.py`, `app/routes/auth.py` (connexion, déconnexion, mot de passe), `app/routes/tableau_de_bord.py`, `app/templates/connexion.html`, `app/templates/formateur/tableau_de_bord.html` (minimal), `app/templates/formateur/mot_de_passe.html`, `app/main.py` (enregistrement des routes), `tests/conftest.py` (client connecté, helper CSRF), `tests/securite/test_sessions.py`, `test_csrf.py`, `test_limitation.py`, `test_dependances.py`, `tests/routes/test_auth.py`, `tests/routes/test_tableau_de_bord.py`, `tests/test_main.py`.
Critères d'acceptation : sections 4.2 (partie changement), 4.3 à 4.5 respectées à la lettre ; durées de session lues dans la configuration ; message d'échec unique « Identifiant ou mot de passe incorrect » ; journal sans donnée personnelle. `formateur_requis` implémente les états « aucune », « mot de passe à changer » et « normal » du tableau de la section 3, sous forme extensible : l'état « kiosque » sera ajouté à l'étape 4, avec relecture Opus.
**Tests de sécurité attendus** (S3) :
1. GET `/formateur` sans cookie → 303 vers `/connexion` ; POST `/deconnexion` sans cookie → 403.
2. Test générique : toute route de `app.routes` sous `/formateur` refuse une requête non authentifiée (GET → 303, POST → 403).
3. Mauvais mot de passe → échec générique, aucun cookie `__Host-session`.
4. Identifiant inconnu → même statut et même corps que le mauvais mot de passe.
5. 5 échecs → 6ᵉ tentative refusée (429) **même avec le bon mot de passe** ; acceptée 15 min plus tard sans aucune action (horloge simulée).
6. 20 échecs depuis une même IP avec identifiants variés → blocage IP ; `X-Forwarded-For` ignoré sans proxy de confiance.
7. Une connexion réussie réinitialise le compteur « compte » (pas le compteur IP).
8. POST `/connexion` sans jeton CSRF, avec jeton faux, ou sans cookie `__Host-csrf` → 403.
9. POST `/deconnexion` sans jeton CSRF / jeton d'une autre session → 403, session toujours valide.
10. POST avec `Origin: https://evil.example` → 403.
11. Cookie de session : `HttpOnly`, `Secure`, `SameSite=Strict`, `Path=/`, sans `Domain`, nom `__Host-session`.
12. La table `sessions` ne contient pas le jeton du cookie.
13. Fixation : un cookie présent avant connexion n'est pas réutilisé.
14. Inactivité > valeur configurée → refusée ; durée > maximum configuré malgré activité → refusée.
15. Après déconnexion, l'ancien cookie est refusé.
16. `/connexion`, `/formateur` et `/formateur/mot-de-passe` portent `Cache-Control: no-store`.
17. caplog sur tout le parcours : ni identifiant, ni mot de passe, ni jeton, ni IP en clair.
18. Première connexion (`doit_changer_mdp = 1`) → redirection vers `/formateur/mot-de-passe` ; GET `/formateur` → 303 vers cette page ; tout autre POST `/formateur/*` → 403.
19. Changement : ancien mot de passe faux → refus et échec compté (5 → 429) ; nouveau < 12 caractères, égal à l'identifiant ou à l'ancien, ou confirmation différente → refus sans modification ; sans CSRF → 403.
20. Changement réussi → `doit_changer_mdp = 0`, une autre session ouverte en parallèle est refusée, l'ancien cookie de la session courante est refusé, un nouveau cookie est émis, connexion possible avec le nouveau mot de passe et impossible avec l'ancien ; `mdp_env_hash` inchangé.
21. Après une réinitialisation (S2, via `lifespan` du client de test) : connexion avec le mot de passe d'environnement → état « mot de passe à changer » (comme test 18).
Vérification manuelle (rapport O1) : le cookie est bien déposé sur `http://localhost` dans le navigateur réel du formateur.

### H1 — Style et README initial (haiku-assistant, en parallèle de S2/S3)
Fichiers : `app/static/css/style.css`, `README.md` (installation sur macOS : Python ≥ 3.11 via Homebrew ou python.org, environnement virtuel `python3 -m venv .venv`, `python3 -m pip install -e .`, commandes en `python3` ; aucune dépendance système à installer ; copie de `emargement.exemple.toml` en `emargement.toml` et réglage de `url_publique`, variables d'environnement de la section 4.7, premier démarrage et changement obligatoire du mot de passe, **retrait de `FORMATEUR_MOT_DE_PASSE_INITIAL` après la première connexion**, procédure « mot de passe oublié » (4.2 : `FORMATEUR_REINITIALISER=1` + **nouveau** mot de passe long et aléatoire jamais utilisé auparavant, redémarrage, connexion, changement obligatoire, puis retrait des deux variables ; activer l'authentification forte sur le compte de l'hébergeur), lancement avec `--no-access-log --workers 1`, accès formateur par `http://localhost` en phase de test, **phase de test uniquement sur un réseau privé WPA2/WPA3, jamais un Wi-Fi public, HTTPS obligatoire avant mise en ligne** (Q19), rappel registre des traitements (données des candidats dont le mode d'émargement, empreintes HMAC 24 h, nom du formateur sur les feuilles, durée 5 ans et justification), synchronisation NTP).
Critères d'acceptation : aucune dépendance CSS externe, aucun style en ligne (CSP), aucune valeur secrète ni exemple de mot de passe réaliste dans le README, aucune mention de cron ni de CLI ; commandes testées sur la base des fichiers S1 (`pyproject.toml`, `emargement.exemple.toml`, `.env.exemple`) ; noms des variables identiques à `.env.exemple` ; CSS : classes utilisées par `base.html`, `base_sans_navigation.html`, `erreur.html` (S1) au minimum, contraste lisible, canvas de signature et boutons utilisables au doigt (cibles ≥ 44 px).
Tests : aucun test Python (pas de code) ; vérification par relecture Opus du README (sécurité) avant fusion.
Interdit : tout fichier de `app/securite/`, `app/routes/`, `app/templates/`, `app/config.py`, `tests/`. Besoin d'une classe CSS dans un gabarit → signalé dans `docs/blocages.md`, pas de modification du gabarit.

### Revue O1 — opus-architecte
Relecture de S1–S3 contre les sections 4 et 7, exécution des tests, vérification de la liste des routes protégées, vérification manuelle du cookie sur `localhost`, mise à jour de `docs/retours.md`.

(Étapes suivantes, pour information : 3 — formations, demi-journées, candidats, QR, libellés « NOM P. » avec allongement (5.3) ; 4 — émargement public, signatures, **mode assisté jusqu'à la fin de la formation et kiosque** (relecture Opus) ; 5 — marquer absent, **page de paramètres PDF** (routes 41-42, `modeles/parametres.py`), export PDF avec en-tête, légende et case de signature ; 6 — purge interne, tâche quotidienne et bandeau de rappel.)

---

## 10. Points ouverts et écarts

### 10.1 Écarts ou ajouts par rapport à CLAUDE.md
Validés par les réponses du formateur ou découlant de la conception. Les anciens écarts ⚠ (mode d'émargement, signature assistée hors fenêtre, fenêtre confirmée + tolérance, purge interne) **ne sont plus des écarts** : CLAUDE.md a été mis à jour par opus-architecte avec l'accord explicite du formateur (Q17), ainsi que le périmètre (mode assisté, page de changement de mot de passe, en-tête PDF paramétrable).
1. **Tables techniques** `formateur`, `sessions`, `tentatives_connexion`, et table `parametres` (une ligne). → Nécessaires à la sécurité ou à l'en-tête PDF ; aucune donnée de candidat.
2. **Empreinte HMAC de l'IP** (et de l'identifiant saisi) conservée 24 h. → Donnée personnelle indirecte, minimisée ; à mentionner au registre.
3. **Nom du formateur** stocké (`parametres.nom_formateur`). → Donnée du responsable de traitement lui-même, saisie par lui (Q18) ; « Données collectées » de CLAUDE.md vise explicitement les candidats et mentionne ce stockage (mise à jour avec l'accord du formateur, 2026-12-06) : **plus un écart** ; à mentionner au registre.
4. **Réinitialisation du mot de passe par variables d'environnement au démarrage** (`FORMATEUR_REINITIALISER`, Q14), avec empreinte `mdp_env_hash`. → Compatible avec la règle « secrets uniquement dans des variables d'environnement » ; mécanisme révisable plus tard (formateur).
5. **Numéro d'ordre « (1) », « (2) »** pour les homonymes complets dans les listes publique, kiosque et formateur (5.3). → Dérivé de l'ordre d'ajout, aucun champ collecté.
6. **Signature ré-encodée** : le PNG stocké n'est pas l'octet-pour-octet envoyé. → Sécurité.
7. **`secure_delete`** et vidage du WAL lors de la purge. → Dans l'esprit RGPD.
8. **Pas de CLI** ; compte créé au démarrage depuis l'environnement ; changement de mot de passe obligatoire par page web.
9. **CSRF sur la route publique** par jeton signé (sans cookie).
10. **Listes publiques et kiosque en libellés courts** (« NOM P. », allongés seulement si nécessaire), masquées hors fenêtre, sans statut « a signé ». → Plus restrictif que CLAUDE.md (réponses Q5, Q16).
11. **Cookie `Secure` maintenu** : formateur sur `http://localhost` en phase de test ; mode assisté sur ce même poste ; candidats en HTTP sur réseau privé pendant la phase de test uniquement (Q19).
12. **Fichier de configuration TOML** non secret, hors dépôt, exemple versionné.
13. **Dépendances hors liste CLAUDE.md** : `pillow`, `python-multipart`, `httpx` (dev). `sqlite3` plutôt que SQLAlchemy ; ReportLab plutôt que WeasyPrint (les deux étaient permis).
14. **Journal d'accès uvicorn désactivé**.
15. **Limite de 512 Kio** par requête et limitation de concurrence argon2.
16. **Pas de suppression manuelle** d'une formation ; suppression d'un candidat ou d'une demi-journée seulement sans émargement ; date/heure d'une demi-journée verrouillées après le premier émargement.
17. **Rappel de purge** sur le tableau de bord 30 jours avant (configurable).
18. **Migration de schéma** par `PRAGMA user_version`.
19. **`Referrer-Policy: same-origin`** au lieu de `no-referrer` (4.6, M18). → `no-referrer` rendait toute soumission de formulaire impossible en navigateur réel (`Origin: null`) ; `same-origin` n'envoie toujours rien hors de l'origine.

### 10.2 Questions encore ouvertes pour le formateur
Aucune ne bloque l'étape 2.
- **Q8 — Sauvegardes** : reportées ; à concevoir avant la mise en ligne, avec une rotation bornée pour respecter la purge à 5 ans.

### 10.3 Questions tranchées en révision 3 (rappel)
- Q14 : réinitialisation par `FORMATEUR_REINITIALISER=1` + nouveau mot de passe, une seule fois (4.2, M25), dans S2.
- Q15 : signature assistée de l'heure de début de la demi-journée jusqu'à la fin du dernier jour de la formation (5.2) ; date et heure réelles + mode sur le PDF (6.2).
- Q16 : plus court préfixe distinguant du prénom ; homonymes complets numérotés (5.3).
- Q17 : CLAUDE.md mis à jour (périmètre 1, 6, 8, 9 ; règles métier ; sécurité « contrôle serveur » ; RGPD données collectées et purge).
- Q18 : table `parametres` dans le schéma dès S1, page à l'étape 5, case de signature vide à signer à la main (2.5, 6.2).
- Q19 : phase de test sur réseau privé, M16 accepté pour cette phase uniquement (4.3).
