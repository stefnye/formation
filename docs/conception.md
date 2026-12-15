# Conception — Application d'émargement (v1)

Rédigé par opus-architecte (étape 1 : conception, aucun code).
Référence : `CLAUDE.md`, `docs/organisation.md`.
Révision 2 (2026-12-05) : intègre les réponses du formateur aux questions Q1 à Q13 et aux points de clarification A, C, D, G (poste de test : macOS ; production : VPS Linux sans terminal).
Révision 3 (2026-12-05) : intègre les réponses Q14 (réinitialisation par l'environnement), Q15 (signature assistée jusqu'à la fin de la formation), Q16 (allongement du prénom en cas d'homonymie), Q17 (CLAUDE.md mis à jour avec l'accord du formateur), Q18 (en-tête PDF paramétrable depuis l'application), Q19 (phase de test sur réseau privé).
Révision 4 (2026-12-06) : découpage de l'étape 3 (section 11) ; modules `services/saisie.py` et `services/conservation.py` ajoutés à l'architecture ; questions Q20 et Q21.
Révision 5 (2026-12-08) : découpage de l'étape 4 (section 12, décisions E1 à E26) ; module `securite/journal_acces.py` ; « Marquer absent » avancé à l'étape 4 ; questions Q22 et Q23.
Statut : étapes 2 et 3 closes (étape 3 validée par le formateur, 95399fd) ; découpage de l'étape 4 en section 12 ; questions ouvertes Q8, Q20 à Q23, aucune ne bloque l'étape 4.
Révision 6 (2026-12-15) : étape 4 close (R4e, 3dc5136) ; règles Q21 et « témoin des mutations » ajoutées à CLAUDE.md (accord du formateur, 2026-12-15) ; découpage de l'étape 5 (section 13, décisions F1 à F24) ; menaces M26 à M30 ; questions Q26 à Q30.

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
│   │   ├── entetes.py            # middleware : en-têtes HTTP de sécurité, limite de taille, contrôle Origin
│   │   └── journal_acces.py      # middleware : journal d'accès applicatif, chemin /e/{jeton} masqué (12, E21)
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
│   │   ├── saisie.py             # validation et normalisation des entrées des formulaires (textes, dates, heures, créneau) (11)
│   │   ├── conservation.py       # seuil de conservation de 5 ans (source unique pour la saisie et la purge) (11)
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
│   │   └── public/               # liste_noms, signer, confirmation, fermee, deja_emarge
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
    │   ├── test_saisie.py   test_conservation.py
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

#### 2.5 bis Schéma n° 2 : logo, cachet, numéro de déclaration d'activité (réponse Q29, 2026-12-15 ; détail en 13.1, F25 à F38)

```sql
-- Migration 1 → 2 (une transaction BEGIN IMMEDIATE, PRAGMA user_version = 2 dans la même transaction)
ALTER TABLE parametres ADD COLUMN numero_declaration TEXT NOT NULL DEFAULT ''
    CHECK (numero_declaration = '' OR (length(numero_declaration) = 11 AND numero_declaration NOT GLOB '*[^0-9]*'));
ALTER TABLE parametres ADD COLUMN cachet_sur_feuilles INTEGER NOT NULL DEFAULT 0
    CHECK (cachet_sur_feuilles IN (0, 1));
CREATE TABLE images_entete (
    nature  TEXT PRIMARY KEY CHECK (nature IN ('logo', 'cachet')),
    png     BLOB NOT NULL CHECK (length(png) BETWEEN 8 AND 1200000
                                 AND substr(png, 1, 8) = X'89504E470D0A1A0A'),
    largeur INTEGER NOT NULL CHECK (largeur BETWEEN 1 AND 600),
    hauteur INTEGER NOT NULL CHECK (hauteur BETWEEN 1 AND 600)
) STRICT;
```

Décisions :
- **Migration n° 2** (`VERSION_SCHEMA = 2`), alors que 2.5 l'évitait : le besoin (Q29) est nouveau. Base neuve : `schema.sql` contient directement le schéma n° 2 ; base n° 1 : script de migration `1 → 2` seul. Base plus récente : refus inchangé. → Une base vit 5 ans : chaque version doit être atteinte par les deux chemins, vérifiés égaux par un test (colonnes, défauts, contraintes rejouées).
- **Images dans une table séparée**, pas en colonnes de `parametres`. → `parametres` est lue par les pages publique et kiosque (identité sous la mention, Q30) : aucune image n'y est chargée ; une seule fonction lit la colonne `png`, gardée nommément comme `signature_png`.
- **Le fichier d'origine n'est jamais stocké** : ni ses octets, ni son nom, ni son type déclaré ; seule l'image ré-encodée (PNG RGB, 600 × 600 au plus, sans métadonnée) l'est. → Les métadonnées (EXIF, GPS, appareil, logiciel) et le nom du fichier sont des données sur le poste ou la personne, inutiles à la feuille.
- `cachet_sur_feuilles` **à 0 par défaut** (Q31, provisoire) ; le logo s'imprime dès qu'il existe ; le numéro s'imprime s'il est renseigné. → Un cachet authentifie la feuille : il n'y figure que par un acte explicite du formateur (même raisonnement que l'absence de signature stockée ci-dessus).
- Logo, cachet et numéro sont des données de l'organisme (responsable de traitement), **non purgées** avec les formations, supprimables à tout moment depuis la page des paramètres (`secure_delete` actif). → Comme `nom_formateur` ; à mentionner au registre (un logo peut représenter une personne).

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
| 41 | GET | `/formateur/parametres` | Formulaire « Paramètres » (nom du formateur, organisme, numéro de déclaration d'activité, case de signature, case du cachet ; aperçus et formulaires d'envoi du logo et du cachet) | F | — | |
| 42 | POST | `/formateur/parametres` | Enregistre les champs texte et les cases (validation F12, F28) | F | oui | |
| 43 | POST | `/formateur/parametres/images/{nature}` | Envoi (`multipart/form-data`) du logo ou du cachet ; `nature` ∈ {`logo`, `cachet`}, sinon 404 (F30 à F33) | F | oui | |
| 44 | POST | `/formateur/parametres/images/{nature}/supprimer` | Supprime le logo ou le cachet (F35) | F | oui | |
| 45 | GET | `/formateur/parametres/images/{nature}.png` | Aperçu de l'image stockée, `image/png` fixe, 404 si absente (F34) | F | — | |

Décisions :
- Préfixe `/formateur` pour tout l'espace protégé, **kiosque compris**, + test automatique qui parcourt `app.routes` et vérifie, pour chaque route sous `/formateur`, le comportement attendu dans chacun des quatre états de session. → Rend exécutable la consigne « vérifier la liste des routes protégées ».
- Préfixe court `/e/{jeton}` pour le public. → QR moins dense, plus facile à scanner.
- Modifications en POST uniquement. → Un lien piégé ou un préchargement ne peut rien modifier.
- Jeton inconnu sur `/e/...` : 404 générique. → Pas d'oracle sur l'existence d'un jeton.
- Pas de documentation automatique (`docs_url=None, redoc_url=None, openapi_url=None`). → Ne pas exposer la carte des routes.
- **Route de suppression d'une formation retirée** (réponse Q13). → Seule la purge à 5 ans supprime une formation.
- **Seules les routes 30 et 38 créent un émargement**, toutes deux via `services/emargement.py`. → Un seul chemin d'écriture à relire ; le formateur n'a aucune route pour « marquer présent ».
- **Page « Changer mon mot de passe » dès l'étape 2** (routes 5-6). → Changement obligatoire à la première connexion et aucun terminal sur l'hébergement.
- **Paramètres PDF en routes F** (41-45, dont l'envoi, la suppression et l'aperçu du logo et du cachet, Q29), pas M ni K. → Un compte au mot de passe à changer ou un appareil en kiosque ne doit modifier aucune donnée ; mis en œuvre à l'étape 5 avec l'export PDF.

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
  Précisé en section 12 : dimensions exactes 600 × 200 lues dans l'en-tête avant `load()` (E2), seuil de 240 pixels encrés (E3), ré-encodage `LA` (E4).
  6. **Ré-encodage** en niveaux de gris avec transparence (`LA`), PNG neuf sans métadonnées ; c'est cette image qui est stockée.
- Stockage : `BLOB` dans `emargements.signature_png`. La purge (2.4) la supprimera avec le reste : elle est **livrée à l'étape 6** (périmètre v1, point 9) ; jusque-là, aucune donnée n'est supprimée automatiquement. *(Corrigé en R4e : la phrase présentait la purge comme déjà en place.)*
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
| M21 | **Candidat qui sort du mode kiosque** (URL tapée, retour arrière, nouvel onglet, expiration) | Accès aux noms complets, signatures, exports, réglages | Verrouillage serveur dans la session ; pages sans navigation ; sortie par mot de passe compté dans la limitation ; rotation de session à la sortie ; expiration kiosque → suppression de session, jamais retour au mode normal ; `no-store` ; recommandations README (onglets, épinglage d'écran, mot de passe jamais enregistré dans le navigateur de l'appareil) ; champ de sortie `autocomplete="new-password"`, `/connexion` refusée à une session kiosque (C7, R4c) ; identité du responsable sous la mention en texte brut, sans lien, avec `format-detection` désactivé (Q30, F39). **Risque résiduel** : un mot de passe enregistré reste proposé dans une fenêtre privée ou un autre profil | `test_kiosque` : en kiosque, GET `/connexion` → 303 `/formateur/kiosque` et POST `/connexion` → 403 (C7) ; en kiosque, chaque route `/formateur/*` non K → 303/403 ; mauvais mot de passe → reste en kiosque, échec compté ; 5 échecs → 429 ; bon mot de passe → nouveau cookie, ancien refusé ; inactivité 10 min → `/connexion` ; demi-journée purgée → session supprimée |
| M22 | **Signature tracée par le formateur à la place du candidat, ou recueillie après coup** (fraude ou soupçon) | Feuille fausse, perte de valeur probante | Aucune route de présence sans tracé ; seules les routes 30 et 38 insèrent un émargement ; mode assisté borné à `[début de la demi-journée, fin du dernier jour de la formation]` ; date et heure réelles + mode imprimés sur la feuille, avec légende. **Risques résiduels** : impossible de prouver techniquement qui tient le stylet (comme sur papier) ; repousser `date_fin` prolonge la plage, mais reste visible sur la feuille (dates de formation vs date de signature) | Test de garde : `INSERT INTO emargements` présent uniquement dans `modeles/emargements.py`, appelé uniquement par `services/emargement.py` ; `test_fenetre` : 1 s avant le début → refus, début → accepté, un jour ultérieur de la formation → accepté, `date_fin` 23:59:59 → accepté, lendemain de `date_fin` 00:00 → refus (entrée et POST) ; PDF : signature assistée un autre jour → date complète et « Assisté » |
| M23 | **Mot de passe initial resté en variable d'environnement** | Prise de contrôle du compte avant ou après la première connexion | Changement forcé à la première connexion ; variable non lue une fois le compte créé ; avertissement au démarrage ; recommandation de la retirer | `test_compte_initial` : compte existant + variables différentes, sans `FORMATEUR_REINITIALISER` → compte inchangé, avertissement sans valeur ; `test_auth` : session « à changer » limitée aux routes M |
| M24 | Configuration non secrète erronée ou affaiblie | Sécurité affaiblie, QR pointant vers une mauvaise adresse | Validation stricte du TOML (clés inconnues, types, bornes), règles de sécurité non configurables ; URL publique affichée sur la page QR | `test_config` : clé inconnue, valeur hors bornes, `hsts` sans `https` → refus de démarrer |
| M25 | **Réinitialisation du mot de passe par l'environnement** détournée ou réappliquée | Prise de contrôle du compte ; retour involontaire à un ancien mot de passe | Déclenchement seulement par `FORMATEUR_REINITIALISER=1` au démarrage (aucune route web) ; appliquée **une seule fois** par mot de passe (empreinte argon2id `mdp_env_hash`) ; changement forcé ; toutes les sessions coupées ; journal « réinitialisé » sans donnée ; avertissement à chaque démarrage tant que les variables restent ; valeur invalide → refus de démarrer. **Risques résiduels** : quiconque peut modifier l'environnement et redémarrer l'application prend le compte (il contrôle déjà l'hébergement et le fichier SQLite : pas de capacité nouvelle ; README : authentification forte sur le compte de l'hébergeur) ; même fenêtre que M23 entre le redémarrage et la connexion du formateur ; un mot de passe de réinitialisation déjà utilisé n'est jamais réappliqué (voulu, signalé au démarrage) ; restauration d'une ancienne base avec les variables en place → réapplication sans danger | `test_compte_initial` : réinitialisation appliquée (hash, `doit_changer_mdp = 1`, sessions et tentatives « compte » supprimées) ; second démarrage identique → rien ne change ; après changement de mot de passe par le formateur, redémarrage avec les mêmes variables → mot de passe du formateur conservé ; valeur `oui` → refus ; mot de passe absent/trop court → refus sans valeur dans le message ; caplog sans secret |
| M26 | **Injection de balisage dans le PDF** (étape 5) : nom, prénom, intitulé de formation, nom du formateur ou organisme interprétés par le mini-langage de `Paragraph` (ReportLab) : `<img src>` lit un fichier local ou une URL, `<a href>` crée un lien, une balise mal formée fait échouer l'export | Fichiers du serveur intégrés au PDF, requête sortante (SSRF), lien piégé sur une feuille transmise à un financeur, export rendu impossible par un nom | Une seule fonction `pdf._paragraphe(texte)` applique `xml.sax.saxutils.escape` ; aucun autre appel à `Paragraph` dans `app/` ; textes fixes et valeurs calculées (dates, mode) en texte brut ; aucune dépendance à `rl_config` (réglage global ; `trustedSchemes = []` n'arrête pas un chemin sans schéma, vérifié en R5c) | `tests/services/test_pdf.py` : nom `<img src="{chemin d'un PNG valide existant}"/>` → texte littéral extrait par `pypdf`, nombre d'images = nombre de présents, `builtins.open` espionné pendant la construction : aucun chemin ouvert ; `<a href="https://evil.example/">x</a>` → ni `/Annots` ni `/URI` ; `<b>X`, `</para>`, `&amp;`, `"`, `'` → export réussi, texte littéral ; même jeu sur l'intitulé, le nom du formateur et l'organisme ; garde AST `tests/securite/test_pdf_garde.py` |
| M27 | **Ressource externe ou active dans le PDF** (police système, image par chemin ou URL, lien, JavaScript, action d'ouverture, fichier joint) | Pistage à l'ouverture, exécution dans le lecteur, rendu dépendant du poste | Police DejaVu Sans 2.37 embarquée depuis un fichier du paquet (empreinte SHA-256 vérifiée par un test) ; images uniquement depuis `io.BytesIO` ; aucune annotation, action, JavaScript ni fichier joint produits ; aucun accès réseau pendant la construction | `test_pdf` : `socket.socket.connect` et `urllib.request.urlopen` remplacés par des fonctions qui échouent → export réussi ; octets du PDF sans `/URI`, `/JavaScript`, `/JS`, `/OpenAction`, `/AA`, `/Launch`, `/EmbeddedFile`, `/Annots`, `/XFA` ; une seule police embarquée (`/FontFile2`, sous-ensemble `DejaVuSans`) ; empreinte du fichier de police égale à la constante ; garde AST : tout `Image(` de `app/` reçoit un `io.BytesIO(…)` |
| M28 | **Déni de service par l'export** (formation très longue, Q20 : aucun plafond ; double clic ; signatures nombreuses ou anormales en base) | Serveur saturé (processeur, mémoire), émargement en cours ralenti | `MAX_LIGNES_EXPORT = 5000` (candidats × demi-journées) contrôlé **avant** la lecture des signatures → 409 ; un seul export à la fois (sémaphore, 503 après 30 s d'attente) ; route `def` (pool de fils) ; chaque signature relue avec contrôle des dimensions exactes 600 × 200 et du mode `LA` sur l'en-tête **avant** `load()` ; longueurs bornées par les `CHECK` (aucune ligne plus haute qu'une page). Mesure R5c : 5 000 lignes, 4,3 s, 75 Mio | `tests/routes/test_exports.py` : constante abaissée à 3, formation de 4 lignes → 409 et `pdf.construire` jamais appelé (espion), lecture des signatures jamais appelée ; sémaphore tenu par le test, attente ramenée à 0 → 503 ; `test_pdf` : signature stockée 601 × 200 ou RGBA → « Signature illisible » dans la cellule, `Image.load` jamais appelé sur elle (espion) ; nom de 100 caractères sans espace, intitulé et organisme de 200 → export sans `LayoutError` |
| M29 | **Fuite d'une feuille par le cache, le nom du fichier ou les métadonnées** | Noms et signatures dans le cache du navigateur, l'historique des téléchargements, les propriétés du fichier | `Cache-Control: no-store` (middleware, préfixe `/formateur`) ; `Content-Disposition: attachment` ; nom de fichier fait d'identifiants numériques, de la date et du créneau seulement ; métadonnées : titre fixe « Feuille d'émargement », auteur, créateur, producteur, sujet et mots-clés vides, mode `invariant` (dates et `/ID` fixes, aucune information sur le poste) ; horodatage réel imprimé sur la page | `test_exports` : `Content-Type: application/pdf`, `Cache-Control: no-store`, `Content-Disposition` exact sur 34 et 35 ; nom conforme à `^emargement-[a-z0-9-]+\.pdf$` avec une formation nommée en ASCII (« Atelier ») : le nom n'y figure pas ; `test_pdf` : métadonnées lues par `pypdf` **égales** au dictionnaire attendu ; deux constructions identiques (horloge figée) → octets identiques |
| M30 | **Export ou paramètres atteints sans session, en « mot de passe à changer » ou depuis le kiosque** | Remise à un candidat des noms complets et de toutes les signatures d'une formation ; modification de l'en-tête | Routes 34, 35, 41, 42 en accès F (`formateur_requis`), POST 42 avec `verifier_csrf` ; aucun lien depuis les pages publiques et kiosque | Parcours générique `tests/test_main.py` (quatre états, `outils.routes`, liste affirmée non vide) avec les quatre routes dans `ROUTES_ATTENDUES` ; `test_exports` : en kiosque, GET 34 et 35 → 303 `/formateur/kiosque` sans appel à `pdf.construire` ni corps PDF ; cookie expiré, invalide ou démesuré → 303 `/connexion`, puis connexion possible (non-blocage) ; `tests/routes/test_parametres.py` : CSRF (sans jeton, jeton faux, autre session, `Origin` étranger) → 403 et ligne `parametres` inchangée ; kiosque : `test_kiosque::test_aucune_page_du_kiosque_n_expose_…` (aucun lien hors kiosque) |
| M31 | **Image d'en-tête malveillante ou indiscrète** (logo, cachet ; étape 5, Q29) : bombe de décompression, fichier polyglotte (HTML, SVG, script) servi puis interprété par le navigateur, faille d'un décodeur rare de Pillow, métadonnées (EXIF, GPS, appareil, profil ICC) ou nom de fichier d'origine conservés puis imprimés ou servis, image démesurée qui sature la base ou le PDF, envoi forcé par CSRF | Exécution dans le navigateur du formateur, saturation, fuite de la position ou de l'identité du poste, feuille piégée transmise à un financeur | Formats PNG et JPEG seuls (`Image.open(…, formats=["PNG", "JPEG"])` **et** contrôle de `format` ∈ {`PNG`, `JPEG`, `MPO`}) ; fichier ≤ 400 Kio (lecture bornée à 400 Kio + 1 octet), sous la limite de 512 Kio du middleware ; dimensions lues dans l'en-tête **avant** `load()` : 16 à 4000 px par côté et 1 000 000 pixels au plus ; une seule image (`n_frames == 1`, sauf MPO : première image seule) ; modes admis `1`, `L`, `LA`, `P`, `RGB`, `RGBA`, `CMYK` ; `load()` dans un `try` (toute exception → refus) ; orientation EXIF appliquée puis **image neuve** (`Image.new` + collage sur fond blanc, RGB), réduite pour tenir dans 600 × 600, ré-encodée en PNG sans `pnginfo`, `exif` ni `icc_profile` ; résultat relu et contrôlé avant stockage ; `CHECK` SQL (octets magiques, taille, dimensions) ; nom et type déclarés du fichier jamais lus ; aperçu servi en `image/png` fixe, `nosniff`, `no-store`, sans nom d'origine ; PDF : image relue avec contrôle (PNG, RGB, ≤ 600 × 600) avant `load()`, passée par `io.BytesIO` ; routes F, CSRF synchroniseur. **Risque résiduel** : faille inconnue des décodeurs PNG/JPEG de Pillow (Pillow tenu à jour ; surface limitée au formateur authentifié) | `tests/services/test_images_entete.py` : GIF, BMP, TIFF, WebP, ICO, SVG, PDF, HTML, polyglotte PNG+HTML (octets ajoutés après `IEND` : absents du résultat), PNG tronqué, APNG à deux images, PNG 16 bits, bombe 20 000 × 20 000 (`load` jamais appelé, espion), 4001 × 10, 1001 × 1000, zTXt géant → refusés avec un message sans valeur ; JPEG avec EXIF GPS et orientation 6 → résultat sans bloc `eXIf`, `iCCP`, `tEXt`, `zTXt`, `iTXt`, `tIME`, sans la chaîne GPS ni le nom d'appareil, tourné ; PNG RGBA → RGB sur fond blanc ; 1200 × 300 → 600 × 150 ; `tests/securite/test_images_entete_garde.py` (lecteurs nommés de `png`, aucun accès à `.filename` ni `.content_type`, `formats=` exact) ; `tests/routes/test_parametres.py` (route 43 : 400 Kio + 1 → 400 sans écriture, 600 Kio → 413 du middleware, CSRF, aperçu : en-têtes exacts, nom d'origine absent de toute réponse et de tout journal) ; `tests/test_db.py` (`CHECK` : JPEG brut, 601 px, 1 200 001 octets → `IntegrityError`) |
| M32 | **Cachet ou logo apposé sans acte du formateur** (session volée, CSRF, cachet imprimé d'office sur toute feuille exportée) | Feuille revêtue du cachet de l'organisme sans contrôle, perte de valeur probante | Cachet imprimé seulement si `cachet_sur_feuilles = 1` (case décochée par défaut, Q31) ; routes 42 à 44 en F avec CSRF ; aperçu sur la page des paramètres ; suppression possible à tout moment ; le cachet imprimé est une **reproduction** : il ne remplace pas la signature manuscrite (case vide maintenue, F8) | `tests/services/test_pdf.py` : cachet stocké et case à 0 → aucune image de cachet dans le PDF ; case à 1 → une image, sur la dernière page de chaque feuille ; `tests/routes/test_parametres.py` : CSRF faux sur 42, 43, 44 → 403, rien d'écrit ni supprimé ; parcours générique `test_main` (43 à 45 dans `ROUTES_ATTENDUES`) |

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
20. **Mention d'information des candidats** sur les listes publique et kiosque (12, E25, Q22 ; texte final H8, 12.4). → Information RGPD au moment de la collecte ; un texte, aucune donnée ni fonctionnalité nouvelle. **Plus un écart** : règle P3 ajoutée à CLAUDE.md (accord du formateur, 2026-12-14).
23. **Cohérence créneau / heure** (Q21, E6) : matin avant 13:00, après-midi à 12:00 ou plus tard. → Décision du formateur (2026-12-14). **Plus un écart** : règle ajoutée à CLAUDE.md, « Règles métier » (accord du formateur, 2026-12-15).
21. **Journal d'accès applicatif affiché en production** (12, E21), sans IP ni jeton. → Remplace le journal d'uvicorn désactivé (4.7) et sert au diagnostic réseau de la phase de test. **Plus un écart** : règle P2 ajoutée à CLAUDE.md (accord du formateur, 2026-12-14).
22. **Rotation de session à l'entrée du kiosque**, durée absolue conservée (12, E13). → Renforce 4.3.

### 10.2 Questions encore ouvertes pour le formateur
Aucune ne bloque l'étape 2.
- **Q8 — Sauvegardes** : reportées ; à concevoir avant la mise en ligne, avec une rotation bornée pour respecter la purge à 5 ans.
- Q20 à Q25 : **tranchées par le formateur le 2026-12-14** (10.4).
- Q26 à Q30 : **tranchées par le formateur le 2026-12-15** (10.4).
- Q31 à Q33 (étape 5, en-tête élargi et identité) : ouvertes, voir 13.6 ; aucune ne bloque (décisions provisoires).

### 10.3 Questions tranchées en révision 3 (rappel)
- Q14 : réinitialisation par `FORMATEUR_REINITIALISER=1` + nouveau mot de passe, une seule fois (4.2, M25), dans S2.
- Q15 : signature assistée de l'heure de début de la demi-journée jusqu'à la fin du dernier jour de la formation (5.2) ; date et heure réelles + mode sur le PDF (6.2).
- Q16 : plus court préfixe distinguant du prénom ; homonymes complets numérotés (5.3).
- Q17 : CLAUDE.md mis à jour (périmètre 1, 6, 8, 9 ; règles métier ; sécurité « contrôle serveur » ; RGPD données collectées et purge).
- Q18 : table `parametres` dans le schéma dès S1, page à l'étape 5, case de signature vide à signer à la main (2.5, 6.2).
- Q19 : phase de test sur réseau privé, M16 accepté pour cette phase uniquement (4.3).

### 10.4 Questions tranchées par le formateur (étape 4 le 2026-12-14, étape 5 le 2026-12-15)

**Validation de l'étape 4 (2026-12-14)**
- **Q20 — Plafond de durée d'une formation : aucun.** D10 devient définitive (bornes 2000–2099 et seuil de conservation seulement). → Choix métier du formateur ; la plage assistée longue (M22) reste bornée par `date_fin` et tracée par le mode et l'heure réelle sur la feuille.
- **Q21 — Cohérence créneau / heure : OUI.** Un « matin » doit commencer avant 13:00 ; un « après-midi » à 12:00 ou plus tard (12:00 à 12:59 acceptés pour les deux). Contrôle serveur aux routes 13 et 16 : tâche E6 (12.4). D11 est remplacée. → Une heure mal saisie décale la fenêtre QR et ne se corrige plus après le premier émargement.
- **Q22 — Mention d'information des candidats : texte complété par Opus** (accord du formateur sur le principe : « les informations qui te paraissent le mieux »), conforme à l'article 13 du RGPD et à CLAUDE.md : texte en 12.4 (H8), remplace celui d'E25. → L'ancien texte ne citait ni la date, ni la présence, ni le mode d'émargement, ni le responsable, ni la réclamation CNIL.
- **Q23 — « Marquer absent » sans limite de temps : confirmé**, avec la case de confirmation (E20 inchangée). → Décision du formateur ; CLAUDE.md « sans historique » respecté.
- **Q24 — Page « Accès refusé » : corrigée avant les premiers essais réels avec des candidats**, donc dans la clôture de l'étape 4 (C8, 12.4), avant l'étape 5.
- **Q25 — Règles P1, P2 (Sécurité) et P3 (RGPD) : acceptées** et ajoutées à CLAUDE.md par opus-architecte (accord du formateur, 2026-12-14). → Elles décrivent l'existant (C6, C7, E25) : aucune correction de code, une garde structurelle P1 ajoutée par T5.
- **Safari et Brave sur `http://localhost:8000` : fonctionnent** (essai du formateur, cookie `Secure` accepté). → Aucune modification de l'attribut `Secure` ; entrée de `docs/retours.md` fermée.

**Étape 5 (2026-12-15)** — réponse du formateur : « Q26 portrait, Q27 noms prenoms complets, Q28 oui, Q29 à ajouter dans la configuration generale dans le site, Q30 oui à mettre dans les configurations dans le site ».
- **Q26 — Orientation : portrait.** F3 devient définitive. → Recommandation confirmée.
- **Q27 — Noms complets sur la feuille.** F5 devient définitive. → Recommandation confirmée.
- **Q28 — Export d'une demi-journée à venir : oui** (feuille vierge). F14 inchangée, définitive. → Recommandation confirmée.
- **Q29 — Logo, cachet et numéro de déclaration d'activité : à ajouter, dans les paramètres généraux du site.** La recommandation (« pas de champ nouveau ») est écartée par le formateur ; c'est un accord explicite pour **élargir l'en-tête**, qui reste le point 8 du périmètre v1 (« en-tête paramétrable depuis l'application »), pas une fonctionnalité hors v1. Conception : 2.5 bis, F25 à F38, M31, M32 ; tâches X5, X2b, X1b, X6, T9 (13.3).
- **Q30 — Identité du responsable sous la mention d'information : oui, configurable dans ces mêmes paramètres** (nom du formateur et organisme). F23 est remplacée par F39 à F41 ; tâches X7 et H11 (13.3). → Article 13 du RGPD (identité du responsable) ; P3 reste respectée (mention sur la liste publique et la liste du kiosque), M21 aussi (aucun lien).
- **À reporter dans CLAUDE.md** (hors règles de sécurité et RGPD, donc par opus-architecte en R5) : périmètre, point 8, « en-tête paramétrable depuis l'application (nom du formateur, organisme, numéro de déclaration d'activité, logo, cachet, case de signature du formateur) ». Les compléments des sections « Sécurité » et « Conformité RGPD » attendent l'accord du formateur (Q33).

---

## 11. Découpage de l'étape 3 (formations, demi-journées, candidats, QR, libellés)

Rédigé par opus-architecte (2026-12-06), après validation de l'étape 2 par le formateur.
Périmètre : routes 7 à 24 (section 3), jetons QR et fenêtre (5.1, **affichage seulement**), libellés « NOM P. » avec allongement (5.3), correction de la course connexion / changement de mot de passe (`docs/retours.md`).
Hors étape 3 : routes `/e/...` (émargement candidat), kiosque et plage du mode assisté, signatures, image de signature (route 26), marquer absent, PDF, paramètres, purge et bandeau de rappel. Un QR scanné à l'étape 3 mène donc à une 404 : c'est attendu.

### 11.1 Décisions prises pour l'étape 3 (non tranchées jusqu'ici)

