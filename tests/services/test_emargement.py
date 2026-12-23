"""Service d'émargement (M7, M8, E5 à E7) : fenêtre, doublons, concurrence réelle, courses par espion."""

import dataclasses
import threading
from datetime import date, datetime, timedelta, timezone

import pytest

from app import db
from app.modeles import candidats, demi_journees, emargements, formations, jetons_qr
from app.services import emargement, fenetre, qr
from app.services.emargement import Resultat
from tests.conftest import PNG_CANVAS_TEST

UTC = timezone.utc
DEBUT_MATIN = datetime(2027, 1, 11, 8, 0, tzinfo=UTC)  # 09:00 à Paris (UTC+1)
SECONDE = timedelta(seconds=1)


def _jeton(connexion, seance):
    return jetons_qr.lire_par_demi_journee(connexion, seance.id).jeton


def _qr(connexion, configuration, donnees, candidat=None, seance=None, png=PNG_CANVAS_TEST, jeton=None):
    seance = seance or donnees.matin
    return emargement.enregistrer_qr(
        connexion, configuration, jeton or _jeton(connexion, seance), (candidat or donnees.premier).id, png
    )


def _assiste(connexion, donnees, candidat=None, seance=None, png=PNG_CANVAS_TEST):
    return emargement.enregistrer_assiste(connexion, (seance or donnees.matin).id, (candidat or donnees.premier).id, png)


def _lignes(connexion):
    return connexion.execute("SELECT candidat_id, demi_journee_id, mode, signe_le FROM emargements").fetchall()


# --- résultat nominal ---
def test_qr_enregistre_avec_l_instant_fige_et_le_mode(donnees, connexion, configuration, horloge_figee, caplog):
    instant = DEBUT_MATIN + timedelta(minutes=5, seconds=7)
    horloge_figee(instant)
    assert _qr(connexion, configuration, donnees) is Resultat.ENREGISTRE
    (ligne,) = _lignes(connexion)
    assert (ligne["candidat_id"], ligne["demi_journee_id"], ligne["mode"]) == (donnees.premier.id, donnees.matin.id, "qr")
    assert ligne["signe_le"] == int(instant.timestamp())
    stockee = connexion.execute("SELECT signature_png FROM emargements").fetchone()[0]
    assert bytes(stockee) == PNG_CANVAS_TEST  # le service stocke le PNG reçu (déjà validé par la route)
    messages = [r.getMessage() for r in caplog.records if r.name == "emargement.emargement"]
    assert messages == ["Émargement enregistré (mode qr)"]


def test_assiste_enregistre_avec_le_mode_assiste(donnees, connexion, horloge_figee, caplog):
    instant = DEBUT_MATIN + timedelta(hours=30)  # lendemain : la plage va jusqu'à la fin du 12
    horloge_figee(instant)
    assert _assiste(connexion, donnees) is Resultat.ENREGISTRE
    (ligne,) = _lignes(connexion)
    assert (ligne["mode"], ligne["signe_le"]) == ("assiste", int(instant.timestamp()))
    assert [r.getMessage() for r in caplog.records if r.name == "emargement.emargement"] == [
        "Émargement enregistré (mode assiste)"
    ]


def test_le_service_ne_laisse_aucune_transaction_ouverte(donnees, connexion, configuration, horloge_figee):
    horloge_figee(DEBUT_MATIN)
    _qr(connexion, configuration, donnees)
    _qr(connexion, configuration, donnees)  # DEJA_EMARGE
    _qr(connexion, configuration, donnees, jeton=qr.nouveau_jeton())  # JETON_INCONNU
    assert not connexion.in_transaction


# --- fenêtre du QR (M7) ---
@pytest.mark.parametrize("tolerance", [0, 15])
def test_fenetre_qr_aux_secondes_pres(donnees, connexion, configuration, horloge_figee, tolerance):
    config = dataclasses.replace(configuration, tolerance_qr_minutes=tolerance)
    fin = DEBUT_MATIN + timedelta(minutes=60 + tolerance)
    sequence = [
        (DEBUT_MATIN - SECONDE, Resultat.PAS_ENCORE_OUVERT),
        (DEBUT_MATIN, Resultat.ENREGISTRE),
        (fin - SECONDE, Resultat.ENREGISTRE),
        (fin, Resultat.FERME),
        (fin + timedelta(hours=3), Resultat.FERME),
    ]
    candidats_ = [donnees.premier, donnees.second, donnees.premier, donnees.second, donnees.second]
    for (instant, attendu), candidat in zip(sequence, candidats_):
        connexion.execute("DELETE FROM emargements")
        horloge_figee(instant)
        assert _qr(connexion, config, donnees, candidat=candidat) is attendu, instant
        assert len(_lignes(connexion)) == (1 if attendu is Resultat.ENREGISTRE else 0)


