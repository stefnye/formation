"""Routes 34 et 35 : export PDF des feuilles (conception 13.1 F13 à F17, F22 ; menaces M10, M21, M28 à M30).

`hygiene_sortie` est active (conftest du dossier). Les émargements du scénario sont créés par les SERVICES
(un `qr`, deux `assiste` d'un autre jour) ; le contenu est lu par `pypdf`.
"""

import io
import re
from datetime import date, datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from pypdf import PdfReader

from app.modeles import candidats, demi_journees, emargements, formations, images_entete, jetons_qr, parametres
from app.routes import exports
from app.services import emargement, pdf, signatures
from app.services import images_entete as service_images
from tests.conftest import (
    CONTACT_DONNEES_TEST,
    FORMATION_JOURNAL_TEST,
    NOM_FORMATEUR_ENTETE_TEST,
    NUMERO_DECLARATION_GROUPE_TEST,
    ORGANISME_ENTETE_TEST,
    URL_HTTPS_TEST,
    champ_signature,
    enregistrements_du_test,
)

QR = datetime(2027, 1, 11, 8, 7, tzinfo=timezone.utc)  # 09:07 Paris, dans la fenêtre QR du matin (09:00-10:00)
ASSISTE_MATIN = datetime(2027, 1, 12, 8, 15, tzinfo=timezone.utc)  # 12/01 à 09:15 Paris, pour la demi-journée du 11
ASSISTE_APRES_MIDI = datetime(2027, 1, 12, 13, 32, tzinfo=timezone.utc)  # 12/01 à 14:32 Paris
EXPORT = datetime(2027, 1, 13, 9, 0, tzinfo=timezone.utc)  # 10:00 Paris
MESSAGE_VIDE = "Aucune demi-journée : rien à exporter."
MESSAGE_VOLUME = "Export trop volumineux : exportez les demi-journées une par une."
NOM_ABSENT = "Zzabsent"


def signature_distincte(graine: int) -> bytes:
    """PNG validé par le service (ReportLab fusionne les images identiques : les tracés diffèrent)."""
    image = Image.new("RGBA", (600, 200), (0, 0, 0, 0))
    ImageDraw.Draw(image).line([(30, 40 + 20 * graine), (570, 160 - 15 * graine)], fill=(0, 0, 0, 255), width=5)
    sortie = io.BytesIO()
    image.save(sortie, format="PNG")
    return signatures.valider(champ_signature(sortie.getvalue()))


def lecteur(octets: bytes) -> PdfReader:
    return PdfReader(io.BytesIO(octets))


def plat(texte: str) -> str:
    return " ".join(texte.split())


def texte_des_pages(octets: bytes) -> list[str]:
    return [plat(p.extract_text()) for p in lecteur(octets).pages]


def nombre_images(octets: bytes) -> int:
    return len(re.findall(rb"/Subtype /Image", octets))


def ligne_de(page, nom: str) -> list[str]:
    """Fragments de texte situés sur la même ligne que `nom`."""
    trouves: list[tuple[str, float]] = []

    def visiteur(t, cm, tm, police, taille):
        if t.strip():
            trouves.append((t.strip(), cm[5] + tm[5]))

    page.extract_text(visitor_text=visiteur)
    y0 = next(y for contenu, y in trouves if contenu == nom)
    return [c for c, y in trouves if abs(y - y0) < 20]


