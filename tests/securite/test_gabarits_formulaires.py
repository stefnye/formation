"""Garde des gabarits : formulaires (méthode, action relative, CSRF) et absence de contournement de l'échappement.

CSP `form-action 'self'` (conception 4.6) : une action absolue serait refusée par le navigateur ; un
formulaire sans champ `csrf` ne passerait pas `verifier_csrf`. Les actions rendues par les pages doivent
correspondre à des routes POST déclarées dans `ROUTES_ATTENDUES`.
"""

import html
import re
from html.parser import HTMLParser
from pathlib import Path

import pytest

from app.services.images_entete import NATURES
from tests.test_main import ROUTES_ATTENDUES

DOSSIER = Path(__file__).resolve().parents[2] / "app" / "templates"
GABARITS = sorted(f for f in DOSSIER.rglob("*") if f.is_file())
FORMULAIRE = re.compile(r"<form\b([^>]*)>(.*?)</form>", re.S | re.I)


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
            (
                '{% block scripts %}<script src="/static/js/signature.js" defer></script>'
                "<script>x()</script>{% endblock %}"
            ),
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


# Valeurs admises par NOM de paramètre de chemin (T5c). Déclarées côté tests, jamais lues depuis `app/` : la garde ne
# doit pas suivre une mutation de l'application ; `test_valeurs_de_nature_alignees_sur_l_application` les confronte.
VALEURS_DE_CHEMIN = {
    "nature": "(?:logo|cachet)",
    "jeton": "[A-Za-z0-9_-]{43}",  # secrets.token_urlsafe(32), app/services/qr.py
    "reponse_id": "[0-9a-f]{32}",  # clé de réponse d'évaluation en hexadécimal (route 54), pas un entier (R8c)
}
VALEUR_IDENTIFIANT = "[1-9][0-9]*"  # tout autre paramètre nommé `*_id`
PARAMETRE = re.compile(r"\{([a-z_]+)\}")


def valeur_de_chemin(nom: str) -> str:
    if nom in VALEURS_DE_CHEMIN:  # avant la règle `*_id` : `reponse_id` n'est pas un entier
        return VALEURS_DE_CHEMIN[nom]
    if nom.endswith("_id"):
        return VALEUR_IDENTIFIANT
    raise ValueError(f"paramètre de chemin sans valeur admise : {nom!r} (à déclarer dans VALEURS_DE_CHEMIN)")


def motifs_post(routes) -> dict[str, re.Pattern]:
    """Motif de chaque route POST déclarée : texte littéral échappé, chaque `{nom}` remplacé par sa valeur typée."""
    motifs = {}
    for methode, chemin in routes:
        if methode != "POST":
            continue
        morceaux = PARAMETRE.split(chemin)  # alternance texte / nom
        motif = "".join(
            valeur_de_chemin(morceau) if i % 2 else re.escape(morceau) for i, morceau in enumerate(morceaux)
        )
        motifs[chemin] = re.compile(motif)
    return motifs


def route_post_de(action: str, motifs: dict[str, re.Pattern]) -> str | None:
    """Chemin déclaré dont `action` est une instance exacte (`fullmatch`), sinon None."""
    for chemin, motif in motifs.items():
        if motif.fullmatch(action):
            return chemin
    return None


JETON_TEST = "A" * 43
CLE_TEST = "0123456789abcdef" * 2  # forme d'une clé de réponse d'évaluation (32 caractères hexadécimaux)


def test_route_post_de_temoins():
    motifs = motifs_post(ROUTES_ATTENDUES)
    assert motifs, "aucune route POST : la garde passerait à vide"
    for sain, attendu in [
        ("/formateur/parametres/images/logo", "/formateur/parametres/images/{nature}"),
        ("/formateur/parametres/images/cachet/supprimer", "/formateur/parametres/images/{nature}/supprimer"),
        ("/formateur/formations/3/candidats", "/formateur/formations/{formation_id}/candidats"),
        ("/deconnexion", "/deconnexion"),
        (f"/e/{JETON_TEST}/candidats/12", "/e/{jeton}/candidats/{candidat_id}"),
        (
            f"/formateur/formations/3/evaluation/reponses/{CLE_TEST}/supprimer",
            "/formateur/formations/{formation_id}/evaluation/reponses/{reponse_id}/supprimer",
        ),  # `reponse_id` lu avant la règle `*_id`
    ]:
        assert route_post_de(sain, motifs) == attendu, sain
    for fautif in (
        "/formateur/parametres/images/photo",  # valeur hors liste
        "/formateur/parametres/images/1",  # nombre à la place de `nature`
        "/formateur/formations/logo/modifier",  # mot à la place d'un identifiant
        "/formateur/formations/0/modifier",
        "/formateur/formations/1a/modifier",
        "/formateur/parametres/images/LOGO",
        "/formateur/parametres/images/logo/",  # ancrage final
        "/x/formateur/parametres/images/logo",  # ancrage initial
        "/formateur/parametres/images/logo.png",  # route GET 45, pas POST
        "/e/court/candidats/1",  # jeton mal formé
        f"/e/{JETON_TEST}x/candidats/1",
        "/formateur/formations/3/evaluation/reponses/12/supprimer",  # entier à la place d'une clé
        f"/formateur/formations/3/evaluation/reponses/{CLE_TEST.upper()}/supprimer",
        f"/formateur/formations/3/evaluation/reponses/{CLE_TEST[:-1]}/supprimer",
        f"/formateur/formations/3/evaluation/reponses/{CLE_TEST}0/supprimer",
    ):
        assert route_post_de(fautif, motifs) is None, fautif
    with pytest.raises(ValueError):
        motifs_post({("POST", "/x/{inconnu}"): ("F", None)})
    assert motifs_post({("GET", "/x/{inconnu}"): ("F", None)}) == {}  # seules les routes POST sont lues


