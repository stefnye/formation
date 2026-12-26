-- Schéma de la base (version 5). Voir docs/conception.md, sections 2.2, 2.3, 2.5 et 2.5 bis, et docs/evaluation.md 2.
-- Base neuve : ce fichier complet. Base en version 1 à 4 : scripts `MIGRATIONS` de app/db.py
-- (les deux chemins doivent aboutir au même schéma : tests/test_db.py).
-- Appliqué par app/db.py dans une transaction ; idempotent (IF NOT EXISTS, INSERT OR IGNORE).

CREATE TABLE IF NOT EXISTS formations (
    id          INTEGER PRIMARY KEY,
    nom         TEXT NOT NULL CHECK (length(trim(nom)) BETWEEN 1 AND 200),
    date_debut  TEXT NOT NULL CHECK (date(date_debut) IS date_debut),
    date_fin    TEXT NOT NULL CHECK (date(date_fin) IS date_fin),
    CHECK (date_fin >= date_debut)
) STRICT;
CREATE INDEX IF NOT EXISTS idx_formations_date_fin ON formations(date_fin);

CREATE TABLE IF NOT EXISTS demi_journees (
    id           INTEGER PRIMARY KEY,
    formation_id INTEGER NOT NULL REFERENCES formations(id) ON DELETE CASCADE,
    date         TEXT NOT NULL CHECK (date(date) IS date),
    creneau      TEXT NOT NULL CHECK (creneau IN ('matin', 'apres_midi')),
    heure_debut  TEXT NOT NULL CHECK (heure_debut GLOB '[0-2][0-9]:[0-5][0-9]'
                                      AND heure_debut <= '23:59'),
    UNIQUE (formation_id, date, creneau),
    UNIQUE (formation_id, id)
) STRICT;

CREATE TABLE IF NOT EXISTS candidats (
    id           INTEGER PRIMARY KEY,
    formation_id INTEGER NOT NULL REFERENCES formations(id) ON DELETE CASCADE,
    nom          TEXT NOT NULL CHECK (length(trim(nom)) BETWEEN 1 AND 100),
    prenom       TEXT NOT NULL CHECK (length(trim(prenom)) BETWEEN 1 AND 100),
    UNIQUE (formation_id, id)
) STRICT;
CREATE INDEX IF NOT EXISTS idx_candidats_formation ON candidats(formation_id, nom, prenom);

