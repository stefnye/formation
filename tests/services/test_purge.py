"""Purge des formations échues (étape 6, P1 ; conception 14, G1 à G6, G10, G12, G14, G16).

Chaque test vise une protection précise : voir le tableau de mutations du rapport de la tâche P1.
`hygiene_sortie` est active (autouse de `tests/services/conftest.py`).
"""

from __future__ import annotations

import dataclasses
import logging
import sqlite3
import threading
import time
from datetime import date, datetime, timezone

import pytest

from app import db
from app.modeles import candidats as modele_candidats
from app.modeles import evaluations
from app.securite.limitation import CONSERVATION_SECONDES
from app.services import purge
from tests.conftest import (
    FORMATION_PURGEE_TEST,
    MARQUEUR_PURGE_OCTETS,
    NOM_PURGE_TEST,
    PRECISION_TEST,
    PRENOM_PURGE_TEST,
    REMARQUE_TEST,
)

AUJOURD_HUI = date(2026, 12, 17)  # seuil : 2021-12-17
MAINTENANT = int(datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc).timestamp())
PNG = b"\x89PNG\r\n\x1a\n"
TABLES_FORMATION = ("formations", "demi_journees", "jetons_qr", "candidats", "emargements")
MESSAGE_ECHEC = "Purge automatique en échec (OperationalError) : nouvelle tentative dans l'heure."
MESSAGE_VIDAGE = "Vidage du journal de la base incomplet : nouvelle tentative dans l'heure."


CANDIDATS_HOMONYMES = ((NOM_PURGE_TEST, PRENOM_PURGE_TEST), (NOM_PURGE_TEST + "2", PRENOM_PURGE_TEST))


def ajouter_formation(c, date_fin: str, nom: str = FORMATION_PURGEE_TEST, candidats=CANDIDATS_HOMONYMES,
                      signature: bytes = b"SIGNATURE-PURGE"):
    """Formation avec une demi-journée, son jeton, des candidats ayant tous émargé. Renvoie les identifiants."""
    formation_id = c.execute(
        "INSERT INTO formations (nom, date_debut, date_fin) VALUES (?, ?, ?)", (nom, date_fin, date_fin)
    ).lastrowid
    seance_id = c.execute(
        "INSERT INTO demi_journees (formation_id, date, creneau, heure_debut) VALUES (?, ?, 'matin', '09:00')",
        (formation_id, date_fin),
    ).lastrowid
    c.execute(
        "INSERT INTO jetons_qr (demi_journee_id, jeton, cree_le) VALUES (?, ?, 1)", (seance_id, f"{seance_id:043d}")
    )
    candidats_ids = []
    for nom_candidat, prenom in candidats:
        candidat_id = c.execute(
            "INSERT INTO candidats (formation_id, nom, prenom) VALUES (?, ?, ?)", (formation_id, nom_candidat, prenom)
        ).lastrowid
        candidats_ids.append(candidat_id)
        c.execute(
            "INSERT INTO emargements (formation_id, demi_journee_id, candidat_id, signature_png, signe_le, mode) "
            "VALUES (?, ?, ?, ?, 1000, 'qr')",
            (formation_id, seance_id, candidat_id, PNG + signature + b"\0" * 60),
        )
    return {"formation": formation_id, "seance": seance_id, "candidats": candidats_ids}


def lignes(c, table: str, colonne: str | None = None, valeur: int | None = None) -> list[tuple]:
    """Contenu d'une table (noms de table fixes des tests, jamais une entrée)."""
    requetes = {
        ("formations", None): "SELECT * FROM formations ORDER BY id",
        ("formations", "id"): "SELECT * FROM formations WHERE id = ? ORDER BY id",
        ("demi_journees", "formation_id"): "SELECT * FROM demi_journees WHERE formation_id = ? ORDER BY id",
        ("jetons_qr", "demi_journee_id"): "SELECT * FROM jetons_qr WHERE demi_journee_id = ? ORDER BY id",
        ("candidats", "formation_id"): "SELECT * FROM candidats WHERE formation_id = ? ORDER BY id",
        ("emargements", "formation_id"): "SELECT * FROM emargements WHERE formation_id = ? ORDER BY id",
        ("parametres", None): "SELECT * FROM parametres",
        ("images_entete", None): "SELECT * FROM images_entete ORDER BY nature",
        ("formateur", None): "SELECT * FROM formateur",
        ("sessions", None): "SELECT jeton_hash FROM sessions ORDER BY jeton_hash",
        ("tentatives_connexion", None): "SELECT cle, instant FROM tentatives_connexion ORDER BY id",
        ("candidats", None): "SELECT * FROM candidats ORDER BY id",
    }
    requete = requetes[(table, colonne)]
    parametres = () if valeur is None else (valeur,)
    return [tuple(ligne) for ligne in c.execute(requete, parametres).fetchall()]