def test_valeurs_de_nature_alignees_sur_l_application():
    """`nature` est déclarée côté tests ; elle doit égaler exactement `NATURES`, et chaque paramètre POST a sa valeur."""
    assert re.fullmatch(r"\(\?:([a-z|]+)\)", VALEURS_DE_CHEMIN["nature"])
    declarees = set(re.fullmatch(r"\(\?:([a-z|]+)\)", VALEURS_DE_CHEMIN["nature"]).group(1).split("|"))
    assert declarees == set(NATURES)
    noms = {
        nom for (methode, chemin) in ROUTES_ATTENDUES if methode == "POST" for nom in PARAMETRE.findall(chemin)
    }
    assert noms, "aucun paramètre de chemin POST : la vérification passerait à vide"
    for nom in noms:
        valeur_de_chemin(nom)  # lève si absent
    # `reponse_id` : même forme que le motif de la route 54 (seule lecture de `app/`, pour comparer, jamais pour la garde)
    from app.routes.evaluation_formateur import IdReponse

    (motif_app,) = [m.pattern for m in IdReponse.metadata if getattr(m, "pattern", None)]
    assert motif_app == "^" + VALEURS_DE_CHEMIN["reponse_id"] + "$"


# Routes de téléchargement (55, 56) : 409 tant que l'évaluation n'est pas close (page 49 réaffichée, ses formulaires
# contrôlés), puis fichier en pièce jointe, jamais lu comme une page (arbitrage R8c, `docs/evaluation.md` §16).
EXPORTS_EVALUATION = {
    "/formateur/formations/{formation_id}/evaluation.pdf": "application/pdf",
    "/formateur/formations/{formation_id}/evaluation.csv": "text/csv; charset=utf-8",
}


def _parcourir_les_pages_f(application, outils, client, ids, motifs, close: bool) -> tuple[int, set[str], int]:
    """GET de chaque route F : (pages HTML lues, actions rendues, exports d'évaluation rencontrés).

    Toute page sert 200, sauf un export avant la clôture (409, page HTML). Un export après la clôture est un fichier
    du type attendu, en pièce jointe, dont le contenu n'est pas lu comme du HTML (un texte libre peut y figurer brut).
    """
    from tests.test_main import routes_f

    pages, exports, actions = 0, 0, set()
    for route in routes_f(application, outils):
        if "GET" not in route.methods:
            continue
        reponse = client.get(outils.chemin_concret(route, ids))
        if route.path in EXPORTS_EVALUATION:
            exports += 1
            if close:
                assert reponse.status_code == 200, route.path
                assert reponse.headers["content-type"] == EXPORTS_EVALUATION[route.path], route.path
                assert reponse.headers["content-disposition"].startswith("attachment;"), route.path
                continue
            assert reponse.status_code == 409, route.path
            assert reponse.headers["content-type"].startswith("text/html"), route.path  # page 49 réaffichée
        else:
            assert reponse.status_code == 200, route.path
        if not reponse.headers["content-type"].startswith("text/html"):
            continue  # image, feuille PDF d'émargement : aucun formulaire
        pages += 1
        for action in re.findall(r'<form\b[^>]*\baction="([^"]*)"', reponse.text):
            actions.add(action)
            assert route_post_de(action, motifs) is not None, action
    return pages, actions, exports