@pytest.fixture
def scenario(donnees, connexion, configuration, horloge_figee):
    """Formation 11-12/01/2027, trois candidats dont un absent partout.

    Matin du 11 : premier en `qr` (09:07), second en `assiste` le 12 à 09:15.
    Après-midi du 11 : premier en `assiste` le 12 à 14:32 ; second absent.
    """
    absent = candidats.creer(connexion, donnees.formation.id, NOM_ABSENT, "Prenomabsent")
    jeton = jetons_qr.lire_par_demi_journee(connexion, donnees.matin.id).jeton
    signatures_png = [signature_distincte(i) for i in range(3)]
    for instant, appel in (
        (QR, lambda: emargement.enregistrer_qr(connexion, configuration, jeton, donnees.premier.id, signatures_png[0])),
        (ASSISTE_MATIN, lambda: emargement.enregistrer_assiste(connexion, donnees.matin.id, donnees.second.id, signatures_png[1])),
        (ASSISTE_APRES_MIDI, lambda: emargement.enregistrer_assiste(connexion, donnees.apres_midi.id, donnees.premier.id, signatures_png[2])),
    ):
        horloge_figee(instant)
        assert appel() is emargement.Resultat.ENREGISTRE
    horloge_figee(EXPORT)  # avant la connexion du formateur : la session naît à cet instant
    parametres.modifier(connexion, NOM_FORMATEUR_ENTETE_TEST, ORGANISME_ENTETE_TEST, True)
    return SimpleNamespace(d=donnees, absent=absent)


@pytest.fixture
def exp(scenario, formateur):
    """Le scénario, puis le formateur connecté (ordre garanti : la session est créée à l'instant d'export)."""
    return SimpleNamespace(d=scenario.d, client=formateur.client, csrf=formateur.csrf)


def url_demi_journee(d) -> str:
    return f"/formateur/demi-journees/{d}/feuille.pdf"


def url_formation(f) -> str:
    return f"/formateur/formations/{f}/feuilles.pdf"


@pytest.fixture
def espions(monkeypatch):
    """Compte les appels de `pdf.construire` et de `emargements.pour_feuille` (sans les empêcher)."""
    appels = SimpleNamespace(construire=0, pour_feuille=0)
    construire, pour_feuille = pdf.construire, emargements.pour_feuille

    def construire_espion(*args, **kwargs):
        appels.construire += 1
        return construire(*args, **kwargs)

    def pour_feuille_espion(*args, **kwargs):
        appels.pour_feuille += 1
        return pour_feuille(*args, **kwargs)

    monkeypatch.setattr(pdf, "construire", construire_espion)
    monkeypatch.setattr(emargements, "pour_feuille", pour_feuille_espion)
    return appels


# --- M29 : en-têtes et nom du fichier -----------------------------------------------------------


@pytest.mark.parametrize(
    "creneau, nom",
    [("matin", "emargement-2027-01-11-matin-dj{id}.pdf"), ("apres_midi", "emargement-2027-01-11-apres-midi-dj{id}.pdf")],
)
def test_route_34_entetes_exacts_et_nom_de_fichier(exp, creneau, nom):
    seance = exp.d.matin if creneau == "matin" else exp.d.apres_midi
    reponse = exp.client.get(url_demi_journee(seance.id))
    assert reponse.status_code == 200 and reponse.content.startswith(b"%PDF-")
    attendu = nom.format(id=seance.id)
    assert reponse.headers["content-type"] == "application/pdf"
    assert reponse.headers["content-disposition"] == f'attachment; filename="{attendu}"'
    assert reponse.headers["cache-control"] == "no-store"
    assert reponse.headers["x-content-type-options"] == "nosniff"


def test_route_35_entetes_exacts_et_nom_de_fichier(exp):
    reponse = exp.client.get(url_formation(exp.d.formation.id))
    assert reponse.status_code == 200 and reponse.content.startswith(b"%PDF-")
    assert reponse.headers["content-type"] == "application/pdf"
    assert reponse.headers["content-disposition"] == f'attachment; filename="emargement-formation-{exp.d.formation.id}.pdf"'
    assert reponse.headers["cache-control"] == "no-store"
    assert reponse.headers["x-content-type-options"] == "nosniff"


