"""Routes 8 à 13 et 21 : formations, demi-journées, ajout de candidats (D3 à D9, D12 à D14, D17)."""

import re
from datetime import date, datetime, timezone

import pytest

from app.modeles import candidats, demi_journees, formations
from tests.conftest import (
    AUTRE_NOM_CANDIDAT_TEST,
    FORMATION_JOURNAL_TEST,
    NOM_CANDIDAT_TEST,
)

TABLES = ("formations", "demi_journees", "candidats", "jetons_qr", "emargements")


def instantane(connexion):
    return {t: connexion.execute(f"SELECT * FROM {t} ORDER BY 1").fetchall() for t in TABLES}


def valides(**remplacements):
    return {"nom": "Sécurité incendie", "date_debut": "2027-02-01", "date_fin": "2027-02-02", **remplacements}


# --- Création (routes 8 et 9) --------------------------------------------------------------------


def test_formulaire_de_creation(formateur):
    html = formateur.client.get("/formateur/formations/nouvelle").text
    assert 'action="/formateur/formations"' in html and 'name="csrf"' in html
    assert 'type="date"' in html


def test_creation_nominale_valeurs_normalisees(formateur, connexion, horloge_figee):
    reponse = formateur.client.post(
        "/formateur/formations",
        data=valides(nom="  Sécurité   incendie  ", csrf=formateur.csrf),
        follow_redirects=False,
    )
    ligne = connexion.execute("SELECT id, nom, date_debut, date_fin FROM formations").fetchone()
    assert reponse.status_code == 303
    assert reponse.headers["location"] == f"/formateur/formations/{ligne['id']}"
    assert (ligne["nom"], ligne["date_debut"], ligne["date_fin"]) == ("Sécurité incendie", "2027-02-01", "2027-02-02")
    page = formateur.client.get(reponse.headers["location"])
    assert page.status_code == 200 and "Sécurité incendie" in page.text


REFUS = [
    ("nom vide", valides(nom="")),
    ("nom d'espaces", valides(nom="   ")),
    ("nom de 201 caractères", valides(nom="a" * 201)),
    ("caractère nul", valides(nom="Nom\x00piégé")),
    ("DEL", valides(nom="Nom\x7fpiégé")),
    ("inversion bidirectionnelle", valides(nom="Nom\u202epiégé")),
    ("espace de largeur nulle", valides(nom="Nom\u200bpiégé")),
    ("date sans zéro", valides(date_debut="2027-2-01")),
    ("date compacte", valides(date_debut="20270201")),
    ("date impossible", valides(date_debut="2027-02-30")),
    ("chiffres arabes", valides(date_debut="٢٠٢٧-٠٢-٠١")),
    ("date avec heure", valides(date_debut="2027-02-01T00:00")),
    ("avant 2000", valides(date_debut="1999-12-31", date_fin="2027-02-02")),
    ("après 2099", valides(date_fin="2100-01-01")),
    ("fin avant début", valides(date_debut="2027-02-02", date_fin="2027-02-01")),
    ("date de fin absente", {"nom": "x", "date_debut": "2027-02-01"}),
    ("formation périmée (seuil - 1 jour)", valides(date_debut="2021-01-01", date_fin="2021-12-05")),
]


@pytest.mark.parametrize("donnees_form", [d for _, d in REFUS], ids=[n for n, _ in REFUS])
def test_creation_refusee_par_la_route(formateur, connexion, horloge_figee, donnees_form):
    """Horloge figée au 2026-12-06 : seuil de purge 2021-12-06."""
    avant = instantane(connexion)
    reponse = formateur.client.post(
        "/formateur/formations", data={**donnees_form, "csrf": formateur.csrf}, follow_redirects=False
    )
    assert reponse.status_code == 400
    assert 'role="alert"' in reponse.text
    assert instantane(connexion) == avant


def test_creation_a_la_date_du_seuil_acceptee(formateur, horloge_figee):
    reponse = formateur.client.post(
        "/formateur/formations",
        data=valides(date_debut="2021-12-01", date_fin="2021-12-06", csrf=formateur.csrf),
        follow_redirects=False,
    )
    assert reponse.status_code == 303