# Page 49 dans chacun de ses états (G3, règle « Une garde qui rend des pages à états … »). Actions exactes attendues,
# suffixes de `/formateur/formations/{id}/evaluation` ; `{cle}` : une entrée par réponse enregistrée. Déclarées côté
# tests ; `test_etats_de_la_page_49_alignes_sur_l_application` confronte les noms d'états à `_etat` (lecture de `app/`
# pour comparer seulement). `a_venir` a les formulaires d'`ouverte` mais il est rendu aussi : son libellé diffère et
# une condition du gabarit peut l'en séparer.
ACTIONS_PAGE_49 = {
    "periode_passee": set(),  # jamais ouverte, après le dernier jour : aucun formulaire propre à la page
    "non_ouverte": {"/ouvrir"},  # « Ouvrir l'évaluation »
    "ouverte": {"/suspendre", "/qr/regenerer", "/clore"},
    "a_venir": {"/suspendre", "/qr/regenerer", "/clore"},  # ouverte, formation pas encore commencée
    "suspendue": {"/ouvrir", "/clore"},  # « Reprendre »
    "terminee": {"/clore"},  # non close, après le dernier jour (EV4b, Q81)
    "close": {"/reponses/{cle}/supprimer"},
}
ACTIONS_COMMUNES = {"/deconnexion"}  # gabarit de base
LIBELLES_PAGE_49 = {  # texte exact de « État : » (fullmatch) ; garantit que l'état rendu est celui qu'on visite
    "periode_passee": "Non ouverte",
    "non_ouverte": "Non ouverte",
    "ouverte": "Ouverte",
    "a_venir": r"Ouverte, accessible aux candidats à partir du [0-9]{2}/[0-9]{2}",
    "suspendue": "Suspendue",
    "terminee": "Terminée",
    "close": "Close",
}
BOUTON_OUVRIR = {"non_ouverte": "Ouvrir l'évaluation", "suspendue": "Reprendre"}  # même formulaire, deux libellés
LIBELLE_ETAT = re.compile(r"<strong>État :\s*(.*?)\s*</strong>", re.S)
BOUTON = re.compile(r"<button\b[^>]*>(.*?)</button>", re.S)


def ecarts_etat_rendu(etat: str, page: str) -> list[str]:
    """Écarts entre la page rendue et l'état visité : libellé « État : », libellé du bouton d'ouverture."""
    ecarts = []
    libelle = LIBELLE_ETAT.search(page)
    if not libelle or not re.fullmatch(LIBELLES_PAGE_49[etat], html.unescape(libelle.group(1))):
        ecarts.append("libellé")
    if etat in BOUTON_OUVRIR and BOUTON_OUVRIR[etat] not in map(html.unescape, BOUTON.findall(page)):
        ecarts.append("bouton")
    return ecarts


def attendues_page_49(etat: str, base: str, cles: list[str]) -> set[str]:
    """Actions exactes de la page 49 dans `etat` (KeyError pour un état non déclaré)."""
    attendues = set(ACTIONS_COMMUNES)
    for suffixe in ACTIONS_PAGE_49[etat]:
        if "{cle}" in suffixe:
            attendues |= {base + suffixe.replace("{cle}", cle) for cle in cles}
        else:
            attendues.add(base + suffixe)
    return attendues


def ecarts_page_49(etat: str, base: str, actions: list[str], cles: list[str] = ()) -> tuple[set[str], set[str]]:
    """(manquantes, en trop) ; une action rendue deux fois compte en trop (un formulaire par action)."""
    attendues = attendues_page_49(etat, base, list(cles))
    doublons = {a for a in actions if actions.count(a) > 1}
    return attendues - set(actions), (set(actions) - attendues) | doublons


def test_ecarts_page_49_temoins():
    """Témoin sain puis témoins fautifs, par état : action manquante, action en trop (même valide), doublon."""
    base = "/formateur/formations/3/evaluation"
    cle = "0123456789abcdef" * 2
    for etat in ACTIONS_PAGE_49:
        cles = [cle] if etat == "close" else []
        saines = sorted(attendues_page_49(etat, base, cles))
        assert ecarts_page_49(etat, base, saines, cles) == (set(), set()), etat
        assert ecarts_page_49(etat, base, saines + saines[:1], cles) == (set(), {saines[0]}), etat  # doublon
        for retiree in saines:
            assert ecarts_page_49(etat, base, [a for a in saines if a != retiree], cles) == ({retiree}, set())
        for suffixe in ("/ouvrir", "/suspendre", "/qr/regenerer", "/clore", f"/reponses/{cle}/supprimer"):
            if base + suffixe not in saines:
                assert ecarts_page_49(etat, base, saines + [base + suffixe], cles) == (set(), {base + suffixe})
    # branches propres à `close` : une suppression par réponse, aucune clé inventée
    assert ecarts_page_49("close", base, ["/deconnexion"], []) == (set(), set())
    autre = "f" * 32
    assert ecarts_page_49("close", base, ["/deconnexion", f"{base}/reponses/{autre}/supprimer"], [cle]) == (
        {f"{base}/reponses/{cle}/supprimer"},
        {f"{base}/reponses/{autre}/supprimer"},
    )
    autre_formation = "/formateur/formations/4/evaluation"  # action d'une autre formation : manquante et en trop
    assert ecarts_page_49("non_ouverte", autre_formation, ["/deconnexion", f"{base}/ouvrir"]) == (
        {f"{autre_formation}/ouvrir"},
        {f"{base}/ouvrir"},
    )
    with pytest.raises(KeyError):
        attendues_page_49("rouverte", base, [])