def test_le_nom_de_fichier_ne_contient_jamais_l_intitule(exp, connexion):
    atelier = formations.creer(connexion, "Atelier", date(2027, 3, 1), date(2027, 3, 2))
    seance = demi_journees.creer(connexion, atelier.id, date(2027, 3, 1), "matin", "09:00").demi_journee_id
    for url in (url_demi_journee(seance), url_formation(atelier.id), url_formation(exp.d.formation.id)):
        reponse = exp.client.get(url)
        assert reponse.status_code == 200
        disposition = reponse.headers["content-disposition"]
        assert re.fullmatch(r'attachment; filename="emargement-[a-z0-9-]+\.pdf"', disposition), disposition
        assert "atelier" not in disposition.lower() and "journal" not in disposition.lower()
        assert "filename*" not in disposition


# --- contenu de bout en bout --------------------------------------------------------------------


def test_route_34_matin_contenu_conforme(exp):
    octets = exp.client.get(url_demi_journee(exp.d.matin.id)).content
    pages = lecteur(octets).pages
    assert len(pages) == 1
    texte = plat(pages[0].extract_text())
    assert FORMATION_JOURNAL_TEST in texte and NOM_FORMATEUR_ENTETE_TEST in texte and ORGANISME_ENTETE_TEST in texte
    assert "lundi 11/01/2027 — Matin — début 09:00" in texte
    assert "édité le 13/01/2027 à 10:00" in texte
    premier = ligne_de(pages[0], "Testnom-Candidat")
    assert "11/01/2027 à 09:07" in premier and "QR" in premier and "Assisté" not in premier
    second = ligne_de(pages[0], "Autrenom-Candidat")
    assert "12/01/2027 à 09:15" in second and "Assisté" in second and "QR" not in second
    assert sorted(ligne_de(pages[0], NOM_ABSENT)) == ["Prenomabsent", NOM_ABSENT]  # case vide : ni date, ni mode
    assert nombre_images(octets) == 2  # une signature par présent, aucune pour l'absent


def test_route_34_apres_midi_n_affiche_pas_les_signatures_de_la_demi_journee_du_matin(exp):
    octets = exp.client.get(url_demi_journee(exp.d.apres_midi.id)).content
    page = lecteur(octets).pages[0]
    assert "Après-midi — début 14:00" in plat(page.extract_text())
    premier = ligne_de(page, "Testnom-Candidat")
    # c'est la signature assistée de l'après-midi, pas la signature QR du matin du même candidat
    assert "12/01/2027 à 14:32" in premier and "Assisté" in premier and "11/01/2027 à 09:07" not in premier
    second = ligne_de(page, "Autrenom-Candidat")  # présent le matin, absent l'après-midi
    assert sorted(second) == ["Autrenom-Candidat", "Autreprenomtest"]
    assert nombre_images(octets) == 1


def test_route_35_une_feuille_par_demi_journee(exp):
    octets = exp.client.get(url_formation(exp.d.formation.id)).content
    pages = texte_des_pages(octets)
    assert len(pages) == 2
    assert "Matin — début 09:00" in pages[0] and "Après-midi — début 14:00" in pages[1]
    assert nombre_images(octets) == 3


def test_route_35_ordre_d7_distinct_de_l_ordre_de_creation(formateur, connexion):
    """Créées dans l'ordre : 12 après-midi, 12 matin, 11 après-midi (ids 1, 2, 3) ; D7 : 11 AM, 12 matin, 12 AM."""
    formation = formations.creer(connexion, "Ordre", date(2027, 1, 11), date(2027, 1, 12))
    for jour, creneau, heure in ((12, "apres_midi", "15:00"), (12, "matin", "08:30"), (11, "apres_midi", "14:00")):
        assert demi_journees.creer(connexion, formation.id, date(2027, 1, jour), creneau, heure).demi_journee_id
    octets = formateur.client.get(url_formation(formation.id)).content
    ordre = [
        re.search(r"(\d\d/\d\d/2027) — (Matin|Après-midi) — début (\d\d:\d\d)", t).groups()
        for t in texte_des_pages(octets)
    ]
    assert ordre == [("11/01/2027", "Après-midi", "14:00"), ("12/01/2027", "Matin", "08:30"), ("12/01/2027", "Après-midi", "15:00")]