def test_refus_reaffiche_la_valeur_echappee(formateur, horloge_figee):
    reponse = formateur.client.post(
        "/formateur/formations",
        data=valides(nom="<b>\"gras\"</b>", date_debut="pas une date", csrf=formateur.csrf),
    )
    assert reponse.status_code == 400
    assert "<b>" not in reponse.text
    assert "&lt;b&gt;&#34;gras&#34;&lt;/b&gt;" in reponse.text
    assert "pas une date" in reponse.text  # la valeur saisie est réaffichée (échappée)
    assert "Date de début" in reponse.text  # le message désigne le champ, sans reprendre la valeur


# --- Page de la formation (route 10) -------------------------------------------------------------


def test_page_formation_contenu_et_formats(formateur, donnees):
    donnees.emarger(donnees.premier.id, donnees.matin.id)
    html = formateur.client.get(f"/formateur/formations/{donnees.formation.id}").text
    assert FORMATION_JOURNAL_TEST in html
    assert "Du 11/01/2027 au 12/01/2027" in html
    assert "lundi 11/01/2027" in html and ">Matin<" in html and ">Après-midi<" in html
    assert "09:00" in html and "14:00" in html
    assert html.count("Verrouillée : émargements enregistrés") == 1  # seule la demi-journée du matin
    assert f'href="/formateur/demi-journees/{donnees.matin.id}"' in html
    assert f'href="/formateur/demi-journees/{donnees.matin.id}/qr"' in html
    assert f'action="/formateur/formations/{donnees.formation.id}/demi-journees"' in html
    assert f'action="/formateur/formations/{donnees.formation.id}/candidats"' in html
    assert f'href="/formateur/candidats/{donnees.premier.id}/modifier"' in html
    assert "<img" not in html  # aucune signature (ni QR)


def test_page_formation_n_expose_pas_le_jeton_qr(formateur, donnees, connexion):
    jeton = connexion.execute(
        "SELECT jeton FROM jetons_qr WHERE demi_journee_id = ?", (donnees.matin.id,)
    ).fetchone()[0]
    assert len(jeton) == 43
    html = formateur.client.get(f"/formateur/formations/{donnees.formation.id}").text
    assert jeton not in html  # D14
    assert "/e/" not in html


def test_ordre_des_demi_journees_d7(formateur, donnees, connexion):
    demi_journees.creer(connexion, donnees.formation.id, date(2027, 1, 12), "apres_midi", "14:00")
    demi_journees.creer(connexion, donnees.formation.id, date(2027, 1, 12), "matin", "09:00")
    html = formateur.client.get(f"/formateur/formations/{donnees.formation.id}").text
    lignes = re.findall(r"<td>(\w+ \d\d/\d\d/\d{4})</td>\s*<td>(Matin|Après-midi)</td>", html)
    assert lignes == [
        ("lundi 11/01/2027", "Matin"),
        ("lundi 11/01/2027", "Après-midi"),
        ("mardi 12/01/2027", "Matin"),
        ("mardi 12/01/2027", "Après-midi"),
    ]


def test_ordre_des_candidats_d7_sans_effet_des_accents_et_de_la_casse(formateur, connexion):
    formation = formations.creer(connexion, "Ordre", date(2027, 1, 11), date(2027, 1, 12))
    for nom, prenom in (("Éluard", "Paul"), ("dupont", "Zoé"), ("Eluard", "Anne")):
        candidats.creer(connexion, formation.id, nom, prenom)
    html = formateur.client.get(f"/formateur/formations/{formation.id}").text
    positions = [html.index(f"<td>{texte}</td>") for texte in ("dupont Zoé", "Eluard Anne", "Éluard Paul")]
    assert positions == sorted(positions)


