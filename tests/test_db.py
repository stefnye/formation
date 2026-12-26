import logging
import os
import re
import sqlite3
from pathlib import Path

import pytest

from app import db

pytestmark = pytest.mark.usefixtures("hygiene_sortie")  # aucune sortie ni journal de donnée personnelle

HASH = "$argon2id$v=19$m=65536,t=3,p=4$exemple$exemple"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 60  # 68 octets, octets magiques PNG


def _formation(c, nom="Formation A", debut="2026-01-05", fin="2026-01-09"):
    return c.execute("INSERT INTO formations (nom, date_debut, date_fin) VALUES (?, ?, ?)", (nom, debut, fin)).lastrowid


def _dj(c, formation_id, date="2026-01-05", creneau="matin", heure="09:00"):
    return c.execute(
        "INSERT INTO demi_journees (formation_id, date, creneau, heure_debut) VALUES (?, ?, ?, ?)",
        (formation_id, date, creneau, heure),
    ).lastrowid


def _candidat(c, formation_id, nom="DUPONT", prenom="Alice"):
    return c.execute(
        "INSERT INTO candidats (formation_id, nom, prenom) VALUES (?, ?, ?)", (formation_id, nom, prenom)
    ).lastrowid


def _emarge(c, formation_id, dj, cand, png=PNG, signe_le=1_780_000_000, mode="qr"):
    return c.execute(
        "INSERT INTO emargements (formation_id, demi_journee_id, candidat_id, signature_png, signe_le, mode) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (formation_id, dj, cand, png, signe_le, mode),
    ).lastrowid


@pytest.fixture
def base(connexion):
    f = _formation(connexion)
    return connexion, f, _dj(connexion, f), _candidat(connexion, f)


def test_pragmas(connexion):
    assert connexion.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert connexion.execute("PRAGMA secure_delete").fetchone()[0] == 1
    assert connexion.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert connexion.execute("PRAGMA busy_timeout").fetchone()[0] == 5000


def test_user_version(connexion):
    assert connexion.execute("PRAGMA user_version").fetchone()[0] == db.VERSION_SCHEMA


def test_valeur_de_la_version_du_schema_et_migrations_continues():
    # Valeur fixée ici : les autres tests suivent `db.VERSION_SCHEMA` et ne verraient pas un changement seul.
    assert db.VERSION_SCHEMA == 5
    assert sorted(db.MIGRATIONS) == list(range(2, db.VERSION_SCHEMA + 1))


def test_schema_idempotent(configuration):
    db.preparer_base(configuration.chemin_base)
    db.preparer_base(configuration.chemin_base)
    c = db.connecter(configuration.chemin_base)
    assert c.execute("SELECT count(*) FROM parametres").fetchone()[0] == 1
    c.close()


def test_schema_idempotent_meme_sans_user_version(connexion):
    # Rejeu du script complet sur une base existante : aucune erreur, une seule ligne parametres.
    connexion.execute("PRAGMA user_version = 0")
    db.initialiser_schema(connexion)
    assert connexion.execute("PRAGMA user_version").fetchone()[0] == db.VERSION_SCHEMA
    assert connexion.execute("SELECT count(*) FROM parametres").fetchone()[0] == 1


def test_base_plus_recente_refusee(connexion):
    connexion.execute(f"PRAGMA user_version = {db.VERSION_SCHEMA + 1}")
    with pytest.raises(db.ErreurBase):
        db.initialiser_schema(connexion)


def test_fichier_base_droits_600(configuration):
    import os
    import stat
    db.preparer_base(configuration.chemin_base)
    assert stat.S_IMODE(os.stat(configuration.chemin_base).st_mode) == 0o600


def test_double_emargement_refuse(base):
    c, f, dj, cand = base
    _emarge(c, f, dj, cand)
    with pytest.raises(sqlite3.IntegrityError):
        _emarge(c, f, dj, cand, mode="assiste")


def test_candidat_d_une_autre_formation_refuse(base):
    c, f, dj, _ = base
    f2 = _formation(c, "Formation B")
    autre = _candidat(c, f2, "MARTIN", "Bob")
    with pytest.raises(sqlite3.IntegrityError):
        _emarge(c, f, dj, autre)


def test_demi_journee_d_une_autre_formation_refusee(base):
    c, f, _, cand = base
    f2 = _formation(c, "Formation B")
    dj2 = _dj(c, f2)
    with pytest.raises(sqlite3.IntegrityError):
        _emarge(c, f, dj2, cand)


def test_cascade_complete(base):
    c, f, dj, cand = base
    c.execute("INSERT INTO jetons_qr (demi_journee_id, jeton, cree_le) VALUES (?, ?, 1)", (dj, "a" * 43))
    _emarge(c, f, dj, cand)
    c.execute("DELETE FROM formations WHERE id = ?", (f,))
    for table in ("demi_journees", "candidats", "jetons_qr", "emargements"):
        assert c.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0


@pytest.mark.parametrize(
    "png",
    [b"GIF89a" + b"\x00" * 80, b"\x89PNG\r\n\x1a\n" + b"\x00" * 10, b"\x89PNG\r\n\x1a\n" + b"\x00" * 102400],
    ids=["pas-png", "trop-court", "trop-gros"],
)
def test_signature_invalide_refusee(base, png):
    c, f, dj, cand = base
    with pytest.raises(sqlite3.IntegrityError):
        _emarge(c, f, dj, cand, png=png)


def test_mode_hors_liste_refuse(base):
    c, f, dj, cand = base
    with pytest.raises(sqlite3.IntegrityError):
        _emarge(c, f, dj, cand, mode="manuel")


def test_signe_le_absent_refuse(base):
    c, f, dj, cand = base
    with pytest.raises(sqlite3.IntegrityError):
        c.execute(
            "INSERT INTO emargements (formation_id, demi_journee_id, candidat_id, signature_png, mode) "
            "VALUES (?, ?, ?, ?, 'qr')",
            (f, dj, cand, PNG),
        )