def test_ecarts_etat_rendu_temoins():
    """Témoins sains par état, puis un témoin fautif par branche : libellé absent, libellé d'un autre état, bouton."""

    def page(libelle: str, bouton: str = "Clore et voir les résultats") -> str:
        return f'<p><strong>État :\n{libelle}\n</strong></p><form><button type="submit">{bouton}</button></form>'

    ouvrir = "Ouvrir l&#39;évaluation"  # apostrophe échappée par Jinja
    saines = {
        "periode_passee": page("Non ouverte"),
        "non_ouverte": page("Non ouverte", ouvrir),
        "ouverte": page("Ouverte"),
        "a_venir": page("Ouverte, accessible aux candidats à partir du 11/01"),
        "suspendue": page("Suspendue", "Reprendre"),
        "terminee": page("Terminée"),
        "close": page("Close"),
    }
    assert set(saines) == set(ACTIONS_PAGE_49)
    for etat, texte in saines.items():
        assert ecarts_etat_rendu(etat, texte) == [], etat
    assert ecarts_etat_rendu("ouverte", "<p>Ouverte</p>") == ["libellé"]  # libellé absent
    assert ecarts_etat_rendu("a_venir", saines["ouverte"]) == ["libellé"]  # état voisin, mêmes formulaires
    assert ecarts_etat_rendu("ouverte", saines["a_venir"]) == ["libellé"]  # pas un simple début de texte
    assert ecarts_etat_rendu("a_venir", page("Ouverte, accessible aux candidats à partir du {{ debut }}")) == [
        "libellé"
    ]
    assert ecarts_etat_rendu("non_ouverte", page("Non ouverte", "Reprendre")) == ["bouton"]
    assert ecarts_etat_rendu("suspendue", page("Suspendue", ouvrir)) == ["bouton"]
    assert ecarts_etat_rendu("suspendue", page("Suspendue")) == ["bouton"]


def test_etats_de_la_page_49_alignes_sur_l_application():
    """Les états déclarés ici sont exactement ceux que `_etat` renvoie (un état ajouté à l'application échoue ici)."""
    import ast

    source = (DOSSIER.parent / "routes" / "evaluation_formateur.py").read_text(encoding="utf-8")
    (fonction,) = [n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.FunctionDef) and n.name == "_etat"]
    renvoyes = set()
    for retour in (n for n in ast.walk(fonction) if isinstance(n, ast.Return)):
        valeurs = [retour.value.body, retour.value.orelse] if isinstance(retour.value, ast.IfExp) else [retour.value]
        for valeur in valeurs:
            assert isinstance(valeur, ast.Constant) and isinstance(valeur.value, str), ast.dump(valeur)
            renvoyes.add(valeur.value)
    assert renvoyes == set(ACTIONS_PAGE_49) == set(LIBELLES_PAGE_49)


def _controler_la_page_49(client, base: str, etat: str, motifs, cles: list[str] = (), statut: int = 200) -> str:
    """GET de la page 49 (ou d'un export refusé qui la réaffiche) : état rendu, actions déclarées et exactes."""
    chemin = base if statut == 200 else base + ".pdf"
    reponse = client.get(chemin)
    assert reponse.status_code == statut, (etat, chemin)
    assert ecarts_etat_rendu(etat, reponse.text) == [], etat
    actions = re.findall(r'<form\b[^>]*\baction="([^"]*)"', reponse.text)
    for action in actions:
        assert route_post_de(action, motifs) is not None, (etat, action)
    assert ecarts_page_49(etat, base, actions, cles) == (set(), set()), etat
    return reponse.text