def test_libelle_public_affiche_et_allonge(formateur, connexion):
    formation = formations.creer(connexion, "Libellés", date(2027, 1, 11), date(2027, 1, 12))
    candidats.creer(connexion, formation.id, "Dupont", "Jean")
    candidats.creer(connexion, formation.id, "Martin", "Claire")
    html = formateur.client.get(f"/formateur/formations/{formation.id}").text
    assert 'class="libelle-public">DUPONT J.</td>' in html and 'class="libelle-public">MARTIN C.</td>' in html
    candidats.creer(connexion, formation.id, "Dupont", "Jacques")  # allonge le libellé de Jean (5.3)
    html = formateur.client.get(f"/formateur/formations/{formation.id}").text
    assert ">DUPONT Je.</td>" in html and ">DUPONT Ja.</td>" in html


# --- Homonymes (D12) -----------------------------------------------------------------------------


def test_homonymes_avertissement_et_numeros(formateur, connexion):
    formation = formations.creer(connexion, "Homonymes", date(2027, 1, 11), date(2027, 1, 12))
    candidats.creer(connexion, formation.id, "Dupont", "Jean")
    page = formateur.client.get(f"/formateur/formations/{formation.id}").text
    assert "Deux candidats portent le même nom" not in page and "(1)" not in page
    candidats.creer(connexion, formation.id, "DUPONT", "Jean")
    page = formateur.client.get(f"/formateur/formations/{formation.id}").text
    assert "Deux candidats portent le même nom : indiquez à chacun son numéro dans la liste" in page
    assert "<td>(1)</td>" in page and "<td>(2)</td>" in page
    assert ">DUPONT Jean (1)</td>" in page and ">DUPONT Jean (2)</td>" in page


def test_avertissement_homonymes_apres_ajout_par_la_route(formateur, donnees):
    url = f"/formateur/formations/{donnees.formation.id}/candidats"
    for _ in range(2):
        reponse = formateur.client.post(
            url, data={"nom": "Dupont", "prenom": "Jean", "csrf": formateur.csrf}, follow_redirects=True
        )
    assert "Deux candidats portent le même nom" in reponse.text  # recalculé à l'affichage, aucun paramètre d'URL
    assert str(reponse.url).endswith(f"/formateur/formations/{donnees.formation.id}")


# --- Modification (routes 11 et 12) --------------------------------------------------------------


def test_formulaire_de_modification_prerempli(formateur, donnees):
    html = formateur.client.get(f"/formateur/formations/{donnees.formation.id}/modifier").text
    assert f'value="{FORMATION_JOURNAL_TEST}"' in html
    assert 'value="2027-01-11"' in html and 'value="2027-01-12"' in html
    assert f'action="/formateur/formations/{donnees.formation.id}/modifier"' in html


def modifier(formateur, formation_id, **champs):
    return formateur.client.post(
        f"/formateur/formations/{formation_id}/modifier",
        data={"nom": "Renommée", "date_debut": "2027-01-11", "date_fin": "2027-01-12", **champs, "csrf": formateur.csrf},
        follow_redirects=False,
    )


def test_modification_nominale(formateur, donnees, connexion):
    reponse = modifier(formateur, donnees.formation.id, nom="  Renommée  ", date_fin="2027-01-20")
    assert reponse.status_code == 303 and reponse.headers["location"] == f"/formateur/formations/{donnees.formation.id}"
    assert formations.lire(connexion, donnees.formation.id).nom == "Renommée"
    assert formations.lire(connexion, donnees.formation.id).date_fin == "2027-01-20"


def test_modification_excluant_des_demi_journees_refusee_409(formateur, donnees, connexion):
    avant = instantane(connexion)
    reponse = modifier(formateur, donnees.formation.id, date_debut="2027-01-12", date_fin="2027-01-13")
    assert reponse.status_code == 409
    assert "2 demi-journée(s)" in reponse.text
    assert instantane(connexion) == avant  # ni nom ni dates


def test_modification_invalide_400_rien_ecrit(formateur, donnees, connexion):
    avant = instantane(connexion)
    reponse = modifier(formateur, donnees.formation.id, nom="")
    assert reponse.status_code == 400 and instantane(connexion) == avant


def test_dates_modifiables_avec_emargements_si_demi_journees_incluses(formateur, donnees, connexion):
    donnees.emarger(donnees.premier.id, donnees.matin.id)
    assert modifier(formateur, donnees.formation.id, date_debut="2027-01-10", date_fin="2027-01-15").status_code == 303
    assert formations.lire(connexion, donnees.formation.id).date_debut == "2027-01-10"
    avant = instantane(connexion)
    assert modifier(formateur, donnees.formation.id, date_debut="2027-01-12", date_fin="2027-01-15").status_code == 409
    assert instantane(connexion) == avant