def ajouter_formateur(c):
    c.execute(
        "INSERT INTO formateur (id, identifiant, mot_de_passe_hash, doit_changer_mdp, mdp_env_hash) "
        "VALUES (1, 'formateur-x', '$argon2id$v=19$aaa', 0, '$argon2id$v=19$bbb')"
    )


def ajouter_session(c, nom: str, expire_le: int, kiosque: int | None = None):
    c.execute(
        "INSERT INTO sessions (jeton_hash, formateur_id, csrf, cree_le, derniere_activite, expire_le, "
        "kiosque_demi_journee_id) VALUES (?, 1, 'c', 1, 1, ?, ?)",
        (nom, expire_le, kiosque),
    )


@pytest.fixture
def base(connexion):
    return connexion


# --- 2. Frontière, voisine intacte, tables du responsable de traitement --------------------------
class TestCritere:
    def test_frontiere_au_jour_pres(self, base):
        veille = ajouter_formation(base, "2021-12-16", "Veille")
        pile = ajouter_formation(base, "2021-12-17", "Pile")
        recente = ajouter_formation(base, "2026-12-17", "Recente")
        resultat = purge.purger(base, AUJOURD_HUI, MAINTENANT)
        restantes = {ligne[1] for ligne in lignes(base, "formations")}
        assert restantes == {"Pile", "Recente"}  # `<` et non `<=` : le jour anniversaire est conservé
        assert resultat.formations == 1
        assert lignes(base, "formations", "id", veille["formation"]) == []
        assert lignes(base, "formations", "id", pile["formation"]) and lignes(base, "formations", "id", recente["formation"])

    def test_rien_a_supprimer(self, base):
        ajouter_formation(base, "2026-01-01")
        resultat = purge.purger(base, AUJOURD_HUI, MAINTENANT)
        assert (resultat.formations, resultat.sessions, resultat.tentatives) == (0, 0, 0)

    def test_cascade_complete_et_voisine_homonyme_intacte(self, base):
        purgee = ajouter_formation(base, "2021-01-01", "Purgee", CANDIDATS_HOMONYMES)
        voisine = ajouter_formation(base, "2026-06-01", "Voisine", CANDIDATS_HOMONYMES)  # mêmes noms de candidats
        avant = {
            "demi_journees": lignes(base, "demi_journees", "formation_id", voisine["formation"]),
            "jetons_qr": lignes(base, "jetons_qr", "demi_journee_id", voisine["seance"]),
            "candidats": lignes(base, "candidats", "formation_id", voisine["formation"]),
            "emargements": lignes(base, "emargements", "formation_id", voisine["formation"]),
            "formations": lignes(base, "formations", "id", voisine["formation"]),
        }
        assert all(avant.values())
        resultat = purge.purger(base, AUJOURD_HUI, MAINTENANT)
        assert resultat.formations == 1  # lignes directes, pas les lignes en cascade
        assert lignes(base, "formations", "id", purgee["formation"]) == []
        assert lignes(base, "demi_journees", "formation_id", purgee["formation"]) == []
        assert lignes(base, "jetons_qr", "demi_journee_id", purgee["seance"]) == []
        assert lignes(base, "candidats", "formation_id", purgee["formation"]) == []
        assert lignes(base, "emargements", "formation_id", purgee["formation"]) == []
        assert lignes(base, "demi_journees", "formation_id", voisine["formation"]) == avant["demi_journees"]
        assert lignes(base, "jetons_qr", "demi_journee_id", voisine["seance"]) == avant["jetons_qr"]
        assert lignes(base, "candidats", "formation_id", voisine["formation"]) == avant["candidats"]
        assert lignes(base, "emargements", "formation_id", voisine["formation"]) == avant["emargements"]
        assert lignes(base, "formations", "id", voisine["formation"]) == avant["formations"]

    def test_donnees_du_responsable_de_traitement_intactes(self, base):
        ajouter_formateur(base)
        base.execute(
            "UPDATE parametres SET nom_formateur = 'N', organisme = 'O', numero_declaration = '123', "
            "cachet_sur_feuilles = 1, contact_donnees = 'c@exemple.invalid' WHERE id = 1"
        )
        base.execute("INSERT INTO images_entete (nature, png, largeur, hauteur) VALUES ('logo', ?, 5, 5)", (PNG + b"L",))
        base.execute("INSERT INTO images_entete (nature, png, largeur, hauteur) VALUES ('cachet', ?, 6, 6)", (PNG + b"C",))
        ajouter_formation(base, "2020-01-01")
        avant = [lignes(base, t) for t in ("parametres", "images_entete", "formateur")]
        version = base.execute("PRAGMA user_version").fetchone()[0]
        assert purge.purger(base, AUJOURD_HUI, MAINTENANT).formations == 1
        assert [lignes(base, t) for t in ("parametres", "images_entete", "formateur")] == avant
        assert all(avant) and base.execute("PRAGMA user_version").fetchone()[0] == version