def test_les_actions_rendues_correspondent_a_des_routes_post_declarees(
    application, outils, client_dans_l_etat, donnees, connexion, horloge_figee
):
    """Pages F rendues avec un identifiant existant : chaque `action` est une route POST attendue (valeurs typées).

    Parcours complet des pages F deux fois (arbitrages EV4, §15, et R8c, §16) : évaluation **ouverte** pendant la
    formation (la page 51 sert 200, les exports répondent 409), puis **close** avec une réponse (exports téléchargés).
    Page 49 dans **chacun** de ses états (G3, §17), actions exactes de `ACTIONS_PAGE_49`, page elle-même et export
    refusé qui la réaffiche (409) : période passée sans ouverture, non ouverte, ouverte, à venir, suspendue, terminée,
    close. Tous les états déclarés sont visités.
    """
    from datetime import datetime, timezone

    from app.modeles import evaluations, images_entete
    from app.services import evaluation
    from app.services.images_entete import valider
    from tests.test_main import PNG_TEST, ids_existants

    motifs = motifs_post(ROUTES_ATTENDUES)
    pendant = datetime(2027, 1, 11, 13, 0, tzinfo=timezone.utc)  # premier jour de la formation de `donnees`
    veille = datetime(2027, 1, 10, 12, 0, tzinfo=timezone.utc)  # avant le premier jour (Paris)
    lendemain = datetime(2027, 1, 13, 12, 0, tzinfo=timezone.utc)  # après le dernier jour (Paris)
    fid = donnees.formation.id
    images_entete.enregistrer(connexion, "logo", valider(PNG_TEST))  # la page 41 rend alors la suppression du logo
    ids = ids_existants(donnees, donnees.emarger(donnees.premier.id, donnees.matin.id))  # page 14 avec un présent
    base = f"/formateur/formations/{fid}/evaluation"
    visites = []
    clients = {}

    def a_l_instant(instant: datetime):
        """Horloge figée à `instant`, client connecté à cet instant (une session ne survit pas à un saut de jours)."""
        horloge_figee(instant)
        if instant not in clients:
            clients[instant], _ = client_dans_l_etat(application, "normal")
        return clients[instant]

    def page_49(etat: str, cles: list[str] = ()) -> None:
        _controler_la_page_49(client, base, etat, motifs, list(cles))
        if etat != "close":  # un export refusé réaffiche la page 49 dans le même état
            _controler_la_page_49(client, base, etat, motifs, list(cles), statut=409)
        visites.append(etat)

    # 1. Aucune évaluation : après le dernier jour, puis pendant la formation.
    client = a_l_instant(lendemain)
    page_49("periode_passee")
    client = a_l_instant(pendant)
    page_49("non_ouverte")

    # 2. Évaluation ouverte : parcours complet des pages F.
    assert evaluations.ouvrir(connexion, fid, pendant) is evaluations.ResultatOuverture.OUVERTE
    pages, actions, exports = _parcourir_les_pages_f(application, outils, client, ids, motifs, close=False)
    assert pages >= 5
    assert exports == len(EXPORTS_EVALUATION), "exports absents du parcours : chemins de EXPORTS_EVALUATION périmés"
    assert any("/emargements/" in a for a in actions)  # « Marquer absent » (route 25) rendu par la page 14
    assert any("/candidats" in a for a in actions)
    assert "/deconnexion" in actions  # formulaire du gabarit de base, rendu par les pages F
    assert {
        "/formateur/parametres/images/logo",
        "/formateur/parametres/images/cachet",
        "/formateur/parametres/images/logo/supprimer",
    } <= actions
    assert {f"{base}/suspendre", f"{base}/qr/regenerer", f"{base}/clore"} <= actions, "page 49 ouverte non contrôlée"
    page_49("ouverte")
    client = a_l_instant(veille)
    page_49("a_venir")

    # 3. Suspendue, puis reprise et une réponse ; terminée après le dernier jour.
    client = a_l_instant(pendant)
    assert evaluations.suspendre(connexion, fid) is evaluations.ResultatSuspension.SUSPENDUE
    page_49("suspendue")
    assert evaluations.ouvrir(connexion, fid, pendant) is evaluations.ResultatOuverture.OUVERTE  # « Reprendre »
    jeton = evaluations.lire_par_formation(connexion, fid).jeton
    reponse = evaluation.valider([("satisfaction", "4")]).reponse
    resultat = evaluations.enregistrer_reponse(connexion, jeton, donnees.premier.id, reponse)
    assert resultat is evaluations.Resultat.ENREGISTREE
    client = a_l_instant(lendemain)
    page_49("terminee")

    # 4. Close, avec une réponse : formulaire de suppression et téléchargements.
    client = a_l_instant(pendant)
    assert evaluations.clore(connexion, fid, int(pendant.timestamp())) is not None
    pages_closes, actions_closes, exports_clos = _parcourir_les_pages_f(
        application, outils, client, ids, motifs, close=True
    )
    assert pages_closes == pages - len(EXPORTS_EVALUATION)
    assert exports_clos == len(EXPORTS_EVALUATION)
    suppressions = [a for a in actions_closes if re.fullmatch(re.escape(base) + r"/reponses/[0-9a-f]{32}/supprimer", a)]
    assert len(suppressions) == 1, "page 49 close non contrôlée"
    assert f"{base}/suspendre" not in actions_closes  # l'état « close » est bien celui qui est rendu
    page_49("close", [r.id.hex() for r in evaluations.lister_reponses(connexion, fid)])

    assert sorted(visites) == sorted(ACTIONS_PAGE_49), "un état de la page 49 n'est pas visité"