# --- Ajout d'une demi-journée (route 13) ---------------------------------------------------------


def ajouter(formateur, formation_id, **champs):
    return formateur.client.post(
        f"/formateur/formations/{formation_id}/demi-journees",
        data={"date": "2027-01-12", "creneau": "matin", "heure": "09:00", **champs, "csrf": formateur.csrf},
        follow_redirects=False,
    )


def test_ajout_demi_journee_nominal_avec_jeton(formateur, donnees, connexion):
    reponse = ajouter(formateur, donnees.formation.id)
    assert reponse.status_code == 303
    assert reponse.headers["location"] == f"/formateur/formations/{donnees.formation.id}"
    ligne = connexion.execute(
        "SELECT d.date, d.creneau, d.heure_debut, j.jeton FROM demi_journees d JOIN jetons_qr j "
        "ON j.demi_journee_id = d.id WHERE d.date = '2027-01-12'"
    ).fetchone()
    assert (ligne["date"], ligne["creneau"], ligne["heure_debut"]) == ("2027-01-12", "matin", "09:00")
    assert re.fullmatch(r"[A-Za-z0-9_-]{43}", ligne["jeton"])


REFUS_DEMI_JOURNEE = [
    ("hors bornes (après)", {"date": "2027-01-13"}, 409),
    ("hors bornes (avant)", {"date": "2027-01-10"}, 409),
    ("doublon", {"date": "2027-01-11", "creneau": "matin"}, 409),
    ("heure 24:00", {"heure": "24:00"}, 400),
    ("heure sans zéro", {"heure": "9:00"}, 400),
    ("heure avec secondes", {"heure": "09:00:00"}, 400),
    ("créneau Matin", {"creneau": "Matin"}, 400),
    ("créneau vide", {"creneau": ""}, 400),
    ("matin à 13:00", {"creneau": "matin", "heure": "13:00"}, 400),
    ("après-midi à 11:59", {"creneau": "apres_midi", "heure": "11:59"}, 400),
    ("date invalide", {"date": "2027-01-1"}, 400),
    ("date compacte", {"date": "20270112"}, 400),
]


@pytest.mark.parametrize("champs, attendu", [(c, a) for _, c, a in REFUS_DEMI_JOURNEE], ids=[n for n, _, _ in REFUS_DEMI_JOURNEE])
def test_ajout_demi_journee_refuse_sans_ecriture(formateur, donnees, connexion, champs, attendu):
    avant = instantane(connexion)
    reponse = ajouter(formateur, donnees.formation.id, **champs)
    assert reponse.status_code == attendu
    assert 'role="alert"' in reponse.text and FORMATION_JOURNAL_TEST in reponse.text  # page formation réaffichée
    assert instantane(connexion) == avant


def test_ajout_demi_journee_bornes_exactes_acceptees(formateur, donnees):
    assert ajouter(formateur, donnees.formation.id, date="2027-01-11", creneau="apres_midi", heure="15:00").status_code == 409
    assert ajouter(formateur, donnees.formation.id, date="2027-01-12", creneau="apres_midi", heure="14:00").status_code == 303


MESSAGES_COHERENCE = [
    ({"creneau": "matin", "heure": "13:00"}, "Heure de début : Le matin doit commencer avant 13:00."),
    (
        {"creneau": "apres_midi", "heure": "11:59"},
        "Heure de début : L&#39;après-midi doit commencer à 12:00 ou plus tard.",
    ),
]