# --- 3. Fuseau ---------------------------------------------------------------------------------
class TestFuseau:
    def test_minuit_de_paris_avant_minuit_utc(self, base, configuration, horloge_figee):
        ajouter_formation(base, "2021-12-16")
        horloge_figee(datetime(2026, 12, 16, 23, 30, tzinfo=timezone.utc))  # 2026-12-17 00:30 à Paris
        assert purge.executer(configuration.chemin_base).formations == 1
        assert lignes(base, "formations") == []

    def test_veille_a_paris_ne_supprime_pas(self, base, configuration, horloge_figee):
        ajouter_formation(base, "2021-12-16")
        horloge_figee(datetime(2026, 12, 16, 22, 30, tzinfo=timezone.utc))  # 23:30 à Paris
        assert purge.executer(configuration.chemin_base).formations == 0
        assert len(lignes(base, "formations")) == 1


# --- 4. Sessions et tentatives -----------------------------------------------------------------
class TestNettoyageTechnique:
    def test_sessions(self, base):
        ajouter_formateur(base)
        ajouter_session(base, "expiree", MAINTENANT - 1)
        ajouter_session(base, "pile", MAINTENANT)  # `expire_le == maintenant` : conservée, comme `sessions.creer`
        ajouter_session(base, "valide", MAINTENANT + 3600)
        resultat = purge.purger(base, AUJOURD_HUI, MAINTENANT)
        assert [ligne[0] for ligne in lignes(base, "sessions")] == ["pile", "valide"]
        assert resultat.sessions == 1

    def test_tentatives(self, base):
        base.executemany(
            "INSERT INTO tentatives_connexion (cle, instant) VALUES (?, ?)",
            [("ancienne", MAINTENANT - CONSERVATION_SECONDES - 1), ("pile", MAINTENANT - CONSERVATION_SECONDES),
             ("limite", MAINTENANT - CONSERVATION_SECONDES + 1), ("recente", MAINTENANT)],
        )
        resultat = purge.purger(base, AUJOURD_HUI, MAINTENANT)
        assert [ligne[0] for ligne in lignes(base, "tentatives_connexion")] == ["limite", "recente"]
        assert resultat.tentatives == 2

    def test_session_kiosque_d_une_seance_purgee_supprimee_session_normale_conservee(self, base):
        ajouter_formateur(base)
        purgee = ajouter_formation(base, "2021-01-01", "Purgee")
        gardee = ajouter_formation(base, "2026-06-01", "Gardee")
        ajouter_session(base, "kiosque-purge", MAINTENANT + 3600, purgee["seance"])
        ajouter_session(base, "kiosque-garde", MAINTENANT + 3600, gardee["seance"])
        ajouter_session(base, "normale", MAINTENANT + 3600)
        purge.purger(base, AUJOURD_HUI, MAINTENANT)
        assert [ligne[0] for ligne in lignes(base, "sessions")] == ["kiosque-garde", "normale"]


# --- 5. Atomicité et lecture avant écriture -----------------------------------------------------
class TestAtomicite:
    def test_un_delete_refuse_annule_tout(self, base):
        ajouter_formateur(base)
        ajouter_formation(base, "2020-01-01")
        ajouter_session(base, "expiree", MAINTENANT - 1)
        base.execute("INSERT INTO tentatives_connexion (cle, instant) VALUES ('vieille', 1)")

        def refuser(action, arg1, arg2, base_de_donnees, declencheur):
            if action == sqlite3.SQLITE_DELETE and arg1 == "tentatives_connexion":
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK

        base.set_authorizer(refuser)
        with pytest.raises(sqlite3.DatabaseError):
            purge.purger(base, AUJOURD_HUI, MAINTENANT)
        base.set_authorizer(None)
        assert len(lignes(base, "formations")) == 1  # rien n'a été validé
        assert len(lignes(base, "candidats")) == 2
        assert [ligne[0] for ligne in lignes(base, "sessions")] == ["expiree"]
        assert not base.in_transaction

    def test_begin_immediate_puis_aucune_lecture_avant_le_delete(self, base):
        ajouter_formation(base, "2020-01-01")
        instructions: list[str] = []
        base.set_trace_callback(instructions.append)
        purge.purger(base, AUJOURD_HUI, MAINTENANT)
        base.set_trace_callback(None)
        premier_delete = next(i for i, texte in enumerate(instructions) if texte.lstrip().upper().startswith("DELETE"))
        avant = [texte.upper() for texte in instructions[:premier_delete]]
        assert "BEGIN IMMEDIATE" in avant
        assert not any("FROM FORMATIONS" in texte for texte in avant)  # pas de SELECT puis DELETE (vérifier puis écrire)
        # les trois DELETE sont dans la même transaction, avant le COMMIT
        commit = next(i for i, texte in enumerate(instructions) if texte.strip().upper() == "COMMIT")
        suppressions = [i for i, texte in enumerate(instructions) if texte.lstrip().upper().startswith("DELETE")]
        assert len(suppressions) >= 3 and max(suppressions) < commit