def test_demi_journee_future_et_sans_candidat_s_exporte(formateur, connexion):
    formation = formations.creer(connexion, "Future", date(2030, 5, 2), date(2030, 5, 3))
    seance = demi_journees.creer(connexion, formation.id, date(2030, 5, 2), "matin", "09:00").demi_journee_id
    reponse = formateur.client.get(url_demi_journee(seance))
    assert reponse.status_code == 200 and "Aucun candidat" in texte_des_pages(reponse.content)[0]


# --- identifiants -------------------------------------------------------------------------------


@pytest.mark.parametrize("url", [url_demi_journee(999999), url_formation(999999)])
def test_objet_inexistant_404_sans_pdf(formateur, url, espions):
    reponse = formateur.client.get(url)
    assert reponse.status_code == 404 and b"%PDF" not in reponse.content
    assert (espions.construire, espions.pour_feuille) == (0, 0)


@pytest.mark.parametrize("identifiant", ["0", "-1", "abc", "9223372036854775808"])
def test_identifiant_invalide_422(formateur, identifiant):
    for url in (url_demi_journee(identifiant), url_formation(identifiant)):
        assert formateur.client.get(url).status_code == 422


# --- M28 : limites ------------------------------------------------------------------------------


def test_limite_depassee_route_35_409_sans_lecture_ni_construction(exp, monkeypatch, espions):
    monkeypatch.setattr(pdf, "MAX_LIGNES_EXPORT", 3)  # 3 candidats x 2 demi-journées = 6 lignes
    reponse = exp.client.get(url_formation(exp.d.formation.id))
    assert reponse.status_code == 409 and MESSAGE_VOLUME in reponse.text and b"%PDF" not in reponse.content
    assert (espions.construire, espions.pour_feuille) == (0, 0)  # contrôle AVANT toute lecture de signature


def test_limite_depassee_route_34_409_sur_la_page_de_la_demi_journee(exp, monkeypatch, espions):
    monkeypatch.setattr(pdf, "MAX_LIGNES_EXPORT", 2)  # 3 candidats
    reponse = exp.client.get(url_demi_journee(exp.d.matin.id))
    assert reponse.status_code == 409 and MESSAGE_VOLUME in reponse.text and "Présences" in reponse.text
    assert (espions.construire, espions.pour_feuille) == (0, 0)


def test_limite_atteinte_exactement_est_acceptee(exp, monkeypatch):
    monkeypatch.setattr(pdf, "MAX_LIGNES_EXPORT", 6)  # 3 x 2 = 6 : permis ; 7 serait refusé
    assert exp.client.get(url_formation(exp.d.formation.id)).status_code == 200
    monkeypatch.setattr(pdf, "MAX_LIGNES_EXPORT", 5)
    assert exp.client.get(url_formation(exp.d.formation.id)).status_code == 409


def test_semaphore_tenu_503_sans_lecture_ni_construction(exp, monkeypatch, espions):
    monkeypatch.setattr(exports, "ATTENTE_EXPORT_S", 0)
    assert exports.SEMAPHORE_EXPORT.acquire(blocking=False)
    try:
        for url in (url_demi_journee(exp.d.matin.id), url_formation(exp.d.formation.id)):
            reponse = exp.client.get(url)
            assert reponse.status_code == 503 and b"%PDF" not in reponse.content
            assert "Service momentanément occupé : réessayez dans un instant." in reponse.text
            assert "Une erreur est survenue." not in reponse.text
    finally:
        exports.SEMAPHORE_EXPORT.release()
    assert (espions.construire, espions.pour_feuille) == (0, 0)
    assert exp.client.get(url_formation(exp.d.formation.id)).status_code == 200  # libéré : l'export repasse


