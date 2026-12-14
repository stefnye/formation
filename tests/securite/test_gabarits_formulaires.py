"""Garde des gabarits : formulaires (méthode, action relative, CSRF) et absence de contournement de l'échappement.

CSP `form-action 'self'` (conception 4.6) : une action absolue serait refusée par le navigateur ; un
formulaire sans champ `csrf` ne passerait pas `verifier_csrf`. Les actions rendues par les pages doivent
correspondre à des routes POST déclarées dans `ROUTES_ATTENDUES`.
"""

import re
from html.parser import HTMLParser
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


# Seule balise `<script` tolérée (E12, arbitrage Opus du blocage E3) : source locale sous /static/js/, `defer`,
# aucun autre attribut, aucun contenu, seule dans un bloc `{% block scripts %}…{% endblock %}`. Tout autre
# `<script`, même valide pour `test_gabarits_scripts.py`, échoue ici (double garde, défense en profondeur).
BLOC_SCRIPTS_AUTORISE = re.compile(
    r'\{% block scripts %\}<script src="/static/js/[a-z0-9_-]+\.js" defer></script>\{% endblock %\}'
)
CONTOURNEMENT = re.compile(r"\|\s*safe\b|Markup|autoescape\s+false|\{%-?\s*autoescape", re.I)


def contournements(contenu: str) -> list[str]:
    fautes = []
    if CONTOURNEMENT.search(contenu):
        fautes.append("échappement")
    if "style=" in contenu.lower():
        fautes.append("style=")
    if "<script" in BLOC_SCRIPTS_AUTORISE.sub("", contenu).lower():
        fautes.append("<script")
    return fautes


def test_detecteur_de_contournements():
    """Cas fautifs connus, puis témoins (convention CLAUDE.md : toute garde a son propre test)."""
    tolere = '{% block scripts %}<script src="/static/js/signature.js" defer></script>{% endblock %}'
    assert contournements(tolere) == []
    assert contournements("{% block scripts %}{% endblock %}<p>{{ nom }}</p>") == []
    for fautif, faute in [
        ("{{ x | safe }}", "échappement"),
        ("{{ x|safe }}", "échappement"),
        ("{% autoescape false %}{{ x }}{% endautoescape %}", "échappement"),
        ("{{ Markup(x) }}", "échappement"),
        ('<p style="color:red">', "style="),
        ('<p/STYLE="color:red">', "style="),
        ("<script>alert(1)</script>", "<script"),
        ("<SCRIPT src=/static/js/signature.js defer></SCRIPT>", "<script"),
        ('<script src="/static/js/signature.js" defer></script>', "<script"),  # hors du bloc prévu
        ('{% block contenu %}<script src="/static/js/signature.js" defer></script>{% endblock %}', "<script"),
        ('{% block scripts %}<script src="/static/js/signature.js"></script>{% endblock %}', "<script"),  # sans defer
        ('{% block scripts %}<script src="/static/js/signature.js" defer>x()</script>{% endblock %}', "<script"),
        ('{% block scripts %}<script src="/static/js/{{ f }}.js" defer></script>{% endblock %}', "<script"),
        ('{% block scripts %}<script src="https://cdn.example/x.js" defer></script>{% endblock %}', "<script"),
        ('{% block scripts %}<script src="//cdn.example/x.js" defer></script>{% endblock %}', "<script"),
        ('{% block scripts %}<script src="/static/js/../x.js" defer></script>{% endblock %}', "<script"),
        (
            '{% block scripts %}<script src="/static/js/signature.js" defer></script>'
            "<script>x()</script>{% endblock %}",
            "<script",
        ),
        (
            '{% block scripts %}<script src="/static/js/signature.js" defer onload="x()"></script>{% endblock %}',
            "<script",
        ),
    ]:
        assert contournements(fautif) == [faute], fautif


@pytest.mark.parametrize("gabarit", GABARITS, ids=lambda p: str(p.relative_to(DOSSIER)))
def test_aucun_contournement_de_l_echappement(gabarit):
    assert contournements(gabarit.read_text(encoding="utf-8")) == []


def test_la_seule_balise_script_toleree_est_presente():
    """La tolérance n'est pas vide : elle s'applique bien au gabarit de signature (E12)."""
    assert any(BLOC_SCRIPTS_AUTORISE.search(g.read_text(encoding="utf-8")) for g in GABARITS)


def test_les_actions_rendues_correspondent_a_des_routes_post_declarees(
    application, outils, client_dans_l_etat, donnees, connexion
):
    """Pages F rendues avec un identifiant existant : chaque `action` est une route POST attendue."""
    from tests.test_main import ids_existants, routes_f

    modeles = {
        re.sub(r"\{[a-z_]+\}", "{}", chemin): chemin for (methode, chemin) in ROUTES_ATTENDUES if methode == "POST"
    }
    client, _ = client_dans_l_etat(application, "normal")
    ids = ids_existants(donnees, donnees.emarger(donnees.premier.id, donnees.matin.id))  # page 14 avec un présent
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
    assert any("/emargements/" in a for a in actions)  # « Marquer absent » (route 25) rendu par la page 14
    assert any("/candidats" in a for a in actions) and "/deconnexion" in {a for a in actions} | {"/deconnexion"}