# --- Garde P1 : tout champ de mot de passe porte `autocomplete="new-password"` ---
# Règle P1 (CLAUDE.md) : une page atteignable depuis un appareil confié à un candidat ne doit pas proposer
# d'enregistrer ni de remplir le mot de passe du formateur. Exceptions nominatives par (gabarit, champ), chacune
# associée à la route GET qui sert le gabarit (arbitrage Opus P1/T5b) :
#   - `connexion.html`, champ `mot_de_passe` : jamais servie à une session kiosque (C7 : GET /connexion y
#     redirige vers la liste du kiosque) ;
#   - `formateur/mot_de_passe.html`, champ `mot_de_passe_actuel` seulement : la page est sous
#     `formateur_ou_changement_mdp` (Etat.NORMAL, Etat.MOT_DE_PASSE_A_CHANGER) ; le kiosque obtient 303 / 403.
# Les chemins sont relatifs au dossier des gabarits, jamais un simple nom ; les autres champs restent stricts.
EXCEPTIONS_P1 = {
    (Path("connexion.html"), "mot_de_passe"): "/connexion",
    (Path("formateur/mot_de_passe.html"), "mot_de_passe_actuel"): "/formateur/mot-de-passe",
}


def est_exception_p1(gabarit: Path, champ: str | None) -> bool:
    return (gabarit.relative_to(DOSSIER), champ) in EXCEPTIONS_P1


class ChampsMotDePasse(HTMLParser):
    """Relève les balises `<input type=password>` (type insensible à la casse) : (name, autocomplete)."""

    def __init__(self):
        super().__init__()
        self.champs: list[tuple[str | None, str | None]] = []

    def handle_starttag(self, tag, attrs):
        if tag != "input":
            return
        attributs = {nom.lower(): valeur for nom, valeur in attrs}
        if (attributs.get("type") or "").strip().lower() == "password":
            self.champs.append((attributs.get("name"), attributs.get("autocomplete")))

    handle_startendtag = handle_starttag  # `<input ... />`


def champs_mot_de_passe(contenu: str) -> list[tuple[str | None, str | None]]:
    analyseur = ChampsMotDePasse()
    analyseur.feed(contenu)
    analyseur.close()
    return analyseur.champs


def fautes_p1(contenu: str, gabarit: Path | None = None) -> list[str | None]:
    """Valeurs d'`autocomplete` fautives (None = attribut absent) ; ignore seulement le champ exempté de `gabarit`.

    `gabarit` est relatif au dossier des gabarits (ex. `Path("connexion.html")`) ; sans lui, aucune exception.
    """
    return [
        valeur
        for nom, valeur in champs_mot_de_passe(contenu)
        if valeur != "new-password" and (gabarit, nom) not in EXCEPTIONS_P1
    ]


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


MOT_DE_PASSE = Path("formateur/mot_de_passe.html")


def test_detecteur_p1_exceptions_par_gabarit_et_par_champ():
    """T5b point 2 : une exception ne vaut que pour son gabarit ET son nom de champ."""
    def champ(nom, valeur="current-password"):
        return f'<input type="password" name="{nom}" autocomplete="{valeur}">'

    # témoins sains : champ exempté en current-password dans son gabarit
    assert fautes_p1(champ("mot_de_passe_actuel"), MOT_DE_PASSE) == []
    assert fautes_p1(champ("mot_de_passe"), Path("connexion.html")) == []
    # nouveau champ en current-password dans le gabarit exempté : relevé
    assert fautes_p1(champ("nouveau_mot_de_passe"), MOT_DE_PASSE) == ["current-password"]
    assert fautes_p1(champ("confirmation"), MOT_DE_PASSE) == ["current-password"]
    # champ exempté ailleurs : relevé
    assert fautes_p1(champ("mot_de_passe_actuel"), Path("kiosque/sortie.html")) == ["current-password"]
    assert fautes_p1(champ("mot_de_passe_actuel"), Path("formateur/connexion.html")) == ["current-password"]
    # champ exempté d'un autre gabarit, ou autre nom dans ce gabarit : relevé
    assert fautes_p1(champ("mot_de_passe"), MOT_DE_PASSE) == ["current-password"]
    assert fautes_p1(champ("mot_de_passe_actuel"), Path("connexion.html")) == ["current-password"]
    # sans gabarit : aucune exception
    assert fautes_p1(champ("mot_de_passe")) == ["current-password"]


def test_exception_p1_est_nominative():
    """Ni un dossier, ni un homonyme ailleurs, ni un autre champ du même gabarit."""
    assert est_exception_p1(DOSSIER / "connexion.html", "mot_de_passe")
    assert est_exception_p1(DOSSIER / "formateur/mot_de_passe.html", "mot_de_passe_actuel")
    for autre, champ in (
        ("mot_de_passe.html", "mot_de_passe_actuel"),  # racine
        ("kiosque/mot_de_passe.html", "mot_de_passe_actuel"),
        ("formateur/connexion.html", "mot_de_passe"),
        ("public/connexion.html", "mot_de_passe"),
        ("kiosque/sortie.html", "mot_de_passe"),
        ("formateur/mot_de_passe.html", "nouveau_mot_de_passe"),
        ("formateur/mot_de_passe.html", "confirmation"),
        ("formateur/mot_de_passe.html", None),
        ("connexion.html", "mot_de_passe_actuel"),
    ):
        assert not est_exception_p1(DOSSIER / autre, champ), (autre, champ)
    assert set(EXCEPTIONS_P1) == {
        (Path("connexion.html"), "mot_de_passe"),
        (Path("formateur/mot_de_passe.html"), "mot_de_passe_actuel"),
    }


