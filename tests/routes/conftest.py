"""`hygiene_sortie` pour tous les tests de ce dossier (aucune sortie, journaux sans donnée personnelle) ;
fixtures de l'évaluation."""

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from app.modeles import evaluations
from app.services import fenetre


@pytest.fixture(autouse=True)
def _hygiene_sortie_automatique(hygiene_sortie):
    yield


# --- Évaluation (version 2, EV3) ----------------------------------------------------------------
INSTANT_EVALUATION = datetime(2027, 1, 11, 13, 0, tzinfo=timezone.utc)
TABLES_EVALUATION = ("evaluations", "participations_evaluation", "reponses_evaluation")


@pytest.fixture
def ouverture(monkeypatch):
    """État « ouverte » ou « fermée » fixé par le seul point d'entrée `fenetre.evaluation_ouverte` (`ouverture.ouverte`).

    La règle d'ouverture elle-même est testée par tests/services/test_fenetre.py. `ouverture.appels` garde les
    arguments reçus, pour contrôler ce que les routes transmettent.
    """
    etat = SimpleNamespace(ouverte=True, appels=[])

    def evaluation_ouverte(*args):
        etat.appels.append(args)
        return etat.ouverte

    monkeypatch.setattr(fenetre, "evaluation_ouverte", evaluation_ouverte)
    return etat


@pytest.fixture
def ev(client, connexion, configuration, donnees, horloge_figee, outils, ouverture):
    """Évaluation ouverte par le formateur, horloge figée : jeton, aides GET et POST du questionnaire."""
    horloge_figee(INSTANT_EVALUATION)
    evaluations.ouvrir(connexion, donnees.formation.id, INSTANT_EVALUATION)
    jeton = evaluations.lire_par_formation(connexion, donnees.formation.id).jeton

    def get(chemin=None, jeton=jeton):
        return client.get(chemin or f"/ev/{jeton}", follow_redirects=False)

    def champ(jeton=jeton) -> str:
        page = get(jeton=jeton)
        assert page.status_code == 200
        return outils.jeton_csrf(page.text)

    def poster(candidat, champ_csrf, jeton=jeton, entetes=None, **reponses):
        formulaire = {"csrf": champ_csrf, **reponses}
        if candidat is not None:
            formulaire["candidat"] = str(candidat)
        return client.post(f"/ev/{jeton}", data=formulaire, headers=entetes, follow_redirects=False)

    def etat() -> dict[str, list]:
        """Les trois tables de l'évaluation, entières."""
        return {
            table: [tuple(ligne) for ligne in connexion.execute(f"SELECT * FROM {table} ORDER BY 1, 2")]  # noms de tables constants
            for table in TABLES_EVALUATION
        }

    return SimpleNamespace(
        client=client, jeton=jeton, d=donnees, get=get, champ=champ, poster=poster, etat=etat,
        horloge=horloge_figee, configuration=configuration, ouverture=ouverture,
    )