# --- 6. Préconditions --------------------------------------------------------------------------
class TestPreconditions:
    def test_sans_cles_etrangeres_refus_et_les_orphelins_seraient_reels(self, base):
        purgee = ajouter_formation(base, "2020-01-01")
        base.execute("PRAGMA foreign_keys = OFF")
        with pytest.raises(RuntimeError, match="Connexion non conforme pour la purge"):
            purge.purger(base, AUJOURD_HUI, MAINTENANT)
        assert len(lignes(base, "formations")) == 1 and len(lignes(base, "candidats")) == 2
        # Contrôle : sans la précondition, la même suppression laisserait des candidats orphelins.
        base.execute("DELETE FROM formations WHERE id = ?", (purgee["formation"],))
        assert len(lignes(base, "candidats", "formation_id", purgee["formation"])) == 2

    @pytest.mark.parametrize("valeur", ["OFF", "FAST"])  # FAST se lit 2 : effacement partiel seulement
    def test_secure_delete_different_de_1_refuse(self, base, valeur):
        ajouter_formation(base, "2020-01-01")
        base.execute(f"PRAGMA secure_delete = {valeur}")  # constante du test, jamais une entrée
        with pytest.raises(RuntimeError, match="Connexion non conforme pour la purge"):
            purge.purger(base, AUJOURD_HUI, MAINTENANT)
        assert len(lignes(base, "formations")) == 1

    def test_secure_delete_fast_laisse_les_octets_d_une_signature_reelle(self, base, configuration):
        """Contrôle de `[FAST]` : sans `purger`, FAST libère les pages de débordement sans les remettre à zéro."""
        chemin = configuration.chemin_base
        purgee = _preparer_octets(base)  # signature de 20 000 octets
        base.execute("PRAGMA secure_delete = FAST")
        assert base.execute("PRAGMA secure_delete").fetchone()[0] == 2
        base.execute("BEGIN IMMEDIATE")
        base.execute("DELETE FROM formations WHERE id = ?", (purgee["formation"],))
        base.execute("COMMIT")
        base.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        assert lignes(base, "formations") == [] and lignes(base, "emargements", "formation_id", purgee["formation"]) == []
        assert _occurrences(_octets(chemin)[0]) >= 4  # le refus protège d'un cas réel : la suite reste dans le fichier


# --- 7. Octets ---------------------------------------------------------------------------------
SUITE_SIGNATURE = b"SUITE-OCTETS-SIGNATURE-PURGE-0123456789"


def _octets(chemin) -> tuple[bytes, bytes]:
    wal = chemin.with_name(chemin.name + "-wal")
    return chemin.read_bytes(), wal.read_bytes() if wal.exists() else b""


TAILLE_SIGNATURE = 20_000  # forme réelle d'une signature de canvas : plus de quatre pages de 4096 o (pages de débordement)
TRAILING = b"\0" * 60  # complément ajouté par `ajouter_formation` après la signature


