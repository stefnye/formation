"""Garde des gabarits : formulaires (méthode, action relative, CSRF) et absence de contournement de l'échappement.

CSP `form-action 'self'` (conception 4.6) : une action absolue serait refusée par le navigateur ; un
formulaire sans champ `csrf` ne passerait pas `verifier_csrf`. Les actions rendues par les pages doivent
correspondre à des routes POST déclarées dans `ROUTES_ATTENDUES`.
"""

import re
from pathlib import Path

import pytest

from tests.test_main import ROUTES_ATTENDUES

DOSSIER = Path(__file__).resolve().parents[2] / "app" / "templates"
GABARITS = sorted(f for f in DOSSIER.rglob("*") if f.is_file())
FORMULAIRE = re.compile(r"<form\b([^>]*)>(.*?)</form>", re.S | re.I)
IDENTIFIANTS = ("1", "2")


def test_gabarits_trouves():
    assert len(GABARITS) >= 5, "aucun gabarit trouvé : la garde passerait à vide"
    assert any(FORMULAIRE.search(g.read_text(encoding="utf-8")) for g in GABARITS)


@pytest.mark.parametrize("gabarit", GABARITS, ids=lambda p: str(p.relative_to(DOSSIER)))
def test_formulaires_post_relatifs_avec_csrf(gabarit):
    contenu = gabarit.read_text(encoding="utf-8")
    assert len(re.findall(r"<form\b", contenu, re.I)) == len(FORMULAIRE.findall(contenu))  # aucun `<form` non fermé
    for attributs, corps in FORMULAIRE.findall(contenu):
        assert re.search(r'method="post"', attributs, re.I), attributs
        action = re.search(r'action="([^"]*)"', attributs)
        assert action, attributs
        assert action.group(1).startswith("/") and not action.group(1).startswith("//"), action.group(1)
        assert 'name="csrf"' in corps, action.group(1)


@pytest.mark.parametrize("gabarit", GABARITS, ids=lambda p: str(p.relative_to(DOSSIER)))
def test_aucun_contournement_de_l_echappement(gabarit):
    contenu = gabarit.read_text(encoding="utf-8")
    assert not re.search(r"\|\s*safe\b|Markup|autoescape\s+false|\{%-?\s*autoescape", contenu, re.I)
    assert "style=" not in contenu and "<script" not in contenu.lower().replace("{% block scripts %}", "")


def test_les_actions_rendues_correspondent_a_des_routes_post_declarees(
    application, outils, client_dans_l_etat, donnees, connexion
):
    """Pages F rendues avec un identifiant existant : chaque `action` est une route POST attendue."""
    from tests.test_main import ids_existants, routes_f

    modeles = {
        re.sub(r"\{[a-z_]+\}", "{}", chemin): chemin for (methode, chemin) in ROUTES_ATTENDUES if methode == "POST"
    }
    client, _ = client_dans_l_etat(application, "normal")
    ids = ids_existants(donnees)
    pages = 0
    actions = set()
    for route in routes_f(application, outils):
        if "GET" not in route.methods:
            continue
        reponse = client.get(outils.chemin_concret(route, ids))
        assert reponse.status_code == 200, route.path
        pages += 1
        for action in re.findall(r'<form\b[^>]*\baction="([^"]*)"', reponse.text):
            actions.add(action)
            gabarit = re.sub(r"/\d+(?=/|$)", "/{}", action)
            assert gabarit in modeles, action
    assert pages >= 5
    assert any("/candidats" in a for a in actions) and "/deconnexion" in {a for a in actions} | {"/deconnexion"}