def test_signe_le_nul_ou_negatif_refuse(base):
    c, f, dj, cand = base
    with pytest.raises(sqlite3.IntegrityError):
        _emarge(c, f, dj, cand, signe_le=0)


def test_signature_absente_refusee(base):
    c, f, dj, cand = base
    with pytest.raises(sqlite3.IntegrityError):
        _emarge(c, f, dj, cand, png=None)


def test_formation_dates_incoherentes_refusees(connexion):
    with pytest.raises(sqlite3.IntegrityError):
        _formation(connexion, debut="2026-02-10", fin="2026-02-01")
    with pytest.raises(sqlite3.IntegrityError):
        _formation(connexion, debut="2026-02-30", fin="2026-03-01")
    with pytest.raises(sqlite3.IntegrityError):
        _formation(connexion, nom="   ")


def test_demi_journee_contraintes(base):
    c, f, _, _ = base
    with pytest.raises(sqlite3.IntegrityError):
        _dj(c, f, creneau="soir", date="2026-01-06")
    with pytest.raises(sqlite3.IntegrityError):
        _dj(c, f, heure="25:00", date="2026-01-06")
    with pytest.raises(sqlite3.IntegrityError):
        _dj(c, f)  # même (formation, date, créneau) que celle de la fixture


def test_jeton_qr_longueur_et_unicite(base):
    c, _, dj, _ = base
    with pytest.raises(sqlite3.IntegrityError):
        c.execute("INSERT INTO jetons_qr (demi_journee_id, jeton, cree_le) VALUES (?, 'court', 1)", (dj,))
    c.execute("INSERT INTO jetons_qr (demi_journee_id, jeton, cree_le) VALUES (?, ?, 1)", (dj, "b" * 43))
    with pytest.raises(sqlite3.IntegrityError):
        c.execute("INSERT INTO jetons_qr (demi_journee_id, jeton, cree_le) VALUES (?, ?, 2)", (dj, "c" * 43))


def test_second_formateur_refuse(connexion):
    connexion.execute(
        "INSERT INTO formateur (id, identifiant, mot_de_passe_hash, mdp_env_hash) VALUES (1, 'formateur', ?, ?)",
        (HASH, HASH),
    )
    with pytest.raises(sqlite3.IntegrityError):
        connexion.execute(
            "INSERT INTO formateur (id, identifiant, mot_de_passe_hash, mdp_env_hash) VALUES (2, 'autre', ?, ?)",
            (HASH, HASH),
        )


def test_formateur_hash_non_argon2id_refuse(connexion):
    with pytest.raises(sqlite3.IntegrityError):
        connexion.execute(
            "INSERT INTO formateur (id, identifiant, mot_de_passe_hash, mdp_env_hash) VALUES (1, 'formateur', ?, ?)",
            ("motdepasse-en-clair", HASH),
        )
    with pytest.raises(sqlite3.IntegrityError):
        connexion.execute(
            "INSERT INTO formateur (id, identifiant, mot_de_passe_hash, mdp_env_hash) VALUES (1, 'formateur', ?, ?)",
            (HASH, "$2b$12$bcrypt"),
        )


def test_formateur_doit_changer_mdp_par_defaut(connexion):
    connexion.execute(
        "INSERT INTO formateur (id, identifiant, mot_de_passe_hash, mdp_env_hash) VALUES (1, 'formateur', ?, ?)",
        (HASH, HASH),
    )
    assert connexion.execute("SELECT doit_changer_mdp FROM formateur").fetchone()[0] == 1


def test_suppression_demi_journee_supprime_sessions_kiosque(base):
    c, f, dj, _ = base
    c.execute(
        "INSERT INTO formateur (id, identifiant, mot_de_passe_hash, mdp_env_hash) VALUES (1, 'formateur', ?, ?)",
        (HASH, HASH),
    )
    for jeton, kiosque in (("h1", dj), ("h2", None)):
        c.execute(
            "INSERT INTO sessions (jeton_hash, formateur_id, csrf, cree_le, derniere_activite, expire_le, "
            "kiosque_demi_journee_id) VALUES (?, 1, 'c', 1, 1, 2, ?)",
            (jeton, kiosque),
        )
    c.execute("DELETE FROM demi_journees WHERE id = ?", (dj,))
    restantes = [r[0] for r in c.execute("SELECT jeton_hash FROM sessions")]
    assert restantes == ["h2"]


def test_parametres_ligne_par_defaut(connexion):
    ligne = connexion.execute("SELECT * FROM parametres").fetchall()
    assert len(ligne) == 1
    assert (ligne[0]["id"], ligne[0]["nom_formateur"], ligne[0]["organisme"]) == (1, "", "")
    assert ligne[0]["case_signature_formateur"] == 1
    assert (ligne[0]["numero_declaration"], ligne[0]["cachet_sur_feuilles"], ligne[0]["contact_donnees"]) == ("", 0, "")


def test_parametres_seconde_ligne_refusee(connexion):
    with pytest.raises(sqlite3.IntegrityError):
        connexion.execute("INSERT INTO parametres (id) VALUES (2)")


def test_parametres_nom_trop_long_refuse(connexion):
    with pytest.raises(sqlite3.IntegrityError):
        connexion.execute("UPDATE parametres SET nom_formateur = ? WHERE id = 1", ("x" * 121,))
    connexion.execute("UPDATE parametres SET nom_formateur = ? WHERE id = 1", ("x" * 120,))
    with pytest.raises(sqlite3.IntegrityError):
        connexion.execute("UPDATE parametres SET organisme = ? WHERE id = 1", ("x" * 201,))


def test_transaction_annulee_sur_exception(connexion):
    with pytest.raises(RuntimeError):
        with db.transaction(connexion):
            _formation(connexion)
            raise RuntimeError
    assert connexion.execute("SELECT count(*) FROM formations").fetchone()[0] == 0
    with db.transaction(connexion):
        _formation(connexion)
    assert connexion.execute("SELECT count(*) FROM formations").fetchone()[0] == 1


def test_tables_strict(connexion):
    with pytest.raises(sqlite3.IntegrityError):
        connexion.execute("INSERT INTO tentatives_connexion (cle, instant) VALUES ('k', 'pas-un-entier')")