@pytest.mark.parametrize("gabarit", GABARITS, ids=lambda p: str(p.relative_to(DOSSIER)))
def test_champs_de_mot_de_passe_en_new_password(gabarit):
    """Tous les gabarits sont contrôlés champ par champ (aucun saut)."""
    assert fautes_p1(gabarit.read_text(encoding="utf-8"), gabarit.relative_to(DOSSIER)) == [], gabarit.name


def test_garde_p1_n_est_pas_a_vide():
    contenus = {g.relative_to(DOSSIER): champs_mot_de_passe(g.read_text(encoding="utf-8")) for g in GABARITS}
    hors_exception = {
        chemin: [(n, a) for n, a in champs if (chemin, n) not in EXCEPTIONS_P1] for chemin, champs in contenus.items()
    }
    assert hors_exception[Path("kiosque/sortie.html")]  # sortie du kiosque contrôlée
    assert len(hors_exception[MOT_DE_PASSE]) >= 2  # nouveau_mot_de_passe et confirmation
    # les champs exemptés existent bel et bien, avec la valeur qui justifie l'exception
    for (chemin, nom) in EXCEPTIONS_P1:
        assert (nom, "current-password") in contenus[chemin], (chemin, nom)


# --- Les gabarits d'exception ne sont jamais servis au kiosque (T5b points 3 et 4) ---
def sert_un_mot_de_passe(client, chemin: str) -> bool:
    """Vrai si la page répond 200 avec au moins un champ de mot de passe (sans suivre les redirections)."""
    reponse = client.get(chemin, follow_redirects=False)
    return reponse.status_code == 200 and bool(champs_mot_de_passe(reponse.text))


def test_exceptions_p1_jamais_servies_au_kiosque(application, client_dans_l_etat):
    client, csrf = client_dans_l_etat(application, "kiosque")
    assert EXCEPTIONS_P1
    # témoin fautif : une page kiosque avec champ de mot de passe est bien reconnue (la vérification n'est pas à vide)
    assert sert_un_mot_de_passe(client, "/formateur/kiosque/sortie")
    for chemin in EXCEPTIONS_P1.values():
        assert not sert_un_mot_de_passe(client, chemin), chemin
        reponse = client.get(chemin, follow_redirects=False)
        assert reponse.status_code == 303, chemin
        assert reponse.headers["location"] == "/formateur/kiosque", chemin
        assert 'type="password"' not in reponse.text, chemin
    reponse = client.post(
        "/formateur/mot-de-passe",
        data={"csrf": csrf, "mot_de_passe_actuel": "x", "nouveau_mot_de_passe": "y", "confirmation": "y"},
        follow_redirects=False,
    )
    assert reponse.status_code == 403


# Directives Jinja qui désignent un autre gabarit ; lues dans les seules balises `{% … %}` (tirets de contrôle,
# espaces, guillemets simples ou doubles compris). Un nom cité en texte ou en commentaire HTML n'est pas relevé.
DIRECTIVE_GABARIT = re.compile(r"\{%[-+]?\s*(include|extends|import|from)\b(.*?)[-+]?%\}", re.S)
NOM_ENTRE_GUILLEMETS = re.compile(r"""(["'])(.*?)\1""")


def citations_dans_gabarit(contenu: str, nom: str) -> int:
    """Nombre de directives `include`/`extends`/`import`/`from … import` qui citent le gabarit `nom`."""
    total = 0
    for _, reste in DIRECTIVE_GABARIT.findall(contenu):
        total += sum(1 for _, cite in NOM_ENTRE_GUILLEMETS.findall(reste) if cite == nom)
    return total


def fichiers_qui_citent(nom: str, racine: Path) -> list[Path]:
    """Fichiers sous `racine` qui citent `nom`, une entrée par occurrence.

    - `.py` : la chaîne `"nom"` ou `'nom'` ;
    - `templates/**/*.html` : une directive `include`, `extends`, `import` ou `from … import` qui cite `nom`,
      hors du gabarit `nom` lui-même (un gabarit peut se citer sans conséquence).
    """
    trouves = []
    for fichier in sorted(racine.rglob("*.py")):
        contenu = fichier.read_text(encoding="utf-8")
        trouves += [fichier.relative_to(racine)] * (contenu.count(f'"{nom}"') + contenu.count(f"'{nom}'"))
    dossier_gabarits = racine / "templates"
    for fichier in sorted(dossier_gabarits.rglob("*.html")):
        if fichier.relative_to(dossier_gabarits).as_posix() == nom:
            continue
        compte = citations_dans_gabarit(fichier.read_text(encoding="utf-8"), nom)
        trouves += [fichier.relative_to(racine)] * compte
    return trouves