def test_semaphore_libere_apres_une_erreur_de_construction(exp, monkeypatch):
    def echoue(*args, **kwargs):
        raise RuntimeError("défaut simulé")

    monkeypatch.setattr(pdf, "construire", echoue)
    with pytest.raises(RuntimeError):
        exp.client.get(url_formation(exp.d.formation.id))
    assert exports.SEMAPHORE_EXPORT.acquire(blocking=False)  # sinon l'export serait bloqué pour toujours
    exports.SEMAPHORE_EXPORT.release()


def test_formation_sans_demi_journee_409_et_lien_absent(formateur, connexion, espions):
    vide = formations.creer(connexion, "Sans séance", date(2027, 4, 1), date(2027, 4, 2))
    reponse = formateur.client.get(url_formation(vide.id))
    assert reponse.status_code == 409 and MESSAGE_VIDE in reponse.text and b"%PDF" not in reponse.content
    assert (espions.construire, espions.pour_feuille) == (0, 0)
    page = formateur.client.get(f"/formateur/formations/{vide.id}")
    assert page.status_code == 200 and "feuilles.pdf" not in page.text and "Télécharger toutes les feuilles" not in page.text


# --- F13 : une seule transaction de lecture, construction après sa fermeture -----------------------


def test_lectures_dans_une_transaction_fermee_avant_la_construction(exp, monkeypatch):
    """`pour_feuille` s'exécute dans une transaction ouverte ; `construire` après sa fermeture (aucun verrou pendant le rendu)."""
    etats = SimpleNamespace(lecture=[], rendu=[], base=None)
    pour_feuille, construire = emargements.pour_feuille, pdf.construire

    def pour_feuille_espion(base, demi_journee_id):
        etats.base = base
        etats.lecture.append(base.in_transaction)
        return pour_feuille(base, demi_journee_id)

    def construire_espion(*args, **kwargs):
        etats.rendu.append(etats.base.in_transaction)
        return construire(*args, **kwargs)

    monkeypatch.setattr(emargements, "pour_feuille", pour_feuille_espion)
    monkeypatch.setattr(pdf, "construire", construire_espion)
    assert exp.client.get(url_formation(exp.d.formation.id)).status_code == 200
    assert etats.lecture == [True, True]  # les deux demi-journées lues dans la transaction
    assert etats.rendu == [False]  # fermée avant la construction


def test_instantane_coherent_une_signature_ajoutee_pendant_l_export_n_apparait_pas(exp, connexion, monkeypatch):
    """Une signature écrite par une autre connexion entre deux lectures de l'export n'apparaît pas à moitié."""
    d = exp.d
    pour_feuille = emargements.pour_feuille
    appels = []

    def pour_feuille_puis_ecriture(base, demi_journee_id):
        lignes = pour_feuille(base, demi_journee_id)
        if not appels:  # après la première lecture, un candidat signe l'autre demi-journée
            appels.append(demi_journee_id)
            connexion.execute(
                "INSERT INTO emargements (formation_id, demi_journee_id, candidat_id, signature_png, signe_le, mode) "
                "VALUES (?, ?, ?, ?, ?, 'assiste')",
                (d.formation.id, d.apres_midi.id, d.second.id, signature_distincte(1), int(ASSISTE_APRES_MIDI.timestamp())),
            )
        return lignes

    monkeypatch.setattr(emargements, "pour_feuille", pour_feuille_puis_ecriture)
    octets = exp.client.get(url_formation(d.formation.id)).content
    assert appels == [d.matin.id]
    assert nombre_images(octets) == 3  # l'écriture concurrente (4e signature) n'est pas vue : instantané
    assert connexion.execute("SELECT COUNT(*) FROM emargements").fetchone()[0] == 4