def test_sql_injection_stocke_tel_quel(base):
    c, f, _, _ = base
    nom = "Robert'); DROP TABLE candidats;--"
    _candidat(c, f, nom, "X")
    assert c.execute("SELECT nom FROM candidats WHERE nom = ?", (nom,)).fetchone()[0] == nom


# --- Migrations depuis la version 1 jusqu'à la version courante (X5, F38, M9, conception 2.5 bis) -------------

SCHEMA_V1 = Path(__file__).parent / "donnees" / "schema_v1.sql"  # copie exacte de `git show 3dc5136:app/schema.sql`
MAGIQUE = b"\x89PNG\r\n\x1a\n"


def _base_v1(chemin, nom_formateur="Nom-Formateur-V1"):
    """Base telle que la version 1 l'a créée (schéma d'origine, `user_version = 1`), avec une valeur renseignée."""
    c = db.connecter(chemin)
    c.executescript(SCHEMA_V1.read_text(encoding="utf-8"))
    c.execute("PRAGMA user_version = 1")
    c.execute("UPDATE parametres SET nom_formateur = ?, organisme = 'Organisme-V1', case_signature_formateur = 0",
              (nom_formateur,))
    return c


def _sql_normalise(sql):
    """SQL de `sqlite_master` comparable d'un chemin à l'autre : sans `IF NOT EXISTS`, espaces réduits et ignorés
    autour des parenthèses et des virgules (`ALTER TABLE ADD COLUMN` recolle la colonne avec une autre mise en page)."""
    reduit = " ".join(re.sub(r"\bIF\s+NOT\s+EXISTS\b", " ", sql, flags=re.IGNORECASE).split())
    return re.sub(r" ?([(),]) ?", r"\1", reduit)