def test_la_tolerance_est_prise_dans_la_configuration(donnees, connexion, configuration, horloge_figee):
    horloge_figee(DEBUT_MATIN + timedelta(minutes=70))
    assert _qr(connexion, configuration, donnees) is Resultat.FERME  # tolérance 0 : fermé à 09:00 + 60 min
    config = dataclasses.replace(configuration, tolerance_qr_minutes=15)
    assert _qr(connexion, config, donnees) is Resultat.ENREGISTRE


def test_le_qr_est_ferme_apres_le_delai_mais_l_assiste_reste_possible(donnees, connexion, configuration, horloge_figee):
    horloge_figee(DEBUT_MATIN + timedelta(hours=3))
    assert _qr(connexion, configuration, donnees) is Resultat.FERME
    assert _assiste(connexion, donnees) is Resultat.ENREGISTRE


# --- plage assistée (M22) ---
def test_plage_assistee_aux_secondes_pres(donnees, connexion, horloge_figee):
    fin = datetime(2027, 1, 12, 23, 0, tzinfo=UTC)  # lendemain de date_fin (12/01) 00:00 Paris
    sequence = [
        (DEBUT_MATIN - SECONDE, Resultat.PAS_ENCORE_OUVERT),
        (DEBUT_MATIN, Resultat.ENREGISTRE),
        (fin - SECONDE, Resultat.ENREGISTRE),
        (fin, Resultat.FERME),
    ]
    for (instant, attendu), candidat in zip(sequence, [donnees.premier, donnees.premier, donnees.second, donnees.second]):
        connexion.execute("DELETE FROM emargements")
        horloge_figee(instant)
        assert _assiste(connexion, donnees, candidat=candidat) is attendu, instant
        assert len(_lignes(connexion)) == (1 if attendu is Resultat.ENREGISTRE else 0)


# --- jeton, candidat ---
def test_jeton_inconnu(donnees, connexion, configuration, horloge_figee):
    horloge_figee(DEBUT_MATIN)
    assert _qr(connexion, configuration, donnees, jeton=qr.nouveau_jeton()) is Resultat.JETON_INCONNU
    assert _qr(connexion, configuration, donnees, jeton="x") is Resultat.JETON_INCONNU
    assert emargement.enregistrer_assiste(connexion, 99999, donnees.premier.id, PNG_CANVAS_TEST) is Resultat.JETON_INCONNU
    assert _lignes(connexion) == []


def _autre_formation(connexion):
    formation = formations.creer(connexion, "Autre", date(2027, 1, 11), date(2027, 1, 12))
    return candidats.creer(connexion, formation.id, "Etranger", "Candidat")


def test_candidat_d_une_autre_formation_ou_inexistant(donnees, connexion, configuration, horloge_figee):
    horloge_figee(DEBUT_MATIN)
    etranger = _autre_formation(connexion)
    assert _qr(connexion, configuration, donnees, candidat=etranger) is Resultat.CANDIDAT_INCONNU
    assert _assiste(connexion, donnees, candidat=etranger) is Resultat.CANDIDAT_INCONNU
    inexistant = dataclasses.replace(donnees.premier, id=987654)
    assert _qr(connexion, configuration, donnees, candidat=inexistant) is Resultat.CANDIDAT_INCONNU
    assert _lignes(connexion) == []


def test_la_fenetre_est_controlee_avant_le_candidat(donnees, connexion, configuration, horloge_figee):
    horloge_figee(DEBUT_MATIN + timedelta(hours=5))
    etranger = _autre_formation(connexion)
    assert _qr(connexion, configuration, donnees, candidat=etranger) is Resultat.FERME  # E5 : 403 avant 404


# --- double signature (M8) ---
@pytest.mark.parametrize(
    "premier,second", [("qr", "qr"), ("qr", "assiste"), ("assiste", "qr"), ("assiste", "assiste")]
)
def test_double_signature_quel_que_soit_le_mode(donnees, connexion, configuration, horloge_figee, premier, second):
    horloge_figee(DEBUT_MATIN + timedelta(minutes=10))
    appeler = {
        "qr": lambda: _qr(connexion, configuration, donnees),
        "assiste": lambda: _assiste(connexion, donnees),
    }
    assert appeler[premier]() is Resultat.ENREGISTRE
    assert appeler[second]() is Resultat.DEJA_EMARGE
    (ligne,) = _lignes(connexion)
    assert ligne["mode"] == premier