# --- M30, M21 : accès ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "etat, destination", [("aucune", "/connexion"), ("mdp", "/formateur/mot-de-passe"), ("kiosque", "/formateur/kiosque")]
)
def test_export_ferme_hors_mode_normal_sans_construction(
    scenario, application, client_dans_l_etat, navigateur, espions, etat, destination
):
    client = navigateur if etat == "aucune" else client_dans_l_etat(application, etat)[0]
    for identifiant in (scenario.d.matin.id, 999999):  # même réponse pour un objet existant ou non
        for url in (url_demi_journee(identifiant), url_formation(identifiant)):
            reponse = client.get(url, follow_redirects=False)
            assert (reponse.status_code, reponse.headers["location"]) == (303, destination), url
            assert b"%PDF" not in reponse.content
    assert (espions.construire, espions.pour_feuille) == (0, 0)


def test_cookie_expire_redirige_vers_la_connexion_puis_la_reconnexion_fonctionne(
    scenario, application, client_dans_l_etat, horloge_figee, outils, espions
):
    client, _ = client_dans_l_etat(application, "normal")
    assert client.get(url_formation(scenario.d.formation.id)).status_code == 200
    espions.construire = 0
    horloge_figee(EXPORT.replace(day=20))  # session expirée (inactivité)
    reponse = client.get(url_formation(scenario.d.formation.id), follow_redirects=False)
    assert (reponse.status_code, reponse.headers["location"]) == (303, "/connexion") and espions.construire == 0
    assert outils.se_connecter(client).headers["location"] == "/formateur"
    assert client.get(url_formation(scenario.d.formation.id)).status_code == 200


@pytest.mark.parametrize("cookie", ["invalide", "x" * 5000], ids=["invalide", "5000-caracteres"])
def test_cookie_invalide_ou_demesure_303_connexion_puis_connexion_possible(
    scenario, application, outils, cookie, espions
):
    from app.securite import sessions

    with TestClient(application, base_url=URL_HTTPS_TEST) as client:  # le démarrage crée le compte
        client.cookies.set(sessions.NOM_COOKIE, cookie)
        for url in (url_demi_journee(scenario.d.matin.id), url_formation(scenario.d.formation.id)):
            reponse = client.get(url, follow_redirects=False)
            assert (reponse.status_code, reponse.headers["location"]) == (303, "/connexion")
        assert espions.construire == 0
        assert outils.se_connecter(client).headers["location"] == "/formateur/mot-de-passe"  # connexion possible


def test_aucune_page_publique_ni_kiosque_ne_porte_de_lien_d_export(
    scenario, application, client_dans_l_etat, navigateur, connexion, horloge_figee
):
    horloge_figee(QR)
    jeton = jetons_qr.lire_par_demi_journee(connexion, scenario.d.matin.id).jeton
    pages = [navigateur.get(f"/e/{jeton}"), navigateur.get("/connexion")]
    client, _ = client_dans_l_etat(application, "kiosque")
    pages += [client.get("/formateur/kiosque")]
    for page in pages:
        assert page.status_code == 200
        assert ".pdf" not in page.text and "Télécharger" not in page.text and "/formateur/parametres" not in page.text


def test_liens_d_export_sur_les_pages_du_formateur_seulement(exp):
    f = exp.d.formation.id
    page = exp.client.get(f"/formateur/formations/{f}").text
    assert f'href="/formateur/formations/{f}/feuilles.pdf"' in page and "Télécharger toutes les feuilles (PDF)" in page
    page = exp.client.get(f"/formateur/demi-journees/{exp.d.matin.id}").text
    assert f'href="/formateur/demi-journees/{exp.d.matin.id}/feuille.pdf"' in page and "Télécharger la feuille (PDF)" in page
    assert 'href="/formateur/parametres"' in page  # navigation (F17)


# --- M14 : journal ------------------------------------------------------------------------------


def test_journal_nombre_de_feuilles_seulement(exp, caplog):
    exp.client.get(url_formation(exp.d.formation.id))
    exp.client.get(url_demi_journee(exp.d.matin.id))
    messages = [r.getMessage() for r in enregistrements_du_test(caplog) if r.name == "emargement.exports"]
    assert messages == ["Export PDF (2 feuilles)", "Export PDF (1 feuilles)"]