def test_fichiers_qui_citent_temoins(tmp_path):
    (tmp_path / "routes").mkdir()
    (tmp_path / "templates").mkdir()
    (tmp_path / "routes" / "auth.py").write_text('render("formateur/mot_de_passe.html")\n', encoding="utf-8")
    assert fichiers_qui_citent("formateur/mot_de_passe.html", tmp_path) == [Path("routes/auth.py")]  # témoin sain
    (tmp_path / "routes" / "kiosque.py").write_text("render('formateur/mot_de_passe.html')\n", encoding="utf-8")
    assert fichiers_qui_citent("formateur/mot_de_passe.html", tmp_path) == [
        Path("routes/auth.py"),
        Path("routes/kiosque.py"),
    ]  # témoin fautif
    assert fichiers_qui_citent("connexion.html", tmp_path) == []  # un homonyme préfixé n'est pas une citation


def test_fichiers_qui_citent_gabarits_temoins(tmp_path):
    """Un témoin fautif par branche de la lecture des gabarits ; témoins sains en tête."""
    gabarits = tmp_path / "templates"
    (gabarits / "kiosque").mkdir(parents=True)
    liste = gabarits / "kiosque" / "liste_noms.html"

    def citants(contenu: str, nom: str = "connexion.html", fichier: Path = liste) -> list[Path]:
        fichier.write_text(contenu, encoding="utf-8")
        resultat = fichiers_qui_citent(nom, tmp_path)
        fichier.unlink()
        return resultat

    cible = [Path("templates/kiosque/liste_noms.html")]
    # témoins sains
    assert citants('{% include "_mention_information.html" %}') == []
    assert citants("<p>connexion.html</p> {# {% include 'x' %} #}") == []  # hors directive
    assert citants('<a href="connexion.html">x</a>') == []
    assert citants('{% include "connexion.html.bak" %}') == []  # homonyme suffixé
    assert citants('{% include "autre/connexion.html" %}') == []  # homonyme préfixé
    # témoins fautifs, un par branche
    assert citants('{% include "connexion.html" %}') == cible  # mutation exploratoire de R4e
    assert citants('{% extends "connexion.html" %}') == cible
    assert citants('{% import "connexion.html" as c %}') == cible
    assert citants('{% from "connexion.html" import champ %}') == cible
    assert citants("{% include 'connexion.html' %}") == cible  # guillemets simples
    assert citants('{%- include "connexion.html" -%}') == cible  # tirets de contrôle
    assert citants('{%include "connexion.html"%}') == cible  # sans espace
    assert citants('{% include "connexion.html" ignore missing %}') == cible
    assert citants('{% include ["x.html", "connexion.html"] %}') == cible
    assert citants('{% include\n   "connexion.html" %}') == cible  # directive sur plusieurs lignes (re.S)
    assert citants('{%- from\n"connexion.html" import x -%}') == cible  # idem, avec tirets de contrôle
    assert citants('{% include "connexion.html" %}{% include "connexion.html" %}') == cible * 2  # par occurrence
    assert citants('{% include "formateur/mot_de_passe.html" %}', "formateur/mot_de_passe.html") == cible
    # le gabarit d'exception ne compte pas pour lui-même ; un homonyme dans un autre dossier, si
    assert citants('{% include "connexion.html" %}', fichier=gabarits / "connexion.html") == []
    assert citants('{% include "connexion.html" %}', fichier=gabarits / "kiosque" / "connexion.html") == [
        Path("templates/kiosque/connexion.html")
    ]


def test_gabarits_d_exception_rendus_par_auth_seulement():
    app = DOSSIER.parent
    assert app.name == "app" and (app / "routes" / "auth.py").exists()
    for chemin, _ in EXCEPTIONS_P1:
        assert fichiers_qui_citent(chemin.as_posix(), app) == [Path("routes/auth.py")], chemin


def test_aucun_gabarit_ne_cite_un_gabarit_d_exception():
    """Garde P1 sur les gabarits : ni `include`, `extends`, `import` ni `from … import` d'un gabarit d'exception.

    Un gabarit du kiosque qui inclurait `connexion.html` servirait un champ de mot de passe à un appareil confié
    à un candidat (mutation exploratoire de R4e). Les gabarits ajoutés plus tard sont parcourus aussi.
    """
    app = DOSSIER.parent
    assert list((app / "templates").rglob("*.html")), "aucun gabarit : la garde passerait à vide"
    for chemin, _ in EXCEPTIONS_P1:
        citants = [f for f in fichiers_qui_citent(chemin.as_posix(), app) if f.suffix == ".html"]
        assert citants == [], (chemin, citants)