def test_un_autre_candidat_ou_une_autre_demi_journee_reste_possible(donnees, connexion, configuration, horloge_figee):
    horloge_figee(DEBUT_MATIN + timedelta(minutes=10))
    assert _qr(connexion, configuration, donnees) is Resultat.ENREGISTRE
    assert _qr(connexion, configuration, donnees, candidat=donnees.second) is Resultat.ENREGISTRE
    horloge_figee(datetime(2027, 1, 11, 13, 10, tzinfo=UTC))  # 14:10 à Paris
    assert _qr(connexion, configuration, donnees, seance=donnees.apres_midi) is Resultat.ENREGISTRE
    assert len(_lignes(connexion)) == 3


# --- E7 : défense en profondeur ---
def test_e7_l_unique_prend_le_relais_si_le_controle_applicatif_est_neutralise(
    donnees, connexion, configuration, horloge_figee, monkeypatch
):
    horloge_figee(DEBUT_MATIN)
    assert _qr(connexion, configuration, donnees) is Resultat.ENREGISTRE
    appels = []
    monkeypatch.setattr(emargements, "existe", lambda *a, **k: appels.append(a) or False)
    assert _qr(connexion, configuration, donnees) is Resultat.DEJA_EMARGE
    assert _assiste(connexion, donnees) is Resultat.DEJA_EMARGE
    assert len(appels) == 2  # le contrôle neutralisé a bien été appelé : c'est l'UNIQUE qui a refusé
    assert len(_lignes(connexion)) == 1
    assert not connexion.in_transaction


def test_une_autre_integrity_error_est_relancee(donnees, connexion, configuration, horloge_figee, monkeypatch):
    import sqlite3

    horloge_figee(DEBUT_MATIN)

    def inserer_faux(*args, **kwargs):
        raise sqlite3.IntegrityError("FOREIGN KEY constraint failed")

    monkeypatch.setattr(emargements, "inserer", inserer_faux)
    with pytest.raises(sqlite3.IntegrityError):
        _qr(connexion, configuration, donnees)
    assert not connexion.in_transaction  # la transaction a été annulée
    assert _lignes(connexion) == []


def _integrity_error(message, nom=None):
    import sqlite3

    erreur = sqlite3.IntegrityError(message)
    if nom is not None:
        erreur.sqlite_errorname = nom
    return erreur


@pytest.mark.parametrize(
    "erreur",
    [
        # NOT NULL sur la même colonne : le fragment nu `emargements.candidat_id` la reconnaissait à tort
        _integrity_error("NOT NULL constraint failed: emargements.candidat_id", "SQLITE_CONSTRAINT_NOTNULL"),
        _integrity_error("NOT NULL constraint failed: emargements.candidat_id"),
        # bon code, mauvais fragment (autre contrainte UNIQUE) : le code seul ne suffit pas
        _integrity_error("UNIQUE constraint failed: autre.colonne", "SQLITE_CONSTRAINT_UNIQUE"),
        # bon fragment, code absent ou différent : le texte seul ne suffit pas
        _integrity_error("UNIQUE constraint failed: emargements.candidat_id"),
        _integrity_error("UNIQUE constraint failed: emargements.candidat_id", "SQLITE_CONSTRAINT_PRIMARYKEY"),
    ],
)
def test_seule_l_unicite_candidat_demi_journee_est_reconnue(
    donnees, connexion, configuration, horloge_figee, monkeypatch, erreur
):
    import sqlite3

    horloge_figee(DEBUT_MATIN)
    appels = []

    def inserer_espion(*args, **kwargs):
        appels.append(args)
        raise erreur

    monkeypatch.setattr(emargements, "inserer", inserer_espion)
    with pytest.raises(sqlite3.IntegrityError) as relancee:
        _qr(connexion, configuration, donnees)
    assert relancee.value is erreur and len(appels) == 1  # l'espion a été appelé, l'erreur relancée telle quelle
    assert not connexion.in_transaction  # transaction annulée
    assert _lignes(connexion) == []


def test_l_unicite_reelle_de_sqlite_est_reconnue(donnees, connexion, configuration, horloge_figee, monkeypatch):
    """Témoin : la vraie erreur SQLite porte bien le code et le fragment attendus (versions de SQLite et de Python)."""
    horloge_figee(DEBUT_MATIN)
    assert _qr(connexion, configuration, donnees) is Resultat.ENREGISTRE
    monkeypatch.setattr(emargements, "existe", lambda *a, **k: False)
    assert _qr(connexion, configuration, donnees) is Resultat.DEJA_EMARGE


