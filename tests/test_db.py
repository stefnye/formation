import sqlite3

import pytest

from app import db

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
    assert connexion.execute("PRAGMA user_version").fetchone()[0] == 1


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
    assert connexion.execute("PRAGMA user_version").fetchone()[0] == 1
    assert connexion.execute("SELECT count(*) FROM parametres").fetchone()[0] == 1


def test_base_plus_recente_refusee(connexion):
    connexion.execute("PRAGMA user_version = 2")
    with pytest.raises(db.ErreurBase):
        db.initialiser_schema(connexion)


def test_fichier_base_droits_600(configuration):
    import os, stat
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
