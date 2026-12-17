"""Tâche de purge : démarrage, réveil horaire, échec, vidage incomplet (conception 14, G7 à G11, G15).

La boucle est pilotée par un `attendre` factice qui avance l'horloge figée : aucun test n'attend une heure.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import zoneinfo
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app import db, horloge, tache_purge
from app.main import create_app
from app.modeles import candidats, demi_journees, formations
from app.securite import sessions
from app.services import purge
from tests.conftest import (
    FORMATION_PURGEE_TEST,
    NOM_PURGE_TEST,
    PRENOM_PURGE_TEST,
    URL_HTTPS_TEST,
    enregistrements_du_test,
)

pytestmark = pytest.mark.usefixtures("hygiene_sortie")

DATE_ECHUE = date(2021, 12, 16)  # échue le 2026-12-17 (heure de Paris), conservée le 2026-12-16


def jouer(coroutine):
    """Joue une coroutine dans un fil neuf, avec sa propre boucle : un test navigateur (Playwright, synchrone) laisse
    une boucle en cours dans le fil principal et `asyncio.run` y échouerait."""
    with ThreadPoolExecutor(max_workers=1) as fil:
        return fil.submit(asyncio.run, coroutine).result()


class Arret(BaseException):
    """Fin de la boucle de test (BaseException : la boucle ne doit pas l'absorber)."""


def instant(annee, mois, jour, heure=0, minute=0) -> datetime:
    return datetime(annee, mois, jour, heure, minute, tzinfo=timezone.utc)


@pytest.fixture
def base(configuration):
    db.preparer_base(configuration.chemin_base)
    return configuration.chemin_base


@pytest.fixture
def compteur(monkeypatch):
    """Espions : nombre d'appels réels à `purge.executer` et à `purge.vider_journal`."""
    appels = {"executer": 0, "vider": 0}
    reel_executer, reel_vider = purge.executer, purge.vider_journal

    def executer(chemin):
        appels["executer"] += 1
        return reel_executer(chemin)

    def vider(chemin):
        appels["vider"] += 1
        return reel_vider(chemin)

    monkeypatch.setattr(purge, "executer", executer)
    monkeypatch.setattr(purge, "vider_journal", vider)
    return appels


def inserer_formation_echue(connexion, nom=FORMATION_PURGEE_TEST, date_fin=DATE_ECHUE) -> int:
    formation = formations.creer(connexion, nom, date_fin - timedelta(days=1), date_fin)
    candidats.creer(connexion, formation.id, NOM_PURGE_TEST, PRENOM_PURGE_TEST)
    return formation.id


def nombre_formations(connexion) -> int:
    return connexion.execute("SELECT COUNT(*) FROM formations").fetchone()[0]


def piloter(base, etat, reveils: int, avancer_s: int, depart: datetime, apres_reveil=None):
    """Purge de démarrage, puis `reveils` réveils de la boucle ; l'horloge avance de `avancer_s` à chaque attente."""
    etat_horloge = {"instant": depart, "reveils": 0}
    horloge.definir_source(lambda: etat_horloge["instant"])

    async def attendre(secondes):
        assert secondes == tache_purge.INTERVALLE_VERIFICATION_S
        if apres_reveil and etat_horloge["reveils"] > 0:
            apres_reveil(etat_horloge["reveils"])  # état observé une fois le réveil précédent terminé
        if etat_horloge["reveils"] == reveils:
            raise Arret
        etat_horloge["reveils"] += 1
        etat_horloge["instant"] += timedelta(seconds=avancer_s)

    async def parcours():
        await tache_purge.demarrer(base, etat)
        await tache_purge.boucle(base, etat, attendre=attendre)

    try:
        with pytest.raises(Arret):
            jouer(parcours())
    finally:
        horloge.definir_source(None)
    return etat_horloge


def lignes_info(caplog) -> list[str]:
    return [
        r.getMessage()
        for r in enregistrements_du_test(caplog)
        if r.name == "emargement.purge" and r.levelno == logging.INFO
    ]


# --- Réveils : une purge par jour de Paris ---------------------------------------------------------


def test_vingt_quatre_reveils_le_meme_jour_une_seule_purge(base, connexion, compteur):
    piloter(base, tache_purge.EtatPurge(), reveils=24, avancer_s=0, depart=instant(2026, 12, 17, 8))
    assert compteur["executer"] == 1  # démarrage seulement ; la boucle compare la date de Paris
    assert compteur["vider"] == 0


def test_minuit_de_paris_relance_une_purge_et_supprime_la_formation_devenue_echue(
    base, connexion, compteur, caplog
):
    """Départ 23:30 à Paris le 16 (22:30 UTC) : conservée ; 23:30 UTC = 00:30 à Paris le 17 : supprimée.

    Le réveil suivant (00:30 UTC, même journée de Paris, mais autre date UTC) ne purge pas : distingue la date
    de Paris de la date UTC dans les deux sens.
    """
    inserer_formation_echue(connexion)
    voisine = inserer_formation_echue(connexion, nom="Formation-Voisine", date_fin=date(2021, 12, 17))
    etat = tache_purge.EtatPurge()
    vus = []
    piloter(
        base, etat, reveils=2, avancer_s=3600, depart=instant(2026, 12, 16, 22, 30),
        apres_reveil=lambda n: vus.append((n, nombre_formations(connexion))),
    )
    # Après le réveil 1 (23:30 UTC, 00:30 Paris le 17) : la formation échue est supprimée, la voisine reste.
    assert vus == [(1, 1), (2, 1)]
    assert compteur["executer"] == 1 + 1  # démarrage + minuit de Paris ; pas de troisième à 00:30 UTC
    assert connexion.execute("SELECT id FROM formations").fetchone()[0] == voisine
    assert etat.derniere_date == date(2026, 12, 17)
    assert lignes_info(caplog) == [
        "Purge automatique : 0 formation(s) supprimée(s).",
        "Purge automatique : 1 formation(s) supprimée(s).",
    ]


# --- Échec et reprise -------------------------------------------------------------------------------


def test_echec_puis_reprise_au_reveil_suivant_meme_jour(base, connexion, monkeypatch):
    appels = []
    reel = purge.executer

    def executer(chemin):
        appels.append(len(appels))
        return None if len(appels) == 1 else reel(chemin)  # `executer` renvoie None quand il échoue

    monkeypatch.setattr(purge, "executer", executer)
    etat = tache_purge.EtatPurge()
    etats = []
    piloter(
        base, etat, reveils=3, avancer_s=0, depart=instant(2026, 12, 17, 8),
        apres_reveil=lambda n: etats.append((n, etat.en_echec, etat.derniere_date)),
    )
    assert etats == [(n, False, date(2026, 12, 17)) for n in (1, 2, 3)]
    assert len(appels) == 2  # démarrage en échec, une reprise au premier réveil, puis plus rien le même jour


def test_echec_de_demarrage_laisse_l_etat_en_echec_sans_date(base, monkeypatch):
    monkeypatch.setattr(purge, "executer", lambda chemin: None)
    etat = tache_purge.EtatPurge()
    horloge.definir_source(lambda: instant(2026, 12, 17, 8))
    try:
        jouer(tache_purge.demarrer(base, etat))
    finally:
        horloge.definir_source(None)
    assert (etat.en_echec, etat.derniere_date) == (True, None)  # sans date : la reprise du même jour reste due


# Pannes réalistes de l'horloge : base des fuseaux absente (sous-classe de KeyError) et valeur invalide ; une
# capture limitée à `RuntimeError` (ou à `RuntimeError` et `KeyError`) les laisserait tuer la tâche.
EXCEPTIONS_HORLOGE = [
    pytest.param(zoneinfo.ZoneInfoNotFoundError, id="ZoneInfoNotFoundError"),
    pytest.param(ValueError, id="ValueError"),
]


@pytest.mark.parametrize("classe", EXCEPTIONS_HORLOGE)
def test_exception_de_l_horloge_dans_la_boucle_ne_la_tue_pas(
    base, connexion, compteur, caplog, monkeypatch, classe
):
    reel = horloge.aujourd_hui
    appels = {"n": 0}

    def aujourd_hui():
        appels["n"] += 1
        if appels["n"] == 3:  # 1 : démarrage (tâche) ; 2 : démarrage (`executer`) ; 3 : premier réveil
            raise classe("detail-secret-horloge")
        return reel()

    monkeypatch.setattr(horloge, "aujourd_hui", aujourd_hui)
    etat = tache_purge.EtatPurge()
    etats = []
    piloter(
        base, etat, reveils=3, avancer_s=0, depart=instant(2026, 12, 17, 8),
        apres_reveil=lambda n: etats.append((n, etat.en_echec)),
    )
    assert etats == [(1, True), (2, False), (3, False)]  # la boucle a continué : reprise au réveil 2
    assert compteur["executer"] == 2
    erreurs = [r for r in enregistrements_du_test(caplog) if r.levelno == logging.ERROR]
    assert [r.getMessage() for r in erreurs] == [
        f"Purge automatique en échec ({classe.__name__}) : nouvelle tentative dans l'heure."
    ]
    assert erreurs[0].exc_info is None
    assert "detail-secret-horloge" not in "".join(r.getMessage() for r in enregistrements_du_test(caplog))


@pytest.mark.parametrize("classe", EXCEPTIONS_HORLOGE)
def test_exception_au_demarrage_n_empeche_pas_de_servir(base, caplog, monkeypatch, classe):
    def aujourd_hui():
        raise classe("detail-secret-demarrage")

    monkeypatch.setattr(horloge, "aujourd_hui", aujourd_hui)
    etat = tache_purge.EtatPurge()
    jouer(tache_purge.demarrer(base, etat))  # ne lève pas
    assert etat.en_echec is True
    erreurs = [r for r in enregistrements_du_test(caplog) if r.levelno == logging.ERROR]
    assert [r.getMessage() for r in erreurs] == [
        f"Purge automatique en échec ({classe.__name__}) : nouvelle tentative dans l'heure."
    ]
    assert "detail-secret-demarrage" not in "".join(r.getMessage() for r in enregistrements_du_test(caplog))


# --- Vidage incomplet ---------------------------------------------------------------------------------


def test_vidage_incomplet_relance_seulement_le_point_de_controle(base, monkeypatch):
    executions = []
    vidages = []

    def executer(chemin):
        executions.append(1)
        return purge.ResultatPurge(0, 0, 0, vidage_complet=False)

    def vider(chemin):
        vidages.append(1)
        return len(vidages) >= 2  # incomplet au premier essai, complet au second

    monkeypatch.setattr(purge, "executer", executer)
    monkeypatch.setattr(purge, "vider_journal", vider)
    etat = tache_purge.EtatPurge()
    etats = []
    piloter(
        base, etat, reveils=4, avancer_s=0, depart=instant(2026, 12, 17, 8),
        apres_reveil=lambda n: etats.append((n, etat.vidage_incomplet)),
    )
    assert len(executions) == 1  # jamais de seconde purge le même jour
    assert len(vidages) == 2  # relancé tant que incomplet, plus après
    assert etats == [(1, True), (2, False), (3, False), (4, False)]


def test_echec_du_point_de_controle_relance_une_purge_complete(base, monkeypatch):
    executions = []

    def executer(chemin):
        executions.append(1)
        return purge.ResultatPurge(0, 0, 0, vidage_complet=len(executions) > 1)

    monkeypatch.setattr(purge, "executer", executer)
    monkeypatch.setattr(purge, "vider_journal", lambda chemin: None)  # échec du point de contrôle
    etat = tache_purge.EtatPurge()
    piloter(base, etat, reveils=3, avancer_s=0, depart=instant(2026, 12, 17, 8))
    assert len(executions) == 2  # le réveil 1 voit l'échec du vidage, le réveil 2 relance la purge complète
    assert (etat.en_echec, etat.vidage_incomplet) == (False, False)


# --- Deux applications sur la même base (G15) -----------------------------------------------------------


def test_deux_applications_sur_la_meme_base_une_seule_suppression(
    configuration, env_formateur, connexion, caplog, horloge_figee
):
    horloge_figee(instant(2026, 12, 17, 8))
    with TestClient(create_app(configuration, env=env_formateur), base_url=URL_HTTPS_TEST):
        pass  # crée le compte ; la base est préparée
    inserer_formation_echue(connexion)
    barriere = threading.Barrier(2)
    erreurs = []

    def demarrer():
        try:
            barriere.wait(timeout=10)
            with TestClient(create_app(configuration, env=env_formateur), base_url=URL_HTTPS_TEST):
                pass
        except BaseException as erreur:  # noqa: BLE001 - remontée au fil principal
            erreurs.append(erreur)

    fils = [threading.Thread(target=demarrer) for _ in range(2)]
    for fil in fils:
        fil.start()
    for fil in fils:
        fil.join(timeout=60)
    assert not erreurs
    assert nombre_formations(connexion) == 0
    lignes = [ligne for ligne in lignes_info(caplog) if "supprimée" in ligne]
    # deux démarrages sérialisés : la formation est supprimée une seule fois (« 1 » puis « 0 »), plus la première
    # application du test (« 0 », avant l'insertion)
    assert sorted(lignes) == sorted(
        ["Purge automatique : 0 formation(s) supprimée(s)."] * 2
        + ["Purge automatique : 1 formation(s) supprimée(s)."]
    )


# --- Kiosque d'une demi-journée purgée -----------------------------------------------------------------


def test_cookie_kiosque_d_une_formation_purgee_mene_a_connexion_puis_reconnexion_possible(
    configuration, env_formateur, connexion, outils, horloge_figee
):
    horloge_figee(instant(2026, 12, 17, 8))
    with TestClient(create_app(configuration, env=env_formateur), base_url=URL_HTTPS_TEST):
        pass  # compte créé
    connexion.execute("UPDATE formateur SET doit_changer_mdp = 0")
    formation_id = inserer_formation_echue(connexion)
    seance = demi_journees.creer(connexion, formation_id, DATE_ECHUE, "matin", "09:00")
    jeton, _ = sessions.creer(connexion, configuration, 1, kiosque_demi_journee_id=seance.demi_journee_id)

    with TestClient(create_app(configuration, env=env_formateur), base_url=URL_HTTPS_TEST) as client:
        assert connexion.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0  # purgée en cascade
        client.cookies.set(sessions.NOM_COOKIE, jeton, domain="testserver.local")
        for chemin in ("/formateur/kiosque", "/formateur"):
            reponse = client.get(chemin, follow_redirects=False)
            assert (reponse.status_code, reponse.headers["location"]) == (303, "/connexion"), chemin
        # non-blocage : le formateur se reconnecte normalement
        assert outils.se_connecter(client).headers["location"] == "/formateur"