# --- concurrence réelle (E6) ---
def test_vingt_fils_un_seul_emargement(donnees, configuration, horloge_figee, connexion):
    horloge_figee(DEBUT_MATIN + timedelta(minutes=10))
    jeton = _jeton(connexion, donnees.matin)
    barriere = threading.Barrier(20)
    resultats, erreurs = [], []
    verrou = threading.Lock()

    def travailler(i):
        propre = db.connecter(configuration.chemin_base)
        try:
            barriere.wait(timeout=10)
            if i % 2:
                r = emargement.enregistrer_qr(propre, configuration, jeton, donnees.premier.id, PNG_CANVAS_TEST)
            else:
                r = emargement.enregistrer_assiste(propre, donnees.matin.id, donnees.premier.id, PNG_CANVAS_TEST)
            with verrou:
                resultats.append(r)
        except BaseException as erreur:  # noqa: BLE001 - tout échec du fil, même hors Exception, est recueilli : le test affirme erreurs == []
            with verrou:
                erreurs.append(erreur)
        finally:
            propre.close()

    fils = [threading.Thread(target=travailler, args=(i,)) for i in range(20)]
    for f in fils:
        f.start()
    for f in fils:
        f.join(timeout=30)
    assert erreurs == []
    assert len(resultats) == 20
    assert resultats.count(Resultat.ENREGISTRE) == 1
    assert resultats.count(Resultat.DEJA_EMARGE) == 19
    assert len(_lignes(connexion)) == 1


# --- courses par espion : une autre connexion agit juste avant que le service n'ouvre sa transaction ---
@pytest.fixture
def course(configuration, monkeypatch):
    """`course(action)` : `action(autre_connexion)` s'exécute juste avant le `BEGIN IMMEDIATE` du service."""
    ouvertes = []
    originale = db.transaction

    def installer(action):
        declenchee = []

        def transaction_espionne(connexion):
            if not declenchee:
                declenchee.append(True)
                autre = db.connecter(configuration.chemin_base)
                ouvertes.append(autre)
                action(autre)
            return originale(connexion)

        monkeypatch.setattr(db, "transaction", transaction_espionne)
        return declenchee

    yield installer
    for c in ouvertes:
        c.close()


def test_course_regeneration_du_jeton(donnees, connexion, configuration, horloge_figee, course):
    horloge_figee(DEBUT_MATIN + timedelta(minutes=10))
    ancien = _jeton(connexion, donnees.matin)
    declenchee = course(lambda autre: jetons_qr.regenerer(autre, donnees.matin.id))
    assert _qr(connexion, configuration, donnees, jeton=ancien) is Resultat.JETON_INCONNU
    assert declenchee and _lignes(connexion) == []


def test_course_heure_de_debut_repoussee(donnees, connexion, configuration, horloge_figee, course):
    horloge_figee(DEBUT_MATIN + timedelta(minutes=10))  # 09:10 : ouvert avant la modification
    declenchee = course(
        lambda autre: demi_journees.modifier(autre, donnees.matin.id, date(2027, 1, 11), "matin", "11:00")
    )
    assert _qr(connexion, configuration, donnees) is Resultat.PAS_ENCORE_OUVERT
    assert declenchee and _lignes(connexion) == []


def test_course_heure_de_debut_repoussee_en_assiste(donnees, connexion, horloge_figee, course):
    horloge_figee(DEBUT_MATIN + timedelta(minutes=10))
    declenchee = course(
        lambda autre: demi_journees.modifier(autre, donnees.matin.id, date(2027, 1, 11), "matin", "11:00")
    )
    assert _assiste(connexion, donnees) is Resultat.PAS_ENCORE_OUVERT
    assert declenchee and _lignes(connexion) == []


def test_course_date_fin_avancee_en_assiste(connexion, horloge_figee, course):
    formation = formations.creer(connexion, "Longue", date(2027, 1, 11), date(2027, 1, 15))
    seance = demi_journees.creer(connexion, formation.id, date(2027, 1, 11), "matin", "09:00")
    candidat = candidats.creer(connexion, formation.id, "Nom", "Prenom")
    horloge_figee(datetime(2027, 1, 13, 9, 0, tzinfo=UTC))  # plage ouverte jusqu'au 15 inclus
    declenchee = course(
        lambda autre: autre.execute("UPDATE formations SET date_fin = '2027-01-12' WHERE id = ?", (formation.id,))
    )
    resultat = emargement.enregistrer_assiste(connexion, seance.demi_journee_id, candidat.id, PNG_CANVAS_TEST)
    assert resultat is Resultat.FERME
    assert declenchee and _lignes(connexion) == []