def _signature_realiste() -> bytes:
    """Octets écrits à la main : `ajouter_formation` ajoute l'en-tête PNG puis ce corps puis 60 octets nuls."""
    corps = TAILLE_SIGNATURE - len(PNG) - len(TRAILING)
    return (SUITE_SIGNATURE * (corps // len(SUITE_SIGNATURE) + 1))[:corps]


def _preparer_octets(c):
    """Formation échue dont la signature mesure 20 000 octets ; renvoie ses identifiants."""
    ids = ajouter_formation(
        c, "2020-01-01", "Purgee", ((MARQUEUR_PURGE_OCTETS, PRENOM_PURGE_TEST),), signature=_signature_realiste()
    )
    stockee = c.execute("SELECT length(signature_png) FROM emargements").fetchone()[0]
    assert stockee == TAILLE_SIGNATURE  # le scénario porte bien la taille visée
    return ids


def _occurrences(contenu: bytes) -> int:
    return contenu.count(SUITE_SIGNATURE)


class TestOctets:
    @pytest.mark.parametrize("avec_point_de_controle", [True, False], ids=["fichier_principal", "journal_wal"])
    def test_marqueur_absent_des_deux_fichiers(self, base, configuration, avec_point_de_controle):
        chemin = configuration.chemin_base
        _preparer_octets(base)
        if avec_point_de_controle:
            base.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        principal, wal = _octets(chemin)
        present = principal if avec_point_de_controle else wal
        assert MARQUEUR_PURGE_OCTETS.encode() in present
        assert _occurrences(present) >= 4  # le scénario couvre plusieurs pages (débordement)
        resultat = purge.purger(base, AUJOURD_HUI, MAINTENANT)
        assert resultat.vidage_complet is True
        for contenu in _octets(chemin):
            assert MARQUEUR_PURGE_OCTETS.encode() not in contenu
            assert _occurrences(contenu) == 0

    def test_lecteur_ouvert_vidage_incomplet_et_avertissement(self, base, configuration, monkeypatch, caplog):
        chemin = configuration.chemin_base
        _preparer_octets(base)
        base.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        assert _occurrences(_octets(chemin)[0]) >= 4
        lecteur = db.connecter(chemin)
        lecteur.execute("BEGIN")
        lecteur.execute("SELECT count(*) FROM formations").fetchone()  # snapshot ouvert : le journal ne peut être tronqué
        connecter = db.connecter

        def sans_attente(c):
            connexion = connecter(c)
            connexion.execute("PRAGMA busy_timeout = 0")
            return connexion

        monkeypatch.setattr(db, "connecter", sans_attente)
        try:
            resultat = purge.executer(chemin)
            assert resultat.formations == 1 and resultat.vidage_complet is False
            avertissements = [r for r in caplog.get_records("call") if r.levelno == logging.WARNING]
            assert [r.getMessage() for r in avertissements] == [MESSAGE_VIDAGE]
            assert purge.vider_journal(chemin) is False  # relance du seul point de contrôle : toujours bloqué
        finally:
            lecteur.execute("ROLLBACK")
            lecteur.close()
        assert purge.vider_journal(chemin) is True
        for contenu in _octets(chemin):
            assert MARQUEUR_PURGE_OCTETS.encode() not in contenu
            assert _occurrences(contenu) == 0

    def test_point_de_controle_meme_sans_formation_purgee(self, base, configuration):
        """G12 : les suppressions de la journée (candidat supprimé) quittent aussi le journal."""
        chemin = configuration.chemin_base
        ajouter_formation(
            base, "2026-06-01", "Gardee", ((MARQUEUR_PURGE_OCTETS, PRENOM_PURGE_TEST),), signature=_signature_realiste()
        )
        assert sum(_occurrences(contenu) for contenu in _octets(chemin)) >= 4
        base.execute("DELETE FROM emargements")
        base.execute("DELETE FROM candidats")
        assert purge.purger(base, AUJOURD_HUI, MAINTENANT).formations == 0
        for contenu in _octets(chemin):
            assert MARQUEUR_PURGE_OCTETS.encode() not in contenu
            assert _occurrences(contenu) == 0


# --- 7 bis. Délai du point de contrôle (I3, M5) ---------------------------------------------------
def _attendre_ecriture_pendant_vidage(chemin) -> tuple[float, object]:
    """Un lecteur ouvert bloque le point de contrôle ; une écriture lancée 0,1 s après le début de la purge est
    chronométrée. Renvoie (durée de l'écriture, résultat de la purge)."""
    lecteur = db.connecter(chemin)
    lecteur.execute("BEGIN")
    lecteur.execute("SELECT count(*) FROM formations").fetchone()
    sortie: list = []
    fil = threading.Thread(target=lambda: sortie.append(purge.executer(chemin)))
    try:
        fil.start()
        time.sleep(0.1)
        ecrivain = db.connecter(chemin)
        debut = time.monotonic()
        with db.transaction(ecrivain):
            ecrivain.execute("UPDATE parametres SET nom_formateur = nom_formateur")
        duree = time.monotonic() - debut
        ecrivain.close()
        fil.join(timeout=15)
    finally:
        lecteur.execute("ROLLBACK")
        lecteur.close()
    return duree, sortie[0]


class TestDelaiPointDeControle:
    def test_ecriture_concurrente_n_attend_pas_le_point_de_controle(self, base, configuration):
        chemin = configuration.chemin_base
        _preparer_octets(base)
        base.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        duree, resultat = _attendre_ecriture_pendant_vidage(chemin)
        assert duree < 1.0  # ~0,2 s avec le réglage, ~4,9 s sans
        assert resultat.formations == 1 and resultat.vidage_complet is False
        assert lignes(base, "formations") == []  # la suppression est faite malgré le lecteur
        assert purge.vider_journal(chemin) is True  # la reprise termine le vidage
        for contenu in _octets(chemin):
            assert _occurrences(contenu) == 0

    def test_la_suppression_garde_son_delai_de_5_s(self, base, configuration):
        """Un écrivain tient le verrou 0,7 s : la suppression (BEGIN IMMEDIATE) doit l'attendre, pas échouer."""
        chemin = configuration.chemin_base
        ajouter_formation(base, "2020-01-01", "Echue")
        voisin = db.connecter(chemin)
        voisin.execute("BEGIN IMMEDIATE")
        sortie: list = []
        fil = threading.Thread(target=lambda: sortie.append(purge.executer(chemin)))
        fil.start()
        time.sleep(0.7)
        voisin.execute("COMMIT")
        voisin.close()
        fil.join(timeout=15)
        assert sortie and sortie[0] is not None and sortie[0].formations == 1  # 200 ms aurait fait échouer la purge
        assert lignes(base, "formations") == []

    def test_delai_court_pose_apres_le_commit_de_la_suppression(self, base):
        ajouter_formation(base, "2020-01-01", "Echue")
        instructions: list[str] = []
        base.set_trace_callback(instructions.append)
        purge.purger(base, AUJOURD_HUI, MAINTENANT)
        base.set_trace_callback(None)
        rangs = {i: n for n, i in enumerate(instructions)}
        assert "COMMIT" in rangs and "PRAGMA busy_timeout = 200" in rangs
        assert rangs["COMMIT"] < rangs["PRAGMA busy_timeout = 200"] < rangs["PRAGMA wal_checkpoint(TRUNCATE)"]


# --- 8. Concurrence ----------------------------------------------------------------------------
def test_deux_purges_et_une_signature_simultanees(configuration):
    chemin = configuration.chemin_base
    db.preparer_base(chemin)
    prep = db.connecter(chemin)
    for numero in range(3):
        ajouter_formation(prep, f"2020-01-0{numero + 1}", f"Echue {numero}")
    gardee = ajouter_formation(prep, "2026-06-01", "Gardee")
    nouveau = prep.execute(
        "INSERT INTO candidats (formation_id, nom, prenom) VALUES (?, 'Nouveau', 'Candidat')", (gardee["formation"],)
    ).lastrowid
    prep.close()
    barriere = threading.Barrier(3)
    resultats: list = []
    erreurs: list = []

    def purger_en_fil():
        c = db.connecter(chemin)
        try:
            barriere.wait()
            resultats.append(purge.purger(c, AUJOURD_HUI, MAINTENANT))
        except Exception as e:  # noqa: BLE001 - collecté pour l'assertion
            erreurs.append(e)
        finally:
            c.close()

    def signer_en_fil():
        c = db.connecter(chemin)
        try:
            barriere.wait()
            with db.transaction(c):
                c.execute(
                    "INSERT INTO emargements (formation_id, demi_journee_id, candidat_id, signature_png, signe_le, mode) "
                    "VALUES (?, ?, ?, ?, 2000, 'qr')",
                    (gardee["formation"], gardee["seance"], nouveau, PNG + b"X" * 60),
                )
        except Exception as e:  # noqa: BLE001 - erreur du fil recueillie, le test affirme erreurs == []
            erreurs.append(e)
        finally:
            c.close()

    fils = [threading.Thread(target=purger_en_fil), threading.Thread(target=purger_en_fil), threading.Thread(target=signer_en_fil)]
    for f in fils:
        f.start()
    for f in fils:
        f.join(30)
    assert erreurs == []
    assert len(resultats) == 2 and sum(r.formations for r in resultats) == 3
    controle = db.connecter(chemin)
    assert [ligne[1] for ligne in lignes(controle, "formations")] == ["Gardee"]
    assert len(lignes(controle, "emargements", "formation_id", gardee["formation"])) == 3  # 2 d'origine + 1 en parallèle
    controle.close()


# --- 9. executer : journal ---------------------------------------------------------------------
class TestExecuter:
    def test_succes_une_ligne_exacte_sans_intitule(self, base, configuration, horloge_figee, caplog):
        horloge_figee(datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc))
        ajouter_formation(base, "2020-01-01")  # intitulé Formation-Purgee-Test, candidats PURGE-NOM-TEST
        resultat = purge.executer(configuration.chemin_base)
        assert isinstance(resultat, purge.ResultatPurge) and resultat.formations == 1
        messages = [(r.name, r.levelno, r.getMessage()) for r in caplog.get_records("call")]
        assert messages == [("emargement.purge", logging.INFO, "Purge automatique : 1 formation(s) supprimée(s).")]

    def test_zero_formation_une_ligne(self, configuration, horloge_figee, caplog):
        db.preparer_base(configuration.chemin_base)
        horloge_figee(datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc))
        assert purge.executer(configuration.chemin_base).formations == 0
        assert [r.getMessage() for r in caplog.get_records("call")] == ["Purge automatique : 0 formation(s) supprimée(s)."]

    def test_echec_une_ligne_nom_de_classe_sans_exc_info(self, configuration, monkeypatch, caplog):
        db.preparer_base(configuration.chemin_base)

        def verrouillee(*arguments):
            raise sqlite3.OperationalError(f"database is locked {FORMATION_PURGEE_TEST}")

        monkeypatch.setattr(purge, "purger", verrouillee)
        assert purge.executer(configuration.chemin_base) is None
        enregistrements = list(caplog.get_records("call"))
        assert [(r.levelno, r.getMessage()) for r in enregistrements] == [(logging.ERROR, MESSAGE_ECHEC)]
        assert enregistrements[0].exc_info is None and enregistrements[0].exc_text is None
        assert enregistrements[0].name == "emargement.purge"

    def test_echec_de_connexion_aussi_rattrape(self, configuration, monkeypatch, caplog):
        def impossible(chemin):
            raise sqlite3.OperationalError("unable to open database file")

        monkeypatch.setattr(db, "connecter", impossible)
        assert purge.executer(configuration.chemin_base) is None
        assert [r.getMessage() for r in caplog.get_records("call")] == [MESSAGE_ECHEC]

    def test_la_connexion_est_fermee_apres_un_echec(self, configuration, monkeypatch):
        db.preparer_base(configuration.chemin_base)
        ouvertes = []
        connecter = db.connecter

        def espion(chemin):
            c = connecter(chemin)
            ouvertes.append(c)
            return c

        def echoue(*arguments):
            raise sqlite3.OperationalError("x")

        monkeypatch.setattr(db, "connecter", espion)
        monkeypatch.setattr(purge, "purger", echoue)
        purge.executer(configuration.chemin_base)
        with pytest.raises(sqlite3.ProgrammingError):
            ouvertes[0].execute("SELECT 1")

    def test_une_interruption_n_est_pas_avalee(self, configuration, monkeypatch):
        db.preparer_base(configuration.chemin_base)

        def interrompue(*arguments):
            raise KeyboardInterrupt

        monkeypatch.setattr(purge, "purger", interrompue)
        with pytest.raises(KeyboardInterrupt):
            purge.executer(configuration.chemin_base)

    def test_vider_journal_echec_rattrape(self, configuration, monkeypatch, caplog):
        def impossible(chemin):
            raise sqlite3.OperationalError("x")

        monkeypatch.setattr(db, "connecter", impossible)
        assert purge.vider_journal(configuration.chemin_base) is None
        assert [r.getMessage() for r in caplog.get_records("call")] == [MESSAGE_ECHEC]