# --- X6 : logo, cachet et numéro de déclaration (F13, F36, F43, M32) -----------------------------------------


def image_entete(couleur: str, taille=(120, 60)) -> bytes:
    sortie = io.BytesIO()
    Image.new("RGB", taille, couleur).save(sortie, format="PNG")
    return sortie.getvalue()


@pytest.fixture
def lectures_png(monkeypatch, connexion):
    """Espion de `images_entete.lire_png` : natures lues, et état de la transaction au moment de chaque lecture."""
    appels = SimpleNamespace(natures=[], dans_transaction=[])
    lire = images_entete.lire_png

    def espion(base, nature):
        appels.natures.append(nature)
        appels.dans_transaction.append(base.in_transaction)
        return lire(base, nature)

    monkeypatch.setattr(images_entete, "lire_png", espion)
    return appels


def configurer_entete(exp, *, cachet: bool, logo=True, image_cachet=True, numero=NUMERO_DECLARATION_GROUPE_TEST):
    """Saisie par les routes 42 et 43 (le formateur connecté), comme en production."""
    donnees = {
        "csrf": exp.csrf,
        "nom_formateur": NOM_FORMATEUR_ENTETE_TEST,
        "organisme": ORGANISME_ENTETE_TEST,
        "numero_declaration": numero,
        "contact_donnees": CONTACT_DONNEES_TEST,
        "case_signature_formateur": "oui",
    }
    if cachet:
        donnees["cachet_sur_feuilles"] = "oui"
    assert exp.client.post("/formateur/parametres", data=donnees, follow_redirects=False).status_code == 303
    for nature, present, couleur in (("logo", logo, "blue"), ("cachet", image_cachet, "green")):
        if present:
            reponse = exp.client.post(
                f"/formateur/parametres/images/{nature}",
                data={"csrf": exp.csrf},
                files={"fichier": ("x.png", image_entete(couleur), "image/png")},
                follow_redirects=False,
            )
            assert reponse.status_code == 303


def test_export_de_bout_en_bout_logo_cachet_numero_sans_contact(exp, lectures_png):
    base = nombre_images(exp.client.get(url_formation(exp.d.formation.id)).content)
    configurer_entete(exp, cachet=True)
    lectures_png.natures.clear()
    for url in (url_formation(exp.d.formation.id), url_demi_journee(exp.d.matin.id)):
        octets = exp.client.get(url).content
        texte = " ".join(texte_des_pages(octets))
        assert NUMERO_DECLARATION_GROUPE_TEST in texte  # tel que saisi (F28), jamais reformaté
        assert CONTACT_DONNEES_TEST not in texte and "contact-donnees" not in texte  # F43
        assert nombre_images(octets) >= 2  # logo et cachet présents
    assert nombre_images(exp.client.get(url_formation(exp.d.formation.id)).content) == base + 2


def test_numero_exact_et_vide(exp):
    configurer_entete(exp, cachet=False, logo=False, numero="AB 12/34")
    assert "AB 12/34" in " ".join(texte_des_pages(exp.client.get(url_formation(exp.d.formation.id)).content))
    configurer_entete(exp, cachet=False, logo=False, numero="")
    assert "AB 12/34" not in " ".join(texte_des_pages(exp.client.get(url_formation(exp.d.formation.id)).content))


def test_case_a_zero_le_cachet_n_est_jamais_lu_ni_imprime(exp, lectures_png, connexion):
    base = nombre_images(exp.client.get(url_formation(exp.d.formation.id)).content)
    configurer_entete(exp, cachet=False)  # un cachet est stocké, la case reste décochée
    assert set(images_entete.presentes(connexion)) == {"logo", "cachet"}
    lectures_png.natures.clear()
    lectures_png.dans_transaction.clear()
    octets = exp.client.get(url_formation(exp.d.formation.id)).content
    assert lectures_png.natures == ["logo"]  # espion : `lire_png("cachet")` jamais appelée
    assert nombre_images(octets) == base + 1  # le logo seul