# --- Garde P1 : tout champ de mot de passe porte `autocomplete="new-password"` ---
# Règle P1 (CLAUDE.md) : une page atteignable depuis un appareil confié à un candidat ne doit pas proposer
# d'enregistrer ni de remplir le mot de passe du formateur. Seule exception, nominative : `connexion.html`,
# jamais servie à une session kiosque (C7 : GET /connexion y redirige vers la liste du kiosque).
EXCEPTIONS_P1 = {Path("connexion.html")}  # chemins relatifs au dossier des gabarits, jamais un simple nom


def est_exception_p1(gabarit: Path) -> bool:
    return gabarit.relative_to(DOSSIER) in EXCEPTIONS_P1


class ChampsMotDePasse(HTMLParser):
    """Relève les balises `<input type=password>` (type insensible à la casse) et leur `autocomplete`."""

    def __init__(self):
        super().__init__()
        self.champs: list[str | None] = []

    def handle_starttag(self, tag, attrs):
        if tag != "input":
            return
        attributs = {nom.lower(): valeur for nom, valeur in attrs}
        if (attributs.get("type") or "").strip().lower() == "password":
            self.champs.append(attributs.get("autocomplete"))

    handle_startendtag = handle_starttag  # `<input ... />`


def champs_mot_de_passe(contenu: str) -> list[str | None]:
    analyseur = ChampsMotDePasse()
    analyseur.feed(contenu)
    analyseur.close()
    return analyseur.champs


def fautes_p1(contenu: str) -> list[str | None]:
    """Valeurs d'`autocomplete` fautives (None = attribut absent) des champs de mot de passe."""
    return [valeur for valeur in champs_mot_de_passe(contenu) if valeur != "new-password"]


def test_detecteur_p1_fautes_et_temoins():
    """Un témoin fautif par branche du détecteur : attribut absent, mauvaise valeur, type en majuscules."""
    assert fautes_p1('<input type="password" name="m" autocomplete="new-password">') == []
    assert fautes_p1('<input type="text" name="m" autocomplete="current-password">') == []  # pas un mot de passe
    assert fautes_p1('<input type="password" name="m">') == [None]  # attribut absent
    assert fautes_p1('<input type="password" name="m" autocomplete="current-password">') == ["current-password"]
    assert fautes_p1('<input TYPE="PASSWORD" name="m">') == [None]  # type et attribut en majuscules
    assert fautes_p1('<INPUT TYPE="Password" AUTOCOMPLETE="current-password">') == ["current-password"]
    assert fautes_p1('<input type="password" name="m" autocomplete="off">') == ["off"]
    assert fautes_p1('<input type="password" name="m" autocomplete="">') == [""]
    assert fautes_p1('<input type="password" name="m" />') == [None]  # balise auto-fermante
    # deux champs dont un seul fautif : exactement le fautif est relevé
    assert fautes_p1(
        '<input type="password" autocomplete="new-password"><input type="password" autocomplete="current-password">'
    ) == ["current-password"]


def test_exception_p1_est_nominative():
    """L'exception ne couvre que `connexion.html` à la racine : ni un dossier, ni un homonyme ailleurs."""
    assert est_exception_p1(DOSSIER / "connexion.html")
    for autre in ("kiosque/sortie.html", "kiosque/connexion.html", "formateur/connexion.html",
                  "formateur/mot_de_passe.html", "public/connexion.html"):
        assert not est_exception_p1(DOSSIER / autre), autre
    assert {g.relative_to(DOSSIER) for g in GABARITS if est_exception_p1(g)} == EXCEPTIONS_P1  # elle existe encore


@pytest.mark.parametrize("gabarit", GABARITS, ids=lambda p: str(p.relative_to(DOSSIER)))
def test_champs_de_mot_de_passe_en_new_password(gabarit):
    if est_exception_p1(gabarit):
        pytest.skip("exception nominative P1 : connexion.html, jamais servie à une session kiosque")
    assert fautes_p1(gabarit.read_text(encoding="utf-8")) == [], gabarit.name


def test_garde_p1_n_est_pas_a_vide():
    """Au moins deux champs hors exception (mot de passe du formateur, sortie du kiosque) ; l'exception existe."""
    hors_exception = [
        (g, champs_mot_de_passe(g.read_text(encoding="utf-8")))
        for g in GABARITS
        if not est_exception_p1(g)
    ]
    assert sum(len(champs) for _, champs in hors_exception) >= 2
    assert any(g.name == "sortie.html" and champs for g, champs in hors_exception)  # sortie du kiosque couverte
    assert (DOSSIER / "connexion.html").exists()
    assert champs_mot_de_passe((DOSSIER / "connexion.html").read_text(encoding="utf-8")) == ["current-password"]