def _structure(c):
    """Colonnes (noms, types, notnull, défauts, clés), index et clés étrangères de chaque table ; déclencheurs et vues."""
    tables = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")]
    assert "images_entete" in tables and "parametres" in tables  # le parcours ne passe pas à vide
    resultat = {}
    for t in tables:
        colonnes = [tuple(r) for r in c.execute(f"PRAGMA table_xinfo({t})")]
        index = sorted(tuple(r)[1:] for r in c.execute(f"PRAGMA index_list({t})"))
        cles = sorted(tuple(r)[1:] for r in c.execute(f"PRAGMA foreign_key_list({t})"))
        resultat[t] = (colonnes, index, cles)
    resultat["__index__"] = sorted(r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'index'"))
    objets = sorted(
        (r[0], r[1], _sql_normalise(r[2]))
        for r in c.execute("SELECT type, name, sql FROM sqlite_master WHERE type IN ('trigger', 'view')")
    )
    assert objets  # au moins le déclencheur des appareils reconnus : la comparaison ne passe pas à vide
    resultat["__declencheurs_et_vues__"] = objets
    return resultat


def _png_stocke(n=100, magique=MAGIQUE):
    return (magique + b"\x00" * n)[:n]


def _insertions_invalides():
    """Le même jeu rejoué sur les deux chemins : chaque entrée doit lever `IntegrityError`."""
    ins = "INSERT INTO images_entete (nature, png, largeur, hauteur) VALUES (?, ?, ?, ?)"
    return [
        ("UPDATE parametres SET numero_declaration = ?", ("1" * 21,)),  # 21 caractères
        ("UPDATE parametres SET numero_declaration = ?", ("NDA 11 75 12345 75 xyz",)),  # 22 caractères, lettres et espaces
        ("UPDATE parametres SET contact_donnees = ?", ("c" * 201,)),
        ("UPDATE parametres SET contact_donnees = ?", (None,)),
        ("UPDATE parametres SET numero_declaration = ?", (None,)),
        ("UPDATE parametres SET cachet_sur_feuilles = ?", (2,)),
        (ins, ("photo", _png_stocke(), 10, 10)),
        (ins, ("logo", _png_stocke(1_200_001), 10, 10)),  # un octet de trop
        (ins, ("logo", _png_stocke(7), 10, 10)),  # trop court
        (ins, ("logo", b"\xff\xd8\xff\xe0" + b"\x00" * 100, 10, 10)),  # octets JPEG
        (ins, ("logo", _png_stocke(), 601, 10)),
        (ins, ("logo", _png_stocke(), 10, 601)),
        (ins, ("logo", _png_stocke(), 0, 10)),
        (ins, ("logo", _png_stocke(), 10, 0)),
        (ins, ("logo", None, 10, 10)),
    ] + _evaluations_invalides()


def _insertions_valides():
    ins = "INSERT INTO images_entete (nature, png, largeur, hauteur) VALUES (?, ?, ?, ?)"
    return [
        ("UPDATE parametres SET numero_declaration = ?", ("NDA 11 75 12345 75 x",)),  # 20 caractères, texte libre
        ("UPDATE parametres SET numero_declaration = ?", ("1" * 20,)),
        ("UPDATE parametres SET numero_declaration = ?", ("1234567890a",)),
        ("UPDATE parametres SET numero_declaration = ?", ("",)),
        ("UPDATE parametres SET contact_donnees = ?", ("c" * 200,)),
        ("UPDATE parametres SET contact_donnees = ?", ("12 rue Exemple, 75000 Ville",)),
        ("UPDATE parametres SET contact_donnees = ?", ("",)),
        ("UPDATE parametres SET cachet_sur_feuilles = ?", (1,)),
        (ins, ("logo", _png_stocke(8), 1, 1)),
        (ins, ("cachet", _png_stocke(1_200_000), 600, 600)),
    ] + _evaluations_valides()


# Évaluation (n° 4) : formations 101 et 102, candidats 201 (formation 101) et 202 (formation 102), évaluation
# préparée pour la 101 seulement. Chaque cas refusé ne viole qu'une contrainte (le témoin voisin est admis).
NOTES_1_5 = ("note_a", "note_b", "note_c", "note_d", "note_e", "note_f", "note_g")
NOTES_0_5 = ("note_h", "note_i", "note_j")
SQL_PARTICIPATION = "INSERT INTO participations_evaluation (formation_id, candidat_id) VALUES (?, ?)"
SQL_EVALUATION = "INSERT INTO evaluations (formation_id, jeton, version_questionnaire, close_le) VALUES (?, ?, ?, ?)"
SQL_EVALUATION_OUVERTE = (
    "INSERT INTO evaluations (formation_id, jeton, version_questionnaire, close_le, ouverte) VALUES (?, ?, ?, ?, ?)"
)


def _preparer_evaluation(c):
    # 103 et 104 : sans candidat ni évaluation, pour les témoins admis de la colonne `ouverte`.
    for f in (103, 104):
        c.execute("INSERT INTO formations (id, nom, date_debut, date_fin) VALUES (?, 'E', '2026-01-05', '2026-01-09')", (f,))
    for f, cand in ((101, 201), (102, 202)):
        c.execute("INSERT INTO formations (id, nom, date_debut, date_fin) VALUES (?, 'E', '2026-01-05', '2026-01-09')", (f,))
        c.execute("INSERT INTO candidats (id, formation_id, nom, prenom) VALUES (?, ?, 'N', 'P')", (cand, f))
    c.execute(SQL_EVALUATION, (101, "j" * 43, 1, None))


def _reponse(numero, **colonnes):
    """INSERT d'une réponse : identifiant unique, `satisfaction` renseignée sauf si le cas dit autre chose."""
    valeurs = {"id": numero.to_bytes(16, "big"), "formation_id": 101, "version_questionnaire": 1,
               "satisfaction": 3} | colonnes
    noms = ", ".join(valeurs)
    marques = ", ".join("?" * len(valeurs))
    return (f"INSERT INTO reponses_evaluation ({noms}) VALUES ({marques})", tuple(valeurs.values()))


def _evaluations_invalides():
    cas = [
        _reponse(1001, id=b"x" * 15),
        _reponse(1002, id=b"x" * 17),
        _reponse(1003, id="x" * 16),  # TEXT
        _reponse(1004, id=None),
        _reponse(1005, formation_id=102),  # aucune évaluation pour la formation 102
        _reponse(1006, version_questionnaire=2),
        _reponse(1007, suite="peut-être"),
        _reponse(1008, suite_precision="sans suite"),
        _reponse(1009, satisfaction=None),  # aucune réponse
        _reponse(1010, suite="oui", suite_precision="é" * 501),
        _reponse(1011, remarques="é" * 2001),
        _reponse(1012, satisfaction=0),
        _reponse(1013, satisfaction=6),
        (SQL_EVALUATION, (102, "k" * 42, 1, None)),
        (SQL_EVALUATION, (102, "k" * 44, 1, None)),
        (SQL_EVALUATION, (102, "k" * 43, 2, None)),
        (SQL_EVALUATION, (102, "k" * 43, 1, 0)),
        (SQL_EVALUATION, (102, "j" * 43, 1, None)),  # jeton déjà pris
        (SQL_EVALUATION, (101, "m" * 43, 1, None)),  # seconde évaluation de la formation
        (SQL_EVALUATION_OUVERTE, (102, "n" * 43, 1, None, 2)),
        (SQL_EVALUATION_OUVERTE, (102, "n" * 43, 1, None, -1)),
        (SQL_EVALUATION_OUVERTE, (102, "n" * 43, 1, None, None)),
        (SQL_EVALUATION_OUVERTE, (102, "n" * 43, 1, 1, 1)),  # close et ouverte
        ("UPDATE evaluations SET ouverte = 1 WHERE formation_id = ?", (104,)),  # ouvrir une close (témoins ci-dessous)
        (SQL_PARTICIPATION, (101, 202)),  # candidat d'une autre formation
        (SQL_PARTICIPATION, (102, 202)),  # formation sans évaluation
        (SQL_PARTICIPATION, (101, 999)),
        (SQL_PARTICIPATION, (101, 201)),  # seconde participation (la première est dans les valides)
    ]
    cas += [_reponse(1100 + i * 2 + j, **{n: v}) for i, n in enumerate(NOTES_1_5) for j, v in enumerate((0, 6))]
    cas += [_reponse(1200 + i * 2 + j, **{n: v}) for i, n in enumerate(NOTES_0_5) for j, v in enumerate((-1, 6))]
    return cas


def _evaluations_valides():
    cas = [
        (SQL_PARTICIPATION, (101, 201)),
        (SQL_EVALUATION_OUVERTE, (103, "o" * 43, 1, None, 1)),  # ouverte, non close
        (SQL_EVALUATION_OUVERTE, (104, "p" * 43, 1, 1, 0)),  # close, fermée
        _reponse(1, suite="oui", suite_precision="é" * 500),
        _reponse(2, suite="non", satisfaction=None),
        _reponse(3, satisfaction=None, remarques="é" * 2000),
        _reponse(4, satisfaction=1),
        _reponse(5, satisfaction=5),
        _reponse(6, satisfaction=None, note_j=0),  # « Sans objet » seul : une réponse
    ]
    cas += [_reponse(100 + i * 2 + j, satisfaction=None, **{n: v})
            for i, n in enumerate(NOTES_1_5) for j, v in enumerate((1, 5))]
    cas += [_reponse(200 + i * 2 + j, satisfaction=None, **{n: v})
            for i, n in enumerate(NOTES_0_5) for j, v in enumerate((0, 5))]
    return cas


SCHEMA_V3 = Path(__file__).parent / "donnees" / "schema_v3.sql"  # copie exacte de `git show 445b53b:app/schema.sql`
TABLES_EVALUATION = ("evaluations", "participations_evaluation", "reponses_evaluation")


def _base_v3(chemin):
    """Base telle que la version 1 en service l'a créée (`user_version = 3`)."""
    c = db.connecter(chemin)
    c.executescript(SCHEMA_V3.read_text(encoding="utf-8"))
    c.execute("PRAGMA user_version = 3")
    return c


SCHEMA_V4 = Path(__file__).parent / "donnees" / "schema_v4.sql"  # copie exacte de `git show 45a9637:app/schema.sql`


def _base_v4(chemin):
    """Base telle qu'EV1 à EV3 l'ont créée (`user_version = 4`, sans la colonne `ouverte`)."""
    c = db.connecter(chemin)
    c.executescript(SCHEMA_V4.read_text(encoding="utf-8"))
    c.execute("PRAGMA user_version = 4")
    return c


def _quatre_bases(tmp_path):
    neuve = db.connecter(tmp_path / "neuve.sqlite3")
    db.initialiser_schema(neuve)
    depuis_v1 = _base_v1(tmp_path / "v1.sqlite3")
    db.initialiser_schema(depuis_v1)
    depuis_v3 = _base_v3(tmp_path / "v3.sqlite3")
    db.initialiser_schema(depuis_v3)
    depuis_v4 = _base_v4(tmp_path / "v4.sqlite3")
    db.initialiser_schema(depuis_v4)
    return {"neuve": neuve, "depuis_v1": depuis_v1, "depuis_v3": depuis_v3, "depuis_v4": depuis_v4}


def _sql_des_tables_d_evaluation(c):
    """Texte complet (contraintes `CHECK` comprises, que les `PRAGMA` ne montrent pas)."""
    objets = [
        (r[0], _sql_normalise(r[1])) for r in c.execute(
            "SELECT name, sql FROM sqlite_master WHERE tbl_name IN (?, ?, ?) AND sql IS NOT NULL ORDER BY name",
            TABLES_EVALUATION,
        )
    ]
    assert len(objets) == 4  # trois tables et un index
    return objets


def _refus(c, cas):
    resultat = []
    for sql, params in cas:
        try:
            c.execute(sql, params)
            resultat.append(False)
        except sqlite3.IntegrityError:
            resultat.append(True)
    return resultat


def test_sql_normalise_ignore_if_not_exists_et_la_mise_en_page():
    assert _sql_normalise("CREATE TRIGGER if  not\nexists t\n    AFTER DELETE ON x") == "CREATE TRIGGER t AFTER DELETE ON x"


@pytest.mark.parametrize(
    "ecart",
    [
        ["DROP TRIGGER oubli_appareils_apres_reinitialisation",
         "CREATE TRIGGER autre AFTER DELETE ON candidats BEGIN SELECT 1; END"],
        ["DROP TRIGGER oubli_appareils_apres_reinitialisation",
         ("CREATE TRIGGER oubli_appareils_apres_reinitialisation AFTER UPDATE OF mdp_env_hash ON formateur "
          "BEGIN SELECT 1; END")],
        ["CREATE VIEW intruse AS SELECT 1"],
    ],
    ids=["declencheur-remplace", "corps-du-declencheur", "vue-en-plus"],
)
def test_structure_distingue_les_declencheurs_et_les_vues(tmp_path, ecart):
    a, b = db.connecter(tmp_path / "a.sqlite3"), db.connecter(tmp_path / "b.sqlite3")
    db.initialiser_schema(a)
    db.initialiser_schema(b)
    assert _structure(a) == _structure(b)  # témoin
    for sql in ecart:
        b.execute(sql)
    assert _structure(a) != _structure(b)


def test_base_neuve_vers_version_courante(tmp_path):
    db.preparer_base(tmp_path / "neuve.sqlite3")
    c = db.connecter(tmp_path / "neuve.sqlite3")
    assert c.execute("PRAGMA user_version").fetchone()[0] == db.VERSION_SCHEMA
    ligne = c.execute("SELECT * FROM parametres").fetchone()
    assert (ligne["numero_declaration"], ligne["cachet_sur_feuilles"], ligne["contact_donnees"]) == ("", 0, "")
    assert c.execute("SELECT count(*) FROM images_entete").fetchone()[0] == 0


def test_migration_v1_vers_version_courante_conserve_les_valeurs_et_pose_les_defauts(tmp_path):
    c = _base_v1(tmp_path / "v1.sqlite3")
    assert c.execute("PRAGMA user_version").fetchone()[0] == 1
    assert {"numero_declaration", "contact_donnees"}.isdisjoint(r[1] for r in c.execute("PRAGMA table_info(parametres)"))
    db.initialiser_schema(c)
    assert c.execute("PRAGMA user_version").fetchone()[0] == db.VERSION_SCHEMA
    ligne = c.execute("SELECT * FROM parametres").fetchone()
    assert (ligne["nom_formateur"], ligne["organisme"], ligne["case_signature_formateur"]) == ("Nom-Formateur-V1", "Organisme-V1", 0)
    assert (ligne["numero_declaration"], ligne["cachet_sur_feuilles"], ligne["contact_donnees"]) == ("", 0, "")
    assert c.execute("SELECT count(*) FROM images_entete").fetchone()[0] == 0
    assert not c.in_transaction


def test_migration_idempotente_et_donnees_des_autres_tables_conservees(tmp_path):
    c = _base_v1(tmp_path / "v1.sqlite3")
    f = _formation(c)
    _candidat(c, f)
    db.initialiser_schema(c)
    db.initialiser_schema(c)  # déjà en version courante : rien à faire
    assert c.execute("SELECT count(*) FROM candidats").fetchone()[0] == 1
    assert c.execute("SELECT count(*) FROM parametres").fetchone()[0] == 1


def test_les_deux_chemins_aboutissent_au_meme_schema_et_aux_memes_contraintes(tmp_path):
    bases = _quatre_bases(tmp_path)
    neuve = bases["neuve"]
    for c in bases.values():
        assert c.execute("PRAGMA user_version").fetchone()[0] == db.VERSION_SCHEMA
        assert _structure(c) == _structure(neuve)
        assert _sql_des_tables_d_evaluation(c) == _sql_des_tables_d_evaluation(neuve)
        _preparer_evaluation(c)
    cas, valides = _insertions_invalides(), _insertions_valides()
    for nom, c in bases.items():
        # Témoins d'abord : sans eux, un refus pourrait venir d'une préparation ratée.
        assert _refus(c, valides) == [False] * len(valides), nom
        refus = _refus(c, cas)
        assert [cas[i] for i, refuse in enumerate(refus) if not refuse] == [], nom


def test_colonnes_de_parametres_dans_le_meme_ordre_par_les_deux_chemins(tmp_path):
    neuve = db.connecter(tmp_path / "neuve.sqlite3")
    db.initialiser_schema(neuve)
    migree = _base_v1(tmp_path / "migree.sqlite3")
    db.initialiser_schema(migree)
    attendu = ["id", "nom_formateur", "organisme", "case_signature_formateur", "numero_declaration",
               "cachet_sur_feuilles", "contact_donnees"]
    for c in (neuve, migree):
        assert [r[1] for r in c.execute("PRAGMA table_xinfo(parametres)")] == attendu


def test_le_fichier_de_reference_v1_est_bien_la_version_1(tmp_path):
    c = _base_v1(tmp_path / "v1.sqlite3")
    colonnes = [r[1] for r in c.execute("PRAGMA table_info(parametres)")]
    assert colonnes == ["id", "nom_formateur", "organisme", "case_signature_formateur"]
    assert c.execute("SELECT count(*) FROM sqlite_master WHERE name = 'images_entete'").fetchone()[0] == 0


def test_echec_au_milieu_de_la_migration_annule_tout(tmp_path):
    c = _base_v1(tmp_path / "v1.sqlite3")
    c.execute("CREATE TABLE images_entete (intrus TEXT)")  # fait échouer le `CREATE TABLE` du script, après les deux `ALTER`
    with pytest.raises(sqlite3.OperationalError):
        db.initialiser_schema(c)
    assert not c.in_transaction
    assert c.execute("PRAGMA user_version").fetchone()[0] == 1
    assert [r[1] for r in c.execute("PRAGMA table_info(parametres)")] == [
        "id", "nom_formateur", "organisme", "case_signature_formateur"
    ]
    assert [r[1] for r in c.execute("PRAGMA table_info(images_entete)")] == ["intrus"]
    assert c.execute("SELECT nom_formateur FROM parametres").fetchone()[0] == "Nom-Formateur-V1"
    # Une seconde base, ouverte à part, voit le même état (rien n'est resté à moitié validé).
    autre = db.connecter(tmp_path / "v1.sqlite3")
    assert autre.execute("PRAGMA user_version").fetchone()[0] == 1
    assert {"numero_declaration", "contact_donnees", "cachet_sur_feuilles"}.isdisjoint(
        r[1] for r in autre.execute("PRAGMA table_info(parametres)"))


def test_echec_de_creation_du_schema_complet_annule_tout(tmp_path):
    c = db.connecter(tmp_path / "neuve.sqlite3")
    c.execute("CREATE TABLE candidats (intrus TEXT)")  # `IF NOT EXISTS` l'ignore ; une vue du même nom que formations échoue
    c.execute("CREATE VIEW formations AS SELECT 1")
    with pytest.raises(sqlite3.OperationalError):
        db.initialiser_schema(c)
    assert not c.in_transaction
    assert c.execute("PRAGMA user_version").fetchone()[0] == 0
    assert c.execute("SELECT count(*) FROM sqlite_master WHERE name IN ('parametres', 'images_entete')").fetchone()[0] == 0


def test_version_relue_sous_verrou(tmp_path):
    """Deux démarrages simultanés : le second, après l'attente du verrou, voit la version courante et ne migre pas."""
    chemin = tmp_path / "v1.sqlite3"
    c = _base_v1(chemin)
    db.initialiser_schema(db.connecter(chemin))  # l'autre processus a déjà migré

    class Perime:
        """Connexion dont la première lecture de `user_version` est périmée (valait 1 avant le verrou)."""

        def __init__(self, reelle):
            self._reelle, self._lue = reelle, False

        def execute(self, sql, *a):
            if sql == "PRAGMA user_version" and not self._lue:
                self._lue = True
                return self._reelle.execute("SELECT 1")
            return self._reelle.execute(sql, *a)

        def __getattr__(self, nom):
            return getattr(self._reelle, nom)

    db.initialiser_schema(Perime(c))  # sans relecture sous verrou : `ALTER TABLE` en double -> OperationalError
    assert c.execute("PRAGMA user_version").fetchone()[0] == db.VERSION_SCHEMA
    assert not c.in_transaction


def test_base_plus_recente_refusee_sans_rien_modifier(tmp_path):
    db.preparer_base(tmp_path / "x.sqlite3")
    c = db.connecter(tmp_path / "x.sqlite3")
    c.execute(f"PRAGMA user_version = {db.VERSION_SCHEMA + 1}")
    avant = _structure(c)
    with pytest.raises(db.ErreurBase):
        db.initialiser_schema(c)
    assert c.execute("PRAGMA user_version").fetchone()[0] == db.VERSION_SCHEMA + 1
    assert _structure(c) == avant


def test_suppression_de_l_image_efface_les_octets_du_fichier(tmp_path):
    """`secure_delete` : la valeur n'est plus retrouvée dans le fichier après suppression (droit d'effacement)."""
    chemin = tmp_path / "x.sqlite3"
    db.preparer_base(chemin)
    c = db.connecter(chemin)
    marque = b"MARQUE-SECRETE-D-IMAGE" * 5
    c.execute("INSERT INTO images_entete (nature, png, largeur, hauteur) VALUES ('logo', ?, 5, 5)", (MAGIQUE + marque,))
    c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    assert marque in chemin.read_bytes()
    c.execute("DELETE FROM images_entete WHERE nature = 'logo'")
    c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    assert marque not in chemin.read_bytes()


def test_instructions_decoupe_un_script_et_refuse_un_script_incomplet():
    assert db._instructions("-- c ; ici\nSELECT 1;\n\nSELECT 'a;b';\n-- fin\n") == ["-- c ; ici\nSELECT 1;\n", "\nSELECT 'a;b';\n"]
    with pytest.raises(db.ErreurBase):
        db._instructions("SELECT 1;\nSELECT 2")


# --- M8 : droits du dossier et du fichier de la base, synchronous = FULL -------------------------------------

def _mode(chemin) -> int:
    return chemin.stat().st_mode & 0o777


@pytest.mark.parametrize("masque", [0o022, 0o000, 0o077, 0o200])
def test_dossier_cree_en_700_quel_que_soit_l_umask(tmp_path, masque):
    chemin = tmp_path / "data" / "sous" / "x.sqlite3"
    ancien = os.umask(masque)
    try:
        db.preparer_base(chemin)
    finally:
        os.umask(ancien)
    assert _mode(chemin.parent) == 0o700
    assert _mode(chemin) == 0o600


def test_dossier_preexistant_non_modifie(tmp_path):
    dossier = tmp_path / "choisi"
    dossier.mkdir()
    os.chmod(dossier, 0o755)  # noqa: S103 - droits choisis par le test (dossier existant non modifié)
    db.preparer_base(dossier / "x.sqlite3")
    assert _mode(dossier) == 0o755  # choix de l'utilisateur : on ne touche pas aux droits d'un dossier existant


@pytest.mark.parametrize("mode", [0o644, 0o666, 0o640, 0o700])
def test_fichier_preexistant_ramene_a_600_avec_avertissement_sans_chemin(tmp_path, caplog, mode):
    chemin = tmp_path / "ancienne.sqlite3"
    chemin.touch()
    os.chmod(chemin, mode)
    db.preparer_base(chemin)
    assert _mode(chemin) == 0o600
    avertissements = [r for r in caplog.get_records("call") if r.levelno == logging.WARNING]
    assert len(avertissements) == 1
    texte = avertissements[0].getMessage()
    assert str(tmp_path) not in texte and "ancienne" not in texte and "sqlite3" not in texte


def test_fichier_deja_en_600_ou_400_sans_avertissement(tmp_path, caplog):
    chemin = tmp_path / "x.sqlite3"
    db.preparer_base(chemin)
    db.preparer_base(chemin)
    assert _mode(chemin) == 0o600
    assert not [r for r in caplog.get_records("call") if r.levelno == logging.WARNING]


def test_fichiers_wal_et_shm_pas_plus_ouverts_que_600(tmp_path):
    chemin = tmp_path / "x.sqlite3"
    ancien = os.umask(0o000)
    try:
        db.preparer_base(chemin)
        c = db.connecter(chemin)  # connexion ouverte : -wal et -shm existent
        c.execute("INSERT INTO formations (nom, date_debut, date_fin) VALUES ('F', '2026-01-05', '2026-01-09')")
        for suffixe in ("-wal", "-shm"):
            fichier = Path(str(chemin) + suffixe)
            assert fichier.exists()
            assert _mode(fichier) & 0o077 == 0
        c.close()
    finally:
        os.umask(ancien)


def test_synchronous_full_sur_une_connexion_de_connecter(connexion):
    assert connexion.execute("PRAGMA synchronous").fetchone()[0] == 2


def _connexion_avec_defaut_normal(monkeypatch):
    """Remplace `sqlite3.connect` : la connexion neuve a `synchronous = NORMAL` (défaut d'une autre compilation)
    et chaque instruction exécutée est enregistrée (espion)."""
    instructions: list[str] = []

    class Espion(sqlite3.Connection):
        def execute(self, sql, *a):
            instructions.append(sql)
            return super().execute(sql, *a)

    reelle = sqlite3.connect

    def fausse(*args, **kw):
        c = reelle(*args, factory=Espion, **kw)
        c.execute("PRAGMA synchronous = NORMAL")
        instructions.clear()
        return c

    monkeypatch.setattr(db.sqlite3, "connect", fausse)
    return instructions


def test_connecter_fixe_synchronous_full_meme_si_le_defaut_est_normal(tmp_path, monkeypatch):
    instructions = _connexion_avec_defaut_normal(monkeypatch)
    c = db.connecter(tmp_path / "x.sqlite3")
    try:
        assert c.execute("PRAGMA synchronous").fetchone()[0] == 2  # tuerait la mutation « ligne retirée »
        assert "PRAGMA synchronous = FULL" in instructions  # garde structurelle (la ligne figure bien dans connecter)
    finally:
        c.close()


# --- Migration n° 4 : évaluation (EV1) ------------------------------------------------------------------------


def test_le_fichier_de_reference_v3_est_bien_la_version_3(tmp_path):
    c = _base_v3(tmp_path / "v3.sqlite3")
    noms = {r[0] for r in c.execute("SELECT name FROM sqlite_master")}
    assert "appareils_reconnus" in noms and "oubli_appareils_apres_reinitialisation" in noms
    assert noms.isdisjoint(TABLES_EVALUATION)


def test_migration_v3_vers_version_courante_conserve_les_donnees_et_le_declencheur(tmp_path):
    c = _base_v3(tmp_path / "v3.sqlite3")
    f = _formation(c)
    cand = _candidat(c, f)
    _emarge(c, f, _dj(c, f), cand)
    c.execute(
        "INSERT INTO formateur (id, identifiant, mot_de_passe_hash, mdp_env_hash) VALUES (1, 'formateur', ?, ?)",
        (HASH, HASH),
    )
    c.execute("INSERT INTO appareils_reconnus (jeton_hash, formateur_id, expire_le) VALUES (?, 1, 2)", ("h" * 64,))
    tables = ("formations", "demi_journees", "candidats", "emargements", "formateur", "appareils_reconnus")
    avant = {t: [tuple(r) for r in c.execute(f"SELECT * FROM {t}")] for t in tables}
    assert all(avant.values())
    db.initialiser_schema(c)
    assert c.execute("PRAGMA user_version").fetchone()[0] == db.VERSION_SCHEMA
    assert {t: [tuple(r) for r in c.execute(f"SELECT * FROM {t}")] for t in tables} == avant
    for table in TABLES_EVALUATION:
        assert c.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0
    c.execute("UPDATE formateur SET mdp_env_hash = ?", (HASH + "x",))
    assert c.execute("SELECT count(*) FROM appareils_reconnus").fetchone()[0] == 0


def test_echec_de_la_migration_4_annule_tout(tmp_path):
    c = _base_v3(tmp_path / "v3.sqlite3")
    c.execute("CREATE TABLE reponses_evaluation (intrus TEXT)")  # échoue après la création des deux autres tables
    with pytest.raises(sqlite3.OperationalError):
        db.initialiser_schema(c)
    assert not c.in_transaction
    assert c.execute("PRAGMA user_version").fetchone()[0] == 3
    noms = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert noms.isdisjoint({"evaluations", "participations_evaluation"})


# --- Migration n° 5 : ouverture par le formateur (EV1c) -----------------------------------------------------


def test_le_fichier_de_reference_v4_est_bien_la_version_4(tmp_path):
    c = _base_v4(tmp_path / "v4.sqlite3")
    colonnes = [r[1] for r in c.execute("PRAGMA table_xinfo(evaluations)")]
    assert colonnes == ["formation_id", "jeton", "version_questionnaire", "close_le"]


def test_migration_4_vers_5_conserve_evaluation_participation_et_reponse(tmp_path):
    c = _base_v4(tmp_path / "v4.sqlite3")
    _preparer_evaluation(c)
    c.execute(SQL_EVALUATION, (102, "k" * 43, 1, 1_800_000_000))  # une évaluation close
    c.execute(SQL_PARTICIPATION, (101, 201))
    sql, params = _reponse(1, suite="oui", remarques="Texte-v4")
    c.execute(sql, params)
    tables = ("formations", "candidats", "participations_evaluation", "reponses_evaluation")
    avant = {t: [tuple(r) for r in c.execute(f"SELECT * FROM {t} ORDER BY 1, 2")] for t in tables}
    evaluations_avant = [tuple(r) for r in c.execute("SELECT * FROM evaluations ORDER BY formation_id")]
    assert all(avant.values()) and len(evaluations_avant) == 2
    db.initialiser_schema(c)
    assert c.execute("PRAGMA user_version").fetchone()[0] == db.VERSION_SCHEMA
    assert {t: [tuple(r) for r in c.execute(f"SELECT * FROM {t} ORDER BY 1, 2")] for t in tables} == avant
    apres = [tuple(r) for r in c.execute("SELECT * FROM evaluations ORDER BY formation_id")]
    assert apres == [(*ligne, 0) for ligne in evaluations_avant]  # fermées (ouverte = 0), le reste inchangé
    assert [r[1] for r in c.execute("PRAGMA table_xinfo(evaluations)")][-1] == "ouverte"


def test_echec_de_la_migration_5_laisse_la_version_4(tmp_path):
    c = _base_v4(tmp_path / "v4.sqlite3")
    c.execute("ALTER TABLE evaluations ADD COLUMN ouverte TEXT")  # fait échouer le `ADD COLUMN` du script
    with pytest.raises(sqlite3.OperationalError):
        db.initialiser_schema(c)
    assert not c.in_transaction
    assert c.execute("PRAGMA user_version").fetchone()[0] == 4


@pytest.fixture(params=["neuve", "depuis_v1", "depuis_v3", "depuis_v4"])
def base_evaluation(tmp_path, request):
    c = _quatre_bases(tmp_path)[request.param]
    _preparer_evaluation(c)
    return c


def test_colonnes_des_reponses_et_des_participations_sans_candidat_ni_date(base_evaluation):
    c = base_evaluation
    assert [r[1] for r in c.execute("PRAGMA table_xinfo(participations_evaluation)")] == ["formation_id", "candidat_id"]
    assert [r[1] for r in c.execute("PRAGMA table_xinfo(reponses_evaluation)")] == [
        "id", "formation_id", "version_questionnaire", "suite", "suite_precision", "satisfaction",
        *NOTES_1_5, *NOTES_0_5, "remarques",
    ]
    cles = {r[2] for r in c.execute("PRAGMA foreign_key_list(reponses_evaluation)")}
    assert cles == {"evaluations"}


@pytest.mark.parametrize("table", ["participations_evaluation", "reponses_evaluation"])
def test_aucun_rowid(base_evaluation, table):
    with pytest.raises(sqlite3.OperationalError):
        base_evaluation.execute(f"SELECT rowid FROM {table}")


def test_cascade_formation_vers_evaluation_participations_et_reponses(base_evaluation):
    c = base_evaluation
    c.execute(SQL_PARTICIPATION, (101, 201))
    c.execute(*_reponse(1))
    for table in TABLES_EVALUATION:
        assert c.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 1
    c.execute("DELETE FROM formations WHERE id = 101")
    for table in TABLES_EVALUATION:
        assert c.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0, table


def test_suppression_d_un_candidat_retire_la_participation_pas_la_reponse(base_evaluation):
    c = base_evaluation
    c.execute(SQL_PARTICIPATION, (101, 201))
    c.execute(*_reponse(1))
    c.execute("DELETE FROM candidats WHERE id = 201")
    assert c.execute("SELECT count(*) FROM participations_evaluation").fetchone()[0] == 0
    assert c.execute("SELECT count(*) FROM reponses_evaluation").fetchone()[0] == 1


def test_suppression_directe_d_une_evaluation_emporte_participations_et_reponses(base_evaluation):
    """Test structurel : à la purge, la participation part aussi par la cascade des candidats, qui masque celle de
    l'évaluation. Aucune route ne supprime une évaluation seule ; le SQL direct sépare les deux chemins."""
    c = base_evaluation
    c.execute(SQL_EVALUATION, (102, "k" * 43, 1, None))  # témoin
    c.execute(SQL_PARTICIPATION, (101, 201))
    c.execute(SQL_PARTICIPATION, (102, 202))
    c.execute(*_reponse(1))
    c.execute(*_reponse(2, formation_id=102))
    c.execute("DELETE FROM evaluations WHERE formation_id = 101")
    for table in TABLES_EVALUATION:
        assert [r[0] for r in c.execute(f"SELECT formation_id FROM {table}")] == [102], table
    assert c.execute("SELECT count(*) FROM formations WHERE id = 101").fetchone()[0] == 1
    assert c.execute("SELECT count(*) FROM candidats WHERE id = 201").fetchone()[0] == 1