@pytest.mark.parametrize("champs, message", MESSAGES_COHERENCE, ids=["matin", "après-midi"])
def test_ajout_demi_journee_incoherente_message_exact(formateur, donnees, connexion, champs, message):
    """Q21 : date libre et dans les bornes, seule la cohérence refuse ; contrôlée avant le modèle (doublon, bornes)."""
    avant = instantane(connexion)
    reponse = ajouter(formateur, donnees.formation.id, **champs)
    assert reponse.status_code == 400 and message in reponse.text
    assert instantane(connexion) == avant
    # même saisie incohérente sur une date hors bornes ou en doublon : 400 de saisie, jamais 409
    assert ajouter(formateur, donnees.formation.id, date="2027-01-13", **champs).status_code == 400
    assert ajouter(formateur, donnees.formation.id, date="2027-01-11", **champs).status_code == 400
    assert instantane(connexion) == avant


def test_ajout_demi_journee_bornes_de_coherence_ecrites(formateur, donnees, connexion):
    assert ajouter(formateur, donnees.formation.id, creneau="matin", heure="12:59").status_code == 303
    assert ajouter(formateur, donnees.formation.id, creneau="apres_midi", heure="12:00").status_code == 303
    lignes = connexion.execute(
        "SELECT creneau, heure_debut FROM demi_journees WHERE date = '2027-01-12' ORDER BY creneau"
    ).fetchall()
    assert [tuple(ligne) for ligne in lignes] == [("apres_midi", "12:00"), ("matin", "12:59")]


# --- Ajout d'un candidat (route 21) --------------------------------------------------------------


def ajouter_candidat(formateur, formation_id, **champs):
    return formateur.client.post(
        f"/formateur/formations/{formation_id}/candidats",
        data={"nom": "Durand", "prenom": "Luc", **champs, "csrf": formateur.csrf},
        follow_redirects=False,
    )


def test_ajout_candidat_nominal(formateur, donnees, connexion):
    reponse = ajouter_candidat(formateur, donnees.formation.id, nom="  O'Brien ", prenom="Jean   Pierre")
    assert reponse.status_code == 303
    assert reponse.headers["location"] == f"/formateur/formations/{donnees.formation.id}"
    noms = {(c.nom, c.prenom) for c in candidats.lister_par_formation(connexion, donnees.formation.id)}
    assert ("O'Brien", "Jean Pierre") in noms


@pytest.mark.parametrize(
    "champs, attendu",
    [
        ({"nom": "a" * 100}, 303),
        ({"prenom": "a" * 100}, 303),
        ({"nom": "a" * 101}, 400),
        ({"prenom": "a" * 101}, 400),
        ({"nom": ""}, 400),
        ({"prenom": "   "}, 400),
        ({"nom": "Du\u202epont"}, 400),
        ({"prenom": "Lu\x00c"}, 400),
    ],
)
def test_ajout_candidat_bornes_et_refus(formateur, donnees, connexion, champs, attendu):
    avant = instantane(connexion)
    reponse = ajouter_candidat(formateur, donnees.formation.id, **champs)
    assert reponse.status_code == attendu
    if attendu != 303:
        assert instantane(connexion) == avant
        assert 'role="alert"' in reponse.text


def test_ajout_candidat_formation_inexistante(formateur, connexion):
    assert ajouter_candidat(formateur, 999999).status_code == 404
    assert connexion.execute("SELECT COUNT(*) FROM candidats").fetchone()[0] == 0


# --- XSS ----------------------------------------------------------------------------------------

BALISE = "<script>alert(1)</script>"
BALISE_ECHAPPEE = "&lt;script&gt;alert(1)&lt;/script&gt;"
IMG = '"><img src=x onerror=alert(1)>'
IMG_ECHAPPEE = "&#34;&gt;&lt;img src=x onerror=alert(1)&gt;"