def test_resultat_figee_sans_donnee_personnelle():
    resultat = purge.ResultatPurge(1, 2, 3, True)
    with pytest.raises(dataclasses.FrozenInstanceError):
        resultat.formations = 5  # type: ignore[misc]
    assert set(vars(resultat)) == {"formations", "sessions", "tentatives", "vidage_complet"}



# --- 10. Évaluation (version 2 : EV7 ; M19, M34, M41) ------------------------------------------
# Les textes reprennent `REMARQUE_TEST` et `PRECISION_TEST` (interdits dans les journaux) et portent une étiquette
# propre à leur formation : l'absence des uns et la présence des autres se lisent dans les mêmes fichiers.
ETIQUETTE_ECHUE = "[EV7-ECHUE]"
ETIQUETTE_GARDEE = "[EV7-GARDEE]"
REQUETES_EVALUATION = {
    "evaluations": "SELECT * FROM evaluations ORDER BY formation_id",
    "participations_evaluation": "SELECT * FROM participations_evaluation ORDER BY formation_id, candidat_id",
    "reponses_evaluation": "SELECT * FROM reponses_evaluation ORDER BY id",
}


def _tables_evaluation(c) -> dict[str, list[tuple]]:
    """Contenu entier des trois tables de l'évaluation."""
    return {table: [tuple(ligne) for ligne in c.execute(requete)] for table, requete in REQUETES_EVALUATION.items()}