def test_course_candidat_supprime(donnees, connexion, configuration, horloge_figee, course):
    horloge_figee(DEBUT_MATIN + timedelta(minutes=10))
    declenchee = course(lambda autre: autre.execute("DELETE FROM candidats WHERE id = ?", (donnees.premier.id,)))
    assert _qr(connexion, configuration, donnees) is Resultat.CANDIDAT_INCONNU
    assert declenchee and _lignes(connexion) == []


def test_course_demi_journee_supprimee(donnees, connexion, horloge_figee, course):
    horloge_figee(DEBUT_MATIN + timedelta(minutes=10))
    declenchee = course(lambda autre: demi_journees.supprimer(autre, donnees.matin.id))
    assert _assiste(connexion, donnees) is Resultat.JETON_INCONNU
    assert declenchee and _lignes(connexion) == []


def test_course_instant_lu_apres_le_verrou(donnees, connexion, configuration, horloge_figee, course):
    """L'instant contrôlé est lu après l'obtention du verrou : une horloge qui franchit la fin entre-temps ferme."""
    fin = DEBUT_MATIN + timedelta(minutes=60)
    horloge_figee(fin - SECONDE)
    declenchee = course(lambda autre: horloge_figee(fin))  # le temps passe pendant l'attente du verrou
    assert _qr(connexion, configuration, donnees) is Resultat.FERME
    assert declenchee and _lignes(connexion) == []


def test_course_instant_lu_apres_le_verrou_en_assiste(donnees, connexion, horloge_figee, course):
    fin = datetime(2027, 1, 12, 23, 0, tzinfo=UTC)  # lendemain de date_fin 00:00 à Paris
    horloge_figee(fin - SECONDE)
    declenchee = course(lambda autre: horloge_figee(fin))
    assert _assiste(connexion, donnees) is Resultat.FERME
    assert declenchee and _lignes(connexion) == []


def test_course_signe_le_est_l_instant_controle(donnees, connexion, configuration, horloge_figee, course):
    horloge_figee(DEBUT_MATIN + timedelta(minutes=10))
    course(lambda autre: horloge_figee(DEBUT_MATIN + timedelta(minutes=20)))
    assert _qr(connexion, configuration, donnees) is Resultat.ENREGISTRE
    assert _lignes(connexion)[0]["signe_le"] == int((DEBUT_MATIN + timedelta(minutes=20)).timestamp())


# --- structurel : chaque contrôle décisif se fait dans la transaction ---
def test_les_controles_decisifs_sont_dans_la_transaction(donnees, connexion, configuration, horloge_figee, monkeypatch):
    horloge_figee(DEBUT_MATIN + timedelta(minutes=10))
    vus = {"qr_ouvert": [], "plage_assistee_ouverte": [], "existe": []}

    def espion(nom, originale):
        def enveloppe(*args, **kwargs):
            vus[nom].append(connexion.in_transaction)
            return originale(*args, **kwargs)

        return enveloppe

    monkeypatch.setattr(fenetre, "qr_ouvert", espion("qr_ouvert", fenetre.qr_ouvert))
    monkeypatch.setattr(fenetre, "plage_assistee_ouverte", espion("plage_assistee_ouverte", fenetre.plage_assistee_ouverte))
    monkeypatch.setattr(emargements, "existe", espion("existe", emargements.existe))
    assert _qr(connexion, configuration, donnees) is Resultat.ENREGISTRE
    assert _assiste(connexion, donnees, candidat=donnees.second) is Resultat.ENREGISTRE
    assert _qr(connexion, configuration, donnees) is Resultat.DEJA_EMARGE
    assert vus["qr_ouvert"] == [True, True]
    assert vus["plage_assistee_ouverte"] == [True]
    assert vus["existe"] == [True, True, True]
    assert not connexion.in_transaction


def test_le_verrou_est_pris_des_le_debut_de_la_transaction(donnees, connexion, configuration, horloge_figee):
    """BEGIN IMMEDIATE (écriture réservée dès le début) et non BEGIN différé : une seconde connexion en écriture attend."""
    horloge_figee(DEBUT_MATIN + timedelta(minutes=10))
    jeton = _jeton(connexion, donnees.matin)
    requetes = []
    connexion.set_trace_callback(requetes.append)
    try:
        _qr(connexion, configuration, donnees, jeton=jeton)
    finally:
        connexion.set_trace_callback(None)
    debuts = [r for r in requetes if r.upper().startswith("BEGIN")]
    assert debuts == ["BEGIN IMMEDIATE"]
    assert requetes.index("BEGIN IMMEDIATE") == 0  # aucune lecture avant le verrou
    assert any("jetons_qr" in r for r in requetes)