def test_xss_tableau_de_bord_page_formation_et_formulaires(formateur, connexion):
    formation = formations.creer(connexion, BALISE, date(2027, 1, 11), date(2027, 1, 12))
    candidat = candidats.creer(connexion, formation.id, IMG, IMG)
    candidats.creer(connexion, formation.id, "Dupont", "<b>a")
    candidats.creer(connexion, formation.id, "Dupont", "<b>c")
    pages = [
        "/formateur",
        f"/formateur/formations/{formation.id}",
        f"/formateur/formations/{formation.id}/modifier",
        f"/formateur/candidats/{candidat.id}/modifier",
    ]
    for chemin in pages:
        html = formateur.client.get(chemin).text
        assert BALISE not in html and "<img" not in html and "<b>" not in html, chemin
        assert "onerror=alert(1)>" not in html.replace("&gt;", ""), chemin
    assert BALISE_ECHAPPEE in formateur.client.get("/formateur").text
    page = formateur.client.get(f"/formateur/formations/{formation.id}").text
    assert BALISE_ECHAPPEE in page and IMG_ECHAPPEE in page
    assert ">DUPONT &lt;b&gt;a</td>" in page and ">DUPONT &lt;b&gt;c</td>" in page  # libellés allongés échappés
    assert f'value="{BALISE_ECHAPPEE}"' in formateur.client.get(f"/formateur/formations/{formation.id}/modifier").text
    assert f'value="{IMG_ECHAPPEE}"' in formateur.client.get(f"/formateur/candidats/{candidat.id}/modifier").text


def test_xss_reponses_400(formateur, donnees, horloge_figee):
    reponse = formateur.client.post(
        "/formateur/formations", data=valides(nom=BALISE, date_debut="x", csrf=formateur.csrf)
    )
    assert reponse.status_code == 400 and BALISE not in reponse.text and BALISE_ECHAPPEE in reponse.text
    reponse = formateur.client.post(
        f"/formateur/formations/{donnees.formation.id}/candidats",
        data={"nom": IMG, "prenom": "", "csrf": formateur.csrf},
    )
    assert reponse.status_code == 400 and "<img" not in reponse.text and IMG_ECHAPPEE in reponse.text
    reponse = formateur.client.post(
        f"/formateur/formations/{donnees.formation.id}/demi-journees",
        data={"date": IMG, "creneau": "matin", "heure": "09:00", "csrf": formateur.csrf},
    )
    assert reponse.status_code == 400 and "<img" not in reponse.text and IMG_ECHAPPEE in reponse.text
    reponse = formateur.client.post(
        f"/formateur/formations/{donnees.formation.id}/modifier",
        data={"nom": BALISE, "date_debut": "x", "date_fin": "y", "csrf": formateur.csrf},
    )
    assert reponse.status_code == 400 and BALISE not in reponse.text and BALISE_ECHAPPEE in reponse.text


def test_pages_de_donnees_ne_cachent_jamais_le_nom_dans_les_journaux(formateur, donnees):
    """`hygiene_sortie` (autouse) échoue si un nom de test était journalisé ; on exerce les chemins d'erreur."""
    formateur.client.post(
        f"/formateur/formations/{donnees.formation.id}/candidats",
        data={"nom": NOM_CANDIDAT_TEST, "prenom": "", "csrf": formateur.csrf},
    )
    formateur.client.post(
        f"/formateur/formations/{donnees.formation.id}/modifier",
        data={"nom": AUTRE_NOM_CANDIDAT_TEST, "date_debut": "", "date_fin": "", "csrf": formateur.csrf},
    )


@pytest.mark.parametrize("champ, valeur", [("date", ""), ("date", "   "), ("heure", ""), ("heure", "  ")])
def test_ajout_demi_journee_champ_vide_message_obligatoire(formateur, donnees, connexion, champ, valeur):
    avant = instantane(connexion)
    reponse = ajouter(formateur, donnees.formation.id, **{champ: valeur})
    assert reponse.status_code == 400 and "Ce champ est obligatoire." in reponse.text
    assert instantane(connexion) == avant


@pytest.mark.parametrize("jour", ["2027-01-10", "2027-01-13"])
def test_ajout_demi_journee_hors_bornes_message_unique(formateur, donnees, jour):
    reponse = ajouter(formateur, donnees.formation.id, date=jour)
    assert reponse.status_code == 409
    assert "La date doit être comprise entre le 11/01/2027 et le 12/01/2027 (dates de la formation)." in reponse.text


# --- Date de suppression automatique (étape 6, P4, Q36, G2) --------------------------------------------------


def _inserer_formation(connexion, nom: str, date_fin: str) -> int:
    curseur = connexion.execute(
        "INSERT INTO formations (nom, date_debut, date_fin) VALUES (?, ?, ?)", (nom, date_fin, date_fin)
    )
    return curseur.lastrowid