def _reponse(etiquette: str) -> evaluations.ReponseEvaluation:
    """Réponse complète aux textes de longueur maximale (la remarque déborde sur des pages de débordement)."""
    precision = f"{PRECISION_TEST} {etiquette} "
    remarque = f"{REMARQUE_TEST} {etiquette}\n"
    return evaluations.ReponseEvaluation(
        suite="oui",
        suite_precision=(precision * (500 // len(precision) + 1))[:500],
        satisfaction=4,
        note_a=5, note_b=4, note_c=3, note_d=2, note_e=1, note_f=5, note_g=4, note_h=0, note_i=3, note_j=2,
        remarques=(remarque * (2000 // len(remarque) + 1))[:2000],
    )


def _evaluation_ouverte(c, formation_id: int, date_fin: str):
    """Évaluation ouverte le dernier jour de la formation."""
    instant = datetime.fromisoformat(f"{date_fin}T12:00:00+00:00")
    assert evaluations.ouvrir(c, formation_id, instant) is evaluations.ResultatOuverture.OUVERTE
    return evaluations.lire_par_formation(c, formation_id)


def _formation_evaluee(c, date_fin: str, nom: str, etiquette: str):
    """Formation avec émargements, évaluation préparée, une participation et une réponse (écrites par le modèle)."""
    ids = ajouter_formation(c, date_fin, nom)
    evaluation = _evaluation_ouverte(c, ids["formation"], date_fin)
    resultat = evaluations.enregistrer_reponse(c, evaluation.jeton, ids["candidats"][0], _reponse(etiquette))
    assert resultat is evaluations.Resultat.ENREGISTREE
    return {**ids, "jeton": evaluation.jeton}


@pytest.fixture
def voisine(configuration):
    """Connexion restée ouverte à côté de la purge, sans transaction : sans elle, la fermeture de la connexion de
    `executer` viderait le journal à la place du point de contrôle visé (T10)."""
    db.preparer_base(configuration.chemin_base)
    c = db.connecter(configuration.chemin_base)
    c.execute("SELECT count(*) FROM formations").fetchone()
    yield c
    c.close()


class TestEvaluation:
    @pytest.mark.parametrize("avec_point_de_controle", [True, False], ids=["fichier_principal", "journal_wal"])
    def test_evaluation_purgee_lignes_et_octets_voisine_conservee(
        self, configuration, voisine, horloge_figee, avec_point_de_controle
    ):
        chemin = configuration.chemin_base
        horloge_figee(datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc))
        ecrivain = db.connecter(chemin)
        echue = _formation_evaluee(ecrivain, "2020-01-01", "Echue", ETIQUETTE_ECHUE)
        gardee = _formation_evaluee(ecrivain, "2026-06-01", "Gardee", ETIQUETTE_GARDEE)
        ecrivain.close()
        if avec_point_de_controle:
            voisine.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        avant = _tables_evaluation(voisine)
        assert [len(lignes_table) for lignes_table in avant.values()] == [2, 2, 2]
        principal, wal = _octets(chemin)
        present = principal if avec_point_de_controle else wal
        assert present.count(ETIQUETTE_ECHUE.encode()) >= 10  # remarque et précision, sur plusieurs pages
        assert ETIQUETTE_GARDEE.encode() in present
        assert echue["jeton"].encode() in present

        resultat = purge.executer(chemin)

        assert resultat.formations == 1 and resultat.vidage_complet is True
        contenus = _octets(chemin)  # lus pendant que la connexion voisine est encore ouverte
        for contenu in contenus:
            assert ETIQUETTE_ECHUE.encode() not in contenu
            assert echue["jeton"].encode() not in contenu
        # Témoin : la formation non échue garde son évaluation, sa participation, sa réponse et leurs octets.
        ensemble = b"".join(contenus)
        assert ensemble.count(ETIQUETTE_GARDEE.encode()) >= 10
        assert gardee["jeton"].encode() in ensemble
        reponse = _reponse(ETIQUETTE_GARDEE)
        [conservee] = evaluations.lister_reponses(voisine, gardee["formation"])
        assert (conservee.remarques, conservee.suite_precision) == (reponse.remarques, reponse.suite_precision)
        # Tables entières : il ne reste que les lignes de la voisine non échue.
        apres = _tables_evaluation(voisine)
        assert apres["evaluations"] == [ligne for ligne in avant["evaluations"] if ligne[0] == gardee["formation"]]
        assert apres["participations_evaluation"] == [(gardee["formation"], gardee["candidats"][0])]
        assert apres["reponses_evaluation"] == [
            ligne for ligne in avant["reponses_evaluation"] if ligne[1] == gardee["formation"]
        ]
        assert [len(lignes_table) for lignes_table in apres.values()] == [1, 1, 1]

    def test_reponse_d_un_candidat_supprime_part_avec_la_formation(self, configuration, voisine, horloge_figee):
        """La réponse n'est pas rattachée au candidat : seule la cascade de l'évaluation peut l'emporter."""
        chemin = configuration.chemin_base
        horloge_figee(datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc))
        ecrivain = db.connecter(chemin)
        ids = ajouter_formation(ecrivain, "2020-01-01", "Echue")
        parti = modele_candidats.creer(ecrivain, ids["formation"], "Parti", "Candidat")  # sans émargement
        evaluation = _evaluation_ouverte(ecrivain, ids["formation"], "2020-01-01")
        resultat = evaluations.enregistrer_reponse(ecrivain, evaluation.jeton, parti.id, _reponse(ETIQUETTE_ECHUE))
        assert resultat is evaluations.Resultat.ENREGISTREE
        assert modele_candidats.supprimer(ecrivain, parti.id) is modele_candidats.Resultat.OK
        ecrivain.close()
        avant = _tables_evaluation(voisine)
        assert [len(lignes_table) for lignes_table in avant.values()] == [1, 0, 1]  # la réponse est restée
        assert _octets(chemin)[1].count(ETIQUETTE_ECHUE.encode()) >= 10

        resultat_purge = purge.executer(chemin)

        assert resultat_purge.formations == 1 and resultat_purge.vidage_complet is True
        for contenu in _octets(chemin):
            assert ETIQUETTE_ECHUE.encode() not in contenu
        assert [len(lignes_table) for lignes_table in _tables_evaluation(voisine).values()] == [0, 0, 0]