def test_case_cochee_logo_puis_cachet_dans_la_transaction_de_lecture(exp, lectures_png):
    configurer_entete(exp, cachet=True)
    lectures_png.natures.clear()
    lectures_png.dans_transaction.clear()
    exp.client.get(url_demi_journee(exp.d.matin.id))
    assert lectures_png.natures == ["logo", "cachet"]
    assert lectures_png.dans_transaction == [True, True]  # même transaction que les émargements (F13)


def test_case_cochee_sans_image_de_cachet_export_reussi_sans_cachet(exp):
    base = nombre_images(exp.client.get(url_formation(exp.d.formation.id)).content)
    configurer_entete(exp, cachet=True, logo=False, image_cachet=False)
    reponse = exp.client.get(url_formation(exp.d.formation.id))
    assert reponse.status_code == 200 and nombre_images(reponse.content) == base


def test_cachet_present_case_cochee_est_imprime_et_logo_seul_ne_l_est_pas(exp):
    base = nombre_images(exp.client.get(url_formation(exp.d.formation.id)).content)
    configurer_entete(exp, cachet=True, logo=False)
    assert nombre_images(exp.client.get(url_formation(exp.d.formation.id)).content) == base + 1  # cachet seul
    configurer_entete(exp, cachet=False, logo=False)
    assert nombre_images(exp.client.get(url_formation(exp.d.formation.id)).content) == base  # drapeau à 0


@pytest.mark.parametrize("route", [34, 35])
def test_export_trop_volumineux_lire_png_jamais_appelee(exp, monkeypatch, lectures_png, route):
    configurer_entete(exp, cachet=True)
    lectures_png.natures.clear()
    monkeypatch.setattr(pdf, "MAX_LIGNES_EXPORT", 2)
    url = url_demi_journee(exp.d.matin.id) if route == 34 else url_formation(exp.d.formation.id)
    assert exp.client.get(url).status_code == 409
    assert lectures_png.natures == []


def test_kiosque_303_inchange_lire_png_jamais_appelee(scenario, application, client_dans_l_etat, lectures_png):
    client, _ = client_dans_l_etat(application, "kiosque")
    for url in (url_demi_journee(scenario.d.matin.id), url_formation(scenario.d.formation.id)):
        reponse = client.get(url, follow_redirects=False)
        assert (reponse.status_code, reponse.headers["location"]) == (303, "/formateur/kiosque")
    assert lectures_png.natures == []


def test_cote_maximal_du_pdf_egale_celui_des_images_stockees():
    assert pdf.COTE_IMAGE_MAX == service_images.COTE_STOCKE_MAX == 600


@pytest.mark.parametrize(
    "case, image_cachet", [(False, True), (False, False), (True, True), (True, False)],
    ids=["case0-cachet", "case0-sans-cachet", "case1-cachet", "case1-sans-cachet"],
)
def test_entete_transmise_au_pdf_drapeau_egal_a_la_case_et_cachet_seulement_si_coche(exp, monkeypatch, case, image_cachet):
    """Test structurel (défense en profondeur, M32) : la case commande à la fois la lecture et le drapeau, chacun seul."""
    recus = []
    construire = pdf.construire

    def espion(entete, *args, **kwargs):
        recus.append(entete)
        return construire(entete, *args, **kwargs)

    monkeypatch.setattr(pdf, "construire", espion)
    configurer_entete(exp, cachet=case, image_cachet=image_cachet)
    assert exp.client.get(url_formation(exp.d.formation.id)).status_code == 200
    (entete,) = recus
    assert entete.imprimer_cachet is case  # drapeau = case, indépendamment de la présence d'une image
    assert (entete.cachet_png is not None) is (case and image_cachet)  # jamais lue si la case est décochée
    assert entete.logo_png is not None and entete.numero_declaration == NUMERO_DECLARATION_GROUPE_TEST