def _page(formateur, formation_id: int) -> str:
    return formateur.client.get(f"/formateur/formations/{formation_id}").text


def test_suppression_prevue_date_de_g2_et_non_formule_naive(horloge_figee, formateur, connexion):
    identifiant = _inserer_formation(connexion, FORMATION_JOURNAL_TEST, "2023-02-28")
    html = _page(formateur, identifiant)
    assert "<p>Suppression automatique prévue le 01/03/2028.</p>" in html
    assert "29/02/2028" not in html and "aujourd'hui" not in html


def test_suppression_prevue_date_ordinaire(horloge_figee, formateur, connexion):
    identifiant = _inserer_formation(connexion, FORMATION_JOURNAL_TEST, "2026-12-17")
    html = _page(formateur, identifiant)
    assert "<p>Suppression automatique prévue le 18/12/2031.</p>" in html


def test_suppression_prevue_place_juste_apres_les_dates(horloge_figee, formateur, connexion):
    identifiant = _inserer_formation(connexion, FORMATION_JOURNAL_TEST, "2026-12-17")
    html = _page(formateur, identifiant)
    assert re.search(r"<p>Du 17/12/2026 au 17/12/2026</p>\s*<p>Suppression automatique prévue le ", html)


def test_suppression_prevue_formation_echue_dit_aujourd_hui(horloge_figee, formateur, connexion):
    # horloge figée au 2026-12-06 : seuil = 2021-12-06 ; date_fin = seuil - 1 jour, échue et pas encore purgée
    identifiant = _inserer_formation(connexion, FORMATION_JOURNAL_TEST, "2021-12-05")
    html = _page(formateur, identifiant)
    assert "<p>Suppression automatique prévue aujourd'hui.</p>" in html
    assert "prévue le" not in html


@pytest.mark.parametrize(
    "instant, attendu",
    [
        (datetime(2026, 12, 16, 23, 30, tzinfo=timezone.utc), "<p>Suppression automatique prévue aujourd'hui.</p>"),
        (datetime(2026, 12, 16, 22, 30, tzinfo=timezone.utc), "<p>Suppression automatique prévue le 17/12/2026.</p>"),
    ],
)
def test_suppression_prevue_suit_la_date_de_paris(instant, attendu, horloge_figee, application, client_dans_l_etat, connexion):
    horloge_figee(instant)
    client, _ = client_dans_l_etat(application, "normal")
    identifiant = _inserer_formation(connexion, FORMATION_JOURNAL_TEST, "2021-12-16")  # échéance 2026-12-17
    html = client.get(f"/formateur/formations/{identifiant}").text
    assert attendu in html
    assert ("prévue le" in html) == ("prévue le" in attendu)


def test_suppression_prevue_suit_la_modification_de_date_fin(horloge_figee, formateur, donnees, connexion):
    avant = _page(formateur, donnees.formation.id)
    assert "prévue le 13/01/2032." in avant  # date_fin 2027-01-12
    modifier(formateur, donnees.formation.id, nom="Formation-Journal-Test", date_debut="2027-01-11", date_fin="2027-01-20")
    apres = _page(formateur, donnees.formation.id)
    assert "prévue le 21/01/2032." in apres and "13/01/2032" not in apres


def test_suppression_prevue_presente_sur_la_page_reaffichee_par_une_erreur(horloge_figee, formateur, donnees):
    reponse = ajouter(formateur, donnees.formation.id, date="2030-01-01", creneau="matin", heure="09:00")
    assert reponse.status_code == 409
    assert "<p>Suppression automatique prévue le 13/01/2032.</p>" in reponse.text


def test_suppression_prevue_absente_du_tableau_de_bord(horloge_figee, formateur, donnees):
    assert "Suppression automatique prévue" not in formateur.client.get("/formateur").text


def test_suppression_prevue_kiosque_reste_redirige(application, client_dans_l_etat, donnees):
    client, _ = client_dans_l_etat(application, "kiosque")
    reponse = client.get(f"/formateur/formations/{donnees.formation.id}", follow_redirects=False)
    assert reponse.status_code == 303
    assert "Suppression automatique" not in reponse.text