CREATE TABLE IF NOT EXISTS jetons_qr (
    id              INTEGER PRIMARY KEY,
    demi_journee_id INTEGER NOT NULL UNIQUE REFERENCES demi_journees(id) ON DELETE CASCADE,
    jeton           TEXT NOT NULL UNIQUE CHECK (length(jeton) = 43),
    cree_le         INTEGER NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS emargements (
    id              INTEGER PRIMARY KEY,
    formation_id    INTEGER NOT NULL,
    demi_journee_id INTEGER NOT NULL,
    candidat_id     INTEGER NOT NULL,
    signature_png   BLOB NOT NULL CHECK (
                        length(signature_png) BETWEEN 67 AND 102400
                        AND substr(signature_png, 1, 8) = X'89504E470D0A1A0A'),
    signe_le        INTEGER NOT NULL CHECK (signe_le > 0),
    mode            TEXT NOT NULL CHECK (mode IN ('qr', 'assiste')),
    UNIQUE (candidat_id, demi_journee_id),
    FOREIGN KEY (formation_id, demi_journee_id)
        REFERENCES demi_journees(formation_id, id) ON DELETE CASCADE,
    FOREIGN KEY (formation_id, candidat_id)
        REFERENCES candidats(formation_id, id) ON DELETE CASCADE
) STRICT;
CREATE INDEX IF NOT EXISTS idx_emargements_demi_journee ON emargements(demi_journee_id);

CREATE TABLE IF NOT EXISTS formateur (
    id                INTEGER PRIMARY KEY CHECK (id = 1),
    identifiant       TEXT NOT NULL UNIQUE CHECK (length(identifiant) BETWEEN 3 AND 64),
    mot_de_passe_hash TEXT NOT NULL CHECK (mot_de_passe_hash LIKE '$argon2id$%'),
    doit_changer_mdp  INTEGER NOT NULL DEFAULT 1 CHECK (doit_changer_mdp IN (0, 1)),
    mdp_env_hash      TEXT NOT NULL CHECK (mdp_env_hash LIKE '$argon2id$%')
) STRICT;

CREATE TABLE IF NOT EXISTS sessions (
    jeton_hash        TEXT PRIMARY KEY,
    formateur_id      INTEGER NOT NULL REFERENCES formateur(id) ON DELETE CASCADE,
    csrf              TEXT NOT NULL,
    cree_le           INTEGER NOT NULL,
    derniere_activite INTEGER NOT NULL,
    expire_le         INTEGER NOT NULL,
    kiosque_demi_journee_id INTEGER
        REFERENCES demi_journees(id) ON DELETE CASCADE
) STRICT;
CREATE INDEX IF NOT EXISTS idx_sessions_expire ON sessions(expire_le);

CREATE TABLE IF NOT EXISTS tentatives_connexion (
    id      INTEGER PRIMARY KEY,
    cle     TEXT NOT NULL,
    instant INTEGER NOT NULL
) STRICT;
CREATE INDEX IF NOT EXISTS idx_tentatives_cle_instant ON tentatives_connexion(cle, instant);

-- Appareils reconnus du formateur (M9) : empreinte SHA-256 du jeton du cookie `__Host-appareil`.
CREATE TABLE IF NOT EXISTS appareils_reconnus (
    jeton_hash   TEXT PRIMARY KEY CHECK (length(jeton_hash) = 64),
    formateur_id INTEGER NOT NULL REFERENCES formateur(id) ON DELETE CASCADE,
    expire_le    INTEGER NOT NULL CHECK (expire_le > 0)
) STRICT;
-- `mdp_env_hash` ne change qu'à une réinitialisation par l'environnement : les appareils sont oubliés.
CREATE TRIGGER IF NOT EXISTS oubli_appareils_apres_reinitialisation
AFTER UPDATE OF mdp_env_hash ON formateur
BEGIN
    DELETE FROM appareils_reconnus;
END;

CREATE TABLE IF NOT EXISTS parametres (
    id                       INTEGER PRIMARY KEY CHECK (id = 1),
    nom_formateur            TEXT NOT NULL DEFAULT '' CHECK (length(nom_formateur) <= 120),
    organisme                TEXT NOT NULL DEFAULT '' CHECK (length(organisme) <= 200),
    case_signature_formateur INTEGER NOT NULL DEFAULT 1 CHECK (case_signature_formateur IN (0, 1)),
    numero_declaration       TEXT NOT NULL DEFAULT ''
        CHECK (length(numero_declaration) <= 20),
    cachet_sur_feuilles      INTEGER NOT NULL DEFAULT 0 CHECK (cachet_sur_feuilles IN (0, 1)),
    contact_donnees          TEXT NOT NULL DEFAULT ''
        CHECK (length(contact_donnees) <= 200)
) STRICT;
INSERT OR IGNORE INTO parametres (id) VALUES (1);

CREATE TABLE IF NOT EXISTS images_entete (
    nature  TEXT PRIMARY KEY CHECK (nature IN ('logo', 'cachet')),
    png     BLOB NOT NULL CHECK (length(png) BETWEEN 8 AND 1200000
                                 AND substr(png, 1, 8) = X'89504E470D0A1A0A'),
    largeur INTEGER NOT NULL CHECK (largeur BETWEEN 1 AND 600),
    hauteur INTEGER NOT NULL CHECK (hauteur BETWEEN 1 AND 600)
) STRICT;

-- Évaluation de la formation (version 2) : aucune colonne des réponses ne désigne un candidat, aucune date.
CREATE TABLE IF NOT EXISTS evaluations (
    formation_id          INTEGER PRIMARY KEY REFERENCES formations(id) ON DELETE CASCADE,
    jeton                 TEXT NOT NULL UNIQUE CHECK (length(jeton) = 43),
    version_questionnaire INTEGER NOT NULL CHECK (version_questionnaire = 1),
    close_le              INTEGER CHECK (close_le IS NULL OR close_le > 0),
    ouverte               INTEGER NOT NULL DEFAULT 0 CHECK (ouverte IN (0, 1)) CHECK (close_le IS NULL OR ouverte = 0)
) STRICT;
CREATE TABLE IF NOT EXISTS participations_evaluation (
    formation_id INTEGER NOT NULL REFERENCES evaluations(formation_id) ON DELETE CASCADE,
    candidat_id  INTEGER NOT NULL,
    PRIMARY KEY (formation_id, candidat_id),
    FOREIGN KEY (formation_id, candidat_id)
        REFERENCES candidats(formation_id, id) ON DELETE CASCADE
) STRICT, WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS reponses_evaluation (
    id                    BLOB PRIMARY KEY CHECK (typeof(id) = 'blob' AND length(id) = 16),
    formation_id          INTEGER NOT NULL REFERENCES evaluations(formation_id) ON DELETE CASCADE,
    version_questionnaire INTEGER NOT NULL CHECK (version_questionnaire = 1),
    suite                 TEXT CHECK (suite IN ('oui', 'non')),
    suite_precision       TEXT NOT NULL DEFAULT '' CHECK (length(suite_precision) <= 500),
    satisfaction          INTEGER CHECK (satisfaction BETWEEN 1 AND 5),
    note_a INTEGER CHECK (note_a BETWEEN 1 AND 5),
    note_b INTEGER CHECK (note_b BETWEEN 1 AND 5),
    note_c INTEGER CHECK (note_c BETWEEN 1 AND 5),
    note_d INTEGER CHECK (note_d BETWEEN 1 AND 5),
    note_e INTEGER CHECK (note_e BETWEEN 1 AND 5),
    note_f INTEGER CHECK (note_f BETWEEN 1 AND 5),
    note_g INTEGER CHECK (note_g BETWEEN 1 AND 5),
    note_h INTEGER CHECK (note_h BETWEEN 0 AND 5),
    note_i INTEGER CHECK (note_i BETWEEN 0 AND 5),
    note_j INTEGER CHECK (note_j BETWEEN 0 AND 5),
    remarques             TEXT NOT NULL DEFAULT '' CHECK (length(remarques) <= 2000),
    CHECK (suite_precision = '' OR suite IS NOT NULL),
    CHECK (suite IS NOT NULL OR suite_precision <> '' OR satisfaction IS NOT NULL
           OR coalesce(note_a, note_b, note_c, note_d, note_e, note_f, note_g,
                       note_h, note_i, note_j) IS NOT NULL
           OR remarques <> '')
) STRICT, WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS idx_reponses_evaluation_formation ON reponses_evaluation(formation_id, id);