| # | Décision | Justification |
|---|---|---|
| D1 | **Dates affichées `JJ/MM/AAAA`** ; demi-journées précédées du jour en toutes lettres (« lundi 11/01/2027 ») ; heures `HH:MM` sur 24 h ; créneaux « Matin » / « Après-midi ». Noms des jours **en dur** dans `services/affichage.py`, jamais via `locale`. | Format attendu en France ; `locale` dépend du système (macOS en test, VPS en production) et n'est pas fiable. |
| D2 | **Saisie** : `<input type="date">` (`AAAA-MM-JJ`) et `<input type="time">` (`HH:MM`) ; le serveur valide par expression régulière **ASCII** stricte (`[0-9]`, jamais `\d`) **avant** `date.fromisoformat`. | `\d` accepte les chiffres non ASCII et `fromisoformat` (Python ≥ 3.11) accepte aussi `20270111` : sans regex stricte, deux écritures d'une même date passeraient. |
| D3 | **Textes (nom de formation, nom, prénom)** : NFC, `strip()`, suites d'espaces réduites à une espace (au sens de `\s` Unicode : tabulation, retours à la ligne, U+001C–U+001F, U+0085, espaces insécables compris ; précision R3a), puis **refus de tout caractère de catégorie Unicode `C*`** (contrôle, format dont U+202E, privé, non attribué) ; longueur après normalisation : formation 1–200, nom et prénom 1–100. Aucun autre caractère refusé (`<`, `'`, `"` permis : l'échappement est le rôle des gabarits). | Les caractères de format (inversion bidirectionnelle) permettent de maquiller un libellé public ; `O'Brien` doit rester saisissable ; bornes identiques aux `CHECK` SQL. |
| D4 | **Bornes de dates** : toute date entre 2000-01-01 et 2099-12-31 ; `date_fin ≥ date_debut` ; **`date_fin ≥ seuil de purge`** (`services/conservation.seuil_de_purge(aujourd_hui)`, aujourd'hui en Europe/Paris), sinon refus « Cette formation serait supprimée immédiatement (conservation de 5 ans dépassée). » | Une formation plus ancienne serait effacée par la purge de l'étape 6 dès le démarrage suivant ; la fonction de seuil est la source unique que la purge réutilisera (2.4 : saisie et purge ne peuvent pas diverger). |
| D5 | **Date d'une demi-journée dans `[date_debut, date_fin]` de sa formation**, contrôlée à l'ajout et à la modification de la demi-journée, et à la modification des dates de la formation, **dans la même instruction SQL que l'écriture** (`INSERT … SELECT … WHERE …`, `UPDATE … WHERE NOT EXISTS (…)`), jamais par une lecture préalable. | Décision 2.2 (contrôle applicatif) rendue atomique selon la convention « vérifier puis écrire » : deux onglets ne peuvent pas créer une incohérence. |
| D6 | **Modification des dates d'une formation ayant des demi-journées** : permise si toutes ses demi-journées restent dans les nouvelles bornes, refusée (409, message listant le nombre de demi-journées hors bornes, sans modification) sinon. Permise aussi si des émargements existent. | Conforme à 5.2 (« permise tant qu'elle reste ≥ la dernière demi-journée ») ; le prolongement de la plage assistée est le risque déjà accepté M22. |
| D7 | **Ordre des listes** : tableau de bord : formations par `date_debut` décroissante puis `id` décroissant ; demi-journées : `date` croissante, matin avant après-midi (`CASE`, car `'apres_midi' < 'matin'` en ordre alphabétique), puis `id` ; candidats : clé `affichage.cle_de_tri` (nom puis prénom normalisés comme en 5.3, puis `id`), triés en Python, pas en SQL. | Formation en cours en tête ; ordre chronologique des séances ; un seul ordre des candidats pour l'interface, les listes publique et kiosque (étape 4) et le PDF, insensible aux accents (`COLLATE NOCASE` ne l'est pas). |
| D8 | **Verrouillage après émargement, atomique** : suppression d'une demi-journée ou d'un candidat = `DELETE … WHERE id = ? AND NOT EXISTS (SELECT 1 FROM emargements WHERE …)` ; modification de date, créneau ou heure d'une demi-journée = `UPDATE … WHERE … AND NOT EXISTS (…)` ; `rowcount = 0` → relecture dans la même transaction pour distinguer 404 (absent) et 409 (verrouillé). Valeurs identiques soumises sur une demi-journée verrouillée → 303 sans écriture. Le nom et le prénom d'un candidat restent modifiables. | Les cascades `ON DELETE` effaceraient des signatures : une lecture « aucun émargement » suivie d'un `DELETE` séparé laisserait une signature de l'étape 4 disparaître entre les deux. |
| D9 | **Suppression avec case de confirmation** : les formulaires de suppression (routes 17, 24) portent une case obligatoire `confirmation=oui` ; absente ou autre valeur → 400 sans suppression. Aucune page de confirmation, aucun JavaScript. | Évite la suppression par clic involontaire sans route supplémentaire ni script (CSP). |
| D10 | **Pas de plafond de durée** d'une formation en v1 (question Q20 au formateur ; **confirmée le 2026-12-14**, 10.4). | Aucune règle ne l'exige ; c'est un choix métier. |
| D11 | **Pas de contrôle de cohérence créneau / heure** (question Q21 au formateur). **Remplacée le 2026-12-14** (Q21 : OUI, tâche E6, 12.4). | Aucune règle ne l'exige ; une formation à horaires décalés est possible. |
| D12 | **Avertissement d'homonymie complète calculé à l'affichage** : la page de la formation affiche l'avertissement de 5.3 tant qu'au moins deux candidats sont homonymes complets ; aucun message « flash », aucun paramètre dans l'URL. | Pas d'état de présentation à stocker ; l'avertissement reste visible tant que la situation dure. |
| D13 | **Colonne « Libellé affiché aux candidats »** (résultat de `libelles_publics`) dans la liste des candidats de la page formation, à côté du nom complet et du numéro d'homonyme. | Le formateur voit avant l'étape 4 ce que verront les candidats ; l'échappement des libellés allongés est testable dès l'étape 3. Pas une fonctionnalité nouvelle : un affichage de 5.3. |
| D14 | **Le jeton QR n'apparaît que sur la page QR (route 18) et dans le SVG (route 19)** : jamais sur la page formation, la page demi-journée ni dans un journal. | Moins d'exposition (écran partagé, capture) ; la page QR est la seule faite pour être projetée. |
| D15 | **Régénération du QR sans confirmation**, permise même si des émargements existent, redirection vers la page QR. | Un jeton compromis doit pouvoir être remplacé à tout moment ; l'action ne détruit aucune donnée. |
| D16 | **Paramètres de chemin nommés** `{formation_id}`, `{demi_journee_id}`, `{candidat_id}` (au lieu de `{id}` dans le tableau de la section 3), typés `int` avec `Path(ge=1, le=2**63 - 1)` ; non numérique ou hors bornes → 422 (page générique existante), identifiant valide inexistant → 404 générique. | Le parcours générique des routes sait quel objet substituer ; sans borne haute, SQLite lève `OverflowError` (500). |
| D17 | **Après un POST réussi** : 303 vers la page de l'objet (Post/Redirect/Get) ; **erreur de saisie** : formulaire réaffiché, statut 400, valeurs saisies réaffichées (échappées), message en français ; **conflit** (verrouillage, doublon `UNIQUE (formation_id, date, creneau)`, bornes D5/D6) : statut 409, même page avec message explicite. Jamais de 500 sur une `IntegrityError` prévisible. | Comportement uniforme et testable ; pas de double soumission par rechargement. |
| D18 | **Ajout de demi-journée et de candidat** : formulaires sur la page formation (route 10) ; les routes 13 et 21 vivent dans `routes/formations.py` (chemin `/formateur/formations/{formation_id}/…`). | Pas de nouvelle route GET de formulaire ; un fichier de routes par préfixe de chemin. |
| D19 | **Fenêtre QR affichée** sur la page QR : « Ouverture : lundi 11/01/2027 à 09:00 — Fermeture : 10:00 (tolérance : 0 min) », calculée par `services/fenetre.fenetre_qr` (seule fonction, réutilisée telle quelle au POST de l'étape 4). `plage_assistee_ouverte` est écrite à l'étape 4. | Une seule définition de la fenêtre pour l'affichage et pour le contrôle ; la plage assistée relève du kiosque. |
| D20 | **Hygiène des journaux renforcée** : `hygiene_sortie` refuse en plus, dans le message **et la trace d'exception** (`exc_text`) des enregistrements de **tous** les journaux sauf `httpx` et `httpcore`, toute chaîne de 43 caractères de l'alphabet `[A-Za-z0-9_-]` (format des jetons QR, de session et CSRF) ; `INTERDITS_DANS_LES_JOURNAUX` reçoit les noms de formation et de candidats des tests. Révision R3a : liste d'exclusion au lieu de la liste `emargement*`/`uvicorn*` ; la fixture a son propre test (pytester). | Les jetons QR sont aléatoires (pas de liste fixe possible) ; le journal `httpx` des tests (URL des requêtes) est exclu car il n'existe pas en production. Une liste d'inclusion laissait passer le logger racine et tout logger mal nommé (démontré en R3a). |

### 11.2 Ordonnancement

| Tâche | Agent | Dépend de | En parallèle de | Relecture Opus |
|---|---|---|---|---|
| C1 — course connexion / changement de mot de passe | sonnet-developpeur | — | D1, D2, H2 | oui (R3a) |
| D1 — saisie, conservation, modèles, jetons QR, fenêtre, image QR | sonnet-developpeur | — | C1, D2, H2 | oui (R3a) |
| D2 — libellés « NOM P. », tri, formats d'affichage | sonnet-developpeur | — | C1, D1, H2 | non (pas de sécurité ; R3c la couvre) |
| H2 — CSS des nouvelles pages | haiku-assistant | — | C1, D1, D2, D3, D4 | non |
| R3a — relecture C1 et D1 | opus-architecte | C1, D1 | D3 | — |
| D3 — routes et pages formations et candidats (7–13, 21–24) | sonnet-developpeur | D1, D2 (tests verts) | R3a, H2 | dans R3c |
| D4 — routes et pages demi-journées et QR (14–20) | sonnet-developpeur | D3, R3a acceptée | H2 | dans R3c |
| H3 — textes français des nouvelles pages, README | haiku-assistant | D4 | — | relecture du diff (R3c) |
| T3 — tests fonctionnels navigateur et régression | sonnet-testeur | H3 | — | — |
| R3c — revue de fin d'étape | opus-architecte | T3 | — | — |

- **Phase A, en parallèle** (worktrees séparés recommandés) : C1, D1, D2, H2. Fichiers disjoints (listes ci-dessous). Ordre de fusion : D1, D2, puis C1 ; C1 relance `python3 -m pytest` après fusion de D1 (D1 modifie `hygiene_sortie`).
- **Phase B, séquentielle** : D3 puis D4. → Fichiers communs : `app/routes/__init__.py`, `tests/test_main.py`, `tests/conftest.py`, `app/templates/formateur/formation.html`. R3a se déroule pendant D3 (aucun fichier commun) ; une correction demandée par R3a sur C1 ou D1 ne touche que les fichiers de C1 ou D1 et doit être fusionnée **avant** D4 (D4 utilise les jetons).
- **Phase C, séquentielle** : H3 → T3 → R3c. → H3 modifie des gabarits que T3 parcourt ; T3 doit tester les textes définitifs.
- H2 n'a aucun fichier commun avec les autres tâches et peut courir pendant les phases A et B ; il doit être fusionné avant T3.
- Chaque tâche se termine par `python3 -m pytest -rs` vert (nombre de tests sautés indiqué dans le rapport) ; les tâches qui touchent un formulaire (C1, D3, D4) lancent aussi `python3 -m pytest -m navigateur` (convention CLAUDE.md ; dans cet environnement `playwright==1.63.*`, voir `docs/retours.md`). Un blocage suit `docs/organisation.md` §3.
- Aucune dépendance nouvelle : `qrcode` figure déjà dans `pyproject.toml` et est installé dans `.venv` ; les commandes de test s'exécutent avec l'interpréteur de `.venv` (le `python3` système n'a pas les dépendances).

### C1 — Course connexion / changement de mot de passe (sonnet-developpeur, phase A)
Fichiers exclusifs : `app/routes/auth.py`, `app/modeles/formateur.py`, `tests/routes/test_auth.py`, `tests/modeles/test_formateur.py`.
Origine : `docs/retours.md`, entrée « symétrique de C7 côté connexion » (opus-architecte, relecture de 7aa7985).
Critères d'acceptation :
- Dans la transaction de succès de `POST /connexion` (`BEGIN IMMEDIATE`), **avant** toute création de session : relecture du compte ; si `mot_de_passe_hash` en base diffère de celui qui a été vérifié (`compte.mot_de_passe_hash` lu avant argon2), la transaction est annulée et la réponse est l'échec générique (401, `MESSAGE_ECHEC_CONNEXION`, aucun cookie `__Host-session`). La réservation de tentative (déjà validée hors de cette transaction) reste comptée comme un échec.
- Rehachage : écriture conditionnelle `UPDATE formateur SET mot_de_passe_hash = ? WHERE id = 1 AND mot_de_passe_hash = ?` (nouvelle fonction de `modeles/formateur.py`, par exemple `remplacer_mot_de_passe_si_inchange`, qui renvoie le nombre de lignes modifiées) ; `mettre_a_jour_mot_de_passe` sans condition n'est plus appelé par `connexion`.
- La destination (`/formateur/mot-de-passe` ou `/formateur`) est calculée à partir du compte relu dans la transaction.
- Journal : « Connexion abandonnée : mot de passe modifié entre-temps » (niveau `warning`), sans aucune donnée.
Tests attendus (`tests/routes/test_auth.py`) :
1. `mots_de_passe.verifier` remplacé par une fonction qui, par une **autre connexion SQLite**, remplace le hash en base par `hacher(MDP_AUTRE_TEST)` puis renvoie `True` → 401, corps contenant le message générique, aucun cookie `__Host-session`, table `sessions` vide, hash en base = celui de `MDP_AUTRE_TEST`, une ligne `compte:` dans `tentatives_connexion`.
2. Même scénario avec `mots_de_passe.a_rehacher` forcé à `True` → hash en base toujours celui de `MDP_AUTRE_TEST` (pas le rehachage de l'ancien), 401.
3. Rehachage sans course (`a_rehacher` forcé à `True`) → connexion réussie, nouveau hash vérifie le mot de passe saisi.
4. Mutation à vérifier par l'agent et citée dans le rapport : retirer la relecture → les tests 1 et 2 échouent.
Tests `tests/modeles/test_formateur.py` : la fonction conditionnelle renvoie 1 si le hash attendu est en base, 0 sinon (et n'écrit rien).

### D1 — Saisie, conservation, modèles, jetons QR, fenêtre, image QR (sonnet-developpeur, phase A)
Fichiers exclusifs : `app/services/__init__.py`, `app/services/saisie.py`, `app/services/conservation.py`, `app/services/fenetre.py`, `app/services/qr.py`, `app/modeles/formations.py`, `app/modeles/demi_journees.py`, `app/modeles/candidats.py`, `app/modeles/jetons_qr.py`, `tests/conftest.py`, `tests/modeles/conftest.py` (nouveau, `hygiene_sortie` autouse), `tests/services/conftest.py` (nouveau, idem), `tests/services/test_saisie.py`, `tests/services/test_conservation.py`, `tests/services/test_fenetre.py`, `tests/services/test_qr.py`, `tests/modeles/test_formations.py`, `tests/modeles/test_demi_journees.py`, `tests/modeles/test_candidats.py`, `tests/modeles/test_jetons_qr.py`, `tests/securite/test_aleatoire.py` (nouveau, garde AST).
Critères d'acceptation :
- `services/saisie.py` : `ErreurSaisie(champ, message)` (message français fixe, sans reprendre la valeur) ; `texte(valeur, champ, maximum)` (D3) ; `date_iso(valeur, champ)` (D2, bornes D4) ; `heure(valeur)` (`^([01][0-9]|2[0-3]):[0-5][0-9]$`) ; `creneau(valeur)` (`matin` ou `apres_midi` exactement) ; `formation(nom, date_debut, date_fin, aujourd_hui)` qui applique D3 et D4 et renvoie un objet validé ; `confirmation(valeur)` (D9). Aucune entrée non validée n'atteint un modèle.
- `services/conservation.py` : `DUREE_CONSERVATION_ANS = 5` (constante), `seuil_de_purge(aujourd_hui) -> date` (aujourd'hui − 5 ans, 29 février → 28 février) ; une formation est conservée si `date_fin >= seuil`.
- `services/fenetre.py` : `DUREE_QR = timedelta(minutes=60)` (constante) ; `fenetre_qr(date, heure_debut, tolerance_minutes) -> (debut_utc, fin_utc)` : heure murale Europe/Paris, `fold=0`, fin = début + 60 min + tolérance ; `qr_ouvert(…, maintenant) -> bool` sur `[début, fin[` ; tolérance hors 0–30 → `ValueError` (défense en profondeur, la configuration la borne déjà).
- `services/qr.py` : `nouveau_jeton()` = `secrets.token_urlsafe(32)` ; `url_emargement(url_publique, jeton)` = `f"{url_publique}/e/{jeton}"` ; `svg(url) -> bytes` avec `qrcode` (`ERROR_CORRECT_M`, fabrique `SvgPathImage`), sans script, sans lien externe.
- Modèles (SQL paramétré uniquement, `dataclass` avec `repr=False` sur `nom`, `prenom` et `jeton`) :
  - `formations` : `creer`, `lire`, `lister` (D7), `modifier` (D5/D6 atomique ; renvoie `MODIFIEE`, `ABSENTE` ou `HORS_BORNES` avec le nombre de demi-journées hors bornes).
  - `demi_journees` : `creer(connexion, formation_id, date, creneau, heure, generer_jeton)` : **une** transaction `BEGIN IMMEDIATE` pour la demi-journée (`INSERT … SELECT … FROM formations WHERE id = ? AND ? BETWEEN date_debut AND date_fin`) **et** son jeton ; `lire`, `lister_par_formation` (D7), `modifier` (D5 + D8), `supprimer` (D8), `a_des_emargements`, `emargements` (lecture des présents : `candidat_id`, `signe_le`, `mode`, **jamais** `signature_png`) ; résultats `ABSENTE`, `HORS_BORNES`, `DOUBLON`, `VERROUILLEE`, `OK`.
  - `candidats` : `creer` (refus si la formation n'existe pas), `lire`, `lister_par_formation`, `modifier` (nom, prénom seulement : aucun `formation_id` modifiable), `supprimer` (D8).
  - `jetons_qr` : `creer` (dans la transaction de l'appelant), `regenerer(connexion, demi_journee_id, generer_jeton)` (**`UPDATE`** de la ligne existante, nouveau `cree_le`), `lire_par_demi_journee`, `trouver(jeton)` (utilisé à l'étape 4 ; ici pour prouver l'invalidation). Collision `UNIQUE (jeton)` → nouvelle génération, 3 essais au plus, puis exception (aucune écriture partielle).
- `tests/conftest.py` : D20 (`hygiene_sortie` : motif de 43 caractères refusé dans les journaux `emargement*` et `uvicorn*` ; nouveaux noms de test ajoutés à `INTERDITS_DANS_LES_JOURNAUX`) ; constantes de données de test distinctives (formation « Formation-Journal-Test », candidats « Testnom-Candidat » / « Prenomtest ») ; `PNG_TEST` (PNG valide 100 × 50 produit par Pillow) ; fixture `donnees` qui crée par les modèles une formation, deux demi-journées, deux candidats, et une aide `emarger(candidat_id, demi_journee_id, mode, signe_le)` qui **insère directement en base** un émargement (seul moyen à l'étape 3).
Tests attendus :
1. `test_saisie` : chaque borne des deux côtés (200/201, 100/101 caractères après normalisation ; chaîne vide, espaces seuls ; `\x00`, `\x7f`, `‮`, `​` refusés ; `"  Jean   Pierre "` → `"Jean Pierre"` ; `"<script>"` et `"O'Brien"` acceptés tels quels) ; dates `2027-01-11` acceptée, `2027-1-11`, `20270111`, `2027-02-30`, `٢٠٢٧-٠١-١١`, `2027-01-11T00:00`, `1999-12-31`, `2100-01-01` refusées ; heures `00:00`, `23:59` acceptées, `24:00`, `9:00`, `09:60`, `09:00:00`, `０９:００` refusées ; créneau `Matin`, `après-midi`, `""` refusés ; `date_fin < date_debut` refusée ; seuil D4 : `date_fin = seuil` acceptée, `seuil − 1 jour` refusée (horloge figée) ; confirmation absente ou `"1"` refusée. Les messages d'erreur ne contiennent pas la valeur saisie.
2. `test_conservation` : 2026-12-06 → 2021-12-06 ; 2028-02-29 → 2023-02-28 ; 2025-03-01 → 2020-03-01.
3. `test_fenetre` (M7, déterministe) : tolérance 0, 15, 30 : début − 1 s → fermé ; début → ouvert ; fin − 1 s → ouvert ; fin → fermé ; conversion Europe/Paris en hiver et en été ; 2027-03-28 02:30 (heure inexistante) et 2027-10-31 02:30 (ambiguë, `fold=0` → première occurrence, +02:00) donnent un instant UTC précis attendu ; tolérance −1 et 31 → `ValueError`.
4. `test_qr` : `secrets.token_urlsafe` espionné → appelé avec 32 ; jeton de 43 caractères de `[A-Za-z0-9_-]` ; 1 000 jetons distincts ; `url_emargement("https://emargement.example", j)` exact, et pour `URL_PUBLIQUE_TEST` ; `svg` : `QRCode.add_data` espionné reçoit exactement l'URL, correction `M` ; SVG analysable par `xml.etree`, sans `<script`, `href`, ni attribut `on…` ; deux URL différentes → deux SVG différents.
5. `test_aleatoire` (garde AST sur `app/`) : aucun `import random` ni `from random`, aucun appel `uuid.uuid1`, aucun `token_hex`/`token_urlsafe`/`token_bytes` avec un argument < 16. Affirmer d'abord que la liste des fichiers parcourus n'est pas vide.
6. `test_jetons_qr` : création de deux demi-journées → deux jetons distincts ; insertion SQL directe d'un jeton déjà utilisé → `IntegrityError` ; second jeton pour la même demi-journée → `IntegrityError` ; collision simulée (générateur qui renvoie d'abord un jeton existant) → succès avec un nouveau jeton ; collision permanente → exception, **ni demi-journée ni jeton** créés ; `regenerer` → nouveau jeton différent, une seule ligne pour la demi-journée, `trouver(ancien)` → `None`, `trouver(nouveau)` → la demi-journée ; suppression de la demi-journée → jeton supprimé (cascade).
7. `test_demi_journees` : création hors bornes de la formation (veille de `date_debut`, lendemain de `date_fin`) → `HORS_BORNES`, aucune ligne, aucun jeton ; bornes exactes acceptées ; doublon (même date, même créneau) → `DOUBLON` ; échec simulé à l'insertion du jeton → aucune demi-journée (transaction) ; ordre D7 (« apres_midi » d'un jour placé après le « matin » du même jour) ; avec un émargement inséré directement : `supprimer` → `VERROUILLEE`, la demi-journée, le jeton et l'émargement sont toujours là ; `modifier` (date, créneau ou heure différents) → `VERROUILLEE`, rien n'a changé ; valeurs identiques → `OK` sans écriture. **Atomicité** : `a_des_emargements` remplacé par une fonction qui renvoie toujours faux → `supprimer` et `modifier` refusent quand même (l'écriture est conditionnelle, pas précédée d'une lecture) ; `emargements()` ne renvoie aucun champ `signature_png`.
8. `test_formations` : création, lecture, ordre D7 ; `modifier` vers des bornes qui excluent une demi-journée → `HORS_BORNES` (avec le nombre), rien n'a changé ; bornes qui les incluent toutes → `MODIFIEE` ; même contrôle d'atomicité que le point 7 (aucune lecture préalable décisive) ; `repr` d'une formation sans son nom.
9. `test_candidats` : création, modification (nom, prénom), refus de créer pour une formation inexistante ; `Robert'); DROP TABLE candidats;--` stocké tel quel ; suppression avec émargement inséré directement → `VERROUILLEE` et tout est conservé ; contrôle d'atomicité ; `repr` sans nom ni prénom.

### D2 — Libellés « NOM P. », tri, formats d'affichage (sonnet-developpeur, phase A)
Fichiers exclusifs : `app/services/affichage.py`, `tests/services/test_affichage.py`.
`app/services/__init__.py` et `tests/services/conftest.py` appartiennent à D1 : en worktree séparé, D2 ne les crée pas (le dossier sans `__init__.py` reste importable comme paquet de namespace) ; la fusion de D1 les apporte.
Critères d'acceptation :
- `libelles_publics(candidats) -> dict[int, str]` : algorithme 5.3 **à la lettre** (normalisation de comparaison, `S(c)`, `k(c)`, saut des espaces, tirets et apostrophes, prénom complet sans point si `k ≥ longueur`), calculé sur la liste complète reçue.
- `numeros_homonymes(candidats) -> dict[int, int]` : numéro d'ordre « (1) », « (2) »… par `id` croissant pour chaque groupe d'homonymes complets, absent sinon ; les libellés publics des homonymes complets sont « NOM Prénom (n) ».
- `cle_de_tri(candidat)` (D7) ; fonctions de format D1 : `date_courte(date_iso)`, `date_avec_jour(date_iso)`, `creneau(code)`, `heure(datetime_paris)`, `date_heure(horodatage_utc)` (Europe/Paris via `horloge.vers_paris`).
- Fonctions pures, chaînes brutes : **aucun échappement HTML** dans ce module (Jinja2 s'en charge ; un double échappement afficherait `&amp;lt;`). Aucun accès base, aucun journal.
Tests attendus (`tests/services/test_affichage.py`) :
1. Les exemples de 5.3 exactement : Jean / Jacques DUPONT → « DUPONT Je. » / « DUPONT Ja. » ; Jean / Jeanne → « DUPONT Jean » / « DUPONT Jeann. » ; Jean-Pierre / Jean-Paul → « DUPONT Jean-Pi. » / « DUPONT Jean-Pa. » ; sans homonyme → « MARTIN C. ».
2. Comparaison sans accents ni casse : « Dupont Émile » et « DUPONT emma » sont homonymes de nom ; « Élise » / « Elisa » → allongés jusqu'à la lettre qui diffère ; « Jean » / « jean » / « Jéan » = homonymes complets → numérotés (1), (2), (3) par `id`, prénom affiché dans sa casse saisie.
3. Mélange : Jean (id 1), Jean (id 2), Jacques (id 3) DUPONT → « DUPONT Jean (1) », « DUPONT Jean (2) », « DUPONT Ja. ».
4. Saut de séparateur : « Jean Marc » / « Jean-Luc » / « Jean'Ann » / « Jeanne » ; `k` qui tomberait sur l'espace, le tiret ou l'apostrophe avance d'une position ; prénom d'une lettre ; prénom plus court que `k` → complet sans point.
5. Le libellé dépend de tous les candidats passés (ajout de Jacques allonge Jean) ; un candidat d'un autre nom n'influe pas.
6. `<script>` dans le nom → libellé contenant `<SCRIPT>` brut (pas d'entité HTML) ; nom avec `ß` → `upper()` documenté.
7. Formats : `2027-01-11` → « 11/01/2027 » et « lundi 11/01/2027 » (les sept jours vérifiés) ; `apres_midi` → « Après-midi » ; horodatage d'hiver et d'été → heure de Paris correcte ; aucune dépendance à `locale` (test avec `locale.setlocale` modifié si disponible, sinon garde AST : pas d'`import locale`).
8. Mutation à vérifier par l'agent : comparer sans normalisation (casse ou accents) ou ignorer l'étape 4 → au moins un test échoue.

### H2 — CSS des nouvelles pages (haiku-assistant, phases A et B)
Fichier exclusif : `app/static/css/style.css`.
Contrat de classes (les gabarits de D3 et D4 n'utilisent que celles-ci en plus des éléments déjà stylés) : `.tableau` (tableaux de listes, défilement horizontal sur mobile), `.actions` (groupe de boutons ou de petits formulaires en ligne), `.formulaire-en-ligne`, `.message-erreur`, `.message-avertissement`, `.message-info`, `.bouton-secondaire`, `.bouton-danger`, `.verrouille` (mention « modification impossible : émargements enregistrés »), `.libelle-public` (police à chasse fixe facultative), `.case-vide` (cellule d'absence : vide, jamais barrée), `.qr` (conteneur de la page QR : image carrée grande, `width: min(80vmin, 32rem)`, fond blanc, marge blanche ≥ 4 modules), `.qr-url` (URL lisible, coupure de ligne autorisée `overflow-wrap: anywhere`), `.fenetre-qr` (heures d'ouverture et de fermeture en gros caractères).
Critères d'acceptation : aucune ressource externe, aucun `@import` distant, aucun style en ligne ; contraste AA ; cibles tactiles ≥ 44 px ; page QR lisible projetée (aucune navigation masquant le QR : `header` peut rester, le QR reste entièrement visible à 1280 × 720) ; impression non requise.
Interdit : tout autre fichier. Besoin d'une classe non listée → `docs/blocages.md`.

### R3a — Relecture Opus de C1 et D1 (pendant D3)
Relecture de `app/routes/auth.py`, `app/modeles/formateur.py`, `services/qr.py`, `modeles/jetons_qr.py`, `services/fenetre.py`, des écritures conditionnelles D5/D8, et de `hygiene_sortie`. Mutations rejouées sur une copie, chacune doit faire échouer au moins un test : relecture C1 retirée ; `secrets.token_urlsafe(32)` → `token_urlsafe(8)` et → `random` ; `regenerer` en `INSERT` ; jeton non lié à la transaction de la demi-journée ; `NOT EXISTS` retiré d'un `DELETE` ou d'un `UPDATE` ; borne `[début, fin[` changée en `]début, fin]` ; tolérance ignorée ; `fold=1` ; motif D20 retiré de `hygiene_sortie`. Entrée de `docs/retours.md` (course connexion) cochée si acceptée.

### D3 — Routes et pages formations et candidats, routes 7 à 13 et 21 à 24 (sonnet-developpeur, phase B)
Fichiers exclusifs : `app/routes/__init__.py`, `app/routes/tableau_de_bord.py`, `app/routes/formations.py` (8–13, 21), `app/routes/candidats.py` (22–24), `app/main.py` (filtres Jinja2 de D2 uniquement), `app/templates/base.html` (lien éventuel), `app/templates/formateur/tableau_de_bord.html`, `app/templates/formateur/formation.html` (détail : demi-journées avec liens vers les routes 14 et 18, candidats, formulaires d'ajout), `app/templates/formateur/formation_formulaire.html` (création et modification), `app/templates/formateur/candidat_formulaire.html`, `tests/conftest.py`, `tests/test_main.py`, `tests/routes/test_tableau_de_bord.py`, `tests/routes/test_formations.py`, `tests/routes/test_candidats.py`, `tests/securite/test_gabarits_formulaires.py` (nouveau).
Critères d'acceptation :
- Toutes les routes : dépendance `formateur_requis` (F) ; chaque POST avec `verifier_csrf` placé après elle ; routes `def` (pas `async def`) ; entrées validées par `services/saisie.py` ; aucune donnée personnelle ni jeton journalisé ; décisions D7, D9, D12, D13, D16, D17, D18 appliquées.
- Tableau de bord : liste des formations (nom, dates D1) avec lien, lien « Nouvelle formation » ; pas de bandeau de purge (étape 6).
- Page formation : nom, dates, demi-journées (D1, D7 ; mention « verrouillée » si émargements), candidats (nom complet, numéro d'homonyme, libellé public D13, D7), avertissement D12, formulaires d'ajout de demi-journée (route 13) et de candidat (route 21), lien de modification de chaque candidat. Aucun jeton QR (D14), aucune signature.
- Route 13 : `demi_journees.creer` ; erreurs → page formation réaffichée (400 ou 409, D17).
- Champs inattendus ignorés (`formation_id` envoyé à la route 23 n'a aucun effet).
- `tests/conftest.py` : la fabrique `client_dans_l_etat` crée une **vraie** formation et une vraie demi-journée pour l'état kiosque (plus de `PRAGMA foreign_keys = OFF`) ; aide `outils.chemin_concret(route, ids)` qui remplace chaque `{…_id}` par l'identifiant voulu.
- `tests/test_main.py` : `ROUTES_ATTENDUES` complété avec les routes 8 à 13 et 21 à 24 (accès F, CSRF synchroniseur sur chaque POST).
Tests attendus :
1. Liste exacte des routes et de leur protection (`ROUTES_ATTENDUES`).
2. **Parcours générique dans les quatre états** (`outils.routes`, liste affirmée non vide) : pour chaque route F, chemin concret avec un identifiant **existant** puis **inexistant** (999999) : sans session → GET 303 `/connexion`, POST 403 ; mot de passe à changer → GET 303 `/formateur/mot-de-passe`, POST 403 ; kiosque → GET 303 `/formateur/kiosque`, POST 403 (même réponse pour un identifiant existant ou non : aucun oracle) ; normal → GET existant 200, GET inexistant 404.
3. **CSRF générique** : pour chaque POST F en état normal, avec des données de formulaire valides : sans champ `csrf`, jeton faux, jeton d'une autre session ouverte, `Origin: https://evil.example` → 403, et **instantané de la base identique** (contenu de `formations`, `demi_journees`, `candidats`, `jetons_qr`, `emargements`) avant et après.
4. **Identifiants (IDOR)** générique en état normal : chaque route à paramètre, identifiant inexistant → 404 en GET et en POST avec CSRF valide et données valides, instantané inchangé ; `abc`, `0`, `-1` et `9223372036854775808` → 422, jamais 500.
5. Formations : création nominale (303 vers la page, valeurs normalisées en base) ; chaque refus de `test_saisie` rejoué au moins une fois par la route (400, rien écrit, valeur réaffichée échappée) ; modification D6 : bornes qui excluent une demi-journée → 409, rien changé ; formation à émargements : dates modifiables tant que D5 est respectée.
6. Ajout de demi-journée (route 13) : nominale → ligne et jeton de 43 caractères ; hors bornes → 409 ; doublon → 409 ; heure ou créneau invalides → 400 ; aucune écriture dans les cas de refus.
7. Candidats : ajout nominal, bornes 100/101, modification avec émargement inséré directement → permise ; suppression sans `confirmation` → 400, avec → 303 et supprimé ; suppression avec émargement inséré directement → 409, candidat et émargement conservés ; `formation_id` parasite ignoré.
8. Homonymes : deux « Jean DUPONT » → avertissement D12 présent, numéros (1) et (2) affichés ; un seul → pas d'avertissement.
9. **XSS** : formation `<script>alert(1)</script>`, candidats `"><img src=x onerror=alert(1)>` et deux DUPONT de prénoms `<b>a` / `<b>c` (libellés allongés) : sur le tableau de bord, la page formation, les formulaires de modification (attribut `value`) et dans les réponses 400 : la chaîne brute absente, la forme échappée présente.
10. Ordre D7 (formations ; demi-journées ; candidats saisis (nom, prénom) = (« Éluard », « Paul »), (« dupont », « Zoé »), (« Eluard », « Anne ») → affichés dans l'ordre dupont Zoé, Eluard Anne, Éluard Paul : accents et casse sans effet) et formats D1 sur les pages.
11. Le jeton QR de la demi-journée n'apparaît pas dans la page formation (D14).
12. `test_gabarits_formulaires.py` (garde, tous les fichiers de `app/templates/`, liste affirmée non vide) : chaque `<form` a `method="post"`, une `action` qui commence par `/` (jamais absolue, conforme à `form-action 'self'`) et un champ `name="csrf"` ; aucun `|safe`, `Markup`, `autoescape false`. Test de cohérence associé : pour chaque page F rendue par le parcours générique, chaque `action` de formulaire correspond à une route POST déclarée dans `ROUTES_ATTENDUES`.
13. `hygiene_sortie` active sur tous ces fichiers (autouse des `conftest.py` de `tests/routes` et `tests/securite`).
14. `python3 -m pytest -m navigateur` vert (tests existants : formulaires de connexion et de déconnexion inchangés).

### D4 — Routes et pages demi-journées et QR, routes 14 à 20 (sonnet-developpeur, phase B, après D3)
Fichiers exclusifs : `app/routes/__init__.py` (enregistrement du routeur), `app/routes/demi_journees.py`, `app/templates/formateur/demi_journee.html`, `app/templates/formateur/demi_journee_formulaire.html`, `app/templates/formateur/qr.html`, `app/templates/formateur/formation.html` (ajustements de liens seulement), `tests/test_main.py`, `tests/conftest.py` (si compléments), `tests/routes/test_demi_journees.py`.
Critères d'acceptation :
- Mêmes règles générales que D3.
- Route 14 : tous les candidats de la formation (D7) avec, pour les présents, date et heure de signature (`date_heure`, Europe/Paris) et mode « QR » / « Assisté » ; absents : cellule vide (`.case-vide`) ; jamais d'image ni d'octets de signature, aucun lien `signature.png` (étape 5), aucun jeton.
- Routes 15–17 : D5, D8, D9, D17 ; formulaire de modification indiquant le verrouillage s'il y a des émargements.
- Route 18 : nom de la formation, demi-journée (D1), image `<img src="/formateur/demi-journees/{id}/qr.svg" alt="…">`, URL complète `url_emargement(configuration.url_publique, jeton)` en texte, fenêtre D19 avec la tolérance de la configuration, bouton « Régénérer le QR code » (POST, CSRF) avec une phrase : « L'ancien QR code ne fonctionnera plus. »
- Route 19 : `Content-Type: image/svg+xml`, corps = `services/qr.svg(url)`, `Cache-Control: no-store` (préfixe `/formateur`), `X-Content-Type-Options: nosniff`.
- Route 20 : `jetons_qr.regenerer`, 303 vers la page QR ; journal « QR régénéré » sans jeton.
- `ROUTES_ATTENDUES` complété (14 à 20) : la liste couvre alors exactement les routes 1 à 24.
Tests attendus :
1. Les tests génériques de D3 (états, CSRF, IDOR, liste des routes) couvrent automatiquement les routes 14 à 20 : vérifier qu'elles y figurent (nombre de routes parcourues indiqué dans le rapport).
2. Route 14 : émargements insérés directement (un `qr`, un `assiste` un autre jour) → heures et modes exacts affichés ; absent → cellule vide ; réponse sans `data:image`, sans octets `\x89PNG`, sans `signature`.
3. Routes 15–17 : avec émargement inséré directement, modification de la date, du créneau ou de l'heure → 409 et rien changé ; valeurs identiques → 303 sans écriture ; suppression → 409, demi-journée, jeton et émargement conservés ; sans émargement : modification hors bornes de la formation → 409, doublon → 409, suppression sans confirmation → 400, avec confirmation → 303, demi-journée **et jeton** supprimés.
4. Route 18 avec deux configurations (`URL_PUBLIQUE_TEST` et `https://emargement.example`) : URL affichée exacte avec le jeton de la base ; fenêtre affichée pour une tolérance de 0 puis de 15 min (heure de fermeture différente).
5. Route 19 : statut, en-têtes ci-dessus ; corps **identique** à `qr.svg(url_emargement(url_publique, jeton_en_base))` et différent du SVG d'un autre jeton.
6. Route 20 : nouveau jeton différent de l'ancien, `jetons_qr.trouver(ancien)` → `None`, une seule ligne pour la demi-journée, page QR et SVG mis à jour ; permise avec émargements ; sans CSRF → 403 et jeton inchangé.
7. Le jeton n'apparaît ni dans la page formation, ni dans la page demi-journée, ni dans aucun journal (D20 : motif de 43 caractères).
8. XSS : nom de formation piégé échappé sur les pages 14, 15 et 18.
9. `python3 -m pytest -m navigateur` vert.

### H3 — Textes français et README (haiku-assistant, phase C, après D4)
Fichiers exclusifs : `app/templates/formateur/tableau_de_bord.html`, `formation.html`, `formation_formulaire.html`, `candidat_formulaire.html`, `demi_journee.html`, `demi_journee_formulaire.html`, `qr.html` (**texte visible uniquement**), `README.md` (section « Utilisation : formations, demi-journées, candidats et QR code » : créer une formation, ajouter les demi-journées et les candidats, projeter la page QR, régénérer un QR divulgué ; rappel que l'émargement par QR arrive à l'étape suivante ; rappel D4 sur les formations de plus de 5 ans).
Critères d'acceptation : orthographe, typographie française (espaces insécables avant `:` `?` `!` facultatives mais cohérentes), libellés de champs explicites, messages d'erreur compréhensibles ; **aucune** modification des balises `form`, `input`, `button`, des attributs `name`, `action`, `method`, `value`, des expressions `{{ … }}` et `{% … %}`, ni des classes ; suite de tests verte. Le diff est relu par opus-architecte en R3c (fichiers de gabarits = surface XSS).
Interdit : `app/routes/`, `app/services/`, `app/modeles/`, `app/securite/`, `tests/`, autres gabarits.

### T3 — Tests fonctionnels en navigateur réel et régression (sonnet-testeur, phase C, après H3)
Fichiers exclusifs : `tests/e2e/conftest.py` (compléments : aide de connexion en mode normal), `tests/e2e/test_gestion_formations_navigateur.py` (nouveau). Aucun fichier de `app/`.
Parcours (Chromium, WebKit et Firefox paramétrés et sautés s'ils ne se lancent pas) :
1. Connexion, changement obligatoire du mot de passe, création d'une formation, ajout de deux demi-journées et de trois candidats dont deux DUPONT (Jean, Jacques) : la colonne des libellés affiche « DUPONT Je. » et « DUPONT Ja. ».
2. Chaque POST de formulaire observé (`page.on("request")`) porte l'`Origin` exact du serveur ; aucune réponse 403 sur le parcours nominal.
3. Page QR : l'image est chargée (`naturalWidth > 0` : la CSP n'empêche pas le SVG) ; l'URL affichée commence par `url_publique` du site de test ; « Régénérer » → URL et image changent.
4. Suppression d'un candidat : case non cochée → refus (message) ; cochée → disparu. Émargement inséré directement en base par le test → suppression refusée avec message.
5. Nom piégé `<img src=x onerror=alert(1)>` : aucun dialogue (`page.on("dialog")` jamais appelé), texte littéral visible.
6. Formulaires de création en largeur mobile (390 × 844) : champs et boutons utilisables, aucune erreur console CSP (`page.on("console")`).
7. Régression : `python3 -m pytest -rs` et `python3 -m pytest -m navigateur -rs` ; nombre de tests exécutés et sautés dans le rapport ; défauts remontés selon `.claude/agents/sonnet-testeur.md` (défaut de sécurité → `docs/blocages.md`).

### R3c — Revue de fin d'étape (opus-architecte)
- Relecture des routes 7 à 24 contre la section 3 et le tableau 11.1 ; liste des routes protégées (`ROUTES_ATTENDUES`) ; diff de H3 (aucun attribut, aucune expression modifiés).
- Mutations sur une copie, chacune doit faire échouer au moins un test : `formateur_requis` retiré d'une route quelconque ; `verifier_csrf` retiré d'un POST ; `|safe` ajouté sur un libellé ; recherche d'un objet avant l'authentification (404 au lieu de 303 sans session) ; `Path(le=…)` retiré ; contrôle D4 (seuil) retiré ; `NOT EXISTS` retiré (route) ; `print` d'un nom de candidat dans un chemin d'erreur ; journal contenant le jeton à la régénération ; `ORDER BY` changé.
- `docs/retours.md` lu, leçons retenues ajoutées à CLAUDE.md (hors règles de sécurité et RGPD sans accord du formateur), entrées cochées ; rapport au formateur avec les questions Q20 et Q21 et la vérification Safari restée ouverte.

### État de l'étape 3 (R3c, opus-architecte, 2026-12-06, sur 5c26642)
- **Verdict** : étape 3 validable par le formateur **après** les deux corrections « avant validation » ci-dessous (tests et CSS seuls, aucune modification du code applicatif Python). Aucune faille trouvée dans les routes 7 à 24.
- **Relecture** : routes 7 à 24 conformes à la section 3 et à 11.1 (D1 à D20) ; `ROUTES_ATTENDUES` couvre exactement les routes 1 à 24 (parcours par `outils.routes`, liste affirmée non vide) ; chaque route F porte `formateur_requis`, chaque POST `verifier_csrf` après elle ; l'état de session est contrôlé avant la validation du chemin (sans session : `abc`, `0`, 2^63 → 303) ; SQL paramétré partout (f-chaînes et `+` limités à des constantes de module) ; écritures conditionnelles D5/D8 en une instruction ; jetons `secrets.token_urlsafe(32)`, uniques (`UNIQUE` + 3 tirages), régénération par `UPDATE` ; fenêtre unique `fenetre.fenetre_qr` ; `repr=False` sur nom de formation, nom, prénom, jeton ; messages de saisie sans la valeur ; aucun journal de donnée personnelle (seul journal ajouté : « QR régénéré ») ; diff H3 : texte seul, aucun attribut ni expression modifiés ; aucun `|safe`.
- **Mutations** (copie hors dépôt, suite sans navigateur ; 30 valides jouées, 29 tuées ; une première version de « jeton sur la page formation » était mal construite (identifiant au lieu du jeton) et a été rejouée correctement) : `formateur_requis` retiré (route 19) ou remplacé par `session_quelconque` (route 22) ; `verifier_csrf` retiré (routes 17, 21) ; `| safe` sur le libellé public ; recherche de la formation en dépendance avant l'authentification (route 11) ; `Path(le=…)` retiré (formation, candidat) ; seuil D4 retiré ; `NOT EXISTS` retiré (suppression de candidat, modification de demi-journée, modification de formation) ; `print` du nom dans un chemin d'erreur (route 21) ; nom journalisé en `debug` (route 23) ; jeton journalisé à la régénération ; URL du QR journalisée par le logger racine ; `ORDER BY` des formations et des demi-journées changés ; tri des candidats retiré ; jeton affiché sur la page formation ; SVG d'une autre demi-journée ; régénération sans effet ; `signature_png` lue par `emargements()` ; confirmation ignorée ; `C*` réduit à `Cc` ; tolérance ignorée sur la page QR ; `url_publique` ignorée ; jeton de 16 octets (refusé par le `CHECK` de longueur) ; avertissement d'homonymie retiré. **Survivante équivalente** : `_DATE` en `\d` (Python 3.13 : `date.fromisoformat` refuse déjà les chiffres non ASCII).
- **Avant validation** : (1) sonnet-developpeur, tests seuls : garde M6 `tests/securite/test_sql_parametre.py` (prototype vérifié, voir `docs/retours.md`, entrée R3c) et test direct de `saisie._DATE` sur `٢٠٢٧-٠١-١١` ; (2) haiku-assistant, `app/static/css/style.css` seul : formulaires `.formulaire-en-ligne` de la page formation alignés à 1280 px (chaque libellé au-dessus ou à gauche de son champ, jamais décalé), vérifié en navigateur par sonnet-testeur à 1280 × 720 et 412 px.
- **Étape 4, en premier (C6)** : journaux `uvicorn*` visibles des fixtures d'hygiène (site e2e `log_config=None`, `log_level="info"`, test d'une exception serveur), journal d'accès applicatif masquant `/e/{jeton}` (4.7), `repr=False` sur `limitation.Cles`. Puis reports mineurs de T3 (messages, accessibilité, indication de défilement).
- **Questions au formateur** : Q20 (plafond de durée d'une formation), Q21 (cohérence créneau / heure), vérification Safari et Brave sur `http://localhost:8000` (cookie `Secure`), restent ouvertes ; aucune ne bloque l'étape 4.

---

## 12. Découpage de l'étape 4 (émargement candidat, mode assisté, modification des émargements)

Rédigé par opus-architecte (2026-12-08), après validation de l'étape 3 par le formateur (dernier commit vérifié : 95399fd, 669 tests passés, 0 sauté).

### 12.0 Périmètre

**Dans l'étape 4** (CLAUDE.md, périmètre v1, points 6 et 7) :
- Émargement par QR : routes 36 à 39 (`/e/{jeton}…`), fenêtre 5.1 contrôlée au POST, jeton CSRF signé 4.5, libellés 5.3, page « fermé » sans noms.
- Signature assistée en mode kiosque : routes 27 à 33, état de session « kiosque » (tableau de la section 3, 4.3, 5.2), plage assistée `[début de la demi-journée, lendemain de date_fin à 00:00[` (`fenetre.plage_assistee_ouverte`, écrite ici), sortie par mot de passe comptée dans la limitation.
- Contrôle, ré-encodage et stockage des signatures PNG (6.1, précisé par E1 à E4), `static/js/signature.js`.
- Côté formateur : page de la demi-journée (route 14) avec l'image de chaque signature (route 26), bouton « Marquer absent » (route 25, suppression sans historique) et bouton d'entrée en mode assisté (route 27).
- Tâche C6 décidée en R3c (journaux `uvicorn*` visibles des fixtures d'hygiène, journal d'accès applicatif qui masque `/e/{jeton}`, `repr=False` sur `limitation.Cles`) et reports mineurs de T3.

« Marquer absent » (route 25), prévu à l'étape 5 dans le plan de la section 9, est avancé ici. → Le formateur l'a demandé avec l'étape 4, et c'est la parade prévue à M9 (marquer absent puis faire signer le vrai candidat en mode assisté) : elle doit exister dès que l'émargement existe.

**Hors étape 4** (étapes suivantes, rien n'est anticipé) :
- Étape 5 : export PDF (routes 34-35, `services/pdf.py`), page de paramètres de l'en-tête (routes 41-42, `modeles/parametres.py`), légende des modes sur la feuille.
- Étape 6 : purge interne (démarrage puis quotidienne), nettoyage technique, bandeau de rappel du tableau de bord.
- Hors v1 (inchangé) : évaluation, import CSV, multi-formateurs, signature électronique qualifiée, QR tournant, géolocalisation, « marquer présent », historique des modifications.

Le QR scanné mène désormais à une vraie page : la note README « 404 attendue sur /e/ avant l'étape 4 » disparaît (H6).

### 12.1 Décisions nouvelles

| # | Décision | Justification |
|---|---|---|
| E1 | **Champ `signature`** : chaîne qui commence exactement par `data:image/png;base64,` ; longueur totale ≤ 22 + 136 536 caractères, contrôlée **avant** tout décodage ; `base64.b64decode(…, validate=True)` (aucun espace, aucun retour à la ligne) ; octets décodés ≤ 100 Kio (`TAILLE_MAX_SIGNATURE = 102400`, constante) ; octets magiques PNG. | On borne la chaîne avant de l'allouer décodée ; `validate=True` refuse les caractères parasites que `b64decode` ignore sinon. |
| E2 | **Dimensions exactes 600 × 200**, lues dans l'en-tête (`Image.open(...).size`) **avant** `load()` ; `format == "PNG"` ; `verify()` puis réouverture et `load()` ; `Image.MAX_IMAGE_PIXELS = 1_000_000` et `DecompressionBombWarning` transformé en erreur dans `signatures.py` ; `PngImagePlugin.MAX_TEXT_CHUNK` et `MAX_TEXT_MEMORY` ramenés à 64 Kio. Remplace la plage 100 × 50 à 1200 × 400 de 6.1. | Le canvas a une taille interne fixe (600 × 200) et `toDataURL` la restitue quelle que soit la densité de l'écran : tout autre format est fabriqué à la main. Le contrôle sur l'en-tête empêche toute décompression d'une image géante ; les blocs de texte compressés (zTXt) sont la seule autre voie d'amplification mémoire. |
| E3 | **Signature vide refusée** : image composée sur fond blanc, pixel « encré » = alpha ≥ 128 **et** luminance < 128 ; au moins **240 pixels encrés** (0,2 % de 120 000), constante `ENCRE_MIN_PIXELS`. Message : « La signature est vide. Signez dans le cadre, puis validez. » (400). | Seuil fixé (6.1 le laissait « à ajuster ») : un paraphe court de 3 px d'épaisseur sur 80 px passe, un point ou un clic accidentel ne passe pas. La définition par composition gère aussi un PNG opaque (blanc) envoyé par un client modifié. |
| E4 | **Ré-encodage** : conversion RGBA → `LA` (niveaux de gris + alpha), image neuve sans métadonnées (`Image.new` + données de pixels, `save(format="PNG", optimize=True)` sans `pnginfo`) ; le résultat est revérifié (octets magiques, ≤ 100 Kio). Seule l'image ré-encodée est stockée. | Supprime tout contenu caché (blocs auxiliaires, profils, texte) ; le `CHECK` SQL reste le dernier filet. |
| E5 | **Ordre des contrôles au POST public (route 38)** : format du jeton (sinon 404) → jeton CSRF signé (HMAC et expiration, sinon 403 ; expiration dépassée → page « fermé ») → validation PNG (Pillow, hors transaction) → **transaction `BEGIN IMMEDIATE`** : jeton → demi-journée → formation (sinon 404) ; instant `maintenant` lu **après** l'obtention du verrou ; fenêtre QR (sinon 403 « fermé ») ; candidat de la formation (sinon 404) ; émargement existant (sinon 409) ; `INSERT` avec `signe_le` = ce même instant, `mode = 'qr'` ; `IntegrityError` d'unicité → 409. | Le CSRF signé (bon marché) n'est obtenu qu'avec un jeton valide pendant la fenêtre : Pillow n'est jamais exposé à un inconnu. Tout ce qui dépend de l'état de la base est contrôlé et écrit dans la même transaction (convention « vérifier puis écrire ») ; l'instant contrôlé est l'instant enregistré. |
| E6 | **Concurrence** (tous réglés par E5 et E10, sans verrou applicatif) : double signature simultanée (QR/QR, QR/assisté, assisté/assisté) → une seule ligne, les autres 409 ; régénération du QR pendant une signature → le jeton est relu dans la transaction : ancien jeton → 404, rien d'écrit ; modification de la date ou de l'heure d'une demi-journée sans émargement pendant une signature → la fenêtre (ou la plage) est recalculée dans la transaction avec les valeurs en base ; si la signature passe d'abord, la modification est refusée par D8 ; suppression du candidat ou de la demi-journée pendant une signature → 404 ou verrou D8, jamais d'émargement orphelin ; modification de `date_fin` pendant une signature assistée → plage relue dans la transaction. | `BEGIN IMMEDIATE` sérialise les écrivains SQLite ; une lecture décisive hors transaction rouvrirait exactement les courses S2/S3. |
| E7 | **Défense en profondeur sur la double signature** : contrôle « émargement existant » dans la transaction **et** `UNIQUE (candidat_id, demi_journee_id)` ; chacune a son test (espion qui neutralise le contrôle applicatif → l'`IntegrityError` donne quand même 409, jamais 500 ; `test_db` garde l'`UNIQUE`). | Convention CLAUDE.md « deux protections qui se recouvrent ». |
| E8 | **Jeton CSRF signé public** (`csrf.py`) : `champ_emargement(cle, jeton, candidat_id, expiration)` = `f"{expiration}.{HMAC(cle, 'emargement|{jeton}|{candidat_id}|{expiration}')}"` ; format strict `^[0-9]{10,11}\.[0-9a-f]{64}$` ; expiration = fin de fenêtre (tolérance comprise, secondes Unix) ; refusé si expiration ≤ maintenant ou > maintenant + 90 min ; comparaison `hmac.compare_digest`. Aucun cookie posé sur `/e/…`. | Contexte `emargement|` distinct de `connexion|` (pas de rejeu d'un jeton de connexion) ; lié au jeton QR (invalide après régénération) et au candidat (pas de transfert d'un nom à l'autre) ; borne haute contre une expiration forgée si la clé fuyait partiellement. |
| E9 | **Chemins publics** : `jeton` et `candidat_id` reçus en `str` et validés dans la route (`^[A-Za-z0-9_-]{43}$` ; `^[1-9][0-9]{0,18}$` et ≤ 2^63 − 1) ; toute valeur invalide → **404**, jamais 422. Jeton inconnu → 404 ; candidat d'une autre formation → 404. | Écart voulu à D16 pour le public : aucune réponse ne distingue « mal formé » de « inconnu » ; le 422 ne sert qu'à l'espace formateur. |
| E10 | **Fenêtre côté public** : avant l'ouverture → 403, page « L'émargement de cette demi-journée n'est pas encore ouvert. Ouverture à HH:MM. » ; après la fermeture → 403, « L'émargement par QR code est fermé pour cette demi-journée. Adressez-vous au formateur. » ; aucune liste de noms dans les deux cas. Confirmation (route 39) : affichée pour tout jeton **existant**, fenêtre ouverte ou non (aucune donnée dans la page), 404 sinon. | L'heure d'ouverture n'est pas une donnée personnelle et évite des scans répétés ; une signature faite à la dernière seconde ne doit pas aboutir à un « fermé » trompeur après la redirection. |
| E11 | **« Déjà émargé » dès le GET** de la page de signature (route 37, et route 29 en kiosque) : 409, « Un émargement est déjà enregistré pour ce nom. Si ce n'est pas vous, prévenez le formateur. », sans canvas ni signature. | Même information que la réponse au POST (M9, accepté) : la cacher au GET ne protège rien et ferait signer pour rien. Risque résiduel noté : un détenteur du QR peut savoir, pendant la fenêtre, qui a déjà signé. |
| E12 | **JavaScript minimal compatible CSP** : un seul fichier `static/js/signature.js`, chargé par `<script src="/static/js/signature.js" defer>` dans le bloc `scripts` de `base_sans_navigation.html` (pages de signature seulement) ; aucun script ni gestionnaire `on…` en ligne, aucun `style=` ; Pointer Events (`pointerdown/move/up`, `setPointerCapture`), coordonnées ramenées à 600 × 200 (`canvas.width / rect.width`) ; `touch-action: none` dans le CSS ; bouton « Effacer » (`type="button"`) ; bouton « Valider ma signature » désactivé tant qu'aucun trait n'est tracé, désactivé à l'envoi (double clic) ; à l'envoi, `toDataURL("image/png")` dans le champ caché ; aucun `fetch`, `XMLHttpRequest`, `eval`, `innerHTML`, `localStorage`, ni URL absolue. `<noscript>` : « Activez JavaScript pour signer, ou demandez au formateur la signature assistée. » La CSP n'est pas modifiée. | `script-src 'self'` suffit ; le serveur reste seul juge (signature vide, double envoi) ; aucune donnée ne reste dans le navigateur. |
| E13 | **Entrée en mode kiosque (route 27)** : POST F + CSRF ; dans une transaction `BEGIN IMMEDIATE` : plage assistée ouverte (sinon 409, page 14 réaffichée avec « La signature assistée n'est pas possible maintenant : … ») ; suppression de la session courante et création d'une **nouvelle** session kiosque (nouveau cookie, nouveau CSRF) qui **conserve `expire_le`** de la session d'origine ; 303 vers `/formateur/kiosque`. Nouvelle fonction `sessions.basculer_en_kiosque`. | Rotation à l'entrée aussi (4.3 ne la prévoyait qu'à la sortie) : les pages normales restées ouvertes dans d'autres onglets n'ont plus de CSRF valide. Conserver `expire_le` empêche d'allonger la durée absolue de 8 h en entrant en kiosque. |
| E14 | **Pages kiosque** (`base_sans_navigation.html`) : nom de la formation, date et créneau de la demi-journée, liste « NOM P. » (5.3, ordre D7), aucun compteur ni état « a signé », aucun nom complet, aucun lien hors kiosque sauf « Sortie formateur » (route 32) ; **aucun bouton de déconnexion** affiché (la route 4 reste acceptée en kiosque, 5.2). Plage fermée pendant le kiosque (minuit après `date_fin`) : la liste est remplacée par « La signature assistée est terminée pour cette formation. » et le lien de sortie ; le POST 30 renvoie 403 ; la session **reste** en kiosque. | Rien n'invite le candidat à quitter le kiosque ; la fermeture de la plage ne rend jamais l'interface formateur. |
| E15 | **Ce que le candidat ne peut pas atteindre en kiosque** : toute route F ou M (dépendance commune : GET → 303 `/formateur/kiosque`, POST → 403), une autre demi-journée (les routes K n'ont **aucun** identifiant de demi-journée : celle de la session fait foi), un candidat d'une autre formation (404), une image de signature (route 26 en F), la sortie sans mot de passe. Reste possible et sans élévation : `/deconnexion` (perte d'accès), `/connexion` (exige le mot de passe), `/e/…` (exige un jeton). | Le verrouillage est porté par la session côté serveur, jamais par l'affichage (5.2, M21). |
| E16 | **Sortie du kiosque (route 33)** : `limitation.reserver_tentative` sur les clés de l'identifiant **du compte** (jamais saisi) et de l'IP, **avant** argon2 ; bloqué → 429, reste en kiosque ; mot de passe faux → 401 « Mot de passe incorrect. », échec compté, reste en kiosque ; succès → transaction `BEGIN IMMEDIATE` : relecture du hash (course C1 : hash changé entre-temps → échec générique, rien créé), `DELETE` **conditionnel** de la session kiosque (`rowcount = 1`, sinon 403 : deux sorties simultanées ne créent pas deux sessions), création d'une session normale (durée pleine : le mot de passe vient d'être saisi), `confirmer_succes` ; 303 vers la page de la demi-journée. Fonction `sessions.quitter_kiosque`. | Mêmes règles que la connexion (4.4, C1) ; atomique selon la convention. |
| E17 | **Signature assistée (route 30)** : K + CSRF synchroniseur ; même service que le QR (`services/emargement.enregistrer_assiste`), demi-journée **lue dans la session**, plage relue dans la transaction, `mode = 'assiste'` imposé par le serveur ; tout champ parasite (`mode`, `demi_journee_id`, `signe_le`, `formation_id`) ignoré ; succès → 303 vers `/formateur/kiosque/confirmation` : « Émargement enregistré. Rendez l'appareil au formateur. » + lien « Retour à la liste ». | Un seul chemin d'écriture (section 3) ; le client ne fixe ni le mode ni l'heure. |
| E18 | **Côté formateur, route 14** : pour chaque présent, date et heure, mode, **image** `<img src="/formateur/emargements/{id}/signature.png" alt="Signature de NOM Prénom" width="300" height="100">` et formulaire « Marquer absent » (case `confirmation=oui` obligatoire, D9) ; bouton « Signature assistée » (route 27) affiché seulement si la plage est ouverte, avec « Signature assistée possible jusqu'au JJ/MM/AAAA à 23:59 » ; sinon la raison (pas encore commencée / formation terminée). `Presence` reçoit le champ `id` de l'émargement (toujours sans `signature_png`). | Le formateur contrôle visuellement chaque signature ; la plage affichée et la plage contrôlée viennent de la même fonction. |
| E19 | **Route 26** : F ; seule lecture de `signature_png` de l'application (`modeles/emargements.lire_signature`) ; `Content-Type: image/png`, `X-Content-Type-Options: nosniff`, `Cache-Control: no-store`, `Content-Disposition: inline` sans nom de fichier ; identifiant inexistant → 404. | 6.1 ; une garde vérifie qu'aucun autre module ne lit la colonne. |
| E20 | **Route 25 « Marquer absent »** : F + CSRF + `confirmation=oui` (sinon 400) ; `DELETE FROM emargements WHERE id = ?` (`secure_delete` efface les octets) ; inexistant → 404 ; 303 vers la page de la demi-journée ; aucun historique (CLAUDE.md point 7) ; journal « Émargement supprimé » sans identifiant de candidat. Possible à tout moment, y compris après la fin de la formation. Le candidat peut ensuite signer de nouveau (QR dans la fenêtre ou mode assisté dans la plage). | Seule modification d'émargement permise : le formateur ne peut jamais créer une présence (section 3). |
| E21 | **Journal d'accès applicatif** (`app/securite/journal_acces.py`, middleware ASGI, journal `emargement.acces`, niveau INFO) : méthode, chemin **masqué**, statut, durée en ms ; jamais l'IP, la chaîne de requête, les en-têtes ni le corps. Masquage : sur `/e/…`, le deuxième segment devient `***` quelle que soit sa longueur (`/e/***/candidats/12`) ; ailleurs, tout segment de 20 caractères ou plus de `[A-Za-z0-9_-]` devient `***`. Affichage en production : `create_app()` **sans configuration passée** (lancement réel) attache au journal `emargement` un gestionnaire `stderr` niveau INFO s'il n'en a aucun ; les tests (configuration passée) n'en attachent pas. `--no-access-log` reste dans la commande de lancement. | 4.7 : uvicorn écrirait le jeton ; sans gestionnaire, Python n'affiche pas les messages INFO et le journal serait invisible ; il sert au diagnostic réseau du README (une ligne `/e/***` apparaît quand le téléphone atteint le Mac). Un jeton mal recopié reste un secret partiel : masqué aussi. Précision R4a : après masquage, caractères de contrôle (C0, DEL, C1) remplacés par `?` et chemin borné à 200 caractères (pas de fausse ligne injectée) ; au lancement réel, l'application désactive aussi `uvicorn.access` (C6b), en plus de `--no-access-log`. |
| E22 | **Cache et retour arrière** : `Cache-Control: no-store` déjà servi sur `/formateur/*` et `/e/*` (4.6) ; après chaque POST réussi, 303 vers une page de confirmation (PRG) ; le canvas est vide à chaque chargement. | Le bouton « retour » ne réaffiche ni une signature ni la page d'un autre candidat. |
| E23 | **Erreur de signature au POST** (vide, mal formée, trop grande dans la limite de 512 Kio) : page de signature réaffichée, statut 400, message, **nouveau** jeton CSRF (public) ou même CSRF (kiosque) ; aucune donnée renvoyée au navigateur (le tracé est perdu). Requête > 512 Kio → 413 (middleware). | La signature n'est jamais renvoyée au client (6.1) ; message compréhensible plutôt qu'une page générique. |
| E24 | **Messages en français** (textes fixes, sans valeur saisie) : ceux de E3, E10, E11, E14, E16, E17, E23 ; « La signature n'a pas pu être lue. Effacez et signez de nouveau. » (format) ; titre de la liste publique « Choisissez votre nom » ; page de signature « Vous signez pour : NOM P. » ; confirmation publique « Votre émargement est enregistré. Vous pouvez fermer cette page. » ; entrée en kiosque « Remettez l'appareil au candidat : il signe lui-même. » H5 peut reformuler sans changer le sens ; les tests visent des fragments stables (fixés dans les tâches). | Interface uniquement en français ; un seul endroit pour la reformulation (H5). |
| E25 | **Mention d'information des candidats (RGPD, art. 13)** sur la liste publique et la liste kiosque, texte court par défaut : « Votre nom, votre prénom, votre signature et l'heure de signature sont enregistrés par votre formateur pour justifier votre présence. Ils sont conservés 5 ans après la fin de la formation, puis supprimés. Pour exercer vos droits, adressez-vous au formateur. » Question Q22 au formateur pour la formulation (non bloquante). **Texte remplacé par celui de H8 (12.4), Q22 tranchée le 2026-12-14.** | Les personnes doivent être informées au moment de la collecte ; aucune donnée ni fonctionnalité nouvelle, un texte. |
| E26 | **Aucune limitation de débit propre à `/e/…`** en v1. | Jeton de 256 bits, fenêtre d'une heure, Pillow derrière le CSRF signé, 512 Kio par requête ; en ligne, limitation au proxy inverse (M15). |

Précisions apportées aux sections antérieures (sans en changer le sens) : 6.1 points 4 et 5 précisés par E2 et E3 ; 4.3 « rotation » complété par E13 ; 4.7 « journal applicatif » précisé par E21 ; section 3, route 39 précisée par E10.

### 12.2 Ordonnancement

| Tâche | Agent | Dépend de | En parallèle de | Relecture Opus |
|---|---|---|---|---|
| C6 — journaux uvicorn, journal d'accès, `repr` de `Cles` | sonnet-developpeur | — | E1, H4 | oui (R4a) |
| E1 — signatures, plage assistée, CSRF signé, modèle et service d'émargement | sonnet-developpeur | — | C6, H4 | oui (R4b) |
| H4 — CSS des pages de signature, kiosque, défilement des tableaux | haiku-assistant | — | toutes jusqu'à H5 | non |
| C6b — corrections R4a/R4b (journal uvicorn neutralisé, unicité, garde) | sonnet-developpeur | R4a, R4b | H4, H6 | relecture du diff (acceptée, ecb9ce4) |
| E2 — reports mineurs T3 côté serveur (messages, page d'erreur) | sonnet-developpeur | C6 acceptée, C6b (fichier `app/main.py` commun) | E1 (fin), H4, H6 | non (R4d) |
| H6 — README « Phase de test » et diagnostic réseau | haiku-assistant | C6 acceptée | E1, E2, E3, E4, E5, H4 | relecture du diff (R4d) |
| E3 — routes publiques 36 à 39, `signature.js` | sonnet-developpeur | R4a, R4b acceptées, E2 | H4, H6 | oui (R4c) |
| E4 — kiosque, routes 27 à 33, état K | sonnet-developpeur | E3 | H4, H6 | oui (R4c) |
| E5 — routes 25-26, page 14 côté formateur | sonnet-developpeur | E4 | H4, H6 | dans R4c |
| R4c — relecture E3, E4, E5 | opus-architecte | E5 | H5 (aucun fichier commun) | — |
| H5 — textes français, accessibilité des gabarits | haiku-assistant | E5 | R4c | relecture du diff (R4d) |
| T4 — tests navigateur (origine non loopback, téléphone, kiosque) et régression | sonnet-testeur | H5, R4c acceptée, C7 acceptée, H4 fusionnée (toutes levées, 576ea1e) | — | — |
| R4d — revue de fin d'étape | opus-architecte | T4 | — | — |
| C8, T5, H7 — reports R4d, **avancés en clôture de l'étape 4 (Q24, 12.4)** avec E6, H8, T6, R4e | sonnet-developpeur, sonnet-testeur, haiku-assistant | R4d | C8 ∥ T5 (fichiers disjoints) ; H7 après C8 | relecture du diff (C8) |

- **Phase A, en parallèle** (worktrees séparés recommandés) : C6, E1, H4. Fichiers disjoints (listes ci-dessous). Ordre de fusion : C6, puis E1 (E1 relance `python3 -m pytest -rs` après fusion de C6 : le journal d'accès ajoute des enregistrements contrôlés par `hygiene_sortie`).
- **Phase B** : E2 et H6 dès que C6 est acceptée ; E2 partage `app/main.py` avec C6 (d'où l'ordre), aucun fichier avec E1. Puis **E3 → E4 → E5, strictement séquentielles** : fichiers communs `app/routes/__init__.py`, `tests/test_main.py`, `tests/conftest.py`, `app/templates/base_sans_navigation.html`, `app/routes/demi_journees.py`, `app/templates/formateur/demi_journee.html`. Aucune route publique avant l'acceptation de C6 (le journal qui masque le jeton doit exister avant la première route qui le porte dans le chemin).
- **Phase C, séquentielle** : H5 → T4 → R4d. R4c se déroule pendant H5 (R4c ne modifie aucun fichier ; une correction demandée par R4c est faite par sonnet-developpeur **après** H5 ou avant son début, jamais pendant, sur les fichiers de E3 à E5).
- H4 ne touche que `app/static/css/style.css` et court jusqu'à H5 ; il est fusionné avant T4.
- H6 et H5 modifient tous deux `README.md` : H6 doit être fusionnée avant le début de H5.
- Chaque tâche se termine par `.venv/bin/python -m pytest -rs` (nombre de tests exécutés et sautés dans le rapport, un test sauté n'est jamais vert) ; toute tâche qui touche un formulaire, un en-tête ou un cookie (C6, E3, E4, E5) lance aussi `-m navigateur -rs`. Mutations sur une copie hors dépôt uniquement (scratchpad), « ancien code » = dernier commit vérifié cité dans le rapport. Blocage : `docs/organisation.md` §3.
- Aucune dépendance nouvelle : `pillow` est déjà dans `pyproject.toml` ; Playwright reste l'extra facultatif `navigateur`.

### C6 — Journaux uvicorn visibles, journal d'accès applicatif, `repr` de `Cles` (sonnet-developpeur, phase A) — **fichiers de sécurité, relecture Opus R4a**
Fichiers exclusifs : `app/securite/journal_acces.py` (nouveau), `app/securite/limitation.py`, `app/main.py`, `tests/securite/test_journal_acces.py` (nouveau), `tests/securite/test_limitation.py`, `tests/e2e/conftest.py`, `tests/e2e/test_hygiene_e2e.py`. Interdit : `tests/conftest.py` (appartient à E1).
Critères d'acceptation :
- `limitation.Cles` : `compte: str = field(repr=False)`, `ip: str = field(repr=False)`.
- `journal_acces.py` conforme à E21 ; middleware ajouté dans `create_app` **après** `EntetesSecuriteMiddleware` (donc exécuté avant lui, à l'extérieur) pour que ses réponses 403 (Origin) et 413 soient aussi journalisées ; exception de l'application : une ligne avec statut 500 puis l'exception relancée (comportement inchangé).
- Fonction `masquer_chemin(chemin) -> str` pure, testée seule.
- Gestionnaire de production (E21) : une fonction `journal_acces.configurer_affichage(flux=None)` appelée par `create_app` seulement quand `configuration is None` ; idempotente (pas de double gestionnaire si appelée deux fois) ; format `%(asctime)s %(levelname)s %(name)s %(message)s`.
- Site e2e : `uvicorn.Config(..., log_config=None, log_level="info", access_log=False)` ; docstring de `hygiene_e2e` corrigée (les journaux `uvicorn*` propagent parce que uvicorn ne configure plus la journalisation).
Tests attendus :
1. `test_limitation` : `repr(Cles(...))` ne contient ni l'empreinte du compte ni celle de l'IP.
2. `test_journal_acces` (`hygiene_sortie` active) : `masquer_chemin` : `/e/<43 car.>` → `/e/***`, `/e/<43>/candidats/7` → `/e/***/candidats/7`, `/e/<42 car.>` et `/e/abc` → `/e/***`, `/formateur/demi-journees/3/qr` inchangé, `/formateur/x/<20 car. [A-Za-z0-9_-]>` masqué, `/e/` seul sans erreur ; requête réelle (`TestClient`) sur `/e/<jeton existant>?a=b` → un enregistrement `emargement.acces` contenant `/e/***`, le statut, aucun jeton, aucune chaîne de requête, aucune IP (`testclient`) ; POST avec `Origin` étranger → ligne avec 403 ; exception provoquée dans une route de test → ligne 500 ; `configurer_affichage(io.StringIO())` → une ligne écrite au format attendu, deux appels → un seul gestionnaire ; `create_app(configuration)` (tests) → aucun gestionnaire ajouté.
3. e2e (`tests/e2e/test_hygiene_e2e.py`) : une route qui lève une exception portant une chaîne de 43 caractères est ajoutée à l'application **avant** le démarrage du site (fixture dédiée) ; une requête la déclenche ; l'enregistrement d'erreur de `uvicorn.error` (avec `exc_text`) figure dans `enregistrements_du_test(caplog)` et la fonction de contrôle de `hygiene_e2e` (extraite si besoin dans le conftest e2e) le refuse ; un témoin sans jeton passe.
Mutations à vérifier (rapport) : `repr=False` retiré de `Cles` ; masquage `/e/` retiré ; masquage limité aux segments de 43 caractères (la requête sur `/e/<42>` doit échouer) ; IP ajoutée au journal ; chaîne de requête ajoutée ; `log_level="critical"` remis sur le site e2e (le test 3 doit échouer) ; `configurer_affichage` appelée sans condition (un test de route doit échouer par `hygiene_sortie`, sortie `stderr`).

### E1 — Signatures, plage assistée, CSRF signé, modèle et service d'émargement (sonnet-developpeur, phase A) — **relecture Opus R4b**
Fichiers exclusifs : `app/services/signatures.py` (nouveau), `app/services/fenetre.py`, `app/services/emargement.py` (nouveau), `app/securite/csrf.py`, `app/modeles/emargements.py` (nouveau), `app/modeles/demi_journees.py` (champ `id` de `Presence`), `tests/conftest.py`, `tests/services/test_signatures.py`, `tests/services/test_fenetre.py`, `tests/services/test_emargement.py`, `tests/securite/test_csrf.py`, `tests/modeles/test_emargements.py`, `tests/modeles/test_demi_journees.py`, `tests/securite/test_ecriture_emargements.py` (nouveau, garde M22/M10).
Critères d'acceptation :
- `signatures.valider(champ: str) -> bytes` (PNG ré-encodé) ou `ErreurSignature(code)` avec `code ∈ {"vide", "illisible"}` ; E1 à E4 à la lettre ; constantes `LARGEUR = 600`, `HAUTEUR = 200`, `TAILLE_MAX_SIGNATURE`, `ENCRE_MIN_PIXELS` ; aucun journal.
- `fenetre.plage_assistee(jour, heure_debut, date_fin) -> (debut_utc, fin_utc)` et `plage_assistee_ouverte(…, maintenant)` sur `[début, lendemain de date_fin 00:00 Europe/Paris[` ; même `_debut_utc` que la fenêtre QR.
- `csrf.champ_emargement` / `csrf.verifier_emargement(cle, jeton, candidat_id, champ, maintenant) -> Verification` (`VALIDE`, `EXPIRE`, `INVALIDE`) conformes à E8.
- `modeles/emargements.py` : `inserer(connexion, formation_id, demi_journee_id, candidat_id, png, signe_le, mode)` (seul `INSERT INTO emargements` de l'application, sans transaction propre : appelé dans celle du service), `existe(connexion, candidat_id, demi_journee_id)`, `lire_signature(connexion, emargement_id) -> bytes | None` (seule lecture de `signature_png`), `supprimer(connexion, emargement_id) -> bool`. SQL paramétré.
- `services/emargement.py` : `enregistrer_qr(connexion, configuration, jeton, candidat_id, png) -> Resultat` et `enregistrer_assiste(connexion, demi_journee_id, candidat_id, png) -> Resultat` ; résultats `ENREGISTRE`, `JETON_INCONNU`, `FERME`, `PAS_ENCORE_OUVERT`, `CANDIDAT_INCONNU`, `DEJA_EMARGE` ; E5, E6, E7 à la lettre (une transaction `BEGIN IMMEDIATE` par appel, instant lu après le verrou, `IntegrityError` d'unicité → `DEJA_EMARGE`, toute autre `IntegrityError` relancée). Le PNG reçu est **déjà validé** (la validation se fait dans la route, hors transaction). Journal : « Émargement enregistré (mode qr|assiste) » sans identifiant.
- `tests/conftest.py` : `PNG_CANVAS_TEST` (600 × 200 RGBA avec un trait de plus de 240 pixels encrés, produit par Pillow) et `CHAMP_SIGNATURE_TEST` (data URL) ; aide `outils.signature_vide()` ; `INTERDITS_DANS_LES_JOURNAUX` inchangé ou complété.
Tests attendus :
1. `test_signatures` (M11) : `CHAMP_SIGNATURE_TEST` accepté → PNG `LA` 600 × 200, sans bloc `tEXt`/`zTXt`/`iTXt`/`eXIf` (lecture des blocs), différent des octets reçus ; refusés : préfixe `data:image/jpeg`, préfixe absent, base64 avec espace ou retour à la ligne, base64 invalide, chaîne de 22 + 136 537 caractères (refus **sans** décodage : `base64.b64decode` espionné non appelé), PNG de 102 401 octets, JPEG, GIF, SVG, HTML derrière l'en-tête PNG, PNG tronqué, 599 × 200, 600 × 201, 10000 × 10000 (en-tête forgé : `load` espionné non appelé), PNG avec bloc zTXt de 1 Mio décompressé, canvas transparent, 239 pixels encrés (refus) et 240 (accepté), PNG opaque blanc (refus), PNG opaque avec trait noir suffisant (accepté) ; les messages ne contiennent aucune donnée.
2. `test_fenetre` (M22) : plage : 1 s avant le début → fermée ; début → ouverte ; un jour ultérieur de la formation → ouverte ; `date_fin` 23:59:59 → ouverte ; lendemain 00:00 → fermée ; heure d'été/hiver ; demi-journée le dernier jour à 23:30.
3. `test_csrf` : jeton valide ; autre candidat, autre jeton QR, clé différente, expiration modifiée, expiration passée (`EXPIRE`), expiration > maintenant + 90 min, format altéré (espace, majuscules hexadécimales, partie vide) → refusés ; un champ `champ_connexion` présenté comme champ d'émargement → refusé.
4. `test_emargements` (modèle) : `inserer` + `existe` ; `lire_signature` renvoie les octets, `None` si absent ; `supprimer` → vrai puis faux.
5. `test_emargement` (service, horloge figée) : chaque résultat ; fenêtre (M7) : début → enregistré, fin − 1 s → enregistré, fin → `FERME`, début − 1 s → `PAS_ENCORE_OUVERT`, tolérance 0 et 15 ; `signe_le` = instant figé et `mode` exact ; candidat d'une autre formation → `CANDIDAT_INCONNU`, rien écrit ; double signature QR/QR, QR/assisté, assisté/QR → `DEJA_EMARGE`, une seule ligne (M8) ; **concurrence réelle** : 20 fils, chacun sa connexion SQLite, `threading.Barrier`, même candidat et même demi-journée (QR et assisté mélangés) → exactement 1 `ENREGISTRE` et 19 `DEJA_EMARGE`, aucune exception ; **courses par espion** (une autre connexion agit au moment où le service ouvre sa transaction, via un crochet sur `db.transaction` ou une fonction d'aide injectée) : régénération du jeton → `JETON_INCONNU`, rien écrit ; heure de début repoussée de 2 h (demi-journée sans émargement) → `PAS_ENCORE_OUVERT` ; `date_fin` avancée à la veille pour l'assisté → `FERME` ; candidat supprimé → `CANDIDAT_INCONNU` ; **structurel** : `fenetre.qr_ouvert`, `fenetre.plage_assistee_ouverte` et `emargements.existe` espionnés constatent `connexion.in_transaction` vrai à chaque appel ; **E7** : `emargements.existe` forcé à faux → `DEJA_EMARGE` quand même (l'`UNIQUE` prend le relais), pas d'exception.
6. `test_ecriture_emargements` (garde, fichiers de `app/` affirmés non vides) : `INSERT INTO emargements` n'apparaît que dans `app/modeles/emargements.py` ; `emargements.inserer` n'est appelé que depuis `app/services/emargement.py` ; `signature_png` n'apparaît dans un `SELECT` que dans `modeles/emargements.lire_signature` ; `services/emargement.py` n'importe ni `fastapi` ni `starlette`.
7. `test_demi_journees` : `Presence` a un `id` et toujours pas de `signature_png` (test existant conservé).
8. `hygiene_sortie` active (conftests existants de `tests/services`, `tests/modeles`, `tests/securite`).
Mutations à vérifier (rapport) : contrôle de fenêtre fait **avant** la transaction (lecture hors `BEGIN IMMEDIATE`) ; instant lu avant le verrou et réutilisé ; `[début, fin[` → `]début, fin]` ; plage jusqu'à `date_fin` 00:00 au lieu du lendemain ; contrôle « candidat de la formation » retiré ; `IntegrityError` non interceptée ; `existe` retiré (doit rester vert grâce à l'`UNIQUE`, et l'espion E7 prouve la reprise : mutation équivalente à citer) ; `validate=True` retiré ; contrôle de dimensions déplacé après `load()` ; seuil d'encre à 0 ; ré-encodage retiré (octets reçus stockés) ; `|` retiré du message HMAC ou `candidat_id` retiré ; comparaison `==` au lieu de `compare_digest` (garde existante `test_comparaisons_jetons.py`).

### H4 — CSS des pages de signature et du kiosque (haiku-assistant, phases A et B)
Fichier exclusif : `app/static/css/style.css`.
Contrat de classes (les gabarits de E3 à E5 n'utilisent que celles-ci en plus des classes existantes) : `.liste-noms` (liste de boutons-liens pleine largeur, un nom par ligne, cible ≥ 48 px, police ≥ 1.125rem), `.signature` (conteneur), `.signature canvas` (largeur 100 %, `max-width: 600px`, `aspect-ratio: 3 / 1`, hauteur automatique, bordure visible, fond blanc, `touch-action: none`), `.signature-actions` (boutons « Effacer » et « Valider ma signature » côte à côte, ≥ 44 px), `.confirmation` (message de réussite en gros caractères), `.fermee` (message de fermeture), `.lien-sortie` (petit lien discret en bas de page, toujours ≥ 44 px de cible), `.information` (mention RGPD, petite taille lisible), `.signature-apercu` (image de signature dans la page 14 : 300 × 100, fond blanc, bordure fine). Défilement des tableaux (report T3 b) : indication visuelle sur `.tableau` quand le contenu déborde, **sans JavaScript** (ombres de défilement par `background-attachment: local`, ou texte « Faites défiler » visible seulement sous 600 px).
Critères d'acceptation : aucune ressource externe, aucun style en ligne ; contraste AA ; page de signature utilisable à 360 × 640 sans défilement horizontal, canvas entièrement visible en portrait ; cibles ≥ 44 px ; mode kiosque lisible sur un écran d'ordinateur à 1280 × 720.
Interdit : tout autre fichier. Besoin d'une classe non listée → `docs/blocages.md`.

### E2 — Reports mineurs de T3 côté serveur (sonnet-developpeur, phase B, après C6)
Fichiers exclusifs : `app/services/saisie.py`, `app/routes/formations.py`, `app/routes/demi_journees.py`, `app/main.py`, `app/templates/erreur.html`, `tests/services/test_saisie.py`, `tests/routes/test_formations.py`, `tests/routes/test_demi_journees.py`, `tests/test_main.py`.
Critères d'acceptation :
- (d) Champ date ou heure **vide** (chaîne vide ou espaces) → « Ce champ est obligatoire. » (dans `saisie.date_iso` et `saisie.heure`, avant la regex) ; valeur non vide invalide → message actuel.
- (c) Un seul message pour la date d'une demi-journée hors des bornes de sa formation, à l'ajout (route 13) et à la modification (route 16) : « La date doit être comprise entre le JJ/MM/AAAA et le JJ/MM/AAAA (dates de la formation). » (constante partagée).
- (e) Pages d'erreur : lien « Retour au tableau de bord » (`/formateur`) **seulement** si le chemin de la requête commence par `/formateur` ; jamais sur `/e/…`, `/connexion` ni `/static/…` (variable de contexte calculée dans `main.page_erreur`, gabarit `erreur.html` avec un test `{% if %}`).
Tests : vide → message obligatoire (date, heure, par la route 13 et la route 16) ; mêmes bornes → même message aux deux routes ; page 404 sous `/formateur/...` (état normal) avec le lien, page 404 sur `/e/<jeton inconnu>` et sur `/inexistant` sans lien vers `/formateur` (chaîne `href="/formateur` absente). Mutation : lien affiché sans condition → le test `/e/` échoue.

### H6 — README, section « Phase de test » (haiku-assistant, phase B, après C6) — **relecture du diff par Opus (R4d)**
Fichier exclusif : `README.md`.
Contenu attendu (section 7, sous-section « Phase de test », sans renvoi numérique entre sections) :
- **Espace formateur** : uniquement sur le Mac qui exécute l'application, à l'adresse exacte `http://localhost:8000`. Depuis un téléphone, une tablette ou par l'adresse IP du Mac en `http`, la connexion est refusée (page « Erreur 403 / Accès refusé ») : **c'est attendu**, le cookie de connexion est réservé aux connexions sûres (cookie `Secure`) et `http://localhost` est la seule adresse non chiffrée que les navigateurs considèrent comme sûre. La signature assistée (mode kiosque) se fait donc sur ce Mac en phase de test.
- **Candidats** : ils ouvrent le QR code, qui pointe vers `http://<adresse IP du Mac>:8000/e/…` ; aucun compte, aucun cookie : cela fonctionne en `http` sur le réseau local.
- Réglage : `url_publique = "http://<adresse IP du Mac>:8000"` et `origines_supplementaires = ["http://localhost:8000"]` ; trouver l'adresse IP : Réglages Système, Wi-Fi, bouton « Détails… » du réseau connecté, ou la commande `ipconfig getifaddr en0`.
- **Si la page ne s'affiche pas sur le téléphone** (vérifications dans l'ordre) : (1) le téléphone est sur **le même Wi-Fi** que le Mac (pas en 4G/5G, pas sur un autre réseau) ; (2) pas de **Wi-Fi invités** ni d'option « isolation des clients » de la box, qui empêchent les appareils de se voir ; (3) **l'adresse IP du Mac a changé** (redémarrage de la box, autre réseau) : corriger `url_publique`, redémarrer l'application ; le QR affiché se met à jour seul, un QR imprimé auparavant est périmé ; (4) le **coupe-feu macOS** (Réglages Système, Réseau, Coupe-feu) bloque Python : autoriser les connexions entrantes pour Python ; (5) l'application est lancée avec **`--host 0.0.0.0`** (sans cette option, elle n'écoute que le Mac lui-même) ; (6) le terminal de l'application affiche une ligne `GET /e/*** …` à chaque ouverture de la page : si rien n'apparaît, la requête n'atteint pas le Mac (points 1 à 5) ; si la ligne indique 403 au moment de signer, `url_publique` ne correspond pas à l'adresse utilisée.
- Le jeton du QR n'est jamais écrit dans ce terminal (masqué par `***`) ; `--no-access-log` reste obligatoire.
- Retrait de la note « 404 attendue sur /e/ avant l'étape 4 ».
Critères d'acceptation : aucune valeur secrète, aucune adresse IP réelle du formateur (exemple `192.168.1.20`), commandes macOS exactes, termes identiques aux libellés de l'application ; aucune modification hors de ces paragraphes et de la note retirée.

### E3 — Routes publiques 36 à 39 et `signature.js` (sonnet-developpeur, phase B) — **relecture Opus R4c**
Fichiers exclusifs : `app/routes/public.py` (nouveau), `app/routes/__init__.py`, `tests/securite/test_journal_acces.py` (route de test `/e/{jeton}` remplacée par la vraie route, voir État R4a point 3), `app/templates/base_sans_navigation.html` (bloc `scripts` déjà présent, rien d'autre si possible), `app/templates/public/liste_noms.html`, `signer.html`, `fermee.html`, `deja_emarge.html`, `confirmation.html` (nouveaux), `app/static/js/signature.js` (nouveau), `tests/routes/test_public.py` (nouveau), `tests/test_main.py`, `tests/conftest.py`, `tests/securite/test_gabarits_scripts.py` (nouveau, garde), `tests/securite/test_ecriture_emargements.py` (témoins d'import relatif et de `modeles.emargements`, voir État C6b), `tests/securite/test_dependances.py` et `tests/securite/test_gabarits_formulaires.py` (gardes CSRF et `<script` adaptées par Opus, arbitrage du blocage E3 dans `docs/blocages.md` ; E4 reprend `test_dependances.py` après E3).
Critères d'acceptation :
- Routes `def`, sans aucune dépendance de session ; E5, E8 à E12, E22 à E25 à la lettre ; libellés par `affichage.libelles_publics` sur tous les candidats de la formation, ordre D7 ; `rendre` avec `base_sans_navigation.html`.
- Aucune réponse `/e/…` ne pose de cookie ; aucune ne contient de prénom complet (hors homonymes complets, 5.3), d'image, de `data:image`, de `signature.png`, d'octets PNG ni le jeton ailleurs que dans les `action` et liens de la page.
- `ROUTES_ATTENDUES` complété (36 à 39, accès Q, CSRF signé sur 38) ; le parcours générique des routes `/formateur` n'est pas affecté.
Tests attendus (`hygiene_sortie` active ; noms de test dans `INTERDITS_DANS_LES_JOURNAUX`) :
1. Fenêtre (M7, horloge figée) : GET liste à début − 1 s → 403 « pas encore ouvert » sans noms ; début → 200 avec libellés ; fin → 403 « fermé » sans noms ; POST à fin − 1 s avec un CSRF émis à début → 303 ; même POST à fin → 403, rien écrit ; tolérance 15 : fin − 1 s acceptée.
2. Jeton : inconnu, mal formé (42 caractères, caractère `+`), ancien jeton après régénération → 404 sur les quatre routes ; `candidat_id` `abc`, `0`, `-1`, `9223372036854775808`, d'une autre formation → 404 (jamais 422 ni 500).
3. CSRF (M4) : sans champ, champ d'un autre candidat, d'un autre jeton, expiré, altéré → 403, instantané de la base identique ; `Origin: https://evil.example` → 403 ; `Origin` égal à `url_publique` → accepté ; jeton émis avant une régénération → refusé.
4. Double signature (M8) : deuxième POST → 409 « déjà émargé » ; émargement assisté inséré par le service puis POST QR → 409 ; GET de la page de signature d'un candidat déjà émargé → 409 sans canvas.
5. Signatures (M11) par la route : vide → 400 avec message et nouveau CSRF, rien écrit ; JPEG → 400 ; corps de 600 Kio → 413 ; PNG valide → ligne avec `mode = 'qr'`, `signe_le` = instant figé, PNG ré-encodé ; champs parasites `mode=assiste`, `signe_le=1`, `demi_journee_id`, `formation_id` ignorés.
6. M10 : pour chaque réponse `/e/…` du parcours (liste, signature, erreurs 400/403/409, confirmation), absence de `PRENOM_CANDIDAT_TEST` complet, de `data:image`, `signature.png`, `\x89PNG` ; présence du libellé « TESTNOM-CANDIDAT P. ».
7. XSS (M5) : nom `<script>alert(1)</script>` et prénom `<b>x` échappés sur la liste et la page de signature.
8. M18 : `Referrer-Policy: same-origin` et `Cache-Control: no-store` sur chaque réponse `/e/…`.
9. M14 : après un parcours complet, aucun enregistrement ne contient le jeton (motif 43 + jeton exact ajouté aux interdits du test) ; le journal d'accès contient `/e/***`.
10. Garde `test_gabarits_scripts.py` (tous les gabarits, liste affirmée non vide) : aucune balise `<script` sans `src`, aucun `src` hors `/static/js/signature.js`, aucun attribut `on[a-z]+=`, aucun `style=`, aucun `javascript:` ; `signature.js` : aucun `eval`, `Function(`, `innerHTML`, `outerHTML`, `document.write`, `fetch`, `XMLHttpRequest`, `localStorage`, `sessionStorage`, `http://`, `https://`. Test de cohérence : la CSP servie contient `script-src 'self'` sans `unsafe-inline` et la page de signature charge exactement `/static/js/signature.js` (200, `Content-Type` JavaScript).
11. Concurrence au niveau HTTP : deux POST simultanés (deux clients, fils) même candidat → un 303 et un 409.
12. `-m navigateur -rs` vert (tests existants) ; essai temporaire en Chromium : tracé souris → 303 et ligne en base (le test permanent est dans T4).
Mutations à vérifier (rapport) : contrôle de fenêtre retiré de la route GET liste (noms hors fenêtre) ; CSRF signé non vérifié ; `candidat_id` retiré du HMAC ; validation PNG appelée après la transaction ou pas du tout ; masquage `/e/` du journal retiré (C6) ; `Set-Cookie` ajouté ; prénom complet dans la liste ; `Path` typé `int` sur `candidat_id` (422 au lieu de 404) ; script en ligne ajouté à `signer.html`.

### E4 — Mode kiosque, routes 27 à 33, état K (sonnet-developpeur, phase B, après E3) — **fichiers de sécurité, relecture Opus R4c**
Fichiers exclusifs : `app/securite/dependances.py` (`kiosque_requis = exiger(Etat.KIOSQUE)`, ajouté à `DEPENDANCES_D_ACCES`, docstring à jour), `app/securite/sessions.py` (`basculer_en_kiosque`, `quitter_kiosque`, E13, E16), `app/routes/kiosque.py` (nouveau, routes 27 à 33), `app/routes/__init__.py`, `app/templates/kiosque/liste_noms.html`, `signer.html`, `confirmation.html`, `sortie.html` (nouveaux), `app/templates/formateur/demi_journee.html` (bouton d'entrée et plage, E18, partie kiosque seulement), `app/routes/demi_journees.py` (plage passée au gabarit de la route 14), `tests/routes/test_kiosque.py` (nouveau), `tests/securite/test_sessions.py`, `tests/securite/test_dependances.py`, `tests/test_main.py`, `tests/conftest.py`.
Critères d'acceptation : E13 à E17 à la lettre ; route 27 en F, routes 28 à 33 en K ; `signer.html` du kiosque réutilise `signature.js` ; liste et page de signature sans nom complet ; `ROUTES_ATTENDUES` complété (27 à 33) ; le tableau des états (section 3) est testé dans les quatre états pour les routes K par le parcours générique (`outils.routes`, liste affirmée non vide).
Tests attendus :
1. Parcours générique : routes K sans session → GET 303 `/connexion`, POST 403 ; mot de passe à changer → GET 303 `/formateur/mot-de-passe`, POST 403 ; normal → GET 303 `/formateur`, POST 403 ; kiosque → 200 / traitement. Toutes les routes F et M en kiosque → GET 303 `/formateur/kiosque`, POST 403 (test existant, nombre de routes parcourues dans le rapport).
2. Entrée (E13) : plage fermée (avant le début, lendemain de `date_fin`) → 409, aucune session kiosque ; ouverte → nouveau cookie, l'ancien cookie refusé, l'ancien CSRF refusé, `kiosque_demi_journee_id` renseigné, `expire_le` identique à celui de la session d'origine ; sans CSRF → 403 et session normale inchangée.
3. Kiosque (M21) : `cid` d'une autre formation → 404 ; double signature (QR puis assisté, assisté puis assisté) → 409 ; plage fermée pendant le kiosque (horloge avancée au lendemain de `date_fin`) → liste sans noms, POST 403, session toujours en kiosque ; champs parasites ignorés (`mode=qr`, `demi_journee_id` d'une autre demi-journée) ; signature enregistrée avec `mode = 'assiste'` et `signe_le` figé ; inactivité de 10 min → session supprimée, GET `/formateur/kiosque` → 303 `/connexion` ; demi-journée supprimée en base (sans émargement) → session supprimée.
4. Sortie (M1, E16) : mot de passe faux → 401, reste en kiosque, une ligne `compte:` ; 5 échecs → 429 même avec le bon mot de passe, reste en kiosque ; bon mot de passe → nouveau cookie normal, ancien refusé, 303 vers la page de la demi-journée ; course C1 (hash changé par une autre connexion pendant la vérification) → échec générique, aucune session créée ; deux sorties simultanées (espion) → une seule session normale.
5. M10 : réponses `/formateur/kiosque…` sans `data:image`, `signature.png`, `\x89PNG`, prénom complet, lien `href="/formateur/` autre que `/formateur/kiosque…` ; aucun bouton de déconnexion.
6. CSRF des POST K : sans jeton, jeton d'une autre session → 403, base identique.
7. `-m navigateur -rs` vert.
Mutations à vérifier (rapport) : `kiosque_requis` remplacé par `session_quelconque` sur la route 30 ; contrôle de plage retiré du POST 30 (seulement à l'entrée) ; `basculer_en_kiosque` sans suppression de l'ancienne session ; `expire_le` recalculé ; sortie sans `reserver_tentative` ; `DELETE` de sortie non conditionnel ; demi-journée prise dans le formulaire au lieu de la session ; inactivité kiosque remplacée par l'inactivité normale.

### E5 — Côté formateur : routes 25 et 26, page de la demi-journée (sonnet-developpeur, phase B, après E4)
Fichiers exclusifs : `app/routes/emargements.py` (nouveau), `app/routes/__init__.py`, `app/routes/demi_journees.py`, `app/templates/formateur/demi_journee.html`, `tests/routes/test_emargements.py` (nouveau), `tests/routes/test_demi_journees.py`, `tests/test_main.py`, `tests/conftest.py`.
Critères d'acceptation : E18 à E20 ; routes F ; `ROUTES_ATTENDUES` couvre alors exactement les routes 1 à 33 et 36 à 39 ; `DONNEES_POST` de la route 25 avec `confirmation=oui`.
Tests attendus :
1. Route 26 : octets identiques à ceux stockés ; en-têtes E19 ; inexistant → 404 ; sans session → 303 `/connexion` ; kiosque → 303 `/formateur/kiosque` (parcours générique).
2. Route 25 : sans `confirmation` → 400, émargement conservé ; avec → 303, ligne supprimée, demi-journée déverrouillée (modification d'heure possible ensuite) ; le même candidat peut ensuite signer de nouveau par le service (QR dans la fenêtre) ; sans CSRF → 403 et ligne conservée ; inexistant → 404.
3. Route 14 : image `signature.png` de chaque présent avec `alt` contenant le nom complet échappé ; bouton « Marquer absent » par présent ; absent → case vide sans image ni bouton ; bouton d'entrée en kiosque présent si la plage est ouverte, absent sinon, avec le texte de plage ; toujours aucun jeton, aucun `data:image`.
4. XSS : nom `"><img src=x onerror=alert(1)>` dans l'attribut `alt` échappé.
5. Garde des formulaires (`test_gabarits_formulaires.py`) et cohérence des `action` avec `ROUTES_ATTENDUES` toujours vertes.
6. `-m navigateur -rs` vert.
Mutations à vérifier (rapport) : `confirmation` ignorée ; route 26 servie en `text/html` ; `nosniff` retiré pour cette route ; `formateur_requis` retiré de la route 26 ; `DELETE` sur `candidat_id` au lieu de l'`id` d'émargement.

### R4a, R4b, R4c — Relectures Opus
- **R4a (après C6)** : `journal_acces.py`, `limitation.py`, `main.py`, conftest e2e ; mutations C6 rejouées sur copie.
- **R4b (après E1)** : `signatures.py`, `csrf.py`, `services/emargement.py`, `modeles/emargements.py`, `fenetre.py` ; mutations E1 rejouées ; essai de signatures malveillantes supplémentaires (PNG entrelacé, palette, 16 bits, APNG) : chacune acceptée ré-encodée en `LA` 600 × 200 ou refusée, jamais une exception non gérée.
- **R4c (après E5)** : routes 25 à 33 et 36 à 39 contre la section 3 et E1 à E26, dépendances, sessions ; mutations E3 à E5 rejouées.

#### État R4a et R4b (opus-architecte, 2026-12-08, sur 46cb4ed ; dernier commit vérifié avant l'étape 4 : b1ffede)
Suite : 820 passés, 0 sauté (`-p no:warnings -rs`) ; `-m navigateur` : 27 exécutés, 0 sauté (Chromium). **C6 et E1 acceptées sous réserve de C6b** (ci-dessous), à faire avant E2 ; E3 démarre après C6b acceptée et E2.

Décisions sur les points signalés :
1. `uvicorn.access` désactivé dans le site e2e : **accepté**. → Pytest attache `caplog` aux journaux qui ne propagent pas (`_pytest/logging.py`) : sans cela uvicorn se croit équipé d'un gestionnaire ; le site reproduit la production avec `--no-access-log`. La garde reste efficace : mutation « `disabled = False` » → `hygiene_e2e` échoue (journal uvicorn avec le jeton), traces `uvicorn.error` visibles (test dédié). **Mais risque réel en production** : vérifié par lancement réel, sans `--no-access-log` uvicorn écrit `IP - "GET /e/<jeton>?… HTTP/1.1"` ; une option oubliée suffit. → C6b : l'application neutralise elle-même `uvicorn.access` au lancement réel (essai sur copie : aucun jeton écrit, avec et sans `--reload`) ; `--no-access-log` reste dans le README.
2. Caractères de contrôle remplacés par `?` et chemin borné à 200 caractères après masquage : **accepté, ajouté à E21**. → Empêche l'injection de fausses lignes de journal ; le masquage précède la troncature.
3. Route de test `/e/{jeton}` dans `test_journal_acces.py` : **acceptée pour C6** ; **E3 doit la remplacer** (fichier ajouté aux fichiers de E3) : une fois le routeur public inclus, la vraie route passe avant la route de test et le test « 200 » échouera ; E3 utilise un jeton réel (fixture `donnees`, horloge figée), affirme `/e/***`, le statut obtenu et l'absence du jeton. → Le test 9 de E3 couvre déjà le parcours complet.
4. `enregistrer_assiste` → `JETON_INCONNU` pour une demi-journée inexistante : **accepté** (commenté dans l'énumération). → Cas atteint seulement par une course (la dépendance K supprime la session d'une demi-journée purgée) ; E4 le traduit en 404.
5. Réglages Pillow globaux à l'import : **acceptés** pour `MAX_IMAGE_PIXELS` et `MAX_TEXT_*` (un réglage local par `catch_warnings` n'est pas sûr entre fils). Le filtre `DecompressionBombWarning` en erreur **n'est pas fiable** : le greffon `warnings` de pytest le retire après la collecte (constaté : simple avertissement sous `pytest` sans `-p no:warnings`), et toute bibliothèque appelant `catch_warnings` peut faire de même. Protection effective : le contrôle exact 600 × 200 sur l'en-tête avant `load()` (mutation tuée). → C6b : commentaire qui le dit. Étape 5 : toute image ouverte par Pillow (ReportLab) au-delà de 1 Mpx sera refusée.
6. HMAC vérifié avant l'expiration : **accepté, c'est l'ordre voulu**. → Une expiration ne fait foi que si elle est authentique ; un champ forgé n'obtient jamais la page « fermé ».
7. Mutation « `existe` retiré » tuée seulement par les espions : **conforme** à la convention (aucun scénario observable ne sépare le contrôle applicatif de l'`UNIQUE`) ; mutation équivalente du point de vue du comportement, citée ici. L'`UNIQUE` seul est gardé par `test_db` et l'espion E7.

Mutations rejouées sur copie hors dépôt (`git archive 46cb4ed`) : 35, 34 tuées, 1 équivalente. C6 (10) : `repr=False` retiré ; masquage `/e/` retiré ; masquage `/e/` limité à 43 caractères (tué par `/e/abc` ; sur `/e/<42>` la règle générique ≥ 20 masque déjà : équivalente pour ce cas) ; IP ajoutée ; chaîne de requête ajoutée ; caractères de contrôle conservés ; ordre des middlewares inversé ; `configurer_affichage` sans condition (`hygiene_sortie` en route) ; `log_level="critical"` sur le site e2e ; `uvicorn.access` réactivé dans le site e2e. E1 (25) : fenêtre contrôlée hors transaction ; instant lu avant le verrou ; `[début, fin[` → `]début, fin]` (QR et plage) ; plage jusqu'à `date_fin` 00:00 ; contrôle « candidat de la formation » retiré ; `IntegrityError` non interceptée ; toute `IntegrityError` → `DEJA_EMARGE` ; `existe` retiré (espions) ; `validate=False` ; longueur contrôlée après décodage ; `load()` avant les dimensions ; seuil d'encre 0 ; ré-encodage retiré ; `MAX_TEXT_*` retirés ; `|` retiré du HMAC ; `candidat_id` retiré du HMAC ; `!=` au lieu de `compare_digest` ; expiration jugée avant le HMAC ; borne de 90 min retirée ; `BEGIN IMMEDIATE` → `BEGIN` (tué par `test_le_verrou…` **et**, seul, par le test des 20 fils) ; `Presence.id` faux. Survivante équivalente : `fullmatch` → `match` sur le format du champ CSRF (la comparaison `compare_digest` du champ entier refuse tout suffixe).
Signatures malveillantes supplémentaires (R4b) : entrelacé (Adam7), palette, 16 bits `I;16` et RGBA 16 bits, 1 bit, iCCP de 60 Kio, PNG suivi de HTML → acceptés ré-encodés `LA` 600 × 200 ; APNG (trame 1 tracée) accepté, APNG à trame 1 vide → « vide » (seule la première trame compte) ; APNG à `fcTL` géant, CRC faux → « illisible » ; IDAT de 50 Mo compressés en 48 Kio → « vide » sans amplification (décodage borné à l'image annoncée) ; 3 000 blocs IDAT d'un octet → « vide ». Aucune exception non gérée.
Tests des menaces touchées (§7) : M7 `test_fenetre`, `test_emargement` ; M8 `test_emargement`, `test_emargements` (modèle), `test_db` ; M10/M22 garde `test_ecriture_emargements` ; M11 `test_signatures` ; M14 `test_journal_acces`, `hygiene_sortie`, `hygiene_e2e` (`test_hygiene_e2e`) ; M22 `test_fenetre` (plage). Restent dus aux tâches suivantes (non manquants) : `test_public` (M4, M7, M8, M9, M10, M12, M15, M18 ; E3), `test_kiosque` (M1, M8, M21 ; E4), entrée/POST de la plage (E4), PDF (étape 5).

### C6b — Corrections R4a/R4b (sonnet-developpeur, après R4a/R4b, avant E2) — **fichiers de sécurité, relecture du diff par Opus**
Fichiers exclusifs : `app/securite/journal_acces.py`, `app/main.py`, `app/services/emargement.py`, `app/services/signatures.py` (commentaire seulement), `app/securite/csrf.py`, `tests/securite/test_journal_acces.py`, `tests/services/test_emargement.py`, `tests/securite/test_csrf.py`, `tests/securite/test_ecriture_emargements.py`, `tests/e2e/test_hygiene_e2e.py`.
1. **(majeur)** `journal_acces.neutraliser_journal_uvicorn()` : `logging.getLogger("uvicorn.access").disabled = True`, docstring « écrit le chemin complet (jeton QR), la chaîne de requête et l'IP » ; appelée par `create_app` dans la même branche que `configurer_affichage` (lancement réel seulement). Test : `create_app()` sans configuration → `uvicorn.access` désactivé ; `create_app(configuration)` → inchangé ; fixture qui restaure `disabled`. Mutation : appel retiré → le test échoue.
2. (mineur) `services/emargement.py` : reconnaître l'unicité par `getattr(erreur, "sqlite_errorname", None) == "SQLITE_CONSTRAINT_UNIQUE"` **et** le fragment `UNIQUE constraint failed: emargements.candidat_id` (le fragment actuel `emargements.candidat_id` reconnaît aussi `NOT NULL constraint failed: emargements.candidat_id`). Test : `IntegrityError("NOT NULL constraint failed: emargements.candidat_id")` levée par `inserer` espionné → relancée, transaction annulée.
3. (mineur) `csrf.verifier_emargement` : `ValueError` si `maintenant` n'a pas de fuseau (comme `fenetre`) ; `timestamp()` d'un instant naïf prendrait l'heure locale. Test.
4. (mineur) `signatures.py` : commentaire sur le filtre `DecompressionBombWarning` (retiré par `catch_warnings`/pytest ; la protection effective est le contrôle exact des dimensions avant `load()`).
5. (mineur) Garde `test_ecriture_emargements.py` : `SELECT *` (ou `emargements.*`) sur `emargements` compté comme lecture de `signature_png` ; `from app.modeles.emargements import inserer` et `import … emargements as x` puis `x.inserer` détectés ; cas fautifs et témoins ajoutés à `test_detecteurs`.
6. (mineur) `tests/e2e/test_hygiene_e2e.py` : imports regroupés en tête de fichier.
Acceptation : `python3 -m pytest -rs` et `-m navigateur -rs` verts (nombres exécutés et sautés) ; mutations des points 1, 2, 3, 5 sur copie hors dépôt, chacune tuée.

#### État C6b (opus-architecte, 2026-12-08, relecture de `git diff 163b021 ecb9ce4` ; dernier commit vérifié : ecb9ce4)
**C6b acceptée.** Suite rejouée sur une copie hors dépôt (`git archive ecb9ce4`) : 831 passés, 0 sauté (`-p no:warnings -rs`) ; `-m navigateur` : 27 passés, 0 sauté (Chromium). Points 1 à 6 conformes.
- Lancement réel sur la copie (`uvicorn --factory app.main:create_app`, **sans** `--no-access-log`, requête `/e/<jeton>?x=…`) : sans et avec `--reload`, seule la ligne `emargement.acces GET /e/*** 404` apparaît ; avec l'appel `neutraliser_journal_uvicorn()` retiré, uvicorn écrit `127.0.0.1:… - "GET /e/<jeton>?x=… HTTP/1.1"`. → La neutralisation agit bien après la configuration des journaux par uvicorn (l'application est créée après `configure_logging`, y compris dans le processus fils de `--reload`).
- Mutations rejouées (19) : 17 tuées, 2 survivantes. Tuées : appel de `neutraliser_journal_uvicorn` retiré ; `disabled = False` ; appel sorti de la branche « lancement réel » ; code `sqlite_errorname` ignoré ; fragment ignoré ; `and` → `or` ; code `SQLITE_CONSTRAINT` ; contrôle du fuseau retiré ; contrôle du fuseau placé après le format ; garde : `SELECT *` non vu, `COUNT(*)` non neutralisé, nom importé `inserer` ignoré, alias ignoré, chemin pointé ignoré ; application : `SELECT * FROM emargements` ajouté dans un service, `from app.modeles.emargements import inserer as _i` appelé dans un service ; fixture qui ne réactive pas `uvicorn.access`. Survivantes : (1) ancien fragment nu `emargements.candidat_id` avec le code conservé : **équivalente** (le code `SQLITE_CONSTRAINT_UNIQUE` exclut la NOT NULL ; aucune autre contrainte UNIQUE ne nomme cette colonne), conforme au rapport de l'agent ; (2) garde : clause « import relatif sans module » (`from . import emargements as em`) retirée : **non gardée**, le témoin `from ..modeles import …` passe par la branche `modeles`. Lacune voisine : `from app import modeles` puis `modeles.emargements.inserer(…)` n'est pas détecté.
- Correction mineure (non bloquante, aucun appel de ce genre dans `app/` aujourd'hui) confiée à **E3** (fichier `tests/securite/test_ecriture_emargements.py` ajouté aux fichiers de E3) : témoins `from . import emargements as em\nem.inserer(c, 1)` → `[2]` et `from app import modeles\nmodeles.emargements.inserer(c, 1)` → `[2]` dans `test_detecteurs`, et détection du second (pour `from <paquet> import modeles [as m]`, ajouter `m.emargements` aux chemins pointés). Mutation attendue : clause relative retirée → `test_detecteurs` échoue.
- Tests des menaces touchées (§7) : M8 `test_emargement` (unicité reconnue par code et fragment, témoin SQLite réel) ; M10/M22 garde `test_ecriture_emargements` ; M14 `test_journal_acces` (neutralisation, fixture et sa garde), `hygiene_e2e`. Aucun manquant pour C6b.
- **Feu vert E3 après E2** (E2 non relue ici ; E3 attend sa fin pour `app/main.py` et `tests/test_main.py`).

#### État R4c (opus-architecte, 2026-12-08, sur c4e50ea ; références : 5189c07 avant E3, 467196e E3, 5fb9ca8 E4, c4e50ea E5 ; H5 terminée sur fbf9945)
**E3, E4 et E5 acceptées sous réserve de C7** (ci-dessous) ; **T4 démarre après C7 acceptée** (relecture du diff par Opus), car C7 change le formulaire de sortie, la page d'erreur et le comportement de `/connexion` en kiosque, que T4 doit tester dans leur état final. Suite rejouée sur une copie hors dépôt (`git archive c4e50ea`) : verte, 0 sauté (Chromium présent).

Défauts :
- **Majeur — sortie du kiosque par le gestionnaire de mots de passe du navigateur (M21).** `connexion.html` porte `autocomplete="current-password"` et `kiosque/sortie.html` aussi : si le formateur a laissé le navigateur enregistrer son mot de passe (Brave le propose à la première connexion), le candidat ouvre « Sortie formateur », ou tape `/connexion`, accepte le remplissage automatique et quitte le kiosque (session normale : signatures, exports, modification des émargements). Le serveur ne peut pas distinguer ce cas d'une saisie. Non reproduit en Chromium sans interface (aucun gestionnaire de mots de passe) : risque déduit du comportement documenté des navigateurs. → C7 points 1 à 3, H5b point 2.
- Mineur — page d'erreur générique (`erreur.html`, `app/main.py` `page_erreur`) sous `/formateur/kiosque…` (CSRF refusé 403, identifiant non numérique 422, chemin inconnu 404) : lien « Retour au tableau de bord » `href="/formateur"`, contraire à E14 (sans accès réel : 303 vers `/formateur/kiosque`). Le contrôle de liens de `test_kiosque` ne parcourt pas ces réponses. → C7 point 4.
- Mineur — garde `test_gabarits_scripts.py` : `<img/src="x"/onerror="x()">` non détecté (mutation rejouée : survit ; `<p/style=…>` est pris par la garde voisine `test_gabarits_formulaires.py`, pas par celle-ci) ; la page de signature du kiosque n'est pas contrôlée par `test_la_page_de_signature_charge_exactement_signature_js`. → C7 point 5.
- Mineur — M5 : aucun test d'échappement dans le kiosque (colonne « Test(s) » de M5 : « liste NOM P., kiosque »). → C7 point 6.
- Mineur — SQL dans une route (`routes/emargements.py`, `demi_journee_de`) : contraire à la séparation §1 (SQL dans `modeles/`). → C7 point 7.
- Mineur — `.lien-sortie` (contrat H4) inutilisée. → C7 point 8.

Décisions sur les points signalés :
1. Garde `[\s/]` dans `GESTIONNAIRE` et `STYLE_EN_LIGNE` : **retenu** (C7 point 5). → Le navigateur accepte `/` comme séparateur d'attributs ; mutation `<img/…onerror>` confirmée survivante.
2. Mutations tuées par une exception serveur : **aucune lacune réelle**. Rejouées avec des variantes qui évitent le 500 : PNG non validé mais octets décodés (400 attendu, 303 obtenu : tuée par `test_signature_vide_400…`) ; validation après l'écriture avec des octets acceptés par le `CHECK` (tuée par assertion de statut et `instantane == []`) ; `candidat_id` typé `int` en GET et en POST (422 ≠ 404, tuée par assertion de statut) ; `candidat_id` retiré du HMAC (tuée dans `test_public.py` par « champ d'un autre candidat » → 303 ≠ 403). → Règle maintenue pour la suite : une mutation de sécurité n'est comptée tuée que par une assertion fine ; un 500 seul la rend « à rejouer sans exception ».
3. Lien `/formateur` sur la page d'erreur en kiosque : **à corriger** (C7 point 4). → E14 est une règle d'affichage ; le chemin suffit (aucune session lue dans le gestionnaire d'erreurs).
4. Session kiosque valable après un 429 à la sortie : **accepté**, c'est E16 (« bloqué → 429, reste en kiosque »). → Rétrograder en session normale serait une élévation ; supprimer la session donnerait au candidat un moyen de chasser le formateur, sans gain ; le formateur garde la déconnexion (route 4) puis attend la fin du blocage.
5. `tests/securite/test_gabarits_formulaires.py` modifié par E5 hors liste : **validé a posteriori**. → La modification renforce la garde (la page 14 est rendue avec un présent et l'`action` de la route 25 est exigée) ; écart de liste noté dans `docs/retours.md`.
6. `SELECT demi_journee_id` dans la route 25 : la garde `test_ecriture_emargements` l'accepte **à juste titre** (elle vise la lecture de `signature_png` et l'`INSERT` ; mutations « `signature_png` ajouté » et « `SELECT *` » tuées) ; **déplacé** dans `modeles/emargements.py` (C7 point 7) pour la séparation §1, sans nouvelle garde (`routes/auth.py` contient déjà un `UPDATE` conditionnel accepté en C1).
7. `nosniff` de la route 26 gardé par un appel direct de la fonction de route : **conforme** à la convention « défense en profondeur » (test structurel quand aucun scénario HTTP ne sépare la route du middleware) ; mutation équivalente côté HTTP citée.
8. T4 complété ci-dessous (§T4, « Ajouts R4c »).

Constats transmis par la coordination :
- H4 : « formulaire d'un candidat déjà émargé affiché en GET » : **erreur de mesure, pas un défaut**. Vérifié en Chromium sur la copie (serveur réel, fenêtre ouverte) : après signature, GET direct de la page du même candidat → 409 sans canvas ; clic depuis la liste → « déjà enregistré », sans canvas ; retour arrière depuis la confirmation → page rechargée, sans canvas. Cas où le formulaire reste visible : un onglet ouvert **avant** la signature (comportement attendu, le POST répond 409). Route 29 : même contrôle (`_page_signature`), mutation équivalente tuée en E4.
- H4 : `.lien-sortie` **conservée** dans le CSS et appliquée au lien « Sortie formateur » (C7 point 8). → Le contrat H4 la prévoit, et le lien du formateur doit se distinguer des noms (petit, discret, cible ≥ 44 px) ; H4 ne retire pas la règle.

Mutations rejouées (copie hors dépôt, `git archive c4e50ea`, une copie par mutation) : 39, 38 tuées, 1 survivante (défaut mineur ci-dessus). E3 (17) : contrôle de fenêtre retiré de la liste ; CSRF signé non vérifié ; `candidat_id` retiré du HMAC ; PNG non validé (deux variantes) ; validation après la transaction (deux variantes) ; `Set-Cookie` sur la confirmation ; prénom complet dans la liste ; `candidat_id` typé `int` en GET, en POST ; script en ligne dans `signer.html` ; « déjà émargé » retiré du GET ; masquage `/e/` du journal retiré (tué par `test_journal_acces` ; équivalente pour `test_public`, le jeton de 43 caractères étant aussi masqué par la règle ≥ 20) ; `<p/style>` (tuée par `test_gabarits_formulaires`) ; **`<img/onerror>` : survit**. E4 (13) : `kiosque_requis` → `session_quelconque` sur la route 30 ; `kiosque_requis` acceptant l'état normal ; plage retirée du POST 30 ; entrée sans contrôle de plage ; entrée sans CSRF ; bascule sans suppression de l'ancienne session ; `expire_le` recalculé ; sortie sans `reserver_tentative` ; sortie sans `confirmer_succes` ; `DELETE` de sortie non conditionnel ; relecture du hash retirée ; demi-journée prise dans le formulaire ; inactivité kiosque → normale. E5 (8) : `confirmation` ignorée ; route 26 en `text/html` ; `nosniff` retiré de la route (tué par l'appel direct) ; `formateur_requis` retiré de la route 26 ; `DELETE` sur le candidat ; `signature_png` lu dans la route ; `SELECT *` dans la route ; route 25 sans CSRF. Aucune mutation n'a été appliquée dans l'arbre de travail.

Tests des menaces touchées (§7), retrouvés : M1 `test_kiosque` (5 échecs → 429, réservation avant argon2, échec compté) ; M2/M3 `test_sessions` (`basculer_en_kiosque`, `quitter_kiosque`), `test_kiosque` (rotation à l'entrée et à la sortie) ; M4 `test_public`, `test_kiosque` (`test_csrf_des_post_du_kiosque`, Origin étranger), `test_emargements` ; M5 `test_public`, `test_emargements` (`alt`), `test_demi_journees` — **manquant : kiosque** (C7 point 6) ; M7 `test_fenetre`, `test_public` ; M8 `test_emargement`, `test_public`, `test_kiosque`, `test_db` ; M9 `test_public` (409 sans signature) ; M10 `test_public`, `test_kiosque`, garde `test_ecriture_emargements` ; M11 `test_signatures`, `test_public` ; M12 `test_public`, `test_kiosque` (`cid` d'une autre formation) ; M14 `test_journal_acces`, `hygiene_sortie` (active dans `tests/routes/`) ; M15 `test_public` (`test_corps_de_600_kio_413`) ; M18 `test_public` ; M20/M21 `test_main`, `test_kiosque` (e2e dû à T4) ; M22 garde `test_ecriture_emargements`, `test_fenetre`, `test_kiosque` (plage à l'entrée et au POST).

### C7 — Corrections R4c (sonnet-developpeur, après H5, avant T4) — **fichiers de sécurité, relecture du diff par Opus**
Fichiers exclusifs : `app/routes/auth.py` (route 2 seulement), `app/main.py` (`page_erreur`), `app/templates/erreur.html`, `app/templates/kiosque/sortie.html`, `app/templates/kiosque/liste_noms.html` (classe du lien de sortie seulement), `app/routes/emargements.py`, `app/modeles/emargements.py`, `tests/routes/test_kiosque.py`, `tests/routes/test_auth.py`, `tests/securite/test_gabarits_scripts.py`, `tests/modeles/test_emargements.py`. Interdits : `README.md`, `formation.html` (H5b), `style.css` (H4).
1. **(majeur)** `kiosque/sortie.html` : `autocomplete="new-password"` sur le champ (pas `off`, ignoré par les navigateurs pour un mot de passe). → Le navigateur ne propose plus le mot de passe enregistré sur la page de sortie. Test : la page 32 contient `autocomplete="new-password"` et pas `current-password`. Mutation : remise de `current-password` → échec.
2. **(majeur)** Route 2 `GET /connexion` avec une session **kiosque** valide → 303 `/formateur/kiosque` (lecture par `contexte_session`, sans autre effet) ; sans session ou avec une session normale : inchangé. → Le candidat ne peut plus atteindre, dans l'onglet du kiosque, le formulaire que le navigateur remplirait. Test : en kiosque, GET `/connexion` → 303 `/formateur/kiosque`, aucun `Set-Cookie` ; sans session → 200 (inchangé). Mutation : condition retirée → échec.
3. **(majeur)** Route 3 `POST /connexion` portant un cookie de session **kiosque** valide → 403 sans vérification du mot de passe ni réservation de tentative, session kiosque conservée. → Même parade pour un formulaire rejoué ou ouvert avant l'entrée en kiosque ; la sortie normale reste la route 33 (ou la déconnexion, route 4, puis connexion). Test : session kiosque + identifiants exacts + CSRF valide → 403, session toujours kiosque, aucune ligne de tentative ; après déconnexion, connexion normale possible. Mutation : contrôle retiré → échec. Relecture Opus obligatoire (route d'authentification).
4. (mineur) `page_erreur` : sous `/formateur/kiosque` (chemin égal ou préfixe `/formateur/kiosque/`), pas de lien vers le tableau de bord mais « Retour à la liste » `href="/formateur/kiosque"`. Test dans `test_kiosque` : POST 30 sans CSRF (403), GET `/formateur/kiosque/candidats/abc` (422), GET `/formateur/kiosque/inconnu` (404) passent par `controler_page_kiosque` (le motif des liens est déjà strict). Mutation : condition retirée → échec.
5. (mineur) `test_gabarits_scripts.py` : `[\s/]` dans `GESTIONNAIRE` et `STYLE_EN_LIGNE` ; cas `<img/src="x"/onerror="x()">` et `<p/style="a">` dans `test_detecteurs` ; `test_la_page_de_signature_charge_exactement_signature_js` paramétré sur `public/signer.html` **et** `kiosque/signer.html`. Mutation : retour à `\s` → `test_detecteurs` échoue.
6. (mineur) `test_kiosque` : candidat `<script>alert(1)</script>` / `<b>x` → texte échappé sur la liste et la page de signature du kiosque (aucune balise brute). Mutation : `|safe` sur le libellé dans `kiosque/liste_noms.html` (copie) → échec.
7. (mineur) `demi_journee_de` déplacée dans `modeles/emargements.py` (même requête, `signature_png` jamais lu), testée dans `tests/modeles/test_emargements.py` (existant → identifiant, inexistant → `None`).
8. (mineur) `kiosque/liste_noms.html` : `<a class="lien-sortie" href="/formateur/kiosque/sortie">`. Aucune autre modification du gabarit.
Acceptation : `.venv/bin/python -m pytest -rs` et `-m navigateur -rs` verts (nombres exécutés et sautés) ; mutations des points 1 à 6 sur copie hors dépôt, chacune tuée, rapport avec le commit de départ.

#### État C7 et H5b (opus-architecte, 2026-12-08, diff `3da46b2..576ea1e`) — **C7 et H5b acceptées, sans correction ; T4 peut démarrer**
Copie hors dépôt (`git archive 576ea1e`, scratchpad `c7`, import de `app` vérifié dans la copie) : suite complète **1050 passés, 0 sauté** (1045 du dépôt, dont 27 navigateur, + 5 essais Opus non versés).
- Route 3, ordre : CSRF (403) → session kiosque (403, lecture seule) → réservation atomique → argon2 → transaction de succès. → Le refus kiosque précède toute écriture de sécurité : rien à rendre atomique (convention « vérifier puis écrire » respectée).
- **403 et non 429 après 5 échecs de sortie : validé.** → Aucun mot de passe n'est essayé et aucune tentative réservée ; renvoyer 429 obligerait à lire le compteur pour une réponse qui n'apporte rien au candidat.
- Absence d'oracle : seul le porteur du cookie kiosque voit ce 403, identique avec bon ou mauvais mot de passe, compteur atteint ou non ; journal sans donnée (« Connexion refusée : session kiosque »).
- Cookie kiosque expiré ou invalide : `sessions.lire` supprime la session expirée et rend `None` ; GET `/connexion` → 200, POST → 303 `/formateur`, nouvelle session normale, échec compté normalement ; cookie inconnu ou de 5000 caractères → connexion normale, l'autre session kiosque n'est jamais promue. Vérifié par 5 essais sur la copie, **non versés** → ajoutés à T4.
- Effet de bord accepté : `contexte_session` (dépendance) s'exécute avant le contrôle CSRF et peut rafraîchir `derniere_activite` ou supprimer une session expirée, comme sur toute autre route ; un POST `/connexion` refusé en kiosque prolonge donc l'inactivité du kiosque comme un GET de la liste. → Pas de décision de sécurité écrite, connexion en autocommit.
- Mutations (copie) : POST kiosque retiré, déplacé après la réservation, étendu à toute session ; GET kiosque retiré, étendu à toute session ; `retour_kiosque` retiré ; ordre `if`/`elif` du gabarit d'erreur inversé ; `current-password` remis ; `|safe` sur le libellé du kiosque ; `\s` au lieu de `[\s/]` dans `GESTIONNAIRE` ; `|safe` sur l'`aria-label` « Modifier » de H5b : **11 tuées**. **1 équivalente** : contrôle kiosque placé avant le CSRF (403 dans les deux cas, aucune écriture ; seul le message de journal diffère).
- H5b : les trois `aria-label` reprennent à l'identique des expressions du même `<tr>` ; échappement automatique de Jinja2 dans l'attribut (`"` → `&#34;`), gardé par `test_xss_tableau_de_bord_page_formation_et_formulaires` (`test_formations`, candidat `"><img …>`), qui tue la mutation `|safe`. Filtres `date_avec_jour` et `creneau` : chaînes simples, pas de `Markup`. README §6.7 conforme au texte demandé. Sélecteurs e2e « Modifier NOM Prénom » exacts : conformes.
- Menaces touchées (§7) : M21 (`test_kiosque` : GET 303, POST 403, `new-password`), M5 kiosque (`test_echappement_des_noms_dans_la_liste_et_la_page_de_signature_du_kiosque`), M1 (`test_post_connexion_en_kiosque_refuse_avant_la_limitation`) : retrouvés.

### H5b — Reports H5 (haiku-assistant, en parallèle de C7, fichiers disjoints) — relecture du diff par Opus (R4d)
Fichiers exclusifs : `app/templates/formateur/formation.html`, `README.md`.
1. Critère (b) de H5, arbitré (blocage H5 du 2026-12-08, `docs/blocages.md`) : `aria-label` contextuel sur « Détail », « QR code » et « Modifier » ; l'attribut peut reprendre, **à l'identique** (mêmes variables, mêmes filtres), une expression déjà présente dans le **même `<tr>`** (ex. `aria-label="Détail du {{ s.demi_journee.date | date_avec_jour }}, {{ s.demi_journee.creneau | creneau }}"`, `aria-label="Modifier {{ ligne.candidat.nom }} {{ ligne.candidat.prenom }}"`) ; aucune autre modification de balise, d'attribut ou de classe ; pas de réagencement des lignes.
2. README, section 6.7 : avertissement « N'enregistrez jamais le mot de passe formateur dans le navigateur de l'appareil utilisé pour la signature assistée ; s'il l'est déjà, supprimez-le dans les réglages du navigateur. Une fenêtre de navigation privée peut aussi proposer les mots de passe enregistrés. »
Acceptation : suite verte ; aucun autre fichier.

### H5 — Textes français et accessibilité des gabarits (haiku-assistant, phase C, après E5)
Fichiers exclusifs : `app/templates/public/*.html`, `app/templates/kiosque/*.html`, `app/templates/formateur/demi_journee.html`, `formation.html`, `tableau_de_bord.html` (**texte visible et attributs d'accessibilité seulement**), `README.md` (section « Utilisation » : émargement par QR, signature assistée et sortie du mode, « Marquer absent » ; recommandations 5.2 : fermer les autres onglets avant le mode assisté, Accès guidé ou épinglage d'écran sur tablette une fois en ligne ; mention RGPD E25 à reporter au registre).
Critères d'acceptation : textes E24 et E25 (sens inchangé) ; reports T3 : (a) `role="region"` sur chaque `.tableau` focalisable, (b) `aria-label` contextuel sur les liens répétés (« Détail du lundi 15/03/2027, matin ») ; aucune modification des balises `form`, `input`, `button`, `canvas`, `script`, des attributs `name`, `action`, `method`, `value`, `src`, des expressions `{{ … }}`/`{% … %}` (sauf ajout d'`aria-label` contenant une expression déjà présente dans la même ligne), ni des classes ; pas de libellé de mode (« QR », « Assisté ») en texte fixe dans `demi_journee.html` (retour H3) ; suite verte.
Interdit : `app/routes/`, `app/services/`, `app/modeles/`, `app/securite/`, `tests/`, autres gabarits.

### T4 — Tests navigateur et régression (sonnet-testeur, phase C, après H5)
Fichiers exclusifs : `tests/e2e/conftest.py` (fixture `site_reseau_local`), `tests/e2e/test_emargement_navigateur.py`, `tests/e2e/test_kiosque_navigateur.py` (nouveaux), `tests/routes/test_kiosque.py` (ajouts C7 ci-dessous seulement). Aucun fichier de `app/`.
**Dépendances levées (opus-architecte, 2026-12-08)** : H5, R4c, C7 et H5b acceptées sur 576ea1e ; H4 présente dans `style.css` (`.lien-sortie`). T4 part de 576ea1e.
- **Ajouts C7** (opus-architecte, hors navigateur, `tests/routes/test_kiosque.py`) : (1) session kiosque expirée par inactivité (11 min) → GET `/connexion` 200, session supprimée, puis connexion → 303 `/formateur` et une seule session, normale ; (2) jeton de formulaire obtenu avant l'entrée, session expirée, POST `/connexion` exact → 303 `/formateur` ; (3) cookie de session remplacé par `invalide` et par 5000 caractères → connexion normale, la session kiosque d'origine reste kiosque (jamais promue) ; (4) cookie expiré + mauvais mot de passe → 401 et un échec `compte:` compté. → Le refus C7 ne doit jamais empêcher le formateur de se reconnecter ; prototype vert sur la copie Opus.
Parcours exigé (point 4 de la demande du formateur) : **émargement candidat sur une origine distincte de localhost, en `http`, en émulation téléphone** :
- Fixture `site_reseau_local` : serveur uvicorn lié à `0.0.0.0` (ou à l'adresse trouvée), `url_publique = "http://<A>:<port>"` où `<A>` est une adresse IPv4 **non loopback** de la machine (socket UDP connecté vers `192.0.2.1`, aucun paquet envoyé, puis `getsockname()`), `origines_supplementaires = ["http://localhost:<port>"]` pour la partie formateur. Si aucune adresse non loopback n'existe : équivalent par nom d'hôte, Chromium lancé avec `--host-resolver-rules="MAP emargement.test 127.0.0.1"` et `url_publique = "http://emargement.test:<port>"`. Jamais `127.0.0.x` (contexte considéré comme sûr par Chromium : la preuve serait fausse).
- Formateur (contexte de bureau, `http://localhost:<port>`) : connexion, formation, demi-journée commençant à l'heure courante arrondie (fenêtre ouverte), deux candidats ; lecture de l'URL affichée sur la page QR.
- Candidat (**nouveau contexte**, `devices["Pixel 7"]` : `is_mobile`, `has_touch`, sans aucun cookie) : `page.goto(url du QR)` ; affirmer `window.isSecureContext === false` et l'origine de la page égale à `http://<A>:<port>` ; choisir son nom ; tracé **tactile** sur le canvas (CDP `Input.dispatchTouchEvent`, `touchStart`/`touchMove`/`touchEnd`) ; « Valider ma signature » ; le POST observé (`page.on("request")`) porte `Origin: http://<A>:<port>` ; arrivée sur la confirmation ; `context.cookies()` vide à la fin ; en base : une ligne `mode = 'qr'`, PNG 600 × 200 `LA`.
- Même téléphone, même nom : page « déjà émargé ». Second candidat : bouton « Valider » désactivé tant que rien n'est tracé ; un tracé minuscule (un point) → message « La signature est vide ».
- **Contre-épreuve Origin** : site lancé avec `url_publique = "http://localhost:<port>"` mais page candidat ouverte par `http://<A>:<port>` → POST refusé (403 du middleware), aucune ligne en base. → Prouve que le contrôle Origin accepte le téléphone **parce que** `url_publique` correspond.
- Aucune erreur console CSP (`page.on("console")`), aucun dialogue, aucun `Referer` vers un tiers.
- Kiosque (bureau, `http://localhost`) : entrée depuis la page de la demi-journée ; tracé souris ; confirmation ; `page.goto("/formateur")`, `/formateur/demi-journees/<id>/qr` et retour arrière → toujours dans le kiosque, aucune signature visible ; sortie avec un mauvais mot de passe → reste en kiosque ; bon mot de passe → page de la demi-journée avec les deux signatures (images chargées, `naturalWidth > 0`) ; « Marquer absent » avec case → la ligne devient vide.
- **Ajouts R4c** (opus-architecte) : kiosque en Chromium avec l'`Origin` réel observé sur les POST 27, 30 et 33 (égal à `http://localhost:<port>`) ; sortie : mauvais mot de passe → reste en kiosque, bon → page de la demi-journée ; le champ de sortie porte `autocomplete="new-password"` ; en kiosque, `page.goto("/connexion")` → retour à la liste du kiosque ; une page d'erreur du kiosque (POST 30 avec CSRF altéré par interception) n'a aucun lien hors `/formateur/kiosque` ; parcours candidat : retour arrière depuis la confirmation → aucune page de signature avec canvas pour ce nom (409), puis « Retour à la liste » (lien de la page « déjà émargé » ; « Choisir un autre nom » n'existe que sur la page de signature, correction R4d) ; contre-épreuve `url_publique` telle que décrite ci-dessus, contexte Pixel 7 sans cookie, adresse IPv4 non loopback. Tout test qui ne s'exécute pas (adresse ou navigateur absent) est rapporté « non vérifié ».
- Largeur 360 × 640 : canvas entièrement visible, aucun défilement horizontal de la page de signature, cibles ≥ 44 px.
- Régression : `python3 -m pytest -rs` et `python3 -m pytest -m navigateur -rs` ; nombres de tests exécutés **et sautés** dans le rapport ; un saut de `site_reseau_local` (aucune adresse et équivalent impossible) est signalé comme **non vérifié**, jamais comme vert. Défauts selon `.claude/agents/sonnet-testeur.md` (sécurité → `docs/blocages.md`).
Mutations (copie hors dépôt) : `url_publique` absente des origines autorisées → contre-épreuve et parcours nominal changent de résultat ; `touch-action: none` retiré du CSS → le tracé tactile n'est plus enregistré (ou le signaler si Chromium émulé ne le distingue pas) ; `disabled` retiré du bouton → le test du bouton échoue.

### R4d — Revue de fin d'étape (opus-architecte)
- Relecture d'ensemble contre 12.1 ; liste des routes protégées (`ROUTES_ATTENDUES` = routes 1 à 33 et 36 à 39) ; diffs de H5 et H6.
- **Tests des menaces touchées** (`§7`, colonne « Test(s) associé(s) ») retrouvés ou signalés manquants : M1 (sortie kiosque, `test_kiosque`), M2/M3 (rotation entrée/sortie, `test_sessions`, `test_kiosque`), M4 (`test_public`, `test_kiosque`, `test_emargements`), M5 (`test_public`, `test_kiosque`, `test_demi_journees`), M7 (`test_fenetre`, `test_public`), M8 (`test_emargement`, `test_public`, `test_kiosque`, `test_db`), M9 (`test_public` « déjà émargé » sans signature), M10 (`test_public`, `test_kiosque`, garde `test_ecriture_emargements`), M11 (`test_signatures`), M12 (`test_public`, `test_kiosque` : `cid` d'une autre formation), M14 (`test_journal_acces`, `hygiene_sortie`, `hygiene_e2e`), M15 (413 sur `/e/`), M18 (`test_public`, e2e), M20/M21 (`test_main`, `test_kiosque`, e2e), M22 (garde `test_ecriture_emargements`, `test_fenetre`).
- Mutations rejouées par Opus sur une copie, depuis le dernier commit vérifié cité : au moins une par tâche E1 à E5 et C6, plus : `BEGIN IMMEDIATE` remplacé par `BEGIN` (DEFERRED) dans le service — le test des 20 fils doit le détecter ou la mutation est citée comme équivalente avec sa justification.
- `docs/retours.md` lu, leçons retenues ajoutées à CLAUDE.md (hors règles de sécurité et RGPD sans accord du formateur), entrées cochées ; rapport au formateur.

#### État T4 et R4d (opus-architecte, 2026-12-08, sur fc90b74 ; étape 4 = `b1ffede..fc90b74`) — **étape 4 validable par le formateur, sans correction bloquante**
Suite rejouée sur une copie hors dépôt (`git archive fc90b74`, import de `app` vérifié dans la copie) : **1054 passés, 0 sauté** (`-p no:warnings -rs`) ; `-m navigateur` : **31 passés, 0 sauté** (Chromium ; `site_reseau_local` sur l'adresse non loopback `192.0.2.2`, pas sur le repli `emargement.test`).
- **T4 acceptée.** Fichiers conformes à la liste (`tests/e2e/conftest.py`, deux fichiers e2e nouveaux, ajouts C7 dans `tests/routes/test_kiosque.py`, `docs/retours.md`). `site_reseau_local` : jamais `127.0.0.x` ; le parcours affirme `isSecureContext === false`, l'origine de la page et l'`Origin` réel du POST (mutation « site en 127.0.0.1 » tuée : le test ne peut pas être faussement vert sur un contexte sûr) ; un serveur injoignable donne un saut « NON VÉRIFIÉ », jamais un vert. `--host-resolver-rules` ne sert qu'au repli et n'introduit pas de contexte sûr (`.test`). `hygiene_e2e` reste active sur tous les tests T4 (via `site` / `site_reseau_local`), `uvicorn.access` neutralisé (mutation « réactivé » tuée par `hygiene_e2e` sur les vraies routes `/e/`), le nouveau mot de passe du formateur est ajouté aux interdits.
- **E2 acceptée** (relue ici) : « Ce champ est obligatoire. » avant la regex (date et heure), message de bornes unique `saisie.message_hors_bornes` (routes 13 et 16), lien « Retour au tableau de bord » seulement sous `/formateur` (puis « Retour à la liste » sous `/formateur/kiosque`, C7). Aucune donnée saisie dans les messages.
- **H6, H5 et H5b acceptées** (diffs README et gabarits relus) : renvois de sections vérifiés (6.4, 7, 9, 10 existent), aucune IP réelle (`192.168.1.20`), aucun secret ; H5 : `role="region"` seul. Imprécisions mineures → H7 ci-dessous.
- Routes : `ROUTES_ATTENDUES` = routes 1 à 33 et 36 à 39 (37 entrées), égalité exacte avec les routes observées par `outils.routes` (accès et CSRF) ; routes F fermées en états « mot de passe à changer » et kiosque (parcours réel) ; routes K dans les quatre états (`test_dependances`) ; CSRF : synchroniseur sur tous les POST F/M/K, jeton signé sur 3 et 38, `Origin` sur liste blanche (middleware).
- RGPD : seules données candidats ajoutées : signature (PNG ré-encodé sans métadonnées), `signe_le`, `mode` ; présence = existence de la ligne. Journal d'accès : méthode, chemin masqué, statut, durée ; ni IP, ni requête, ni jeton. Conforme à CLAUDE.md.
- **Tests des menaces touchées (§7), retrouvés** : M1 `test_kiosque` (`test_cinq_echecs_puis_429…`, `test_limitation_reservee_avant_le_calcul_argon2`) ; M2/M3 `test_sessions` (`basculer_en_kiosque…`, `quitter_kiosque…`), `test_kiosque` (rotation) ; M4 `test_public` (`test_champ_csrf_refuse…`, `test_origine_etrangere…`), `test_kiosque` (`test_csrf_des_post_du_kiosque`), `test_emargements` (`…sans_csrf_403…`), e2e contre-épreuve ; M5 `test_public`, `test_kiosque` (`test_echappement…`), `test_emargements` (`test_xss_alt…`) ; M7 `test_fenetre`, `test_emargement`, `test_public` (dont `test_ancien_jeton_apres_regeneration`) ; M8 `test_emargement` (20 fils), `test_public`, `test_kiosque`, `test_db::test_double_emargement_refuse` ; M9 `test_public` (409 sans canvas) ; M10 `test_public::test_parcours_complet_aucune_fuite`, `test_kiosque::test_aucune_page_du_kiosque…`, garde `test_ecriture_emargements` ; M11 `test_signatures` ; M12 `test_public`/`test_kiosque` (`cid` d'une autre formation) ; M14 `test_journal_acces`, `hygiene_sortie`, `hygiene_e2e` ; M15 `test_public::test_corps_de_600_kio_413`, `test_entetes` ; M18 `test_public`, `test_entetes`, e2e (`test_connexion_navigateur` c, `Observateur.verifier_propre`) ; M20/M21 `test_main`, `test_dependances`, `test_kiosque`, e2e `test_kiosque_navigateur` ; M22 garde `test_ecriture_emargements`, `test_fenetre`, `test_kiosque` (plage). **Aucun manquant pour l'étape 4.** Restent dus (non manquants) : PDF (M5, M22, étape 5), purge (M19, M21 « demi-journée purgée », étape 6).
- **Mutations R4d** (copie hors dépôt, une copie par mutation, départ fc90b74) : 16, **15 tuées par une assertion**, 1 survivante. Tuées : contrôle `Origin` retiré ; `BEGIN IMMEDIATE` → `BEGIN` (tué par `test_vingt_fils_un_seul_emargement` seul : la convention R4d est remplie) ; GET `/connexion` en kiosque sans redirection (e2e kiosque) ; refus de POST `/connexion` étendu à tout cookie de session (tué par les tests de non-blocage C7) ; lien de retour sur toute page d'erreur ; heure vide sans « obligatoire » ; masquage du journal d'accès retiré (`hygiene_sortie`) ; route 29 en `session_quelconque` ; CSRF signé public toujours valide ; `no-store` retiré de `/e/` ; `uvicorn.access` réactivé dans le site e2e (`hygiene_e2e`) ; site réseau local en `127.0.0.1` ; contrôle des journaux retiré de `hygiene_e2e` (garde pytester) ; `current-password` sur la sortie ; seuil d'encre à 1 (e2e : le tracé minuscule passe). **Survivante (non gardée, mineure)** : `_serveur` qui n'ajoute plus la clé et le mot de passe initial du site aux interdits de `hygiene_e2e` : aucun test ne vérifie ce branchement (la garde pytester ajoute ses secrets elle-même).

Classement des constats T4 :
- (a) Page 403 du middleware sans `viewport` ni consigne : **mineur, reporté à C8** (début de l'étape 5) ; → aucune faille, n'apparaît que sur une mauvaise `url_publique` ou une adresse formateur inexacte, cas diagnostiqué par le README ; à avancer si le formateur fait des essais réels avec des candidats avant l'étape 5.
- (b) Avertissement COOP en console sur `http` hors localhost : **information** ; → effet nul, disparaît en HTTPS ; une ligne README (H7).
- (c) « Choisir un autre nom » : **formulation corrigée** dans T4 (« Retour à la liste ») ; → le test vérifie le lien réel.
- (d) Tracé CDP pris pour un « fling » : **artefact d'émulation, pas un défaut** ; → méthode `tracer_au_doigt` retenue, leçon générale dans CLAUDE.md.

Constats R4d (mineurs, non bloquants) :
1. Quatre parcours de routes n'affirment pas que la liste est non vide (convention CLAUDE.md) : `tests/test_main.py::test_toute_route_sous_formateur_est_protegee`, `::test_aucune_route_asynchrone_dans_les_routes_applicatives`, `tests/securite/test_dependances.py::test_methodes_get_et_post_uniquement`, `tests/routes/test_auth.py::test_routes_d_authentification_ne_sont_pas_asynchrones`. Risque faible (`test_liste_des_routes…` compare à `ROUTES_ATTENDUES`), mais chacun passerait seul à vide.
2. Mutation survivante ci-dessus (branchement des secrets du site dans `hygiene_e2e`) ; de plus, l'identifiant `formateur-e2e` et les noms de candidats des tests T4 (`DUPONT`, `Marie`, `MARTIN`, `Paul`) ne sont pas dans les interdits e2e.
3. Commentaire faux dans `ROUTES_ATTENDUES` (`tests/test_main.py`) : « Étape 5 : côté formateur » pour les routes 25-26, livrées à l'étape 4.
4. README : (i) §7 « `--no-access-log` : aucun journal d'accès » contredit la sous-section « Journal d'accès dans le Terminal » (préciser : aucun journal d'accès **d'uvicorn** ; l'application écrit le sien, masqué) ; (ii) la ligne réelle d'un POST est `POST /e/***/candidats/<n> 403`, et un 403 peut venir de trois pages distinctes, à distinguer par le texte affiché : la page du **middleware** (`app/securite/entetes.py`, `Origin` refusé, donc adresse différente de `url_publique` : « Accès refusé. Si le problème persiste, prévenez le formateur. » depuis C8), la page **« fermé »** (`public/fermee.html`, fenêtre QR close ou champ CSRF signé expiré : « L'émargement par QR code est fermé pour cette demi-journée. Adressez-vous au formateur. ») et la page d'erreur **des routes** (`erreur.html`, « Accès refusé. » seul : champ CSRF signé falsifié, inaccessible à un candidat de bonne foi) *(formulation corrigée en R4e : la première rédaction ne citait qu'une page « Accès refusé. »)* ; (iii) « Marquer absent » : le candidat peut aussi signer en mode assisté, pas seulement par QR ; (iv) §9 affirme que la purge « est lancée au démarrage, puis chaque jour » : faux jusqu'à l'étape 6 (antérieur à l'étape 4) ; (v) mention RGPD : « l'adresse à contacter » → « à qui s'adresser (le formateur) » ; (vi) une ligne sur le message de console COOP en `http` hors localhost.

### C8 — Page d'erreur du middleware lisible sur téléphone (sonnet-developpeur, **clôture de l'étape 4**, Q24 ; voir 12.4) — **fichier de sécurité, relecture du diff par Opus**
Fichiers exclusifs : `app/securite/entetes.py` (`_page_erreur` seulement), `tests/securite/test_entetes.py`, `tests/e2e/test_emargement_navigateur.py` (contre-épreuve : une assertion).
- `_page_erreur(code)` reste statique (aucune donnée de la requête) ; ajoute dans `<head>` `<meta name="viewport" content="width=device-width, initial-scale=1">` et `<link rel="stylesheet" href="/static/css/style.css">` (CSP `style-src 'self'` inchangée) ; textes : 403 « Accès refusé. Si le problème persiste, prévenez le formateur. » ; 413 « Requête trop volumineuse. » inchangé. Titre `Erreur {code}` inchangé (tests existants).
- Tests : 403 (Origin étranger) et 413 : corps contient la balise `viewport` exacte et le texte ; ne contient ni l'`Origin` envoyé (`https://evil.example`), ni le chemin, ni `<script` ; contre-épreuve e2e : `expect(page.get_by_text("prévenez le formateur")).to_be_visible()`.
- Mutations (copie hors dépôt) : `viewport` retiré → test 403 échoue ; `Origin` reflété dans la page → test échoue.

### T5 — Corrections de tests R4d (sonnet-testeur, avec C8, fichiers disjoints ; **clôture de l'étape 4**, complétée en 12.4)
Fichiers exclusifs : `tests/test_main.py`, `tests/securite/test_dependances.py`, `tests/routes/test_auth.py`, `tests/e2e/conftest.py`, `tests/e2e/test_hygiene_e2e.py`.
1. `assert routes` (liste non vide) en tête des quatre parcours du constat R4d n° 1 ; commentaire « Étape 5 » corrigé (n° 3).
2. `_serveur` ajoute aussi `IDENTIFIANT` aux interdits ; `preparer_seance_ouverte` et la fixture `bureau` y ajoutent les noms et prénoms des candidats créés (vérifier d'abord qu'aucun journal légitime ne les contient).
3. `test_hygiene_e2e.py` : test qui démarre `site` et affirme que la clé, le mot de passe initial et l'identifiant figurent dans la liste de `hygiene_e2e`. Mutation : `interdits.extend(...)` retiré → ce test échoue.

### H7 — README, imprécisions R4d (haiku-assistant, **clôture de l'étape 4**, complétée en 12.4)
Fichier exclusif : `README.md`. Points (i) à (vi) du constat R4d n° 4, sans renvoi numérique nouveau ; pour (iv), « la purge automatique sera ajoutée à l'étape 6 ; d'ici là, aucune donnée n'est supprimée automatiquement ».

### 12.3 Questions pour le formateur

Aucune question ne bloque le **démarrage** d'une tâche de l'étape 4.
- **Q20 (plafond de durée d'une formation)** : reste ouverte, **non bloquante**, mais devient concrète : à partir de l'étape 4, la plage de signature assistée court jusqu'à `date_fin` (M22). Réponse souhaitée **avant R4d** ; décision provisoire D10 maintenue (aucun plafond).
- **Q21 (cohérence créneau / heure)** : reste ouverte, **non bloquante**, devient concrète : une heure mal saisie décale la fenêtre QR et le début de la plage assistée, et ne se corrige plus après le premier émargement (D8, sauf « Marquer absent » de tous). Atténuation existante : heures d'ouverture et de fermeture affichées sur la page QR et sur la page de la demi-journée. Décision provisoire D11 maintenue.
- **Q22 — Mention d'information des candidats** (E25), non bloquante : le texte par défaut convient-il ? Faut-il y nommer l'organisme ? (Le nom de l'organisme n'est saisi qu'à l'étape 5 ; d'ici là, « votre formateur ».) Si le formateur refuse toute mention, H5 la retire.
- **Q23 — « Marquer absent » sans limite de temps** (E20), non bloquante : le formateur peut-il retirer une signature après la fin de la formation, voire des années plus tard (feuille déjà transmise à un financeur), sans trace (CLAUDE.md : « sans historique ») ? Décision provisoire : oui, avec case de confirmation.
- Vérification Safari et Brave sur `http://localhost:8000` (cookie `Secure`) : toujours ouverte, non bloquante.

**État R4d (2026-12-08)** : Q20 à Q23 restent sans réponse ; aucune ne bloque la validation de l'étape 4 (décisions provisoires D10, D11, texte E25 par défaut, « Marquer absent » sans limite avec confirmation). Elles sont reposées au formateur avec la validation, ainsi que :
- **Q24 — Page « Accès refusé » (constat T4 a)** : correction C8 au début de l'étape 5 (défaut) ou avant vos premiers essais réels avec des candidats ?
- **Q25 — Propositions de règles de sécurité et RGPD pour CLAUDE.md** (non appliquées sans votre accord) : (P1, Sécurité) « Tout champ de mot de passe d'une page atteignable depuis un appareil confié à un candidat porte `autocomplete="new-password"`, et le formulaire de connexion n'est jamais servi à une session kiosque. » ; (P2, Sécurité) « Le journal d'accès est écrit par l'application : méthode, chemin masqué (jeton QR et segments longs), statut, durée ; jamais d'IP, de chaîne de requête ni d'en-tête ; le journal d'accès du serveur reste désactivé par l'application elle-même. » ; (P3, RGPD) « Une mention d'information (données, finalité, durée, droits, à qui s'adresser) est affichée aux candidats sur la liste publique et sur la liste du kiosque, au moment de la collecte. » Pour Q22, la mention actuelle ne cite pas le mode d'émargement (QR ou assisté) ni la date : à compléter si vous le souhaitez.

**Réponses du formateur (2026-12-14, validation de l'étape 4)** : Q20 aucun plafond ; Q21 OUI ; Q22 texte laissé au choix d'Opus ; Q23 « Marquer absent » sans limite de temps ; Q24 page « Accès refusé » corrigée avant les essais réels avec des candidats ; Q25 P1, P2, P3 acceptées ; Safari et Brave fonctionnent sur `http://localhost:8000`. Détail et conséquences : 10.4 ; tâches : 12.4. **Aucune question ouverte pour l'étape 4** (Q8 sauvegardes reste ouverte, avant la mise en ligne).

### 12.4 Clôture de l'étape 4 (avant l'étape 5, sans PDF)

Rédigé par opus-architecte (2026-12-14), après validation de l'étape 4 par le formateur. Départ : **5dd2777** (dernier commit vérifié, suite 1054 passés, 0 sauté). Périmètre : C8, T5, H7 (définies en R4d) et deux tâches nouvelles, E6 (Q21) et H8 (Q22). Rien de l'étape 5 (PDF, paramètres, organisme) n'est anticipé. → Le formateur fait ses premiers essais réels avec des candidats avant l'étape 5 (Q24) : page d'erreur, mention et contrôle de saisie doivent être en place avant.

#### Ordonnancement et fichiers exclusifs

| Ordre | Tâche | Agent | Fichiers exclusifs | Relecture Opus |
|---|---|---|---|---|
| 1 (parallèle) | C8 — page « Accès refusé » | sonnet-developpeur (instance 1) | `app/securite/entetes.py` (`_page_erreur` seulement), `tests/securite/test_entetes.py`, `tests/e2e/test_emargement_navigateur.py` | diff (fichier de sécurité) |
| 1 (parallèle) | E6 — cohérence créneau / heure (Q21) | sonnet-developpeur (instance 2) | `app/services/saisie.py`, `app/routes/formations.py`, `app/routes/demi_journees.py`, `tests/services/test_saisie.py`, `tests/routes/test_formations.py`, `tests/routes/test_demi_journees.py`, `tests/e2e/test_gestion_formations_navigateur.py` | dans R4e |
| 1 (parallèle) | T5 — tests R4d et garde P1 | sonnet-testeur | `tests/test_main.py`, `tests/securite/test_dependances.py`, `tests/routes/test_auth.py`, `tests/e2e/conftest.py`, `tests/e2e/test_hygiene_e2e.py`, `tests/securite/test_gabarits_formulaires.py` | dans R4e |
| 1 (parallèle) | H8 — mention d'information (Q22) | haiku-assistant | `app/templates/_mention_information.html` (nouveau), `app/templates/public/liste_noms.html`, `app/templates/kiosque/liste_noms.html`, `tests/test_gabarits_mention.py` (nouveau) | diff (gabarit du kiosque, RGPD) |
| 2 | H7 — README (R4d, Q21, Q22, C8) | haiku-assistant | `README.md` | diff |
| 3 | T6 — passe navigateur réel et régression | sonnet-testeur | `tests/e2e/test_cloture_etape4_navigateur.py` (nouveau), `docs/retours.md` (ajouts) | — |
| 4 | R4e — relecture de clôture | opus-architecte | `docs/conception.md`, `docs/retours.md`, `CLAUDE.md` (hors règles de sécurité et RGPD) | — |

- **Phase 1** : C8, E6, T5, H8 en parallèle, une branche ou un worktree par tâche ; les quatre listes sont disjointes (vérifié : aucun fichier commun ; T5 lit `ROUTES_ATTENDUES` sans que E6 le modifie, E6 n'ajoute aucune route). → Quatre agents, aucun fichier partagé. Deux instances de sonnet-developpeur sont admises parce que leurs fichiers sont disjoints.
- **Fusion** dans l'ordre C8, E6, T5, H8 ; après chaque fusion, `python3 -m pytest -rs` sur la branche fusionnée (la garde P1 de T5 et `test_formulaires_post_relatifs_avec_csrf` parcourent tous les gabarits, dont le nouveau `_mention_information.html`). → Une garde générique peut réagir à un fichier d'une autre tâche.
- **Phase 2** : H7 après la fusion de C8, E6 et H8 (le README cite leurs textes exacts).
- **Phase 3** : T6 après H7 ; tout défaut → `docs/blocages.md` (sécurité) ou `docs/retours.md`, corrigé par sonnet-developpeur sur les seuls fichiers de la tâche d'origine, puis T6 rejoue ses parcours.
- **Phase 4** : R4e, puis rapport au formateur ; l'étape 5 ne commence qu'après R4e.
- Chaque tâche finit par `.venv/bin/python -m pytest -rs` ; C8, E6 et H8 (formulaire, en-tête ou page de liste) lancent aussi `-m navigateur -rs`. Nombres exécutés **et sautés** dans chaque rapport. Mutations sur une copie hors dépôt (scratchpad), « ancien code » = **5dd2777**. Aucune dépendance nouvelle. Blocage : `docs/organisation.md` §3 ; un agent qui doit toucher un fichier hors de sa liste s'arrête et le signale avant.

#### C8 — complément (Q24)
Définition R4d ci-dessus inchangée, plus :
- Test de cohérence hors navigateur (CLAUDE.md, en-têtes) : sur la réponse 403 du middleware, la CSP servie contient `style-src 'self'` et le `href` de la feuille est un chemin relatif `/static/…` ; `GET /static/css/style.css` → 200, `text/css`. → La page ne doit pas citer une feuille que sa propre CSP bloquerait.
- Mutation supplémentaire : `href` absolu vers une autre origine (`http://exemple.invalid/style.css`) → le test de cohérence échoue.

#### E6 — Cohérence créneau / heure, routes 13 et 16 (sonnet-developpeur, Q21)
Fichiers exclusifs : voir le tableau. Aucune modification de modèle, de schéma ni de gabarit.
- **Règle** : fonction pure `saisie.creneau_et_heure(creneau, heure) -> None` appelée après `saisie.creneau` et `saisie.heure` (valeurs déjà validées), avec les constantes `HEURE_FIN_MATIN = "13:00"` (matin : `heure < "13:00"`) et `HEURE_DEBUT_APRES_MIDI = "12:00"` (après-midi : `heure >= "12:00"`). Comparaison de chaînes `HH:MM` déjà validées par `_HEURE` (zéros en tête garantis). → Une seule définition, testable sans route.
- **Messages exacts** (`ErreurSaisie("heure", …)`, statut **400**, page de formulaire réaffichée, affichage « Heure de début : … » par `message_d_erreur`) :
  - matin : « Le matin doit commencer avant 13:00. » → affiché « Heure de début : Le matin doit commencer avant 13:00. »
  - après-midi : « L'après-midi doit commencer à 12:00 ou plus tard. » → affiché « Heure de début : L'après-midi doit commencer à 12:00 ou plus tard. »
  Textes fixes, sans la valeur saisie. → Convention de `saisie.py`.
- **Ordre des contrôles** : format (date, créneau, heure) → cohérence → modèle (bornes, doublon, verrou). → Une saisie incohérente est une erreur de saisie (400), quel que soit l'état de la demi-journée ; aucune écriture n'a lieu avant.
- **Route 13 (ajout)** : contrôle toujours appliqué.
- **Route 16 (modification)** : contrôle appliqué **sauf si** le triplet soumis (date, créneau, heure) est identique à celui de la demi-journée lue (`seance`) ; dans ce cas, comportement actuel (D8 : 303 sans écriture). → Un formulaire renvoyé sans changement n'écrit rien : il n'y a rien à refuser.
- **Demi-journées existantes déjà incohérentes** : **aucune migration, aucune correction automatique, aucun blocage d'affichage**. Pages 10, 14, 18, liste publique et kiosque inchangées ; la fenêtre QR reste calculée sur l'heure enregistrée. Une demi-journée non verrouillée se corrige par le formulaire (toute modification doit alors être cohérente, y compris un changement de date seul). → Modifier une heure en base décalerait une fenêtre QR déjà affichée aux candidats ; seul le formateur sait quelle valeur est la bonne.
- **Demi-journée verrouillée par un émargement : reste telle quelle**, même incohérente (D8 inchangé : 409 sur tout changement ; envoi identique → 303 sans écriture). → Les signatures ont été recueillies dans la fenêtre calculée sur cette heure ; changer le créneau ou l'heure après coup rendrait la feuille incohérente avec les heures réelles de signature qu'elle imprime (6.2) et modifierait un document probant après signature. Seule voie : « Marquer absent » de tous, ce que l'application ne doit pas inciter à faire pour une étiquette.
- **Tests** (`hygiene_sortie` active par les `conftest` existants) :
  - `test_saisie` : acceptés matin 00:00, 09:00, 12:59 et après-midi 12:00, 14:00, 23:59 ; refusés matin 13:00 et 18:00, après-midi 11:59 et 00:00, avec `champ == "heure"` et message exact ; refus avec 13:07 et 11:58 → la valeur saisie n'apparaît pas dans le message.
  - Route 13 (`test_formations`) : ajout à `REFUS_DEMI_JOURNEE` de « matin à 13:00 » et « après-midi à 11:59 » (400, message exact, aucune écriture) ; bornes acceptées : matin 12:59 et après-midi 12:00 → 303, valeurs lues en base ; corriger `test_ajout_demi_journee_bornes_exactes_acceptees` (après-midi par défaut à 09:00 → donner `heure="14:00"`).
  - Route 16 (`test_demi_journees`) : refus 400 + message exact + `instantane` inchangé pour matin → 13:00 et après-midi → 11:59 ; demi-journée incohérente insérée par `demi_journees.creer` (le modèle ne contrôle pas) : non verrouillée → envoi identique 303 sans écriture, date seule changée 400, créneau corrigé 303 et écrit ; verrouillée → envoi identique 303 sans écriture, heure changée → refus sans écriture ; GET 14 et 18 de cette demi-journée → 200 avec ses heures d'ouverture.
  - Tests existants à réécrire sans affaiblir leur intention : `test_modification_refusee_si_emargements` (« créneau seul » doit rester cohérent, ex. séance au matin 12:30 → après-midi 12:30 ; le témoin doit produire une écriture réelle, vérifiée en base, pour chaque paramètre) ; `test_modification_doublon_409` (après-midi avec `heure="14:30"`).
  - Aides e2e existantes : `heure_de_seance` (matin si l'heure est avant 12:00, sinon après-midi) respecte déjà la règle ; aucune modification de `tests/e2e/conftest.py` (fichier de T5).
  - e2e (`test_gestion_formations_navigateur.py::test_demi_journee_modification_suppression`) : l'étape « doublon » passe l'heure à 14:30 pour garder le message de doublon ; nouvelle étape : après-midi à 09:00 → `role="alert"` exact « Heure de début : L'après-midi doit commencer à 12:00 ou plus tard. », puis la suite du parcours. → Le message est atteignable sans retirer `novalidate` (aucune contrainte native entre deux champs).
- **Mutations** (copie hors dépôt, départ 5dd2777 + E6) : `<` → `<=` à 13:00 ; `>=` → `>` à 12:00 ; créneaux inversés ; appel retiré de la route 13 seule ; appel retiré de la route 16 seule ; exception « triplet identique » retirée ; exception élargie à (créneau, heure) seuls ; contrôle déplacé après l'appel au modèle ; valeur saisie ajoutée au message. Chacune doit faire échouer au moins un test nommé dans le rapport.

#### T5 — complément (garde P1)
Points 1 à 3 de R4d inchangés, plus :
4. `tests/securite/test_gabarits_formulaires.py` : garde P1 par `html.parser` (pas d'expression régulière sur les attributs) : tout `<input type="password">` des gabarits porte `autocomplete="new-password"`, sauf les **champs** listés dans `EXCEPTIONS_P1`, dictionnaire nominatif **(gabarit relatif au dossier des gabarits, nom du champ) → route GET qui le sert** : `(connexion.html, mot_de_passe)` → `/connexion` (jamais servi à une session kiosque, C7) et `(formateur/mot_de_passe.html, mot_de_passe_actuel)` → `/formateur/mot-de-passe` (sous `formateur_ou_changement_mdp` : 303/403 en kiosque). Les autres champs de ces gabarits (`nouveau_mot_de_passe`, `confirmation`) restent contrôlés. Affirme d'abord qu'au moins deux champs de mot de passe hors exception sont trouvés et que chaque champ exempté existe. Témoins fautifs, un par branche : attribut absent ; valeur `current-password` ; `TYPE="PASSWORD"` en majuscules ; champ exempté dans un autre gabarit ; autre champ du gabarit exempté ; témoin sain qui passe. Deux gardes de branchement : chaque route de `EXCEPTIONS_P1` répond 303 `/formateur/kiosque` à une session kiosque, et chaque gabarit d'exception n'est cité que par `app/routes/auth.py`. → CLAUDE.md : chaque branche d'un détecteur a son témoin. *(Corrigé en R4e : la première rédaction exemptait le seul gabarit `connexion.html` et oubliait le champ `mot_de_passe_actuel` ; arbitrage du 2026-12-14 dans `docs/blocages.md`, tâche T5b.)*
- Mutations : `new-password` → `current-password` dans `kiosque/sortie.html` ou sur `nouveau_mot_de_passe` ; exception élargie au gabarit entier (nom de champ ignoré) ; `Etat.KIOSQUE` ajouté à `formateur_ou_changement_mdp` ; gabarit d'exception cité par `app/routes/kiosque.py` → la garde échoue.

#### H8 — Mention d'information des candidats (haiku-assistant, Q22) — relecture du diff par Opus
- `_mention_information.html` contient **un seul** `<p class="information">` avec exactement le texte ci-dessous, sans lien, sans expression `{{ }}`, sans balise autre que `<p>` ; les deux listes remplacent leur `<p class="information">…</p>` par `{% include "_mention_information.html" %}` à la même place (seule modification permise des balises Jinja). → Un seul texte à maintenir ; aucun lien hors du kiosque (M21).
- Texte (Q22) :
  > Vos données personnelles : votre formateur, responsable du traitement, enregistre votre nom, votre prénom, votre signature, la date et l'heure de signature, votre présence et le mode d'émargement (QR code ou signature assistée). Ces éléments servent uniquement à justifier votre présence à la formation, y compris, le cas échéant, auprès de son financeur. Ils sont conservés 5 ans après la fin de la formation, puis supprimés. Pour demander à y accéder, à les faire rectifier ou effacer, ou à en limiter l'usage, adressez-vous au formateur. Vous pouvez aussi adresser une réclamation à la CNIL (cnil.fr).
  → Article 13 : responsable, données, finalité, destinataire éventuel, durée, droits, réclamation ; CLAUDE.md : liste exacte des données collectées. Les sous-chaînes vérifiées par `test_public::test_mention_d_information_sur_la_liste` et `test_kiosque` (« conservés 5 ans après la fin de la formation », « adressez-vous au formateur ») sont conservées : ces tests prouvent la présence sur chaque page.
- `tests/test_gabarits_mention.py` : texte du fichier (espaces normalisés, balises retirées) **égal** au texte ci-dessus ; aucun `<a`, `{{`, `<script` dans le fichier ; chacune des deux listes contient l'`include`. Mutations : « et le mode d'émargement » retiré → échec ; `include` retiré de la liste du kiosque → échec (et `test_kiosque` échoue aussi).
- Base légale : non nommée dans la mention (choix du formateur au registre : obligation de justifier la formation ou intérêt légitime) ; « justifier votre présence » est la finalité. → À confirmer par le formateur dans son registre ; texte à réviser à l'étape 5 si l'organisme doit y figurer.

#### H7 — complément (haiku-assistant, après C8, E6, H8)
Points (i) à (vi) de R4d, plus : (vii) section « Données personnelles (RGPD) » et paragraphe de la mention : reproduire le texte H8 à reporter au registre, avec la base légale à choisir par le formateur ; (viii) section « Utilisation » : « Matin : début avant 13:00 ; après-midi : début à 12:00 ou plus tard » ; (ix) page « Accès refusé. Si le problème persiste, prévenez le formateur. » : cause probable (adresse du QR différente de `url_publique`), renvoi à la section de diagnostic existante.

#### T6 — Passe navigateur réel et régression (sonnet-testeur, après H7)
Fichier exclusif : `tests/e2e/test_cloture_etape4_navigateur.py` (nouveau), via les fixtures `site` / `site_reseau_local` (donc `hygiene_e2e` active) ; noms et prénoms de test ajoutés aux interdits.
- Page « Accès refusé » (contre-épreuve `url_publique` ≠ adresse ouverte, contexte Pixel 7 sans cookie, adresse non loopback) : texte « prévenez le formateur » visible, feuille de style chargée (`document.styleSheets.length >= 1` et une règle de `style.css` appliquée), aucun défilement horizontal à 360 × 640, aucune erreur console CSP.
- Mention : liste publique (Pixel 7) et liste du kiosque : texte exact H8 visible après défilement ; aucun lien dans le paragraphe.
- Q21 route 13 par le formulaire de la page formation : matin à 13:00 → message exact ; après-midi à 12:00 → ajouté.
- Régression : `python3 -m pytest -rs` et `python3 -m pytest -m navigateur -rs`, nombres exécutés et sautés ; un saut de `site_reseau_local` est « non vérifié ».
- Défauts rapportés selon CLAUDE.md (URL, ordre des actions, état de l'onglet, événements reçus), rejoués sur un parcours neuf avant tout correctif.

#### R4e — Relecture de clôture (opus-architecte)
- Diffs C8 (fichier de sécurité), H8 (gabarit du kiosque), H7 ; E6, T5, T6 relus contre 12.4.
- Menaces touchées (§7) retrouvées : M18 et M4 (C8 : contre-épreuve, `test_entetes`), M14 (T5 : interdits `hygiene_e2e`), M21 (H8 : aucun lien sur la liste du kiosque, `test_kiosque`), M5 (C8 : page statique sans donnée de la requête).
- Règles P1, P2, P3 vérifiées sur le code : P1 garde T5 et tests C7 ; P2 `test_journal_acces` et `hygiene_sortie` ; P3 tests de présence sur les deux listes et `test_gabarits_mention`.
- Mutations rejouées sur copie (départ 5dd2777 cité) : au moins une par tâche ; rapport au formateur, puis ouverture de l'étape 5.

#### État R4e (opus-architecte, 2026-12-14, sur 4c07501 ; diff relu : `git diff 5dd2777 4c07501`) — **étape 4 close, sans correction bloquante ; l'étape 5 peut commencer**
Dernier commit vérifié : **4c07501** (T6). Arbre de travail identique à 4c07501 au moment de la relecture (seuls `docs/conception.md` et `docs/retours.md` modifiés par R4e).
- **Suite complète** (lancée par Opus, `.venv/bin/python -m pytest -rs`) : **1131 passés, 0 sauté, 0 échec** (292 s), dont **39 tests navigateur** (`-m navigateur`, collectés et exécutés, aucun saut). Conforme au rapport de sonnet-testeur.
- **C8 et H8** (acceptés le 2026-12-14, f6ff418) : `git diff f6ff418 4c07501` sur `app/securite/entetes.py`, `tests/securite/test_entetes.py`, `tests/e2e/test_emargement_navigateur.py`, `_mention_information.html`, les deux `liste_noms.html` et `tests/test_gabarits_mention.py` : **vide**, inchangés depuis l'acceptation.
- **E6** (Q21) : **acceptée**. `saisie.creneau_et_heure` conforme (constantes, messages fixes sans la valeur, champ `heure`) ; route 13 : contrôle toujours appliqué après le format ; route 16 : contrôle sauf triplet identique à la demi-journée lue, avant le modèle ; aucune migration ni modification de gabarit ou de schéma. Remarque non bloquante : le triplet est comparé à `seance` lu hors transaction ; deux onglets du formateur pourraient réécrire un triplet incohérent déjà présent en base. Aucune donnée nouvelle, aucun enjeu de sécurité (la convention « vérifier puis écrire » vise les contrôles de sécurité) → accepté tel quel.
- **T5 et T5b** : **acceptées**. Quatre parcours de routes affirment une liste non vide ; commentaire « Étape 4 » corrigé ; `_serveur` ajoute l'identifiant et `NOMS_CANDIDATS_E2E` aux interdits, et `test_le_site_ajoute_ses_secrets_et_les_donnees_fictives_aux_interdits` garde ce branchement (mutation survivante de R4d désormais tuée). Variante acceptée : liste constante dans `_serveur` plutôt qu'un ajout par fixture (couvre tous les sites, plus simple). Garde P1 conforme à l'arbitrage T5b (exceptions par gabarit et par champ, témoins par branche, gardes de branchement kiosque et `auth.py`). Définition de T5 (12.4, point 4) corrigée en conséquence.
- **H7** : **acceptée** (points i à ix présents, textes C8, E6 et H8 cités à l'identique, purge annoncée pour l'étape 6). Imprécision mineure : le README nomme la page « fermé » « Émargement fermé » (titre de l'onglet) alors que la page affiche « L'émargement par QR code est fermé pour cette demi-journée. Adressez-vous au formateur. » → à corriger à la prochaine tâche README (H9, étape 5), non bloquant.
- **T6** : **acceptée** (7 tests navigateur, `site` et `site_reseau_local`, donc `hygiene_e2e` active ; aucun défaut applicatif).
- **Menaces touchées (§7), tests retrouvés** :
  - M4 : `tests/routes/test_public.py` (`test_champ_csrf_refuse_dans_tous_les_cas_fautifs`, `test_origine_etrangere_refusee_origine_publique_acceptee`) ; `tests/routes/test_kiosque.py::test_csrf_des_post_du_kiosque` ; `tests/routes/test_emargements.py::test_marquer_absent_sans_csrf_403_ligne_conservee` ; `tests/securite/test_entetes.py` (`test_origin_etranger_refuse_403`, `test_origine_supplementaire_acceptee`) ; contre-épreuve C8 `tests/e2e/test_emargement_navigateur.py` et `tests/e2e/test_cloture_etape4_navigateur.py::test_page_acces_refuse_sur_telephone_…`.
  - M5 : `tests/routes/test_public.py::test_nom_piege_echappe_sur_la_liste_et_la_page_de_signature`, `tests/routes/test_kiosque.py::test_echappement_des_noms_dans_la_liste_et_la_page_de_signature_du_kiosque`, `tests/routes/test_emargements.py::test_xss_alt_de_la_signature_echappe` ; page statique C8 : `tests/securite/test_entetes.py::test_page_erreur_viewport_feuille_et_aucune_donnee_de_la_requete` (ni `Origin`, ni chemin, ni requête, ni `<script`) ; mention : `tests/test_gabarits_mention.py::test_partiel_sans_lien_sans_expression_sans_script`. Volet PDF : dû à l'étape 5 (non manquant).
  - M14 : `tests/securite/test_journal_acces.py`, `hygiene_sortie` (`tests/test_hygiene_sortie.py`), `hygiene_e2e` (`tests/e2e/test_hygiene_e2e.py`, dont le nouveau test de branchement). Volet purge : dû à l'étape 6.
  - M18 : `tests/securite/test_entetes.py::test_referrer_policy_same_origin_strict` (dont la page 403 du middleware), `test_referrer_policy_coherente_avec_controle_origin`, `tests/securite/test_gabarits_referrer.py`, e2e `tests/e2e/test_connexion_navigateur.py` (`test_c_aucun_referer_ni_origin_vers_un_tiers_*`). C8 ajoute une feuille `/static/` (même origine) : `test_page_403_feuille_autorisee_par_sa_propre_csp`.
  - M21 : `tests/routes/test_kiosque.py` (`test_get_connexion_en_kiosque_redirige_sans_cookie`, `test_post_connexion_en_kiosque_403_sans_verification_ni_tentative`, `test_session_kiosque_n_atteint_aucune_page_formateur`, `test_mauvais_mot_de_passe_reste_en_kiosque_et_compte_un_echec`, `test_cinq_echecs_puis_429_meme_avec_le_bon_mot_de_passe`, `test_bon_mot_de_passe_nouvelle_session_normale`, `test_inactivite_du_kiosque_de_10_minutes`, `test_aucune_page_du_kiosque_n_expose_de_signature_de_prenom_ou_de_lien_hors_kiosque`) ; `tests/securite/test_gabarits_formulaires.py::test_exceptions_p1_jamais_servies_au_kiosque` ; mention sans lien : `tests/test_gabarits_mention.py`, `tests/e2e/test_cloture_etape4_navigateur.py::test_mention_visible_en_entier_sur_la_liste_du_kiosque`. Cas « demi-journée purgée » : dû à l'étape 6 (l'équivalent « demi-journée supprimée » est gardé par `test_demi_journee_supprimee_supprime_la_session_kiosque`).
  - **Aucun manquant.**
- **Règles P1 à P3, vérifiées dans le code** :
  - P1 : seuls `kiosque/sortie.html` (`new-password`), `connexion.html` et `formateur/mot_de_passe.html` portent un champ de mot de passe ; les deux derniers ne sont rendus que par `app/routes/auth.py` ; `GET /connexion` en kiosque → 303 (`formulaire_connexion`), `POST` → 403 avant toute vérification ; `/formateur/mot-de-passe` sous `formateur_ou_changement_mdp`. Respectée.
  - P2 : `app/securite/journal_acces.py` écrit méthode, chemin masqué (`/e/<jeton>` toujours, segments de 20 caractères et plus), statut, durée ; ni IP, ni chaîne de requête, ni en-tête ; `create_app()` (lancement réel) appelle `neutraliser_journal_uvicorn()` indépendamment de `--no-access-log`. Respectée.
  - P3 : `_mention_information.html` inclus une fois dans `public/liste_noms.html` et `kiosque/liste_noms.html` ; texte : données (liste exacte de CLAUDE.md), finalité, destinataire éventuel, durée, droits, à qui s'adresser, CNIL. Respectée.
- **Mutations** (copies hors dépôt `scratchpad/r4e/`, une copie par mutation, départ **4c07501** ; témoin non muté lancé d'abord : 478 passés sur les fichiers visés) : **18 mutations prévues, 18 tuées par un test qui vise la protection**, plus une mutation exploratoire (tuée indirectement) et l'essai « ancien code ».
  - E6 : `<` → `<=` à 13:00 (`test_saisie`, `test_formations`, `test_demi_journees`) ; `>=` → `>` à 12:00 (`test_acceptes[apres_midi-12:00]`, `…_bornes_de_coherence_…`) ; appel retiré de la route 13 (`test_ajout_demi_journee_refuse_sans_ecriture`, `…_incoherente_message_exact`) ; appel retiré de la route 16 (`test_modification_incoherente_400_sans_ecriture`, `test_incoherente_verrouillee_reste_telle_quelle`) ; exception élargie à (créneau, heure) (`test_incoherente_non_verrouillee_date_seule_refusee_creneau_corrige_ecrit`) ; exception retirée (`test_incoherente_non_verrouillee_envoi_identique_sans_ecriture`, `test_incoherente_verrouillee_reste_telle_quelle`) ; valeur saisie ajoutée au message (`test_la_valeur_saisie_n_apparait_pas_dans_le_message`) ; contrôle déplacé après l'écriture du modèle (`test_modification_incoherente_400_sans_ecriture`).
  - C8 (contrôle de non-régression) : `viewport` retiré (`test_page_erreur_viewport_…` et e2e `test_page_acces_refuse_…`) ; `href` vers une autre origine (`test_page_403_feuille_autorisee_par_sa_propre_csp`).
  - T5/T5b : branchement `_serveur` → interdits retiré (`test_le_site_ajoute_ses_secrets_…`) ; `nouveau_mot_de_passe` en `current-password` (`test_champs_de_mot_de_passe_en_new_password[formateur/mot_de_passe.html]`) ; `kiosque/sortie.html` en `current-password` (idem et `test_page_de_sortie_champ_new_password_…`) ; exception élargie au gabarit entier (`test_detecteur_p1_exceptions_par_gabarit_et_par_champ`) ; `Etat.KIOSQUE` dans `formateur_ou_changement_mdp` (`test_exceptions_p1_jamais_servies_au_kiosque`, `test_session_kiosque_n_atteint_aucune_page_formateur`, `test_etat_kiosque_jamais_traite_comme_normal`) ; `"formateur/mot_de_passe.html"` cité dans `app/routes/kiosque.py` (`test_gabarits_d_exception_rendus_par_auth_seulement`).
  - H8 : « et le mode d'émargement (…) » retiré (`test_gabarits_mention`, 3 tests, et e2e mention, 3 tests) ; `include` retiré du kiosque (`test_gabarits_mention`, `test_kiosque::test_liste_du_kiosque`).
  - Exploratoire : `{% include "connexion.html" %}` ajouté à `kiosque/liste_noms.html` → tuée **seulement indirectement** (`test_aucune_page_du_kiosque_n_expose_…`, par les liens de la page incluse) : la garde P1 ne voit pas l'inclusion d'un gabarit d'exception par un gabarit du kiosque (elle ne lit que les sources `.py`). Report mineur, tâche T7 ci-dessous.
  - **Ancien code** (`app/` de **5dd2777**, tests de 4c07501) : les tests E6 (`test_saisie`, routes 13 et 16), C8 (`test_entetes`), H8 (`test_gabarits_mention`) et T6 (6 tests navigateur sur 7) échouent ; les tests T5/T5b passent, attendu (ils gardent du code non modifié).
- **Constats de `docs/retours.md`** (tranchés) :
  1. Deux pages 403 (H7) : formulation corrigée en 12.4 (R4d, point ii : trois pages distinctes). **Pas de « prévenez le formateur » sur les 403 des routes** : sur `/e/`, la page d'erreur des routes n'apparaît que pour un champ CSRF signé falsifié (un champ expiré mène à la page « fermé », qui dit déjà « Adressez-vous au formateur ») ; dans le kiosque, le formateur est à côté de l'appareil ; et `MESSAGES_ERREUR[403]` sert aussi les pages du formateur, où la phrase n'a pas de sens. → Aucune tâche ; rien à faire avant les essais réels.
  2. Purge (H7) : 6.1 corrigé. **La purge est livrée à l'étape 6** (12.0, « Hors étape 4 »), avec le nettoyage technique et le bandeau de rappel. Aucune donnée réelle n'atteint 5 ans avant longtemps, et D4 refuse déjà une formation périmée ; la mention « puis supprimés » est un engagement que l'étape 6 tient. L'étape 6 doit être livrée avant la mise en ligne (périmètre v1).
  3. Passe T6 : aucun défaut ; leçon de méthode retenue (lancer d'abord le témoin non muté sur chaque copie, accepter 200 et 304 pour une ressource statique), appliquée ici ; proposée pour CLAUDE.md (convention des mutations), à intégrer à la prochaine mise à jour des règles.
- **Reports mineurs vers l'étape 5** (aucun ne bloque les essais réels) :
  - **T7** (sonnet-testeur, fichiers exclusifs `tests/e2e/conftest.py` et `tests/securite/test_gabarits_formulaires.py`) : (a) compléter `NOMS_CANDIDATS_E2E` avec `BERNARD`, `Luc` et `Dupont` (saisis par `test_gestion_formations_navigateur.py`, absents des interdits ; la comparaison respecte la casse) ; (b) étendre `fichiers_qui_citent` aux gabarits `app/templates/**/*.html` (`{% include %}`, `{% extends %}`, `{% import %}` d'un gabarit d'exception P1 hors de lui-même → relevé), avec un témoin fautif (inclusion dans `kiosque/liste_noms.html`) et un témoin sain. Mutation : la mutation exploratoire ci-dessus doit faire échouer la garde P1 elle-même.
  - **H9** (haiku-assistant, `README.md`, avec la première tâche README de l'étape 5) : citer le texte réel de la page « fermé » à la place de « Émargement fermé ».

---

## 13. Découpage de l'étape 5 (export PDF des feuilles, paramètres de l'en-tête)

Rédigé par opus-architecte (2026-12-15), après la clôture de l'étape 4 (R4e) et l'accord du formateur (« lance l'étape 5 »). Départ : **3dc5136** (dernier commit vérifié, 1131 passés, 0 sauté). Révision R5c : bibliothèque vérifiée dans un environnement jetable hors dépôt (scratchpad `r5c/`), prototype de feuille construit et mesuré. **Révision R5e (2026-12-15, sur 786dfaf, phase 1 en cours)** : réponses Q26 à Q30 (10.4) ; en-tête élargi (logo, cachet, numéro de déclaration d'activité, Q29) et identité du responsable sous la mention (Q30) : F25 à F41, M31, M32, tâches X5, X2b, X1b, X6, X7, H11, T9, R5d.

### 13.0 Périmètre

**Dans l'étape 5** (CLAUDE.md, périmètre v1, point 8) :
- Page « Paramètres des feuilles PDF » (routes 41-42) et `modeles/parametres.py` (table `parametres`, 2.5, déjà dans le schéma : aucune migration).
- Construction des feuilles (`services/pdf.py`) et routes d'export 34 (une demi-journée) et 35 (toute la formation).
- Liens d'export sur la page de la formation (route 10) et de la demi-journée (route 14) ; lien « Paramètres » dans la navigation formateur (`base.html`, jamais `base_sans_navigation.html`).
- Reports de R4e : T7 et H9 (13.2), en début d'étape.
- **En-tête élargi (Q29, accord du formateur du 2026-12-15, point 8 du périmètre)** : numéro de déclaration d'activité, logo et cachet, réglés sur la page des paramètres (routes 41 à 45, schéma n° 2, 2.5 bis), imprimés sur les feuilles (F25 à F38).
- **Identité du responsable sous la mention d'information (Q30)** : nom du formateur et organisme des paramètres, sur la liste publique et la liste du kiosque (F39 à F41).

**Hors étape 5** : purge, nettoyage technique et bandeau de rappel (étape 6) ; coordonnées de contact sous la mention (Q32, seulement si le formateur l'accepte) ; tout autre champ d'en-tête ; évaluation, import CSV, signature électronique qualifiée (hors v1).

Ce que la section 13 **précise ou remplace** dans 6.2 : bibliothèque confirmée et version épinglée (F1) ; police embarquée au lieu d'Helvetica (F2) ; orientation portrait au lieu de paysage (F3, Q26 tranchée) ; validation des champs de l'en-tête alignée sur D3 (F12) ; nom de fichier (F15). Le reste de 6.2 (colonnes, cases vides, légende, case de signature du formateur, échappement) est confirmé.

### 13.1 Décisions

| # | Décision | Justification |
|---|---|---|
| F1 | **ReportLab, épinglé `reportlab~=5.1.3`** (déjà dans `pyproject.toml` en `>=4.2` : la plage est resserrée), et non WeasyPrint. Vérifié en R5c : roue `reportlab-5.1.3-py3-none-any` (Python pur) ; ses deux dépendances ont des roues macOS pour Python 3.14 (`pillow-13.0.0-cp314-…-macosx_11_0_arm64`, `charset_normalizer-3.5.3-cp314-…-macosx_10_15_universal2`, vérifié par `pip download --platform … --python-version 3.14`) ; installation dans un venv neuf : `reportlab`, `pillow`, `charset-normalizer`, rien d'autre. | WeasyPrint exige Pango (bibliothèque système : `brew install pango` sur macOS, gestionnaire de paquets sur le serveur, impossible sans terminal), tire 15 paquets, et rend du HTML/CSS : chaque `<img>`, `url()` ou `@import` est une ressource chargée par son `url_fetcher` (surface SSRF à neutraliser). ReportLab ne charge rien qu'on ne lui passe explicitement. `~=` : correctifs acceptés, version mineure revérifiée par la suite de tests (le mode `invariant`, le balisage de `Paragraph` et la coupure des mots longs sont testés sur 5.1). |
| F2 | **Police DejaVu Sans 2.37 embarquée** : `app/polices/DejaVuSans.ttf` (fichier officiel de la version 2.37, `dejavu-fonts-ttf-2.37.tar.bz2`, empreinte SHA-256 `7da195a74c55bef988d0d48f9508bd5d849425c1770dba5d7bfc6ce9ed848954`, vérifiée en R5c) et sa licence `app/polices/LICENCE-DejaVu.txt` ; enregistrée une fois (`pdfmetrics.registerFont`) ; graisse unique (titres en corps plus grand) ; un test compare l'empreinte du fichier à la constante. Pas le fichier Debian (empreinte différente, recompilé). | Helvetica (police standard du PDF) n'a pas « Ł » : R5c a produit « nukasz » pour « Łukasz » (repli silencieux sur une police de symboles) ; Vera (fournie avec ReportLab) n'a ni « ą », « ę », « ř », ni « ș ». Un nom faux sur un document probant est inacceptable. DejaVu couvre le latin étendu, le grec et le cyrillique ; licence libre (Bitstream Vera + domaine public). Un caractère absent de la police (idéogrammes, émoji) s'imprime en case vide de la police (`.notdef`), sans erreur : cas accepté, le nom complet reste dans l'application. |
| F3 | **Mise en page** : A4 **portrait** (définitif, Q26 tranchée le 2026-12-15), marges 12 mm. Une feuille par demi-journée ; chaque feuille commence sur une nouvelle page ; l'export d'une formation enchaîne les feuilles dans l'ordre D7. Colonnes : **Nom** (45 mm), **Prénom** (40 mm), **Date et heure de signature** (30 mm), **Mode** (17 mm), **Signature** (54 mm, image 54 × 18 mm, rapport 3:1 du canvas) ; ligne d'en-tête du tableau répétée sur chaque page (`repeatRows=1`). Ordre de grandeur (lignes de 20 mm) : 11 lignes en première page et 13 ensuite en portrait, 6 à 8 en paysage. | Portrait : environ deux fois plus de lignes par page, impression courante ; la constante d'orientation est unique, le changement est trivial si le formateur préfère le paysage. |
| F4 | **Ordre des candidats** : `affichage.cle_de_tri` (D7), sur **tous** les candidats de la formation, présents et absents mêlés. | Un seul ordre dans toute l'application ; une feuille qui regrouperait les absents à la fin serait une liste de présence, pas une feuille d'émargement. |
| F5 | **Noms** : nom et prénom **complets**, tels que saisis (5.3 : « PDF : nom et prénom complets »), chacun dans sa colonne ; homonymes complets sur deux lignes, sans numéro. Définitif (Q27 tranchée le 2026-12-15). | La feuille sert de justificatif auprès d'un financeur : « NOM P. » ne permet pas d'identifier la personne. Le libellé court ne sert qu'à l'affichage public. |
| F6 | **Présent** : date complète et heure réelle de signature (`affichage.date_heure(signe_le)`, Europe/Paris, « 11/01/2027 à 09:07 »), mode « QR » ou « Assisté », image. **Absent** : les trois cellules **vides** (aucun tiret, aucun « absent », rien de barré). Ligne de synthèse sous le tableau : « Présents : n sur m ». | CLAUDE.md (absence = case vide ; mode et heure réelle sur la feuille) ; la synthèse est un dénombrement, aucune donnée nouvelle. |
| F7 | **En-tête de chaque feuille** : logo à gauche s'il existe (F36), organisme, numéro de déclaration d'activité (F28, F36) puis nom du formateur (lignes omises si vides, 2.5), « Feuille d'émargement », intitulé de la formation, « du JJ/MM/AAAA au JJ/MM/AAAA », demi-journée « lundi 11/01/2027 — Matin — début 09:00 ». **Pied de page de chaque page** : « {date de la demi-journée} {créneau} — page N / T — édité le JJ/MM/AAAA à HH:MM (heure de Paris) », N et T comptés sur tout le document (deux passes, `canvasmaker`). | Chaque page imprimée seule reste identifiable (demi-journée, rang) ; l'horodatage dit à quel moment l'état des émargements a été figé (une feuille exportée en cours de séance est incomplète, et le lecteur le voit). |
| F8 | **Légende** (texte de 6.2, inchangé) et **case de signature du formateur** (si `case_signature_formateur = 1`) en bas de **la dernière page de chaque feuille**, groupées (`KeepTogether`) : cadre vide de 70 × 25 mm intitulé « Signature du formateur : », nom du formateur imprimé sous le cadre s'il est renseigné ; cachet à droite du cadre si `cachet_sur_feuilles = 1` et s'il existe (F36, M32). | Décision Q18 du formateur (10.3, 2.5) : case vide signée à la main après impression, aucune signature du formateur stockée ; elle n'est pas reposée. Le groupement évite une case orpheline sur une page sans tableau. |
| F9 | **Textes variables dans le PDF** : uniquement par `pdf._paragraphe(texte, style)` = `Paragraph(escape(texte), style)` ; aucun autre appel à `Paragraph` dans `app/`. Une garde AST le vérifie. | Le mini-balisage de `Paragraph` interprète `<img src>` (R5c : un chemin local est ouvert et lu ; `rl_config.trustedSchemes = []` ne l'empêche pas, et c'est un réglage global, donc non fiable selon CLAUDE.md), `<a href>` et `<font>` ; une balise mal formée lève `ValueError`. Point unique, gardé. |
| F10 | **Signatures dans le PDF** : chaque PNG stocké est rouvert par Pillow avec contrôle, sur l'en-tête et avant `load()`, de `format == "PNG"`, taille exacte `signatures.LARGEUR × signatures.HAUTEUR` et mode `LA` ; puis composé sur fond blanc en niveaux de gris (`L`, sans transparence), réencodé en PNG neuf dans un `io.BytesIO` passé à `platypus.Image` à taille fixe. Dans le PDF : un objet image `/DeviceGray`, 600 × 200, `FlateDecode`, sans `/SMask` (vérifié en R5c), aucun bloc PNG d'origine. Un PNG hors format → cellule « Signature illisible » (texte fixe) et journal `warning` « Signature illisible à l'export » sans identifiant ; l'export continue. | Le `CHECK` SQL ne contrôle que la taille et les octets magiques : la base n'est pas une source de confiance pour Pillow. Le gris sans transparence s'imprime à l'identique partout. Un export bloqué par une seule signature priverait le formateur de toutes ses feuilles ; la mention dans la cellule est honnête. |
| F11 | **Métadonnées** : `title="Feuille d'émargement"` (fixe), `author`, `subject`, `creator`, `producer`, `keywords` vides ; `invariant=1` (paramètre du `SimpleDocTemplate`, pas `rl_config`) : dates et `/ID` fixes. Le commentaire d'en-tête « ReportLab Generated PDF document » subsiste (aucune donnée). | Aucune donnée personnelle ni information sur le poste dans les propriétés ; sortie déterministe (testable octet pour octet) ; l'horodatage qui fait foi est celui imprimé (F7). |
| F12 | **Paramètres de l'en-tête** (routes 41-42, `routes/parametres.py`, `formateur/parametres.html`, `modeles/parametres.py`) : champs `nom_formateur` (≤ 120), `organisme` (≤ 200), case `case_signature_formateur`. Validation par une nouvelle fonction `saisie.texte_facultatif(valeur, champ, maximum)` : même normalisation que D3 (NFC, `strip`, espaces réduits, refus de toute catégorie `C*`), chaîne vide **permise** ; case : `oui` → 1, absente → 0, toute autre valeur → 400. Erreur → formulaire réaffiché (400), valeurs échappées, rien écrit ; succès → `UPDATE parametres SET … WHERE id = 1` (une ligne modifiée, sinon erreur), 303 vers la page avec « Paramètres enregistrés. » (paramètre fixe `?enregistre=1`, aucune valeur dans l'URL). `Parametres` : `nom_formateur` en `field(repr=False)`. Journal : « Paramètres des feuilles enregistrés », sans valeur. | 6.2 refusait seulement U+0000–U+001F et U+007F : les caractères de format (U+202E) permettraient de maquiller l'en-tête d'un document probant ; une règle de saisie unique pour tous les textes. Le nom du formateur est une donnée personnelle (2.5, convention `repr`). |
| F13 | **Lecture pour l'export** : nouvelle fonction `modeles/emargements.pour_feuille(connexion, demi_journee_id) -> list[LigneFeuille]` (`candidat_id`, `signe_le`, `mode`, `signature_png` en `repr=False`), seconde et dernière lecture autorisée de `signature_png` (la garde `test_ecriture_emargements` est étendue à cette seule fonction, nommément). Toutes les lectures d'un export dans **une** transaction de lecture (`BEGIN` … `COMMIT`), construction du PDF **après** sa fermeture. | Instantané cohérent (une signature ajoutée ou retirée pendant l'export n'apparaît pas à moitié) ; aucun verrou tenu pendant le rendu (plusieurs secondes) : les candidats continuent de signer. |
| F14 | **Contrôles de l'export, dans l'ordre** : `formateur_requis` (F) → objet existant (sinon 404) → formation sans demi-journée (route 35) → 409, page formation « Aucune demi-journée : rien à exporter. » → lignes = candidats × demi-journées > `MAX_LIGNES_EXPORT = 5000` → 409, page formation ou demi-journée « Export trop volumineux : exportez les demi-journées une par une. » → sémaphore `BoundedSemaphore(1)`, attente 30 s (constante `ATTENTE_EXPORT_S`), sinon 503 → lecture → construction. Une demi-journée **future** s'exporte (feuille vierge, Q28 tranchée « oui » le 2026-12-15, définitif). Journal : « Export PDF (n feuilles) », sans nom ni identifiant. | Les contrôles bon marché avant les coûteux ; 5 000 lignes = 4,3 s mesurées. Un seul formateur : le sémaphore ne limite que le double clic et un abus de session volée. |
| F15 | **Nom du fichier** : route 34 `emargement-{AAAA-MM-JJ}-{matin|apres-midi}-dj{id}.pdf` ; route 35 `emargement-formation-{id}.pdf`. Construit uniquement d'entiers, de la date validée et du code de créneau ; ASCII, sans `filename*`. | Le nom du fichier se retrouve dans les téléchargements, la synchronisation et les journaux du poste : aucun intitulé, aucun nom de personne (l'intitulé peut contenir le nom d'un client ou d'une personne). |
| F16 | **Réponse** : `Content-Type: application/pdf`, `Content-Disposition: attachment; filename="…"`, `Cache-Control: no-store` et `X-Content-Type-Options: nosniff` posés par le middleware (préfixe `/formateur`, 4.6) et **non** redoublés dans la route. | `attachment` : le PDF n'est pas rendu dans un onglet resté ouvert sur un poste partagé. Une seule protection pour `no-store` (pas de recouvrement à garder par un espion, convention CLAUDE.md) ; le test vise la réponse effective des routes 34 et 35. |
| F17 | **Liens** : « Télécharger la feuille (PDF) » sur la page 14, « Télécharger toutes les feuilles (PDF) » sur la page 10 (affiché seulement s'il existe une demi-journée), simples liens GET (aucune modification) ; « Paramètres » dans la navigation de `base.html`. Aucun lien d'export ni de paramètres dans `base_sans_navigation.html` ni dans les pages publiques et kiosque. | Routes F seulement (M30) ; un lien GET ne modifie rien, pas de CSRF à ajouter. |
| F18 | **Structure de `services/pdf.py`** : module pur, sans accès base ni HTTP : `construire(entete: Entete, feuilles: list[Feuille], maintenant: datetime) -> bytes` ; dataclasses `Entete`, `Feuille`, `LigneCandidat` (nom, prénom et PNG en `repr=False`) définies dans le module ; la route assemble les données (modèles, `affichage`) et appelle `construire`. | Testable sans base ni serveur, en parallèle des routes (X2 ∥ X1) ; un seul point d'entrée à espionner (M28, M30). |
| F19 | **Tests du contenu du PDF** : extraction du texte et des métadonnées par **`pypdf~=6.21`**, ajouté à l'extra `test` (Python pur, aucune dépendance, vérifié en R5c : texte « Łukasz Wąsowski », « Ștefan Dvořák » et balises littérales extraits correctement, métadonnées lues). | Avec une police embarquée en sous-ensemble, le texte n'est pas lisible dans les octets ; un extracteur maison des tables `ToUnicode` serait fragile. Jamais requis à l'exécution de l'application. |
| F20 | **Données de test** : nom du formateur « Formateur-Entete-Test » et organisme « Organisme-Entete-Test » ajoutés à `INTERDITS_DANS_LES_JOURNAUX`. | Convention `hygiene_sortie` : chaque nouvelle donnée de test est interdite dans les journaux. |
| F21 | **Cas limites** : demi-journée sans candidat → feuille avec en-tête, tableau réduit à sa ligne de titres et « Aucun candidat » ; formation exportée en cours de séance → état à l'instant F7 ; candidat ajouté après une demi-journée → figure, absent, sur sa feuille (comme sur la page 14). | Même règle que la page 14 (tous les candidats de la formation) ; l'horodatage dit l'état. |
| F22 | **Accès** : routes 34, 35, 41, 42 en **F** (pas M ni K) ; 42 avec `verifier_csrf` après `formateur_requis`. | Section 3 ; un appareil en kiosque ne doit jamais remettre les feuilles (M30). |
| F23 | ~~Mention d'information inchangée~~ **Remplacée par F39 à F41** (Q30 tranchée « oui » le 2026-12-15) : le texte H8 est conservé à l'identique ; une ligne d'identité du responsable s'y ajoute. | Réponse du formateur. |
| F24 | ~~Aucune migration de schéma~~ **Remplacée par F38** (Q29) : la table `parametres` et sa ligne id 1 existent depuis S1 (2.5) et suffisent à X1 ; le numéro, la case du cachet et la table `images_entete` imposent la **migration n° 2** (2.5 bis), livrée par X5 après X1. | X1 reste conforme à sa définition (aucune migration) ; la migration est une tâche séparée, relue (R5b). |
| F25 | **Formats du logo et du cachet : PNG et JPEG** seulement (JPEG à plusieurs images, que Pillow nomme `MPO` : première image seule). Refusés : SVG, GIF, WebP, HEIC, TIFF, BMP, ICO, PDF et tout le reste. | PNG et JPEG sont les sorties de tout scanner, appareil et logiciel de dessin, et les deux décodeurs les plus éprouvés de Pillow. SVG est du XML actif (scripts, ressources externes) ; les autres formats ouvrent des décodeurs rares sans besoin réel ; HEIC exigerait un greffon. Le MPO est le JPEG courant des téléphones : le refuser bloquerait une photo du cachet. |
| F26 | **Contrôles, dans l'ordre** (`services/images_entete.valider(octets) -> ImageValidee`, module pur, sans base ni HTTP) : (1) 1 à `TAILLE_MAX_IMAGE = 409 600` octets (400 Kio ; la route lit au plus 400 Kio + 1 octet) ; (2) `Image.open(BytesIO(octets), formats=["PNG", "JPEG"])` : `DecompressionBombError` ou `DecompressionBombWarning` (Pillow contrôle déjà la taille à l'ouverture, selon le réglage global de `signatures.py`) → code `dimensions`, toute autre exception → code `format` ; (3) `image.format` ∈ {`PNG`, `JPEG`, `MPO`} ; (4) **sur l'en-tête, avant `load()`** : chaque côté entre `COTE_MIN = 16` et `COTE_MAX = 4000` px, `largeur × hauteur ≤ PIXELS_MAX = 1 000 000` ; (5) `n_frames == 1` (PNG animé refusé), MPO : `seek(0)` ; (6) mode ∈ {`1`, `L`, `LA`, `P`, `RGB`, `RGBA`} et `CMYK` pour le JPEG seul (PNG 16 bits, `I`, `F` refusés) ; (7) `load()` dans un `try`, toute exception → refus. Quatre messages fixes, sans valeur : « Format non accepté : envoyez une image PNG ou JPEG. », « L'image dépasse 400 Kio. », « L'image est trop grande : 1 million de pixels au plus (par exemple 1000 × 1000), 16 à 4000 pixels de côté. », « L'image n'a pas pu être lue. ». Exception `ErreurImage(code)` (`format`, `taille`, `dimensions`, `illisible`). Aucun réglage global de Pillow n'est modifié par ce module. | Rien n'est décompressé avant que les dimensions soient connues et bornées (bombe de décompression) ; 1 million de pixels = au plus 4 Mio décodés en RGBA, et suffit largement (le logo s'imprime sur 45 mm : 530 px à 300 dpi). Les réglages globaux de Pillow (posés par `signatures.py`) ne sont pas fiables (CLAUDE.md) : la protection effective est le contrôle explicite (4). |
| F27 | **Ré-encodage** : orientation EXIF appliquée (`ImageOps.exif_transpose`, JPEG), conversion en `RGBA`, collage sur une **image neuve** `Image.new("RGB", taille, "white")` (transparence → fond blanc), réduction pour tenir dans `COTE_STOCKE_MAX = 600` × 600 (`thumbnail`, `LANCZOS`, jamais agrandie), enregistrement en PNG dans un `io.BytesIO` **sans** `pnginfo`, `exif`, `icc_profile` ni `dpi` ; le résultat est relu (PNG, `RGB`, ≤ 600 × 600, ≤ `TAILLE_MAX_STOCKEE = 1 200 000` octets), sinon `RuntimeError` (défaut de programme, pas un refus). Sortie déterministe (mêmes octets pour la même entrée). | Pillow recopie `info` (EXIF, profil ICC, dpi) par `convert` et `copy`, et l'enregistrement PNG reprend le profil ICC de `info` : seule une image neuve garantit un PNG sans métadonnée (GPS, appareil, logiciel). Fond blanc : feuille imprimée sur blanc, aucun `/SMask` dans le PDF. 600 px suffisent à l'impression (F36) et bornent la base et le PDF (1,1 Mo au pire par image). Les octets ajoutés après `IEND` ou en fin de JPEG (polyglotte) disparaissent. |
| F28 | **Numéro de déclaration d'activité** (`parametres.numero_declaration`) : champ texte facultatif ; `saisie.numero_declaration(valeur)` : normalisation D3 (NFC, `strip`, refus `C*`), retrait des espaces U+0020, U+00A0 et U+202F, puis exactement **11 chiffres ASCII** (`[0-9]{11}`, jamais `str.isdigit`, qui accepte d'autres chiffres Unicode) ; vide permis ; sinon 400 « Le numéro de déclaration d'activité doit comporter 11 chiffres. », rien écrit. Stocké sur 11 chiffres ; affiché groupé « 11 75 12345 75 » (2-2-5-2, `affichage.numero_declaration`) sur la feuille et dans le champ du formulaire. `CHECK` SQL identique (2.5 bis). | Le numéro attribué par l'administration (DREETS) a un format fixe de 11 chiffres, imprimé sur le récépissé : un contrôle exact évite une faute sur un document transmis au financeur. Vérification demandée au formateur (13.6) : si son numéro ne suit pas ce format, le contrôle devient un texte borné à 20 caractères. |
| F29 | **Case « Imprimer le cachet sur les feuilles »** (`parametres.cachet_sur_feuilles`, défaut 0) dans le formulaire de la route 42 : mêmes règles que `case_signature_formateur` (`oui` → 1, absente → 0, autre valeur → 400). Sans cachet enregistré, la case n'imprime rien (la page le dit). Provisoire, Q31. | Le cachet authentifie la feuille (M32) : un acte explicite du formateur, révocable sans supprimer l'image. |
| F30 | **Route 43, envoi** : `def`, `dependencies=[formateur_requis, verifier_csrf]` (le champ `csrf` est lu dans le corps `multipart` par la même dépendance), `nature` hors {`logo`, `cachet`} → 404 avant toute lecture ; `fichier: UploadFile | None = File(None)` ; lecture `fichier.file.read(TAILLE_MAX_IMAGE + 1)` ; **jamais** `fichier.filename`, `fichier.content_type` ni `fichier.headers` (garde AST). Absent ou vide → 400 « Choisissez un fichier. » ; refus F26 → page 41 réaffichée en 400 avec le message, valeurs courantes, rien écrit ; succès → `images_entete.enregistrer` (`INSERT … ON CONFLICT (nature) DO UPDATE`, dans `db.transaction`), 303 vers `/formateur/parametres?enregistre=1`. Journal : « Image d'en-tête enregistrée (logo) » ou « Image d'en-tête refusée (logo, dimensions) », nature et code seuls. | Le type et le nom déclarés viennent du client : le format est jugé sur les octets seuls (F26) ; le nom d'origine peut contenir un nom de personne ou de client. Un remplacement est une seule écriture atomique. |
| F31 | **Limite d'envoi et middleware** : `TAILLE_MAX_IMAGE` (400 Kio) **strictement sous** `TAILLE_MAX_REQUETE` (512 Kio, `entetes.py`, **inchangé**), avec 112 Kio de marge pour les séparateurs `multipart` et le champ `csrf`. Entre 400 Kio et la limite du middleware : message clair de la route (400) ; au-delà : 413 du middleware (page C8, « Requête trop volumineuse. »). Un test vérifie `TAILLE_MAX_IMAGE + 16 Kio ≤ TAILLE_MAX_REQUETE ≤ starlette.formparsers.MultiPartParser.spool_max_size` : le fichier reçu reste en mémoire, jamais dans un fichier temporaire sur le disque. Comportement du navigateur sur un 413 émis avant la lecture du corps : vérifié en T8 (une coupure de connexion au lieu de la page est rapportée, pas contournée). | Une seule limite de requête pour toute l'application (M15) ; l'élever pour les images l'élèverait pour toutes les routes publiques. 400 Kio suffisent à un logo ou à un cachet scanné à 600 px. Aucune donnée du formateur ne doit traîner dans `/tmp`. |
| F32 | **Formulaires** de la page 41 : un formulaire `multipart/form-data` par image (logo, cachet), `method="post"`, action relative, `novalidate`, champ caché `csrf` puis `<input type="file" name="fichier" accept="image/png,image/jpeg">` et un bouton (« Envoyer le logo », « Envoyer le cachet ») ; un formulaire de suppression par image présente (route 44, `application/x-www-form-urlencoded`, `csrf`). Le formulaire de la route 42 reste séparé et non `multipart`. La page indique les limites (« PNG ou JPEG, 400 Kio et 1 million de pixels au plus »). | Un envoi raté ne perd pas les champs texte saisis ; la garde `test_formulaires_post_relatifs_avec_csrf` couvre les trois nouveaux formulaires sans exception. `accept` est un confort : le serveur reste juge. |
| F33 | **Stockage** : table `images_entete` (2.5 bis) ; `modeles/images_entete.py` : `enregistrer(connexion, nature, image)`, `supprimer(connexion, nature) -> bool`, `presentes(connexion) -> dict[str, tuple[int, int]]` (dimensions seules, jamais la colonne `png`), `lire_png(connexion, nature) -> bytes | None`, **seul lecteur** de la colonne `png` ; `ImageValidee` avec `png` en `field(repr=False)`. `lire_png` appelée seulement par `routes/parametres.py` (route 45) et `routes/exports.py` (garde AST, liste nominative). | Même principe que `signature_png` (M10) : un chemin de lecture unique, gardé. `repr` : convention CLAUDE.md (un logo peut représenter une personne). |
| F34 | **Aperçu, route 45** : GET, F, `nature` contrôlée (sinon 404), image absente → 404 ; `Response(png, media_type="image/png")` (type **fixe** : seul du PNG ré-encodé est stocké), `Content-Disposition: inline; filename="logo.png"` ou `"cachet.png"` (nom fixe) ; `X-Content-Type-Options: nosniff` et `Cache-Control: no-store` posés par le middleware (préfixe `/formateur`), non redoublés (F16). Page 41 : `<img src="/formateur/parametres/images/logo.png" alt="Logo enregistré" width="…" height="…">` seulement si l'image existe (dimensions de `presentes`, réduites pour l'affichage). | Les octets servis sont ceux du ré-encodage : un polyglotte HTML ne peut pas en sortir ; `nosniff` et le type fixe empêchent toute interprétation autre qu'une image ; jamais de nom d'origine. CSP `img-src 'self'` déjà en place. |
| F35 | **Suppression, route 44** : POST, F, CSRF ; `DELETE FROM images_entete WHERE nature = ?` (`secure_delete` actif : octets effacés du fichier) ; image absente → même réponse (idempotent) ; 303 vers `?enregistre=1` ; journal « Image d'en-tête supprimée (cachet) ». Aucune confirmation (renvoi possible à tout moment) ; `cachet_sur_feuilles` inchangée. | Droit d'effacement du formateur sur ses propres données ; une suppression ne perd aucune donnée de candidat. |
| F36 | **Place sur la feuille** : **logo** en tête de la première page de chaque feuille, à gauche, dans un cadre de 45 × 20 mm au plus (proportions conservées), les lignes F7 à sa droite ; sans logo, F7 inchangé. **Numéro** : ligne « N° de déclaration d'activité : 11 75 12345 75 » sous l'organisme, omise si vide. **Cachet** : dans le groupe F8 (`KeepTogether`, dernière page de chaque feuille), à droite de la case de signature du formateur, cadre de 35 × 35 mm au plus, proportions conservées ; seulement si `cachet_sur_feuilles = 1` **et** si un cachet existe ; si `case_signature_formateur = 0`, le cachet seul, à la même place. `pdf.Entete` gagne `numero_declaration: str = ""` (reçu déjà mis en forme par la route, `affichage.numero_declaration`), `logo_png` et `cachet_png` (`bytes | None = None`, `repr=False`) et `imprimer_cachet: bool = False` (valeurs par défaut : X3 n'est pas touché). Chaque image est **relue avec contrôle** avant `load()` (PNG, `RGB`, ≤ 600 × 600 sur l'en-tête), sinon omise, journal `warning` « Image d'en-tête illisible à l'export » sans identifiant, export poursuivi ; passée par `io.BytesIO` (garde F9/M27 inchangée). Une même image réutilisée sur plusieurs feuilles n'est incorporée qu'une fois (vérifié par un test). | Emplacements demandés (logo en tête, cachet près de la signature) ; la base n'est pas une source de confiance pour Pillow (comme F10) ; le cachet ne remplace pas la case de signature manuscrite (F8, 2.5). |
| F37 | **Données de test** ajoutées à `INTERDITS_DANS_LES_JOURNAUX` : numéro `11759999975` (et sa forme groupée), nom de fichier `photo-cachet-secret-gps.jpg`, modèle d'appareil `Appareil-Secret-Test` et coordonnées GPS du JPEG de test ; le nom de fichier et le modèle d'appareil sont aussi absents de **toute** réponse (pages, aperçu, PDF). | Convention `hygiene_sortie` ; preuve que ni le nom d'origine ni l'EXIF ne ressortent. |
| F38 | **Migration n° 2** (`app/db.py`) : `VERSION_SCHEMA = 2` ; `MIGRATIONS = {2: "<script 2.5 bis>"}` ; version 0 → `schema.sql` (schéma n° 2 complet) ; version 1 → script `1 → 2` et `PRAGMA user_version = 2` **dans la même transaction** `BEGIN IMMEDIATE` (échec → `ROLLBACK`, base restée en version 1) ; version > 2 → refus (inchangé). README : copier le fichier de la base avant la mise à jour (et supprimer cette copie au terme de la conservation). | Une base de 5 ans traverse les versions : les deux chemins doivent aboutir au même schéma, vérifié par un test ; une migration à moitié appliquée serait irréparable sans terminal. |
| F39 | **Identité du responsable (Q30)** : ligne ajoutée **sous** le texte H8, inchangé, dans `_mention_information.html` : `{% if responsable %}<p class="information">Responsable du traitement : {{ responsable }}</p>{% endif %}` ; `affichage.responsable(nom_formateur, organisme) -> str | None` : les deux renseignés → « {nom_formateur}, {organisme} » ; un seul → lui seul ; aucun → `None` (ligne absente). Texte brut échappé, **aucun lien**, aucun `mailto:` ni `tel:` ; `base_sans_navigation.html` porte `<meta name="format-detection" content="telephone=no, email=no, address=no">` (Safari sur iPhone ne fait pas d'un numéro ou d'une adresse un lien qui quitterait le kiosque). | Article 13 du RGPD (identité du responsable) ; un seul gabarit pour les deux listes (H8) ; M21 : aucun lien hors du kiosque, même créé par le navigateur. |
| F40 | **Où** : liste publique (route 36, fenêtre ouverte) et liste du kiosque (route 28) seulement, comme la mention (P3) ; valeur passée explicitement dans le contexte (`responsable`), lue par `parametres.lire_identite(connexion) -> tuple[str, str]` (deux colonnes, aucune image) ; ni sur la page « fermé », ni sur les pages de signature et de confirmation, ni par une variable globale de Jinja2. | P3 vise ces deux listes ; une variable globale l'afficherait partout, page « fermé » comprise, sans test. |
| F41 | **Toujours affichée quand un champ est renseigné, sans case à cocher** ; champs vides → ligne absente, mention H8 seule (« votre formateur », état d'avant l'étape 5). La page 41 l'annonce : « Le nom du formateur et l'organisme s'affichent aussi aux candidats, sous la mention d'information des listes d'émargement. » | Le formateur a demandé l'affichage (Q30) ; une case « ne pas afficher » permettrait de retirer une information exigée par l'article 13. Les mêmes champs servent à la feuille : le formateur règle les deux à la fois, et le sait par le texte de la page. Une case est l'affaire d'une ligne si le formateur la demande plus tard. |

### 13.2 Reports de R4e (en début d'étape)

- **T7** (sonnet-testeur) — fichiers exclusifs `tests/e2e/conftest.py`, `tests/securite/test_gabarits_formulaires.py` :
  (a) `NOMS_CANDIDATS_E2E` complété avec `BERNARD`, `Luc` et `Dupont` (saisis par `test_gestion_formations_navigateur.py`, absents des interdits ; la comparaison respecte la casse) ; vérifier à la lecture des fichiers e2e qu'aucun autre nom saisi ne manque, et le citer dans le rapport.
  (b) Garde P1 étendue : `fichiers_qui_citent` parcourt aussi `app/templates/**/*.html` et relève toute directive `{% include %}`, `{% extends %}`, `{% import %}` ou `{% from … import %}` qui cite un gabarit d'exception P1 (`connexion.html`, `formateur/mot_de_passe.html`) hors de lui-même ; lecture des directives par une expression sur les seules balises `{% … %}` (les guillemets simples et doubles, espaces et tirets de contrôle `{%-` compris). Témoins fautifs, un par branche : `include` dans `kiosque/liste_noms.html`, `extends` dans un gabarit de test, `import`, `from … import`, guillemets simples ; témoin sain : `include "_mention_information.html"`. Critère : la mutation exploratoire de R4e (`{% include "connexion.html" %}` ajouté à `kiosque/liste_noms.html`) fait échouer **la garde P1 elle-même** (nom du test dans le rapport).
  Mutations : chaque branche de la garde retirée seule fait échouer son témoin (convention CLAUDE.md) ; mutation exploratoire de R4e tuée par la garde P1.
- **H9** (haiku-assistant) — fichier exclusif `README.md` : la page « fermé » est citée par son texte réel, « L'émargement par QR code est fermé pour cette demi-journée. Adressez-vous au formateur. » (et non « Émargement fermé », titre de l'onglet). Rien d'autre dans le README à ce stade.

### 13.3 Ordonnancement

| Phase | Tâche | Agent | Dépend de | Fichiers exclusifs | Relecture Opus |
|---|---|---|---|---|---|
| 1 | T7 — reports R4e (interdits e2e, garde P1 sur les gabarits) | sonnet-testeur | — | `tests/e2e/conftest.py`, `tests/securite/test_gabarits_formulaires.py` | dans R5a |
| 1 | H9 — README, page « fermé » | haiku-assistant | — | `README.md` | diff (R5) |
| 1 | X1 — paramètres de l'en-tête (routes 41-42) | sonnet-developpeur (instance 1) | — | voir X1 | **R5a** |
| 1 | X2 — construction des feuilles (`services/pdf.py`), police, dépendances | sonnet-developpeur (instance 2) | — | voir X2 | **R5a** |
| 2 | R5a — relecture X1, X2, T7 | opus-architecte | phase 1 fusionnée | — | — |
| 3 | X3 — routes d'export 34-35, lecture des signatures, liens | sonnet-developpeur (instance 1) | R5a acceptée | voir X3 | **R5b** |
| 3 | X5 — schéma n° 2, migration, modèle et service des images d'en-tête (Q29) | sonnet-developpeur (instance 2) | R5a acceptée | voir X5 | **R5b** |
| 3 | X2b — logo, cachet et numéro sur les feuilles (`pdf.py`, Q29) | sonnet-developpeur (instance 3) | R5a acceptée | voir X2b | **R5b** |
| 4 | R5b — relecture X3, X5, X2b | opus-architecte | phase 3 fusionnée | — | — |
| 5 | X1b — champs, routes 43-45, page des paramètres (Q29) | sonnet-developpeur | R5b acceptée | voir X1b | **R5d** |
| 6 | X6 — câblage de l'export (logo, cachet, numéro) | sonnet-developpeur (instance 1) | X1b fusionnée | voir X6 | **R5d** |
| 6 | X7 — identité du responsable passée aux listes 36 et 28 (Q30) | sonnet-developpeur (instance 2) | X1b fusionnée | voir X7 | **R5d** |
| 6 | H11 — gabarit de la mention : ligne d'identité (Q30) | haiku-assistant | X7 fusionnée (en parallèle de X6) | `app/templates/_mention_information.html`, `tests/test_gabarits_mention.py` | **diff (R5d)** |
| 7 | T9 — tests de sécurité indépendants : images hostiles, identité, mutations | sonnet-testeur | X6, X7, H11 fusionnées | `tests/securite/test_images_entete_hostiles.py`, `tests/securite/test_identite_mention.py` (nouveaux) | dans R5d |
| 8 | R5d — relecture X1b, X6, X7, H11, T9 | opus-architecte | T9 | — | — |
| 9 | H10 — textes de la page des paramètres et des liens, README | haiku-assistant | R5d acceptée | `app/templates/formateur/parametres.html` (texte seul), `README.md` | diff (R5) |
| 10 | T8 — passe navigateur réel, téléchargement, envoi d'images, identité, régression | sonnet-testeur | H10 | `tests/e2e/test_export_pdf_navigateur.py`, `tests/e2e/test_parametres_images_navigateur.py` (nouveaux), `tests/e2e/conftest.py` (compléments), `docs/retours.md` (ajouts) | — |
| 11 | R5 — revue de fin d'étape | opus-architecte | T8 | `docs/conception.md`, `docs/retours.md`, `CLAUDE.md` (hors règles de sécurité et RGPD) | — |

- **Phase 1** (en cours) : quatre tâches en parallèle, une branche ou un worktree par tâche ; listes disjointes (vérifié : X1 seul touche `tests/conftest.py`, `tests/test_main.py`, `app/routes/__init__.py`, `app/services/saisie.py` ; X2 seul `pyproject.toml` et `app/services/pdf.py` ; T7 seul `tests/e2e/conftest.py`). Deux instances de sonnet-developpeur admises (fichiers disjoints, comme en 12.4). → Le service PDF ne dépend pas des routes (F18). **Aucune tâche Q29/Q30 ne démarre avant R5a** : elles reprennent les fichiers de X1 et X2. → Règle « deux agents jamais sur le même fichier » ; X1 et X2 restent conformes à leur définition d'origine.
- **Fusion** dans l'ordre T7, X2, X1, H9 ; `.venv/bin/python -m pytest -rs` après chaque fusion (la garde P1 étendue et `test_formulaires_post_relatifs_avec_csrf` parcourent le nouveau `parametres.html` de X1 ; X2 ajoute `pypdf` : `.venv/bin/python -m pip install -e '.[test]'` après sa fusion).
- **Phase 3** : trois instances en parallèle, listes vérifiées disjointes : X3 seul `app/routes/__init__.py`, `tests/test_main.py`, `app/modeles/emargements.py`, `tests/securite/test_ecriture_emargements.py` ; X5 seul `app/db.py`, `app/schema.sql`, `tests/test_db.py`, `tests/conftest.py` (interdits F37) ; X2b seul `app/services/pdf.py` et ses tests. X3 **lit** `pdf.Entete` sans la modifier : les champs ajoutés par X2b ont des valeurs par défaut (F36), donc X3 passe avant comme après X2b. → Si une seule instance est disponible : X3, X5, X2b dans cet ordre. Fusion dans l'ordre X5, X2b, X3, suite complète après chacune (X5 change la version du schéma : toute la suite tourne sur une base n° 2).
- **Phase 5** : X1b seule (fichiers de X1, `tests/test_main.py` et `tests/conftest.py` partagés avec X3 et X5, terminées).
- **Phase 6** : X6 ∥ X7 (disjoints : `app/routes/exports.py` et ses tests ; `app/routes/public.py`, `app/routes/kiosque.py`, `app/services/affichage.py`, `base_sans_navigation.html` et leurs tests) ; H11 démarre quand X7 est fusionnée (la variable `responsable` existe), en parallèle de X6 si elle n'est pas finie.
- **Phases 7 → 11** strictement séquentielles : T9 teste l'ensemble ; H10 modifie un gabarit que T8 parcourt ; T8 doit tester les textes définitifs.
- Chaque tâche finit par `.venv/bin/python -m pytest -rs` (nombres exécutés **et sautés** dans le rapport) ; X1, X1b, X3, X7, H10 (formulaire, en-têtes, liens, `multipart`) lancent aussi `-m navigateur -rs`. Mutations sur une copie hors dépôt (scratchpad), **témoin non muté lancé d'abord** (règle CLAUDE.md du 2026-12-15), « ancien code » = **le dernier commit vérifié cité par la relecture précédente** (3dc5136 pour la phase 1 ; celui de R5a pour la phase 3 ; celui de R5b pour les phases 5 à 7), jamais `~1`. Un agent qui doit toucher un fichier hors de sa liste s'arrête et le signale avant dans `docs/blocages.md`.

### X1 — Paramètres de l'en-tête, routes 41-42 (sonnet-developpeur, phase 1) — **relecture Opus R5a**
Fichiers exclusifs : `app/modeles/parametres.py` (nouveau), `app/services/saisie.py` (`texte_facultatif` seulement), `app/routes/parametres.py` (nouveau), `app/routes/__init__.py`, `app/templates/formateur/parametres.html` (nouveau), `app/templates/base.html` (lien « Paramètres » seulement), `tests/modeles/test_parametres.py` (nouveau), `tests/services/test_saisie.py`, `tests/routes/test_parametres.py` (nouveau), `tests/test_main.py` (`ROUTES_ATTENDUES` : 41, 42), `tests/conftest.py` (F20, données valides de la route 42 pour le parcours CSRF générique).
Critères : F12, F22, F24 à la lettre ; `modeles/parametres.py` : `lire(connexion) -> Parametres`, `modifier(connexion, nom_formateur, organisme, case) -> None` (SQL paramétré, `rowcount == 1` sinon `RuntimeError`) ; page : trois champs avec `<label>`, `maxlength` 120 et 200 (confort ; le serveur reste juge), case cochée selon la base, CSRF synchroniseur, `novalidate` comme les autres formulaires ; message de succès seulement si `enregistre=1` (toute autre valeur ignorée) ; route `def`.
Tests :
1. `test_saisie` : `texte_facultatif` : `""` et espaces seuls → `""` ; 120/121 et 200/201 après normalisation ; `\x00`, `\x7f`, U+202E, U+200B refusés ; message sans la valeur.
2. `test_parametres` (modèle) : lecture des valeurs par défaut ; écriture puis lecture ; `repr` sans le nom du formateur ; `Robert'); DROP TABLE parametres;--` stocké tel quel.
3. `test_parametres` (routes, `hygiene_sortie` active) : nominal (303, valeurs normalisées en base, message affiché après redirection) ; chaque refus de 1 rejoué par la route (400, rien écrit, valeur réaffichée échappée) ; case absente → 0, `oui` → 1, `1` ou `on` → 400 sans écriture ; vider les deux champs → permis ; XSS `"><script>alert(1)</script>` dans les deux champs → échappé dans l'attribut `value` ; CSRF et états de session par les parcours génériques de `test_main` (route présente dans `ROUTES_ATTENDUES`, instantané de `parametres` inclus dans la comparaison) ; `?enregistre=<script>` → aucun reflet.
4. `-m navigateur -rs` vert (formulaire nouveau : POST réel en Chromium, `Origin` exact, aucune 403) — sinon, rapport « non vérifié ».
Mutations (rapport) : `verifier_csrf` retiré de 42 ; `formateur_requis` remplacé par `formateur_ou_changement_mdp` ; borne 120 → 121 ; refus `C*` limité à `Cc` (U+202E accepté) ; case : toute valeur non vide → 1 ; `repr=False` retiré ; nom du formateur journalisé ; message de succès reflétant le paramètre d'URL.

### X2 — Construction des feuilles, police, dépendances (sonnet-developpeur, phase 1) — **relecture Opus R5a**
Fichiers exclusifs : `app/services/pdf.py` (nouveau), `app/polices/DejaVuSans.ttf` et `app/polices/LICENCE-DejaVu.txt` (nouveaux), `pyproject.toml` (`reportlab~=5.1.3` ; `pypdf~=6.21` dans l'extra `test` ; `polices/*` dans `package-data`), `tests/services/test_pdf.py` (nouveau), `tests/securite/test_pdf_garde.py` (nouveau).
Source de la police : archive officielle `https://github.com/dejavu-fonts/dejavu-fonts/releases/download/version_2_37/dejavu-fonts-ttf-2.37.tar.bz2` (SHA-256 de l'archive `fa9ca4d13871dd122f61258a80d01751d603b4d3ee14095d65453b4e846e17d7`), extraite hors dépôt, fichiers `ttf/DejaVuSans.ttf` et `LICENSE` copiés ; empreinte du TTF vérifiée (F2) avant la copie.
Après la modification de `pyproject.toml` : `.venv/bin/python -m pip install -e '.[test]'` (installe `pypdf` ; `reportlab` 5.1.3 est déjà présent dans `.venv`).
Critères : F1 à F11, F18, F21 à la lettre ; constantes `MAX_LIGNES_EXPORT`, `EMPREINTE_POLICE`, `ORIENTATION` dans `pdf.py` ; aucun accès base, aucun `rl_config` modifié, aucun journal sauf F10 ; `construire` ne lève jamais sur un texte (balise, longueur maximale, caractère hors police).
Tests (`hygiene_sortie` active sur `tests/services`) :
1. Contenu (`pypdf`) : une feuille de trois candidats (présent QR, présent assisté **un autre jour**, absent) → noms et prénoms complets, « 11/01/2027 à 09:07 », « QR », date réelle et « Assisté » pour le second ; pour l'absent, aucune date, aucun mode, aucune image sur sa ligne (nombre d'images du document = nombre de présents, et texte extrait de la ligne réduit à nom et prénom) ; légende exacte ; « Présents : 2 sur 3 » ; pied F7 avec N / T exacts sur un document de 3 pages ; horodatage de l'horloge passée.
2. Ordre F4 (jeu de D3, test 10 : accents et casse sans effet) ; formation de deux demi-journées → deux feuilles, ordre D7, la seconde commence sur une nouvelle page.
3. En-tête : organisme et nom présents ; vides → lignes absentes (aucune ligne vide ni libellé orphelin) ; `case_signature_formateur` 1 → « Signature du formateur : » sur la dernière page de chaque feuille ; 0 → absente.
4. M26 et M27 (voir §7) : injection par chacun des cinq textes variables, `open` et réseau espionnés, octets sans `/URI` ni action, police unique embarquée, empreinte du fichier de police.
5. Police : « Łukasz Wąsowski », « Ștefan Dvořák », « Œuvre » extraits à l'identique ; « 中 » → export sans exception.
6. Signatures F10 : objet image `/DeviceGray` 600 × 200 sans `/SMask` ; PNG 601 × 200, RGBA, ou octets non PNG → « Signature illisible », `Image.load` non appelé sur l'image hors dimensions (espion), journal `warning` sans identifiant.
7. Métadonnées F11 égales au dictionnaire attendu ; deux constructions identiques → octets identiques.
8. M28 : 100 caractères sans espace dans le nom, 200 dans l'intitulé et l'organisme → aucune `LayoutError` ; demi-journée sans candidat (F21).
9. Garde AST `test_pdf_garde.py` (fichiers de `app/` parcourus, liste affirmée non vide) : `Paragraph(` appelé seulement dans `pdf._paragraphe`, dont le premier argument est un appel à `escape` ; tout `Image(` reçoit un appel `io.BytesIO(…)` ; aucune affectation à `rl_config.*` ; aucun import de `pypdf` dans `app/`. Témoins fautifs, un par branche (`Paragraph(nom, …)` ailleurs ; `_paragraphe` sans `escape` ; `Image("chemin")` ; `Image(variable)` ; `rl_config.trustedSchemes = […]` ; `import pypdf`) et un témoin sain.
Mutations (rapport) : `escape` retiré de `_paragraphe` ; `escape` appliqué au nom seul (organisme non échappé) ; `Image(chemin)` ; `invariant=0` ; titre = intitulé de la formation ; absent rempli par « — » ; « Assisté » imprimé « QR » ; date de la demi-journée au lieu de `signe_le` ; tri retiré ; contrôle 600 × 200 retiré ; Helvetica au lieu de DejaVu ; légende retirée ; case du formateur toujours imprimée ; `repeatRows` retiré (le test de pagination doit voir l'absence d'en-tête de tableau en page 2).

### X3 — Routes d'export 34-35, lecture des signatures, liens (sonnet-developpeur, phase 3) — **fichiers de sécurité, relecture Opus R5b**
Fichiers exclusifs : `app/routes/exports.py` (nouveau), `app/modeles/emargements.py` (`pour_feuille` seulement), `app/routes/__init__.py`, `app/templates/formateur/formation.html` et `app/templates/formateur/demi_journee.html` (liens F17 seulement), `tests/routes/test_exports.py` (nouveau), `tests/modeles/test_emargements.py`, `tests/securite/test_ecriture_emargements.py` (liste nominative des lecteurs de `signature_png` : `lire_signature`, `pour_feuille`), `tests/test_main.py` (`ROUTES_ATTENDUES` : 34, 35). Lecture seule de `app/routes/formations.py` et `app/routes/demi_journees.py` (`page_formation`, `page_detail`).
Critères : F6, F13 à F17, F22 à la lettre ; les données passées à `pdf.construire` viennent des modèles et d'`affichage` (dates D1, `date_heure`, `creneau`, `cle_de_tri`) ; `pour_feuille` ne renvoie que les émargements de la demi-journée demandée.
Tests (`hygiene_sortie` active) :
1. Parcours générique (`test_main`) : 34 et 35 dans les quatre états, identifiant existant et inexistant ; nombre de routes parcourues dans le rapport.
2. M29 : en-têtes exacts ; nom de fichier F15 exact pour une demi-journée de matin et d'après-midi et pour la formation ; formation nommée « Atelier » : absent du nom de fichier.
3. Contenu de bout en bout (`pypdf`) : émargements créés **par les services** (un `qr`, un `assiste` un autre jour) et un absent → feuille conforme ; signature d'une **autre** demi-journée du même candidat absente de cette feuille ; route 35 : une feuille par demi-journée, ordre D7.
4. M28 : `MAX_LIGNES_EXPORT` abaissé → 409 avec le message, `pdf.construire` et `pour_feuille` jamais appelés (espions) ; sémaphore tenu, attente 0 → 503 ; formation sans demi-journée → 409, lien absent de la page 10.
5. M30 : kiosque → 303 sans appel à `construire` ; cookie expiré, invalide ou de 5 000 caractères → 303 `/connexion`, puis connexion réussie ; page publique et kiosque sans lien `.pdf`.
6. Garde `test_ecriture_emargements` : un troisième lecteur de `signature_png` (témoin) est refusé ; `pour_feuille` hors de la liste → refusé (témoin) ; liste exacte.
7. Journal : « Export PDF (n feuilles) » ; aucun nom, intitulé ni identifiant (interdits F20).
8. `-m navigateur -rs` vert.
Mutations (rapport) : `formateur_requis` retiré de 34 ; 35 sous `formateur_ou_changement_mdp` ; limite retirée ; limite contrôlée après `pour_feuille` (espion) ; sémaphore retiré ; `inline` au lieu d'`attachment` ; intitulé dans le nom de fichier ; `pour_feuille` sans filtre de demi-journée ; ordre des feuilles inversé ; lecture hors transaction (équivalente attendue : à citer comme telle si aucun test ne la distingue, convention « deux protections »).

### X5 — Schéma n° 2, migration, modèle et service des images d'en-tête (sonnet-developpeur, phase 3, en parallèle de X3 et X2b) — **fichiers de sécurité (envoi de fichier, base), relecture Opus R5b**
Fichiers exclusifs : `app/schema.sql` (schéma n° 2 complet), `app/db.py` (`VERSION_SCHEMA`, `MIGRATIONS`, `initialiser_schema`), `app/modeles/images_entete.py` (nouveau), `app/services/images_entete.py` (nouveau), `tests/donnees/schema_v1.sql` (nouveau : copie exacte de `git show 3dc5136:app/schema.sql`), `tests/test_db.py`, `tests/modeles/test_images_entete.py` (nouveau), `tests/services/test_images_entete.py` (nouveau), `tests/securite/test_images_entete_garde.py` (nouveau), `tests/conftest.py` (interdits F37 seulement). Lecture seule de `app/modeles/parametres.py` (X1) : si sa lecture casse avec les colonnes ajoutées, s'arrêter et le signaler dans `docs/blocages.md`.
Critères : 2.5 bis, F25 à F27, F33, F38 à la lettre ; `services/images_entete.py` pur (aucun accès base, HTTP ni fichier) ; constantes `TAILLE_MAX_IMAGE`, `COTE_MIN`, `COTE_MAX`, `PIXELS_MAX`, `COTE_STOCKE_MAX`, `TAILLE_MAX_STOCKEE`, `NATURES = ("logo", "cachet")` ; aucun réglage global de Pillow modifié ; journal : aucun (la route journalise, X1b).
Tests (`hygiene_sortie` active ; images fabriquées par Pillow dans `tmp_path` ou en mémoire, aucun fichier binaire versionné) :
1. Corpus M31 refusé, code exact par cas : GIF, BMP, TIFF, WebP, ICO, SVG, PDF, HTML, octets vides, 400 Kio + 1 octet (`taille`) ; PNG tronqué, JPEG tronqué (`illisible`) ; APNG à deux images, PNG 16 bits, mode `I` (`format` ou `illisible`, code fixé dans le test) ; 20 000 × 20 000 (en-tête forgé, `Image.Image.load` espionné : jamais appelé), 4001 × 10, 10 × 15, 1001 × 1000 (`dimensions`) ; zTXt de 10 Mio décompressés → refus, aucune exception hors `ErreurImage`.
2. Acceptés : PNG `P` avec transparence, `LA`, `RGBA` (→ RGB sur blanc : pixel transparent lu blanc), JPEG `L`, `RGB`, `CMYK`, MPO à deux images (première seule) ; 1000 × 1000 exactement ; 1200 × 300 → 600 × 150 ; 300 × 200 → inchangé (jamais agrandi).
3. Métadonnées : JPEG portant EXIF (modèle `Appareil-Secret-Test`, GPS, orientation 6) et profil ICC ; PNG portant `tEXt`, `iTXt`, `zTXt`, `tIME`, `iCCP`, `eXIf` et 1 Kio de HTML après `IEND` → résultat : liste exacte des blocs PNG = `IHDR`, `IDAT`…, `IEND` ; aucune des chaînes de test dans les octets ; orientation appliquée (dimensions permutées, pixel repère à la bonne place) ; `Image.open(résultat).info` sans `exif`, `icc_profile`, `dpi`.
4. Déterminisme : deux validations de la même entrée → mêmes octets.
5. Base : v0 → v2 ; v1 (créée depuis `tests/donnees/schema_v1.sql`, avec `nom_formateur` renseigné) → v2, valeur conservée, nouvelles colonnes à leur défaut ; les deux chemins comparés par `PRAGMA table_xinfo` de chaque table (noms, types, `notnull`, défauts, clés) et par le même jeu d'insertions invalides refusé des deux côtés (`CHECK` rejoués : numéro à 10 et 12 chiffres, `1234567890a`, case 2, `nature` `photo`, PNG de 1 200 001 octets, octets JPEG, 601 px) ; échec injecté au milieu de la migration (table `images_entete` préexistante) → `ROLLBACK`, version 1, colonnes absentes ; v3 → refus (inchangé).
6. Modèle : `enregistrer` deux fois la même nature → une ligne, la seconde image ; `supprimer` présent → `True`, absent → `False` ; `presentes` sans la colonne `png` (requête espionnée ou lue dans la source) ; `repr(ImageValidee)` sans octets.
7. Garde `test_images_entete_garde.py` (fichiers de `app/` parcourus, liste affirmée non vide) : (a) la colonne `png` de `images_entete` n'est lue (`SELECT`) que dans `lire_png` ; (b) `lire_png` n'est appelée que depuis `app/routes/parametres.py` et `app/routes/exports.py` ; (c) aucun accès à `.filename`, `.content_type` ni `.headers` d'un `UploadFile` dans `app/` (tout attribut de ce nom dans `app/routes/`) ; (d) dans `services/images_entete.py`, tout `Image.open` porte `formats=["PNG", "JPEG"]` littéral ; (e) aucune affectation à `Image.MAX_IMAGE_PIXELS`, `ImageFile.LOAD_TRUNCATED_IMAGES` ni `PngImagePlugin.MAX_TEXT_*` hors de `services/signatures.py`. Un témoin fautif par branche, et un témoin sain.
8. Cohérence F31 : `TAILLE_MAX_IMAGE + 16 * 1024 <= entetes.TAILLE_MAX_REQUETE <= MultiPartParser.spool_max_size`.
Mutations (rapport, copie hors dépôt, témoin d'abord, « ancien code » = commit vérifié par R5a) : contrôle des dimensions déplacé après `load()` ; produit `PIXELS_MAX` retiré (1001 × 1000 accepté) ; `COTE_MAX` 4000 → 4001 ; image neuve remplacée par `convert("RGB")` (le profil ICC survit) ; `exif_transpose` retiré ; `thumbnail` retiré ; contrôle `n_frames` retiré ; lecture non bornée ; `formats=` retiré **et**, séparément, contrôle de `format` retiré (deux protections qui se recouvrent : la garde (d) protège `formats=` ; un test où `Image.open` est espionné pour ignorer `formats` et ouvrir un TIFF protège le contrôle de `format` ; citer toute mutation équivalente) ; migration hors transaction ; `user_version` écrit avant le script.

### X2b — Logo, cachet et numéro sur les feuilles (sonnet-developpeur, phase 3, en parallèle de X3 et X5) — **relecture Opus R5b**
Fichiers exclusifs : `app/services/pdf.py`, `tests/services/test_pdf.py`, `tests/securite/test_pdf_garde.py` (seulement si un témoin doit être ajouté).
Critères : F36 à la lettre ; le numéro arrive **déjà mis en forme** (« 11 75 12345 75 ») dans `Entete.numero_declaration` : `pdf.py` ne le reformate pas ; constante `COTE_IMAGE_MAX = 600` (égalité avec `images_entete.COTE_STOCKE_MAX` vérifiée par X6) ; F1 à F24 inchangées : tous les tests de X2 restent verts sans modification de leurs attentes (un test qui doit changer → s'arrêter et le signaler).
Tests (`hygiene_sortie` active ; PNG RGB fabriqués par Pillow) :
1. Logo : présent → sur la première page de chaque feuille (images par page lues par `pypdf`), absent des pages suivantes ; trois feuilles → **un seul** objet image pour le logo dans le document ; absent → texte extrait de l'en-tête identique à celui de X2.
2. Numéro : ligne « N° de déclaration d'activité : 11 75 12345 75 » après l'organisme ; vide → aucune ligne ni libellé orphelin.
3. Cachet (M32) : cachet fourni et `imprimer_cachet=False` → aucune image de cachet ; `True` → une image, sur la dernière page de chaque feuille ; `case_signature_formateur = 0` et cachet → cachet seul, « Signature du formateur : » absent.
4. Image hors contrôle (octets JPEG, PNG 601 × 10, PNG `RGBA`) → image omise, export réussi, journal `warning` « Image d'en-tête illisible à l'export » sans identifiant, `Image.load` jamais appelé sur la 601 × 10 (espion).
5. Aucun `/SMask` ; M27 (balayage des octets) et déterminisme F11 rejoués avec logo et cachet.
Mutations (rapport) : `imprimer_cachet` ignoré (cachet toujours imprimé) ; logo sur chaque page ; contrôle de l'image retiré ; image passée par chemin (garde) ; numéro imprimé même vide (« N° de déclaration d'activité : »).

### X1b — Champs, routes 43 à 45, page des paramètres (sonnet-developpeur, phase 5, après R5b) — **fichiers de sécurité (envoi de fichier, CSRF), relecture Opus R5d**
Fichiers exclusifs : `app/modeles/parametres.py` (`numero_declaration`, `cachet_sur_feuilles`, `lire_identite`), `app/services/saisie.py` (`numero_declaration` seulement), `app/services/affichage.py` (`numero_declaration` seulement), `app/routes/parametres.py` (route 42 étendue, routes 43 à 45), `app/templates/formateur/parametres.html`, `tests/modeles/test_parametres.py`, `tests/services/test_saisie.py`, `tests/services/test_affichage.py`, `tests/routes/test_parametres.py`, `tests/test_main.py` (`ROUTES_ATTENDUES` : 43, 44, 45), `tests/conftest.py` (données valides des routes 43 et 44 pour le parcours CSRF générique : un PNG valide en `multipart`).
Critères : F22, F28 à F35, F41 (texte provisoire, H10 le finalise) à la lettre ; `modifier` étendu (SQL paramétré, `rowcount == 1`) ; `Parametres` : `nom_formateur` toujours en `repr=False` ; page : section « En-tête des feuilles » (nom, organisme, numéro, case de signature, case du cachet), sections « Logo » et « Cachet » (aperçu si présent, formulaire d'envoi, formulaire de suppression), limites affichées ; routes `def`.
Tests (`hygiene_sortie` active) :
1. `saisie.numero_declaration` : `""` → `""` ; `"11 75 12345 75"`, `"11755432175"`, espaces insécables → 11 chiffres ; 10 et 12 chiffres, lettre, chiffres arabes-indiens `"١١٧٥٥٤٣٢١٧٥"`, U+202E → refus, message sans la valeur ; `affichage.numero_declaration` : groupement 2-2-5-2.
2. Route 42 : numéro et case du cachet (absente → 0, `oui` → 1, autre → 400 sans écriture), refus réaffichés échappés, rien écrit ; valeurs F12 inchangées.
3. Route 43 : PNG et JPEG valides → 303, ligne en base égale à `valider(octets)` ; chaque code F26 rejoué (un cas par code) → 400, message exact, rien écrit, valeurs courantes réaffichées ; fichier absent, vide → 400 « Choisissez un fichier. » ; 400 Kio + 1 → 400 ; 600 Kio → 413 du middleware ; `nature` `photo` → 404 sans lecture (espion sur `valider`) ; nom de fichier `photo-cachet-secret-gps.jpg` et type déclaré `text/html` sur un PNG valide → accepté, nom absent de la base, des réponses et des journaux ; CSRF dans le corps `multipart` : absent, faux, d'une autre session → 403, rien écrit ; CSRF passé en chaîne de requête seulement → 403.
4. Route 44 : présent → supprimé, 303 ; absent → 303 ; CSRF faux → 403, image conservée.
5. Route 45 : présent → 200, `Content-Type: image/png` exact, `X-Content-Type-Options: nosniff`, `Cache-Control: no-store`, `Content-Disposition: inline; filename="logo.png"`, corps = octets stockés ; absent → 404 ; `nature` inconnue → 404.
6. Parcours génériques `test_main` : 43 à 45 dans les quatre états (kiosque : GET 45 → 303 `/formateur/kiosque`, POST 43 et 44 → 403, rien écrit ni supprimé) ; non-blocage : cookie expiré, invalide, démesuré → comportement normal puis connexion possible ; nombre de routes parcourues dans le rapport.
7. Page 41 : `<img>` d'aperçu seulement si l'image existe ; trois nouveaux formulaires couverts par `test_formulaires_post_relatifs_avec_csrf` et la garde P1 (aucun champ de mot de passe) ; numéro réaffiché groupé.
8. `-m navigateur -rs` vert (envoi `multipart` réel en Chromium, `Origin` exact, aucune 403) — sinon, rapport « non vérifié ».
Mutations (rapport) : `verifier_csrf` retiré de 43, puis de 44 ; 45 sous `formateur_ou_changement_mdp` ; `fichier.filename` journalisé ; lecture non bornée ; `nature` non contrôlée ; `str.isdigit` au lieu de `[0-9]` ; case du cachet : toute valeur non vide → 1 ; `Content-Type` repris du fichier envoyé ; `nosniff` retiré du middleware (le test 5 doit le voir).

### X6 — Câblage de l'export : logo, cachet, numéro (sonnet-developpeur, phase 6, en parallèle de X7) — **relecture Opus R5d**
Fichiers exclusifs : `app/routes/exports.py`, `tests/routes/test_exports.py`, `tests/securite/test_images_entete_garde.py` (liste des appelants de `lire_png` rendue **exacte** : les deux fichiers doivent l'appeler).
Critères : F13 et F36 : `parametres.lire` (numéro, case du cachet), `images_entete.lire_png("logo")` et, **seulement si** `cachet_sur_feuilles = 1`, `lire_png("cachet")`, dans la même transaction de lecture que les émargements, **après** le contrôle `MAX_LIGNES_EXPORT` ; numéro mis en forme par `affichage.numero_declaration` ; `imprimer_cachet` passé à `Entete`.
Tests : PDF de bout en bout avec logo, cachet et numéro saisis par les routes 42 et 43 ; case à 0 → `lire_png("cachet")` jamais appelée (espion), aucune image de cachet ; export trop volumineux → `lire_png` jamais appelée ; kiosque → 303 inchangé ; `pdf.COTE_IMAGE_MAX == images_entete.COTE_STOCKE_MAX`.
Mutations (rapport) : cachet lu et imprimé malgré la case à 0 ; `lire_png` appelée avant le contrôle de taille ; lecture des images hors de la transaction (équivalente attendue, à citer).

### X7 — Identité du responsable passée aux listes 36 et 28 (sonnet-developpeur, phase 6, en parallèle de X6) — **fichiers de sécurité (pages publique et kiosque), relecture Opus R5d**
Fichiers exclusifs : `app/routes/public.py` (route 36 seulement), `app/routes/kiosque.py` (route 28 seulement), `app/services/affichage.py` (`responsable` seulement), `app/templates/base_sans_navigation.html` (balise `format-detection` seulement), `tests/services/test_affichage.py`, `tests/routes/test_public.py`, `tests/routes/test_kiosque.py`.
Critères : F39 et F40 à la lettre ; `_mention_information.html` **non modifié** (H11) ; aucune variable globale Jinja2 ajoutée.
Tests (`hygiene_sortie` active) : `affichage.responsable` (deux champs, un seul, aucun, espaces seuls → `None`) ; route 36 fenêtre ouverte → `response.context["responsable"]` exact ; page « fermé », pages de signature et de confirmation (37, 39, 29, 31) → clé absente et `lire_identite` jamais appelée (espion) ; route 28 → exact ; `format-detection` présent dans les pages 36 et 28 ; aucun nouveau `<a` dans ces pages (compte des liens inchangé).
Mutations (rapport) : identité passée aussi à la page « fermé » ; `format-detection` retiré ; ordre nom/organisme inversé.

### H11 — Gabarit de la mention : ligne d'identité (haiku-assistant, phase 6, après X7) — **relecture du diff par Opus (R5d)**
Fichiers exclusifs : `app/templates/_mention_information.html`, `tests/test_gabarits_mention.py`.
- Le `<p class="information">` H8 reste **identique** au caractère près ; ajouter dessous exactement : `{% if responsable %}<p class="information">Responsable du traitement : {{ responsable }}</p>{% endif %}`. Rien d'autre.
- Garde H8 adaptée (`test_gabarits_mention.py`) : texte du premier paragraphe toujours **égal** au texte H8 ; les seules balises Jinja2 du fichier sont, dans cet ordre, `{% if responsable %}`, `{{ responsable }}`, `{% endif %}` (aucun filtre, aucun `|safe`, aucune autre variable) ; aucun `<a`, `href`, `mailto:`, `tel:`, `<script` ; les deux listes contiennent l'`include` (inchangé). Rendu par Jinja2 : `responsable` = `<script>alert(1)</script>` → échappé ; `None` et `""` → un seul paragraphe. Témoins fautifs, un par branche : `{{ responsable|safe }}`, `{{ autre }}`, `<a href="/">`, `tel:`, texte H8 modifié d'un mot ; témoin sain : le fichier livré.
- Mutations (rapport) : `|safe` ajouté ; `{% if %}` retiré (« Responsable du traitement : » vide affiché) ; paragraphe H8 modifié.

### T9 — Tests de sécurité indépendants : images hostiles, identité, mutations (sonnet-testeur, phase 7) — dans R5d
Fichiers exclusifs : `tests/securite/test_images_entete_hostiles.py`, `tests/securite/test_identite_mention.py` (nouveaux ; `hygiene_sortie` active par `tests/securite/conftest.py`). Ne modifie pas le code applicatif.
1. Par les routes réelles (43 puis 45, puis export 34) : polyglotte PNG + HTML (`<script>` après `IEND`), JPEG avec EXIF GPS, PNG avec `iCCP` → octets servis par 45 et image du PDF sans ces contenus ; corps de 45 ≠ corps envoyé ; aucun fichier créé dans le dossier temporaire pendant un envoi de 400 Kio (`tempfile.gettempdir()` listé avant et après).
2. Identité : liste publique fenêtre ouverte avec organisme `<img src=x onerror=alert(1)>` → texte échappé ; fenêtre fermée → absent ; kiosque → présent ; champs vidés par la route 42 → ligne absente au rechargement.
3. Mutations rejouées sur copie hors dépôt (témoin d'abord, « ancien code » = commit vérifié par R5b) : la liste de X5, X1b, X6, X7 et H11 ; pour chacune, le test qui échoue (nom complet) ou « équivalente » justifiée.

### H10 — Textes et README (haiku-assistant, phase 9) — relecture du diff par Opus (R5)
Fichiers exclusifs : `app/templates/formateur/parametres.html` (texte visible seulement : aucun attribut, `name`, `value`, expression `{{ }}`/`{% %}` ni classe modifiés), `README.md`.
README : (i) installation inchangée (`python3 -m pip install -e .`) : ReportLab est en Python pur, **aucune** bibliothèque système ni Homebrew ; sur macOS avec Python 3.14, toutes les roues existent (F1) ; tests : `python3 -m pip install -e '.[test]'` installe aussi `pypdf` ; (ii) section « Paramètres des feuilles PDF » (champs, case de signature à signer à la main, nom du formateur = donnée personnelle à mentionner au registre) ; (iii) section « Exporter les feuilles » (par demi-journée, par formation, nom des fichiers, feuille éditée à un instant donné, demi-journée future = feuille vierge, limite de 5 000 lignes) ; (iv) police DejaVu Sans incluse et sa licence ; (v) conseil : ranger les PDF téléchargés hors des dossiers synchronisés publics, et les supprimer du poste au terme de la conservation (la purge de l'application n'atteint pas les copies exportées) — rappel registre ; (vi) **Q29** : logo et cachet (PNG ou JPEG, 400 Kio et 1 million de pixels au plus, comment réduire une image sur macOS avec Aperçu, métadonnées retirées à l'envoi, case « Imprimer le cachet », cachet imprimé = reproduction, la case de signature reste à signer à la main), numéro de déclaration d'activité (11 chiffres) ; (vii) **Q30** : le nom du formateur et l'organisme s'affichent aux candidats sous la mention ; (viii) mise à jour : copier le fichier de la base avant de lancer la nouvelle version (migration n° 2, F38), puis supprimer cette copie au terme de la conservation ; registre : logo, cachet, numéro et identité affichée.
Page 41 : textes des sections « Logo » et « Cachet », limites, phrase F41.
Critères : textes exacts des messages F12, F14, F26, F28, F30 cités tels que servis ; aucune valeur réaliste de nom ni de numéro.

### T8 — Passe navigateur réel et régression (sonnet-testeur, phase 10)
Fichiers exclusifs : `tests/e2e/test_export_pdf_navigateur.py` et `tests/e2e/test_parametres_images_navigateur.py` (nouveaux), `tests/e2e/conftest.py` (compléments : interdits F20 et noms saisis), `docs/retours.md` (ajouts). Fixtures `site` (donc `hygiene_e2e` active).
Parcours (Chromium ; WebKit et Firefox paramétrés, sautés s'ils ne se lancent pas, sauts déclarés) :
1. Paramètres par le formulaire : nom et organisme saisis, case décochée puis recochée ; `Origin` exact sur le POST, aucune 403 ; valeur piégée `<img src=x onerror=alert(1)>` : aucun dialogue, texte littéral.
2. **Téléchargement réel** (`page.expect_download()`) depuis la page 14 et la page 10 : `suggested_filename` conforme à F15, fichier enregistré dans `tmp_path`, lu par `pypdf` : nombre de pages, noms complets, en-tête saisi en 1, « Assisté » et date réelle pour une signature assistée faite dans le kiosque du même parcours, cellules vides pour un absent ; en-têtes de la réponse (`Content-Disposition`, `Cache-Control: no-store`) lus par `page.on("response")`.
3. Signature réelle tracée (aide `tracer_au_doigt` existante) → image présente dans le PDF (un objet image par présent).
4. Kiosque : URL d'export tapée dans la barre d'adresse → page du kiosque, **aucun** événement `download` (`page.on("download")` jamais appelé) ; aucun lien `.pdf` ni « Paramètres » dans les pages du kiosque.
5. Page des paramètres en 390 × 844 : champs et bouton utilisables, aucune erreur console CSP.
6. **Images (Q29)** : logo et cachet envoyés par `set_input_files` (PNG puis JPEG) : `Origin` exact sur le POST `multipart`, aucune 403 ; aperçu affiché (`naturalWidth > 0`), réponse de 45 `image/png` ; case du cachet cochée → PDF téléchargé avec logo et cachet (objets image) ; décochée → sans cachet ; fichier de 450 Kio → message de la route ; fichier de 600 Kio → page 413 lisible **ou** coupure de connexion : rapporter ce qui est observé (URL, ordre, événements), sans contourner (F31) ; suppression → aperçu absent.
7. **Identité (Q30)** : liste publique en 390 × 844 (fenêtre ouverte) et liste du kiosque → ligne « Responsable du traitement : … » sous la mention, aucun lien de plus, aucune erreur console ; champs vidés → ligne absente.
8. Régression : `python3 -m pytest -rs` et `-m navigateur -rs`, nombres exécutés et sautés ; défauts rapportés selon CLAUDE.md (URL, ordre, état de l'onglet, événements), rejoués sur un parcours neuf avant tout correctif.
Mutations (copie hors dépôt, témoin d'abord) : `attachment` → `inline` (le parcours 2 doit échouer : aucun téléchargement) ; lien d'export ajouté à `base_sans_navigation.html` (parcours 4) ; « Assisté » → « QR » ; `escape` retiré (parcours 1, PDF) ; `|safe` sur `responsable` (parcours 7, valeur piégée) ; cachet imprimé malgré la case décochée (parcours 6).

### R5a, R5b, R5d, R5 — Relectures Opus
- **R5a** (après la phase 1) : X1 (route F, CSRF, validation, `repr`, journal), X2 (F9 à F11, garde AST, police, métadonnées), T7 (branches de la garde P1). Mutations rejouées sur copie, départ 3dc5136 + phase 1, témoin d'abord ; R5c (prototype) sert de référence pour `<img src>` et `trustedSchemes`.
- **R5b** (après la phase 3) : X3 (routes 34-35 contre F13 à F17, garde `signature_png` étendue nommément, ordre des contrôles F14, transaction de lecture) ; X5 (F25 à F27 et F38 : ordre des contrôles avant `load()`, image neuve, migration atomique, garde des lecteurs de `png`, corpus M31 rejoué) ; X2b (F36, M32). Mutations rejouées sur copie, départ = commit vérifié par R5a, témoin d'abord.
- **R5d** (après T9) : X1b (routes 43-45 : CSRF `multipart`, lecture bornée, aucun nom d'origine, en-têtes de l'aperçu, F31 contre le middleware), X6, X7 (F39, F40, P3, M21), diff H11 (garde H8 adaptée), rapport de mutations de T9 contrôlé. Départ = commit vérifié par R5b.
- **R5** (après T8) : menaces touchées retrouvées dans la suite avec leur fichier (M5 volet PDF, M10, M14, M20, M21, M22 volet PDF, M26 à M30, voir 13.4) ; M31, M32 ; diffs H9 et H10 ; `docs/retours.md` lu, leçons portées à CLAUDE.md (hors règles de sécurité et RGPD sans accord) ; périmètre point 8 complété dans CLAUDE.md (10.4) ; règles P4 et P3 complétées seulement si Q33 est acceptée ; rapport au formateur avec les réponses attendues à Q31 à Q33.

### 13.4 Menaces touchées par l'étape 5 et tests attendus

| Menace | Volet étape 5 | Test(s) attendu(s) (fichier) |
|---|---|---|
| M5 | Volet PDF : textes de la base et des paramètres échappés avant `Paragraph` ; page des paramètres échappée | `tests/services/test_pdf.py` (injection par les cinq textes variables) ; `tests/routes/test_parametres.py` (XSS dans `value`) ; garde `tests/securite/test_pdf_garde.py` |
| M10 | Les signatures ne sortent que par les routes F (26, 34, 35) | `tests/securite/test_ecriture_emargements.py` (lecteurs nommés : `lire_signature`, `pour_feuille`) ; `tests/routes/test_exports.py` (kiosque) |
| M14 | Journaux de l'export et des paramètres sans nom, intitulé, valeur ni identifiant | `hygiene_sortie` sur `tests/routes/test_exports.py`, `test_parametres.py`, `tests/services/test_pdf.py` ; interdits F20 ; `hygiene_e2e` (T8) |
| M20, M30 | Routes 34, 35, 41, 42 en F | `tests/test_main.py` (parcours générique, `ROUTES_ATTENDUES`) ; `tests/routes/test_exports.py` (non-blocage : cookie expiré, invalide, démesuré) |
| M21 | Aucun export ni paramètre depuis le kiosque | `tests/routes/test_exports.py` (303 sans construction) ; `tests/routes/test_kiosque.py::test_aucune_page_du_kiosque_n_expose_…` ; e2e T8 parcours 4 |
| M22 | Volet PDF : date complète réelle et « Assisté » pour une signature assistée un autre jour | `tests/services/test_pdf.py` (test 1) ; `tests/routes/test_exports.py` (test 3) ; e2e T8 parcours 2 |
| M26 | Injection de balisage | voir §7 |
| M27 | Ressources externes ou actives | voir §7 |
| M28 | Taille et déni de service | voir §7 |
| M29 | Cache, nom de fichier, métadonnées | voir §7 |
| M31 | Logo et cachet téléversés (Q29) | voir §7 ; `tests/services/test_images_entete.py`, `tests/securite/test_images_entete_garde.py`, `tests/securite/test_images_entete_hostiles.py`, `tests/routes/test_parametres.py` (routes 43-45), `tests/test_db.py` (`CHECK`, migration) |
| M32 | Cachet apposé sans acte du formateur | voir §7 ; `tests/services/test_pdf.py` (X2b, test 3), `tests/routes/test_exports.py` (X6, case à 0), `tests/routes/test_parametres.py` (CSRF 42 à 44) |
| M5, M21 | Identité du responsable sous la mention (Q30) : échappée, sans lien, sur les deux listes seulement (P3) | `tests/test_gabarits_mention.py` (H11), `tests/routes/test_public.py` et `tests/routes/test_kiosque.py` (X7), `tests/securite/test_identite_mention.py` (T9), e2e T8 parcours 7 |
| M14 | Journaux des routes 43-45 : nature et code seuls ; nom de fichier, EXIF et numéro jamais journalisés | `hygiene_sortie` avec les interdits F37 ; `tests/routes/test_parametres.py` |
| M20, M30 | Routes 43, 44, 45 en F | `tests/test_main.py` (`ROUTES_ATTENDUES`, parcours générique) |

### 13.5 Dépendances

| Bibliothèque | Version | Usage | Justification | Impact README (macOS) |
|---|---|---|---|---|
| `reportlab` | `~=5.1.3` (au lieu de `>=4.2`) | Construction du PDF | F1 ; déjà prévue en 8 ; installée par `pip` seul | Aucun changement d'installation ; aucune commande `brew` |
| `pypdf` (extra `test`) | `~=6.21` | Extraction du texte et des métadonnées dans les tests | F19 ; Python pur, aucune dépendance ; jamais importée par `app/` (garde : `test_pdf_garde` vérifie l'absence d'import de `pypdf` dans `app/`) | `pip install -e '.[test]'` l'installe ; rien de plus |
| Police DejaVu Sans 2.37 (fichier, pas un paquet) | empreinte F2 | Rendu des noms accentués | F2 ; licence libre jointe | Mention de la licence (H10, iv) |

**Q29/Q30 : aucune dépendance nouvelle** (Pillow, déjà présent pour les signatures, fournit `ImageOps` et les décodeurs PNG et JPEG ; `python-multipart`, déjà présent, lit l'envoi de fichier).

Non retenus : WeasyPrint (F1) ; `fpdf2` (même famille que ReportLab, moins éprouvée ici, et ReportLab est déjà la dépendance prévue) ; `pdfminer.six` pour les tests (plus lourd que `pypdf`).

### 13.6 Questions au formateur (étape 5)

**Réponses du formateur (2026-12-15)** — « Q26 portrait, Q27 noms prenoms complets, Q28 oui, Q29 à ajouter dans la configuration generale dans le site, Q30 oui à mettre dans les configurations dans le site » (consignées en 10.4) :
- **Q26 — Orientation : portrait** (recommandation confirmée ; F3 définitive).
- **Q27 — Noms et prénoms complets** (recommandation confirmée ; F5 définitive).
- **Q28 — Feuille d'une demi-journée à venir : oui** (recommandation confirmée ; F14 définitive).
- **Q29 — Logo, cachet, numéro de déclaration d'activité : à ajouter dans les paramètres du site** (recommandation « pas de champ » écartée par le formateur ; en-tête élargi, point 8 du périmètre : 2.5 bis, F25 à F38, M31, M32).
- **Q30 — Identité du responsable sous la mention : oui, réglée dans les mêmes paramètres** (F39 à F41).

**Nouvelles questions** (aucune ne bloque : chaque tâche suit la recommandation, décision provisoire) :
- **Q31 — Cachet : imprimé d'office dès qu'il est enregistré, ou seulement si une case est cochée ?** **Recommandation : case « Imprimer le cachet sur les feuilles », décochée par défaut.** → Un cachet authentifie la feuille : il ne doit pas apparaître sur toute feuille exportée sans un choix explicite (même raison que l'absence de signature du formateur stockée, Q18). Le cachet imprimé est une reproduction : il ne remplace ni la signature à la main dans la case, ni un cachet original si un financeur l'exige. Provisoire : case, décochée (F29).
- **Q32 — Coordonnées pour exercer les droits, sous la mention ?** L'article 13 du RGPD demande l'identité **et les coordonnées** du responsable ; la mention dit « adressez-vous au formateur », ce qui suffit pendant la formation, mais les données sont gardées 5 ans. **Recommandation : oui**, un champ facultatif « Contact pour les données personnelles » (adresse électronique ou postale de l'organisme, 200 caractères au plus), affiché sous l'identité en texte brut, sans lien, sur les deux listes seulement (pas sur la feuille). Provisoire : pas de champ (rien n'est ajouté sans accord).
- **Q33 — Règles de CLAUDE.md (sections « Sécurité » et « Conformité RGPD », modifiables seulement avec votre accord)** : ajouter **P4** « Les images envoyées par le formateur (logo, cachet) sont en PNG ou JPEG, contrôlées en taille et en dimensions avant décodage, ré-encodées sans métadonnées, stockées en base, jamais servies sous leur nom ni leur type d'origine » ; compléter **RGPD** : « Le nom du formateur et l'organisme sont aussi affichés aux candidats sous la mention d'information ; le logo, le cachet et le numéro de déclaration d'activité sont des données de l'organisme, non purgées avec les formations, supprimables depuis les paramètres. » **Recommandation : oui** (elles décrivent la conception 2.5 bis, F26 à F41 ; sans accord, la conception s'applique quand même, mais la règle ne protège pas les évolutions futures).
- **Vérification (pas un choix)** : votre numéro de déclaration d'activité comporte-t-il bien **11 chiffres** (forme « 11 75 12345 75 » du récépissé) ? Si non, le contrôle F28 devient un champ libre de 20 caractères au plus.
- Rappel (inchangé) : **Q8 — Sauvegardes**, avant la mise en ligne ; les PDF exportés et la copie de la base faite avant la migration n° 2 sont aussi des copies à durée de conservation bornée (README, H10 v et viii).
