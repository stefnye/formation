"""Construction des feuilles PDF (conception 13.1 F1 à F11, F18, F21 ; menaces M26 à M29).

Le contenu est lu par `pypdf` (extra `test`, jamais importé par `app/`). `hygiene_sortie` est active
(`tests/services/conftest.py`) : aucune sortie console, journaux sans donnée personnelle.
"""

import builtins
import hashlib
import io
import logging
import re
import socket
import urllib.request
from datetime import datetime, timezone

import pytest
from PIL import Image, ImageDraw
from pypdf import PdfReader

from app.services import pdf

NOM_FORMATEUR_TEST = "Formateur-Entete-Test"
ORGANISME_TEST = "Organisme-Entete-Test"
MAINTENANT = datetime(2026, 12, 15, 9, 0, tzinfo=timezone.utc)  # 10:00 à Paris (hiver)
# 2027-01-11 09:07 à Paris = 08:07 UTC ; 2027-01-15 14:32 à Paris = 13:32 UTC
SIGNE_QR = int(datetime(2027, 1, 11, 8, 7, tzinfo=timezone.utc).timestamp())
SIGNE_ASSISTE = int(datetime(2027, 1, 15, 13, 32, tzinfo=timezone.utc).timestamp())
LEGENDE = (
    "QR : signature tracée par le candidat sur son appareil pendant l'ouverture du QR. "
    "Assisté : signature tracée par le candidat lui-même sur l'appareil du formateur ; "
    "la date et l'heure indiquées sont celles de la signature réelle."
)


def png_signature(graine: int = 0, taille=(600, 200), mode="LA", fond_gris: int = 255) -> bytes:
    """Signature distincte par graine (ReportLab fusionne les images identiques) ; fond transparent."""
    image = Image.new("LA", taille, (fond_gris, 0))
    ImageDraw.Draw(image).line([(10, 10 + graine), (taille[0] - 20, taille[1] - 30 - graine)], fill=(0, 255), width=4)
    if mode != "LA":
        image = image.convert(mode)
    sortie = io.BytesIO()
    image.save(sortie, format="PNG")
    return sortie.getvalue()


def feuille(lignes, intitule="Atelier", date="2027-01-11", creneau="matin", heure="09:00") -> pdf.Feuille:
    return pdf.Feuille(intitule, "2027-01-11", "2027-01-15", date, creneau, heure, lignes)


def entete(nom=NOM_FORMATEUR_TEST, organisme=ORGANISME_TEST, case=True) -> pdf.Entete:
    return pdf.Entete(nom_formateur=nom, organisme=organisme, case_signature_formateur=case)


def lecteur(octets: bytes) -> PdfReader:
    return PdfReader(io.BytesIO(octets))


def texte(octets: bytes) -> str:
    return "\n".join(page.extract_text() for page in lecteur(octets).pages)


def plat(chaine: str) -> str:
    """Espaces et retours à la ligne réduits (une cellule repliée reste comparable)."""
    return " ".join(chaine.split())


def fragments_de_la_page(page) -> list[tuple[str, float]]:
    trouves: list[tuple[str, float]] = []

    def visiteur(t, cm, tm, police, taille):
        if t.strip():
            trouves.append((t.strip(), cm[5] + tm[5]))

    page.extract_text(visitor_text=visiteur)
    return trouves


def nombre_images(octets: bytes) -> int:
    return len(re.findall(rb"/Subtype /Image", octets))


def construire(lignes=(), ent=None, **options) -> bytes:
    return pdf.construire(ent or entete(), [feuille(list(lignes), **options)], MAINTENANT)


# --- 1. Contenu ---------------------------------------------------------------------------------


def trois_candidats():
    return [
        pdf.LigneCandidat(1, "Wąsowski", "Łukasz", SIGNE_QR, "qr", png_signature(1)),
        pdf.LigneCandidat(2, "Dvořák", "Ștefan", SIGNE_ASSISTE, "assiste", png_signature(7)),
        pdf.LigneCandidat(3, "Zzabsent", "Prenomabsent"),
    ]


def test_feuille_de_trois_candidats_contenu_complet():
    octets = construire(trois_candidats())
    t = plat(texte(octets))
    for attendu in ("Wąsowski", "Łukasz", "Dvořák", "Ștefan", "Zzabsent", "Prenomabsent"):
        assert attendu in t
    assert "11/01/2027 à 09:07" in t  # signature QR le jour de la demi-journée
    assert "15/01/2027 à 14:32" in t  # signature assistée un autre jour : date réelle, pas celle de la demi-journée
    assert t.count("QR") >= 2  # la mode et la légende ; « Assisté » aussi
    assert "Assisté" in t
    assert "Présents : 2 sur 3" in t
    assert plat(LEGENDE) in t
    assert "lundi 11/01/2027 — Matin — début 09:00" in t
    assert "du 11/01/2027 au 15/01/2027" in t
    assert "lundi 11/01/2027 Matin — page 1 / 1 — édité le 15/12/2026 à 10:00 (heure de Paris)" in t


def test_mode_et_date_sur_la_bonne_ligne():
    """Les deux présents portent chacun leur date et leur mode (une permutation de colonnes serait vue)."""
    page = lecteur(construire(trois_candidats())).pages[0]
    fragments = fragments_de_la_page(page)

    def ligne_de(nom):
        y0 = next(y for contenu, y in fragments if contenu == nom)
        return [c for c, y in fragments if abs(y - y0) < 20]

    assert "11/01/2027 à 09:07" in ligne_de("Wąsowski") and "QR" in ligne_de("Wąsowski")
    assert "15/01/2027 à 14:32" in ligne_de("Dvořák") and "Assisté" in ligne_de("Dvořák")
    assert "Assisté" not in ligne_de("Wąsowski") and "QR" not in ligne_de("Dvořák")


def test_absent_cellules_vides_et_aucune_image():
    octets = construire(trois_candidats())
    assert nombre_images(octets) == 2  # une image par présent, aucune pour l'absent
    page = lecteur(octets).pages[0]
    fragments = fragments_de_la_page(page)
    y_absent = next(y for contenu, y in fragments if contenu == "Zzabsent")
    ligne = sorted(c for c, y in fragments if abs(y - y_absent) < 20)
    assert ligne == ["Prenomabsent", "Zzabsent"]  # ni date, ni mode, ni tiret, ni « absent »


def test_pied_de_page_n_sur_t_et_ligne_de_titres_repetee_sur_trois_pages():
    lignes = [pdf.LigneCandidat(i, f"Nom{i:03d}", "Prenom") for i in range(1, 28)]  # 27 lignes de 20 mm : 3 pages
    octets = construire(lignes)
    pages = lecteur(octets).pages
    assert len(pages) == 3
    for rang, page in enumerate(pages, start=1):
        t = plat(page.extract_text())
        assert f"lundi 11/01/2027 Matin — page {rang} / 3 — édité le 15/12/2026 à 10:00 (heure de Paris)" in t
        assert "Date et heure de signature" in t  # repeatRows : titres du tableau sur chaque page
        assert "Mode" in t and "Signature" in t
    assert "Présents : 0 sur 27" in plat(pages[2].extract_text())
    assert "Présents" not in pages[0].extract_text()  # synthèse et légende sous le tableau, dernière page seulement


def test_horodatage_d_edition_heure_de_paris_ete_et_hiver():
    ete = pdf.construire(entete(), [feuille([])], datetime(2027, 7, 15, 10, 5, tzinfo=timezone.utc))
    assert "édité le 15/07/2027 à 12:05 (heure de Paris)" in plat(texte(ete))
    assert "édité le 15/12/2026 à 10:00 (heure de Paris)" in plat(texte(construire()))


# --- 2. Ordre et feuilles multiples -----------------------------------------------------------------


def test_ordre_des_candidats_insensible_aux_accents_et_a_la_casse_presents_et_absents_melanges():
    lignes = [
        pdf.LigneCandidat(1, "Evans", "Zoe", SIGNE_QR, "qr", png_signature(1)),
        pdf.LigneCandidat(2, "Étoile", "Zoe"),  # absent, au milieu
        pdf.LigneCandidat(3, "écrin", "Zoe", SIGNE_QR, "qr", png_signature(2)),
        pdf.LigneCandidat(4, "Zola", "Zoe"),
    ]
    t = texte(construire(lignes))
    positions = [t.index(nom) for nom in ("écrin", "Étoile", "Evans", "Zola")]
    assert positions == sorted(positions)  # ordre binaire : Evans, Zola, Étoile, écrin


def test_deux_demi_journees_deux_feuilles_dans_l_ordre_recu_chacune_sur_sa_page():
    premiere = feuille([pdf.LigneCandidat(1, "Premiere", "Feuille")], date="2027-01-11", creneau="matin", heure="09:00")
    seconde = feuille([pdf.LigneCandidat(1, "Seconde", "Feuille")], date="2027-01-11", creneau="apres_midi", heure="14:00")
    pages = lecteur(pdf.construire(entete(), [premiere, seconde], MAINTENANT)).pages
    assert len(pages) == 2
    p1, p2 = plat(pages[0].extract_text()), plat(pages[1].extract_text())
    assert "Premiere" in p1 and "Seconde" not in p1 and "Matin — début 09:00" in p1
    assert "Seconde" in p2 and "Premiere" not in p2 and "Après-midi — début 14:00" in p2
    assert "lundi 11/01/2027 Matin — page 1 / 2" in p1
    assert "lundi 11/01/2027 Après-midi — page 2 / 2" in p2  # pied propre à la feuille, N / T sur tout le document


# --- 3. En-tête -------------------------------------------------------------------------------------


def test_entete_organisme_puis_formateur_puis_titre():
    lignes = texte(construire()).splitlines()
    assert lignes[:3] == [ORGANISME_TEST, NOM_FORMATEUR_TEST, "Feuille d'émargement"]


def test_entete_vide_aucune_ligne_ni_libelle_orphelin():
    t = texte(construire(ent=entete(nom="", organisme="", case=False)))
    assert t.splitlines()[0] == "Feuille d'émargement"
    assert NOM_FORMATEUR_TEST not in t and ORGANISME_TEST not in t
    assert not any(ligne.strip() == "" for ligne in t.splitlines())


def test_entete_seul_l_organisme_ou_seul_le_formateur():
    assert texte(construire(ent=entete(nom="", case=False))).splitlines()[:2] == [ORGANISME_TEST, "Feuille d'émargement"]
    assert texte(construire(ent=entete(organisme="", case=False))).splitlines()[:2] == [NOM_FORMATEUR_TEST, "Feuille d'émargement"]


def test_case_signature_du_formateur_sur_la_derniere_page_de_chaque_feuille():
    longue = feuille([pdf.LigneCandidat(i, f"Nom{i:03d}", "Prenom") for i in range(1, 16)])  # 2 pages
    courte = feuille([pdf.LigneCandidat(1, "Courte", "Feuille")], date="2027-01-12")
    pages = lecteur(pdf.construire(entete(case=True), [longue, courte], MAINTENANT)).pages
    assert len(pages) == 3
    avec_case = ["Signature du formateur :" in p.extract_text() for p in pages]
    assert avec_case == [False, True, True]
    # Le nom du formateur : une fois dans l'en-tête (première page de la feuille), puis sous le cadre (dernière page).
    assert [p.extract_text().count(NOM_FORMATEUR_TEST) for p in pages] == [1, 1, 2]


def test_case_signature_du_formateur_absente_si_desactivee():
    assert "Signature du formateur" not in texte(construire(ent=entete(case=False)))


def test_case_signature_sans_nom_du_formateur_pas_de_ligne_de_nom():
    t = texte(construire(ent=entete(nom="", case=True)))
    assert "Signature du formateur :" in t and NOM_FORMATEUR_TEST not in t


# --- 4. M26 et M27 : injection de balisage, ressources externes, police ---------------------------


def _charges(chemin_png: str) -> list[str]:
    return [
        f'<img src="{chemin_png}"/>',
        '<a href="https://evil.example/">x</a>',
        "<b>X",
        "</para>",
        "&amp;",
        '"',
        "'",
    ]


@pytest.mark.parametrize("champ", ["intitule", "nom", "prenom", "nom_formateur", "organisme"])
def test_injection_par_chacun_des_cinq_textes_variables(champ, tmp_path, monkeypatch):
    chemin = tmp_path / "piege.png"
    chemin.write_bytes(png_signature(3, taille=(60, 20)))
    pdf.construire(entete(), [feuille([])], MAINTENANT)  # enregistre la police avant l'espion
    ouverts: list[str] = []
    vrai_open = builtins.open

    def open_espion(fichier, *args, **kwargs):
        ouverts.append(str(fichier))
        return vrai_open(fichier, *args, **kwargs)

    def refuse(*args, **kwargs):
        raise AssertionError("accès réseau pendant la construction")

    monkeypatch.setattr(builtins, "open", open_espion)
    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(urllib.request, "urlopen", refuse)
    for charge in _charges(str(chemin)):
        valeurs = {"intitule": "Atelier", "nom": "Nom", "prenom": "Prenom", "nom_formateur": "F", "organisme": "O"}
        valeurs[champ] = f"A{charge}Z"
        ligne = pdf.LigneCandidat(1, valeurs["nom"], valeurs["prenom"], SIGNE_QR, "qr", png_signature(1))
        ent = entete(nom=valeurs["nom_formateur"], organisme=valeurs["organisme"])
        octets = pdf.construire(ent, [feuille([ligne], intitule=valeurs["intitule"])], MAINTENANT)
        assert plat(f"A{charge}Z").replace(" ", "") in plat(texte(octets)).replace(" ", "")  # texte littéral
        assert nombre_images(octets) == 1  # la seule signature ; `<img>` n'a rien ajouté
        for interdit in (rb"/URI", rb"/Annots", rb"/OpenAction", rb"/Launch", rb"/EmbeddedFile"):
            assert interdit not in octets
    assert str(chemin) not in ouverts  # aucun chemin cité dans un texte n'a été ouvert


def test_aucune_ressource_active_dans_les_octets_et_police_unique_embarquee():
    octets = construire(trois_candidats())
    for motif in (rb"/URI", rb"/JavaScript", rb"/JS(?![A-Za-z])", rb"/OpenAction", rb"/AA(?![A-Za-z0-9+])", rb"/Launch",
                  rb"/EmbeddedFile", rb"/Annots", rb"/XFA"):
        assert re.search(motif, octets) is None, motif
    assert octets.count(b"/FontFile2") == 1
    assert re.search(rb"/BaseFont /[A-Z]{6}\+DejaVuSans", octets)
    # Tout le texte est composé en DejaVu : aucune opération `Tf` n'emploie une autre police (Helvetica reste déclarée, inutilisée).
    for page in lecteur(octets).pages:
        polices = page["/Resources"]["/Font"]
        contenu = page.get_contents().get_data().decode("latin-1")
        # Police réellement employée = celle d'un `Tf` suivi d'une opération d'affichage (Tj, TJ) avant le `Tf` suivant.
        segments = re.finditer(r"/(F[\w+]+) [\d.]+ Tf(.*?)(?=/F[\w+]+ [\d.]+ Tf|\Z)", contenu, re.S)
        utilisees = {m.group(1) for m in segments if re.search(r"\bT[jJ]\b", m.group(2))}
        assert utilisees
        for nom in utilisees:
            assert "DejaVuSans" in polices[f"/{nom}"]["/BaseFont"]


def test_empreinte_du_fichier_de_police():
    assert hashlib.sha256(pdf.FICHIER_POLICE.read_bytes()).hexdigest() == pdf.EMPREINTE_POLICE
    assert pdf.EMPREINTE_POLICE == "7da195a74c55bef988d0d48f9508bd5d849425c1770dba5d7bfc6ce9ed848954"
    assert (pdf.FICHIER_POLICE.parent / "LICENCE-DejaVu.txt").is_file()


# --- 5. Police -------------------------------------------------------------------------------------


def test_noms_a_diacritiques_extraits_a_l_identique():
    lignes = [
        pdf.LigneCandidat(1, "Wąsowski", "Łukasz"),
        pdf.LigneCandidat(2, "Dvořák", "Ștefan"),
        pdf.LigneCandidat(3, "Œuvre", "Zoé"),
    ]
    t = texte(construire(lignes))
    for attendu in ("Łukasz", "Wąsowski", "Ștefan", "Dvořák", "Œuvre", "Zoé"):
        assert attendu in t


def test_caractere_absent_de_la_police_n_arrete_pas_l_export():
    lignes = [pdf.LigneCandidat(1, "中", "文 😀"), pdf.LigneCandidat(2, "Ok", "Nom")]
    octets = construire(lignes, intitule="Atelier 中")
    assert octets.startswith(b"%PDF") and len(lecteur(octets).pages) == 1


def test_caracteres_de_controle_et_substituts_isoles_n_arretent_pas_l_export():
    bizarres = "A\x00B\x0bC\ud800D\x1fE\x08\x85\u202e\ufffe\U0010ffff\t\r\n"
    lignes = [pdf.LigneCandidat(1, bizarres, bizarres, SIGNE_QR, "qr", png_signature(1))]
    assert pdf.construire(entete(bizarres, bizarres), [feuille(lignes, intitule=bizarres)], MAINTENANT).startswith(b"%PDF")


# --- 6. Signatures (F10, M28) -------------------------------------------------------------------


def test_signature_devient_une_image_gris_600_sur_200_sans_masque():
    octets = construire(trois_candidats())
    page = lecteur(octets).pages[0]
    images = page["/Resources"]["/XObject"]
    assert len(images) == 2
    for reference in images.values():
        image = reference.get_object()
        assert image["/Subtype"] == "/Image"
        assert image["/ColorSpace"] == "/DeviceGray"
        assert (image["/Width"], image["/Height"]) == (600, 200)
        assert "/SMask" not in image
        assert "/FlateDecode" in image["/Filter"]
    assert b"/SMask" not in octets
    assert octets.count(b"\x89PNG") == 0  # aucun bloc PNG d'origine


def test_signature_transparente_composee_sur_fond_blanc():
    # Fond transparent « noir » (0, 0), comme l'exporte un canvas : sans le masque d'alpha il deviendrait noir.
    octets = construire([pdf.LigneCandidat(1, "Nom", "Prenom", SIGNE_QR, "qr", png_signature(1, fond_gris=0))])
    image = next(iter(lecteur(octets).pages[0]["/Resources"]["/XObject"].values())).get_object()
    donnees = image.get_data()
    assert len(donnees) == 600 * 200
    assert donnees[0] == 255  # pixel transparent -> blanc, jamais noir
    assert donnees.count(255) > 0.9 * len(donnees)  # le fond est blanc presque partout
    assert min(donnees) == 0  # le trait reste noir


@pytest.mark.parametrize(
    "illisible",
    [
        pytest.param(png_signature(taille=(601, 200)), id="601x200"),
        pytest.param(png_signature(taille=(600, 199)), id="600x199"),
        pytest.param(png_signature(mode="RGBA"), id="RGBA"),
        pytest.param(png_signature(mode="L"), id="L"),
        pytest.param(b"pas un png du tout", id="octets-non-png"),
        pytest.param(png_signature(1)[:-30], id="png-tronque"),
        pytest.param(b"", id="vide"),
        pytest.param(None, id="aucune"),
    ],
)
def test_signature_hors_format_cellule_signature_illisible_et_journal(illisible, caplog, monkeypatch):
    chargees: list[tuple] = []
    vrai_load = Image.Image.load

    def load_espion(self, *args, **kwargs):
        chargees.append((self.size, self.mode))
        return vrai_load(self, *args, **kwargs)

    monkeypatch.setattr(Image.Image, "load", load_espion)
    ligne = pdf.LigneCandidat(1, "Nom", "Prenom", SIGNE_QR, "qr", illisible)
    octets = construire([ligne, pdf.LigneCandidat(2, "Autre", "Bon", SIGNE_QR, "qr", png_signature(2))])
    assert "Signature illisible" in plat(texte(octets))
    assert nombre_images(octets) == 1  # la signature valide seulement
    assert "Présents : 2 sur 2" in plat(texte(octets))
    avertissements = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert [r.getMessage() for r in avertissements] == ["Signature illisible à l'export"]
    # Aucun `load()` d'une image hors dimensions ou hors mode : le contrôle porte sur l'en-tête.
    assert all(taille == (600, 200) and mode in ("LA", "L") for taille, mode in chargees)


# --- 7. Métadonnées et déterminisme (F11, M29) ------------------------------------------------------


def test_metadonnees_exactes():
    metadonnees = lecteur(construire(trois_candidats(), intitule="Intitule-Secret-Test")).metadata
    assert dict(metadonnees) == {
        "/Title": "Feuille d'émargement",
        "/Author": "",
        "/Subject": "",
        "/Creator": "",
        "/Producer": "",
        "/Keywords": "",
        "/CreationDate": "D:20000101000000+00'00'",
        "/ModDate": "D:20000101000000+00'00'",
        "/Trapped": "/False",
    }


def test_deux_constructions_identiques_donnent_les_memes_octets():
    assert construire(trois_candidats()) == construire(trois_candidats())


def test_l_horodatage_imprime_est_le_seul_effet_de_l_horloge_passee():
    autre = pdf.construire(entete(), [feuille(trois_candidats())], datetime(2026, 12, 16, 9, 0, tzinfo=timezone.utc))
    assert autre != construire(trois_candidats())
    assert "édité le 16/12/2026 à 10:00" in plat(texte(autre))


# --- 8. Longueurs et cas limites (M28, F21) ---------------------------------------------------------


def test_textes_de_longueur_maximale_sans_espace_aucune_layout_error():
    lignes = [pdf.LigneCandidat(1, "N" * 100, "P" * 100, SIGNE_QR, "qr", png_signature(1))]
    octets = pdf.construire(
        entete(nom="F" * 120, organisme="O" * 200),
        [feuille(lignes, intitule="I" * 200)],
        MAINTENANT,
    )
    t = texte(octets).replace("\n", "").replace(" ", "")  # une valeur repliée sur plusieurs lignes reste contiguë
    for lettre, nombre in (("N", 100), ("P", 100), ("F", 120), ("O", 200), ("I", 200)):
        assert lettre * nombre in t


def test_ligne_a_nom_long_ne_chevauche_pas_la_suivante():
    lignes = [pdf.LigneCandidat(1, "A" * 100, "Prenom"), pdf.LigneCandidat(2, "B", "Suivant")]
    page = lecteur(construire(lignes)).pages[0]
    fragments = fragments_de_la_page(page)
    ys_a = [y for contenu, y in fragments if set(contenu) == {"A"}]
    y_suivant = next(y for contenu, y in fragments if contenu == "Suivant")
    # La ligne grandit avec le nom replié (6 lignes) : écart de 40 pt entre le dernier morceau du nom et la ligne
    # suivante, contre 28,6 pt si la hauteur restait fixe à 20 mm (le texte déborderait alors sur la ligne voisine).
    assert len(ys_a) >= 5 and min(ys_a) - y_suivant > 35


def test_demi_journee_sans_candidat():
    t = plat(texte(construire()))
    assert "Aucun candidat" in t and "Présents : 0 sur 0" in t
    assert "Nom Prénom" in t or ("Nom" in t and "Prénom" in t)  # ligne de titres conservée
    assert plat(LEGENDE) in t


def test_demi_journee_future_feuille_vierge():
    lignes = [pdf.LigneCandidat(1, "Nom", "Prenom"), pdf.LigneCandidat(2, "Autre", "Prenom")]
    octets = construire(lignes, date="2027-01-15", creneau="apres_midi", heure="14:00")
    t = plat(texte(octets))
    assert "Présents : 0 sur 2" in t and nombre_images(octets) == 0


def test_mode_inconnu_refuse():
    with pytest.raises(ValueError):
        construire([pdf.LigneCandidat(1, "Nom", "Prenom", SIGNE_QR, "autre", png_signature(1))])


def test_orientation_paysage_possible(monkeypatch):
    monkeypatch.setattr(pdf, "ORIENTATION", "paysage")
    page = lecteur(construire(trois_candidats())).pages[0]
    assert page.mediabox.width > page.mediabox.height


def test_orientation_par_defaut_portrait():
    page = lecteur(construire()).pages[0]
    assert pdf.ORIENTATION == "portrait" and page.mediabox.width < page.mediabox.height
    assert (round(float(page.mediabox.width)), round(float(page.mediabox.height))) == (595, 842)


def test_repr_sans_donnee_personnelle():
    ligne = pdf.LigneCandidat(1, "Nom-Secret", "Prenom-Secret", SIGNE_QR, "qr", png_signature(1))
    f = feuille([ligne], intitule="Intitule-Secret")
    e = entete()
    for objet in (ligne, f, e):
        assert "Secret" not in repr(objet) and NOM_FORMATEUR_TEST not in repr(objet) and "PNG" not in repr(objet)


# --- 9. Logo, cachet et numéro de déclaration d'activité (F36, M31, M32 ; X2b) ---------------------

NUMERO_TEST = "11 75 12345 75"
LIBELLE_NUMERO_TEST = "N° de déclaration d'activité : 11 75 12345 75"
MM = 72 / 25.4


def png_rgb(taille=(300, 100), couleur=(200, 30, 30), mode="RGB", format="PNG") -> bytes:
    """Image d'en-tête fabriquée par Pillow ; `couleur` distingue le logo du cachet (ReportLab fusionne les identiques)."""
    image = Image.new(mode, taille, couleur if mode == "RGB" else (*couleur, 255))
    ImageDraw.Draw(image).line([(0, 0), (taille[0] - 1, taille[1] - 1)], fill=(0, 0, 0) if mode == "RGB" else (0, 0, 0, 255), width=3)
    sortie = io.BytesIO()
    image.save(sortie, format=format)
    return sortie.getvalue()


LOGO = png_rgb((300, 100), (200, 30, 30))
CACHET = png_rgb((200, 200), (30, 30, 200))


def entete_images(logo=LOGO, cachet=CACHET, imprimer=False, numero="", nom=NOM_FORMATEUR_TEST, organisme=ORGANISME_TEST, case=True):
    return pdf.Entete(
        nom_formateur=nom,
        organisme=organisme,
        case_signature_formateur=case,
        numero_declaration=numero,
        logo_png=logo,
        cachet_png=cachet,
        imprimer_cachet=imprimer,
    )


def images_rgb(page) -> list[tuple[int, int, int]]:
    """Images en couleur (logo, cachet ; jamais les signatures en gris) d'une page : (numéro d'objet, largeur, hauteur)."""
    ressources = page["/Resources"]
    trouvees = []
    for reference in (ressources["/XObject"].values() if "/XObject" in ressources else []):
        image = reference.get_object()
        assert "/SMask" not in image
        if image["/ColorSpace"] == "/DeviceRGB":
            trouvees.append((reference.idnum, image["/Width"], image["/Height"]))
    return trouvees


def images_posees(page) -> list[tuple[float, float, float, float]]:
    """(x, y, largeur, hauteur) en points de chaque image dessinée sur la page, matrices `cm` composées (q / Q)."""
    contenu = page.get_contents().get_data().decode("latin-1")
    pile: list[tuple[float, ...]] = []
    courante = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
    poses = []
    for ligne in contenu.splitlines():
        ligne = ligne.strip()
        if ligne == "q":
            pile.append(courante)
        elif ligne == "Q":
            courante = pile.pop()
        elif ligne.endswith(" cm"):
            a, b, c, d, e, f = (float(v) for v in ligne.split()[:6])
            assert b == 0 and c == 0
            sx, sy, ox, oy = courante[0], courante[3], courante[4], courante[5]
            courante = (a * sx, 0.0, 0.0, d * sy, e * sx + ox, f * sy + oy)
        elif ligne.endswith(" Do"):
            poses.append((courante[4], courante[5], courante[0], courante[3]))
    return poses


def poses_en_couleur(octets: bytes, rang: int) -> list[tuple[float, float, float, float]]:
    """Poses des images en couleur de la page `rang` (tout sauf les signatures, de largeur `LARGEUR_IMAGE`)."""
    page = lecteur(octets).pages[rang]
    return [p for p in images_posees(page) if abs(p[2] - pdf.LARGEUR_IMAGE) > 0.5]


def trois_feuilles(lignes=None):
    """Feuille A sur 2 pages (15 lignes de 20 mm), feuilles B et C sur 1 page : 4 pages."""
    longue = feuille([pdf.LigneCandidat(i, f"Nom{i:03d}", "Prenom") for i in range(1, 16)], date="2027-01-11")
    courte = feuille(lignes or [pdf.LigneCandidat(1, "Courte", "Feuille")], date="2027-01-12")
    derniere = feuille([pdf.LigneCandidat(1, "Derniere", "Feuille")], date="2027-01-13")
    return [longue, courte, derniere]


def construire_images(feuilles=None, **options) -> bytes:
    return pdf.construire(entete_images(**options), feuilles or trois_feuilles(), MAINTENANT)


def test_constantes_d_image_d_entete():
    assert pdf.COTE_IMAGE_MAX == 600


def test_logo_sur_la_premiere_page_de_chaque_feuille_seulement():
    pages = lecteur(construire_images()).pages
    assert len(pages) == 4
    assert [len(images_rgb(p)) for p in pages] == [1, 0, 1, 1]  # feuille A : pages 1 et 2 ; B : page 3 ; C : page 4


def test_logo_incorpore_une_seule_fois_pour_trois_feuilles():
    octets = construire_images()
    assert nombre_images(octets) == 1  # aucune signature : le logo seul
    identifiants = {i[0] for p in lecteur(octets).pages for i in images_rgb(p)}
    assert len(identifiants) == 1


def test_logo_a_gauche_dans_son_cadre_proportions_conservees():
    octets = construire_images(feuilles=[feuille([])])
    (x, y, largeur, hauteur), = poses_en_couleur(octets, 0)
    assert largeur == pytest.approx(45 * MM, abs=0.5) and hauteur == pytest.approx(15 * MM, abs=0.5)  # 300 x 100 -> 45 x 15 mm
    assert x == pytest.approx(pdf.MARGE, abs=0.5)
    # Les lignes de l'en-tête sont à droite du logo, pas dessous.
    abscisses = {}

    def visiteur(t, cm, tm, police, taille):
        if t.strip() in (ORGANISME_TEST, "Feuille d'émargement"):
            abscisses[t.strip()] = cm[4] + tm[4]

    lecteur(octets).pages[0].extract_text(visitor_text=visiteur)
    assert abscisses[ORGANISME_TEST] > x + largeur and abscisses["Feuille d'émargement"] > x + largeur


@pytest.mark.parametrize("taille, attendu_mm", [((100, 300), (20 / 3, 20)), ((1200 // 4, 150), (40, 20)), ((600, 600), (20, 20))])
def test_logo_hauteur_ou_largeur_limitante(taille, attendu_mm):
    octets = construire_images(feuilles=[feuille([])], logo=png_rgb(taille))
    (_, _, largeur, hauteur), = poses_en_couleur(octets, 0)
    assert (largeur / MM, hauteur / MM) == pytest.approx(attendu_mm, abs=0.2)
    assert largeur <= 45 * MM + 0.5 and hauteur <= 20 * MM + 0.5


def _mm_par_pixel(ppp=150):
    return 25.4 / ppp


@pytest.mark.parametrize(
    "taille, attendu_mm",
    [
        ((100, 40), (100 * 25.4 / 150, 40 * 25.4 / 150)),  # 16,9 x 6,8 mm : non agrandi jusqu'au cadre
        ((60, 60), (60 * 25.4 / 150, 60 * 25.4 / 150)),  # 10,2 x 10,2 mm
    ],
)
def test_petit_logo_jamais_agrandi_au_dela_de_150_ppp(taille, attendu_mm):
    octets = construire_images(feuilles=[feuille([])], logo=png_rgb(taille))
    (_, _, largeur, hauteur), = poses_en_couleur(octets, 0)
    assert (largeur / MM, hauteur / MM) == pytest.approx(attendu_mm, abs=0.1)


def test_logo_borne_exacte_266_pixels_de_large_pour_45_mm():
    assert pdf.RESOLUTION_MIN_PPP == 150
    # 266 px a 150 ppp = 45,04 mm : le cadre (45 mm) limite ; 265 px = 44,87 mm : le plafond limite.
    (_, _, l266, _), = poses_en_couleur(construire_images(feuilles=[feuille([])], logo=png_rgb((266, 50))), 0)
    (_, _, l265, _), = poses_en_couleur(construire_images(feuilles=[feuille([])], logo=png_rgb((265, 50))), 0)
    assert l266 / MM == pytest.approx(45, abs=0.02)
    assert l265 / MM == pytest.approx(265 * 25.4 / 150, abs=0.02) and l265 / MM < 44.9


def test_logo_grand_limite_par_le_cadre_pas_par_le_plafond():
    (_, _, largeur, hauteur), = poses_en_couleur(construire_images(feuilles=[feuille([])], logo=png_rgb((600, 600))), 0)
    assert (largeur / MM, hauteur / MM) == pytest.approx((20, 20), abs=0.1)


def test_cachet_jamais_agrandi_au_dela_de_150_ppp_et_limite_par_le_cadre():
    petit = construire_images(imprimer=True, logo=None, cachet=png_rgb((100, 100), (30, 200, 30)), feuilles=[feuille([])])
    (_, _, largeur, hauteur), = poses_en_couleur(petit, 0)
    assert (largeur / MM, hauteur / MM) == pytest.approx((100 * 25.4 / 150,) * 2, abs=0.1)  # 16,9 mm, pas 35
    grand = construire_images(imprimer=True, logo=None, cachet=png_rgb((600, 600), (30, 200, 30)), feuilles=[feuille([])])
    (_, _, largeur, hauteur), = poses_en_couleur(grand, 0)
    assert (largeur / MM, hauteur / MM) == pytest.approx((35, 35), abs=0.1)
    (_, _, l206, _), = poses_en_couleur(construire_images(imprimer=True, logo=None, cachet=png_rgb((207, 207), (30, 200, 30)), feuilles=[feuille([])]), 0)
    assert l206 / MM == pytest.approx(35, abs=0.02)  # 207 px = 35,05 mm : le cadre limite


def test_sans_logo_l_entete_est_celui_de_x2():
    sans = texte(construire_images(logo=None, cachet=None))
    x2 = texte(pdf.construire(pdf.Entete(NOM_FORMATEUR_TEST, ORGANISME_TEST, True), trois_feuilles(), MAINTENANT))
    assert sans == x2 and nombre_images(construire_images(logo=None)) == 0
    assert sans.splitlines()[:3] == [ORGANISME_TEST, NOM_FORMATEUR_TEST, "Feuille d'émargement"]


def test_avec_logo_le_texte_de_l_entete_est_le_meme_qu_sans_logo():
    avec = plat(texte(construire_images(cachet=None)))
    sans = plat(texte(construire_images(logo=None, cachet=None)))
    assert sorted(avec.split()) == sorted(sans.split())


def test_numero_apres_l_organisme_avant_le_formateur():
    lignes = texte(construire_images(logo=None, cachet=None, numero=NUMERO_TEST)).splitlines()
    assert lignes[:4] == [ORGANISME_TEST, LIBELLE_NUMERO_TEST, NOM_FORMATEUR_TEST, "Feuille d'émargement"]


def test_numero_avec_logo_meme_ordre():
    t = texte(construire_images(feuilles=[feuille([])], numero=NUMERO_TEST))
    assert t.index(ORGANISME_TEST) < t.index(LIBELLE_NUMERO_TEST) < t.index(NOM_FORMATEUR_TEST)


def test_numero_vide_aucune_ligne_ni_libelle_orphelin():
    for options in ({}, {"logo": None}, {"nom": "", "organisme": "", "case": False, "logo": None}):
        t = texte(construire_images(cachet=None, numero="", feuilles=[feuille([])], **options))
        assert "déclaration" not in t and "N°" not in t
        assert not any(ligne.strip() == "" for ligne in t.splitlines())


def test_numero_imprime_tel_quel_et_sans_interpretation_du_balisage():
    brut = "11755432175"
    assert f"{pdf.LIBELLE_NUMERO}{brut}" in texte(construire_images(logo=None, numero=brut))  # jamais reformaté ici
    piege = "<b>1</b> &amp; <img src='/etc/passwd'/>"
    assert piege in texte(construire_images(logo=None, numero=piege))


def test_cachet_non_imprime_si_le_drapeau_est_faux_par_defaut():
    assert pdf.Entete("", "", True).imprimer_cachet is False
    octets = construire_images(imprimer=False)
    assert nombre_images(octets) == 1  # le logo seul
    assert all(len(images_rgb(p)) <= 1 for p in lecteur(octets).pages)
    assert not any(p[3] / MM == pytest.approx(35, abs=0.5) for i in range(4) for p in poses_en_couleur(octets, i))


def test_cachet_imprime_sur_la_derniere_page_de_chaque_feuille():
    octets = construire_images(imprimer=True, logo=None)
    pages = lecteur(octets).pages
    assert [len(images_rgb(p)) for p in pages] == [0, 1, 1, 1]  # A : page 2 ; B : page 3 ; C : page 4
    assert nombre_images(octets) == 1  # un seul objet pour trois impressions
    (x, y, largeur, hauteur), = poses_en_couleur(octets, 1)
    assert largeur == pytest.approx(96, abs=0.5) and hauteur == pytest.approx(96, abs=0.5)  # 200 px a 150 ppp = 33,9 mm (X2c ; 35 mm avant)
    assert x >= pdf.MARGE + pdf.CASE_FORMATEUR[0] - 0.5  # à droite de la case de signature


def test_cachet_proportions_conservees_dans_son_cadre():
    octets = construire_images(imprimer=True, logo=None, cachet=png_rgb((400, 100), (30, 200, 30)), feuilles=[feuille([])])
    (_, _, largeur, hauteur), = poses_en_couleur(octets, 0)
    assert (largeur / MM, hauteur / MM) == pytest.approx((35, 8.75), abs=0.2)


def test_logo_et_cachet_ensemble_logo_en_tete_cachet_en_pied():
    octets = construire_images(imprimer=True, feuilles=[feuille([])])
    logo, cachet = sorted(poses_en_couleur(octets, 0), key=lambda p: -p[1])
    assert logo[1] > cachet[1]  # le logo est au-dessus du cachet
    assert nombre_images(octets) == 2


def test_cachet_seul_sans_case_de_signature():
    octets = construire_images(imprimer=True, logo=None, case=False, feuilles=[feuille([])])
    assert "Signature du formateur" not in texte(octets)
    (x, _, largeur, _), = poses_en_couleur(octets, 0)
    assert largeur == pytest.approx(200 * 72 / 150, abs=0.5)  # 200 px a 150 ppp = 33,9 mm (X2c ; 35 mm avant)
    assert x >= pdf.MARGE + pdf.CASE_FORMATEUR[0] - 0.5  # même place qu'à droite de la case


def test_case_sans_cachet_inchangee_et_cachet_absent_avec_drapeau_vrai_n_imprime_rien(caplog):
    octets = construire_images(imprimer=True, logo=None, cachet=None, feuilles=[feuille([])])
    assert nombre_images(octets) == 0 and "Signature du formateur :" in texte(octets)
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]  # aucune image : aucun avertissement


def test_cachet_non_controle_quand_il_n_est_pas_imprime(caplog):
    construire_images(imprimer=False, cachet=b"pas une image")
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]


def _jpeg() -> bytes:
    return png_rgb((100, 50), format="JPEG")


def _png_cmyk_ou_p() -> bytes:
    sortie = io.BytesIO()
    Image.new("P", (100, 50)).save(sortie, format="PNG")
    return sortie.getvalue()


HORS_CONTROLE = [
    pytest.param(_jpeg(), id="jpeg"),
    pytest.param(png_rgb((601, 10)), id="601x10"),
    pytest.param(png_rgb((10, 601)), id="10x601"),
    pytest.param(png_rgb((100, 50), mode="RGBA"), id="RGBA"),
    pytest.param(_png_cmyk_ou_p(), id="palette"),
    pytest.param(png_rgb()[:-30], id="tronque"),
    pytest.param(b"pas un png du tout", id="octets-non-png"),
]


@pytest.mark.parametrize("nature", ["logo", "cachet"])
@pytest.mark.parametrize("hors", HORS_CONTROLE)
def test_image_hors_controle_omise_export_reussi_et_journal(nature, hors, caplog, monkeypatch):
    chargees: list[tuple] = []
    vrai_load = Image.Image.load

    def load_espion(self, *args, **kwargs):
        chargees.append((self.size, self.mode, self.format))
        return vrai_load(self, *args, **kwargs)

    monkeypatch.setattr(Image.Image, "load", load_espion)
    options = {nature: hors, "imprimer": True}
    octets = construire_images(feuilles=[feuille([pdf.LigneCandidat(1, "Nom", "Prenom")])], **options)
    assert len(images_rgb(lecteur(octets).pages[0])) == 1  # l'autre image, valide, reste
    assert "Présents : 0 sur 1" in plat(texte(octets)) and "Signature du formateur :" in texte(octets)
    avertissements = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert avertissements == ["Image d'en-tête illisible à l'export"]
    # Aucun `load()` d'une image hors format, hors mode ou hors dimensions : le contrôle porte sur l'en-tête.
    assert all(f == "PNG" and m == "RGB" and max(t) <= 600 for t, m, f in chargees if t != (600, 200))


def test_image_hors_controle_toutes_les_deux_aucune_image_deux_avertissements(caplog):
    octets = construire_images(logo=_jpeg(), cachet=png_rgb((601, 10)), imprimer=True, feuilles=[feuille([])])
    assert nombre_images(octets) == 0
    assert [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING] == ["Image d'en-tête illisible à l'export"] * 2


def test_image_hors_controle_un_seul_avertissement_par_image_et_par_export_quel_que_soit_le_nombre_de_feuilles(caplog):
    octets = construire_images(logo=_jpeg(), cachet=png_rgb((601, 10)), imprimer=True)  # 3 feuilles, 4 pages
    assert nombre_images(octets) == 0 and len(lecteur(octets).pages) == 4
    assert [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING] == ["Image d'en-tête illisible à l'export"] * 2


def test_image_d_entete_valide_aux_bornes_600_x_600():
    octets = construire_images(logo=png_rgb((600, 600)), feuilles=[feuille([])])
    (_, _, largeur, hauteur), = poses_en_couleur(octets, 0)
    assert (largeur / MM, hauteur / MM) == pytest.approx((20, 20), abs=0.2)


def test_aucun_masque_aucune_ressource_active_et_police_unique_avec_logo_et_cachet():
    octets = construire_images(imprimer=True, numero=NUMERO_TEST)
    assert b"/SMask" not in octets and octets.count(b"\x89PNG") == 0
    for motif in (rb"/URI", rb"/JavaScript", rb"/JS(?![A-Za-z])", rb"/OpenAction", rb"/AA(?![A-Za-z0-9+])", rb"/Launch",
                  rb"/EmbeddedFile", rb"/Annots", rb"/XFA"):
        assert re.search(motif, octets) is None, motif
    assert octets.count(b"/FontFile2") == 1 and re.search(rb"/BaseFont /[A-Z]{6}\+DejaVuSans", octets)


def test_metadonnees_et_determinisme_avec_logo_et_cachet():
    premier, second = construire_images(imprimer=True, numero=NUMERO_TEST), construire_images(imprimer=True, numero=NUMERO_TEST)
    assert premier == second
    assert dict(lecteur(premier).metadata)["/Author"] == "" and dict(lecteur(premier).metadata)["/Producer"] == ""


def test_images_et_numero_absents_des_repr():
    e = entete_images(imprimer=True, numero=NUMERO_TEST)
    assert "PNG" not in repr(e) and "x89" not in repr(e) and "logo_png" not in repr(e) and "cachet_png" not in repr(e)


def test_controle_du_format_garde_meme_si_le_filtre_d_ouverture_est_contourne(monkeypatch, caplog):
    """Seconde protection (format lu) : sans `formats=`, un JPEG RGB de taille valide s'ouvre ; il doit être refusé."""
    vrai_open = Image.open

    def ouvre_sans_filtre(fichier, mode="r", formats=None):
        return vrai_open(fichier, mode)

    monkeypatch.setattr(pdf.ImagePIL, "open", ouvre_sans_filtre)
    octets = construire_images(logo=_jpeg(), cachet=None, feuilles=[feuille([])])
    assert nombre_images(octets) == 0
    assert [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING] == ["Image d'en-tête illisible à l'export"]


# --- 10. Numéro en texte libre (R5f) : sixième texte variable, imprimé tel que saisi --------------------


@pytest.mark.parametrize("numero", ["NDA 75/2027-a", "1234567890a", "11755432175", "  x  y "])
def test_numero_libre_imprime_a_l_identique_sans_mise_en_forme(numero):
    assert plat(f"{pdf.LIBELLE_NUMERO}{numero}") in plat(texte(construire_images(logo=None, cachet=None, numero=numero)))


def test_numero_balisage_imprime_litteralement_et_aucun_fichier_ouvert(monkeypatch):
    pdf.construire(entete(), [feuille([])], MAINTENANT)  # enregistre la police avant l'espion
    ouverts: list[str] = []
    vrai_open = builtins.open

    def open_espion(fichier, *args, **kwargs):
        ouverts.append(str(fichier))
        return vrai_open(fichier, *args, **kwargs)

    def refuse(*args, **kwargs):
        raise AssertionError("accès réseau pendant la construction")

    monkeypatch.setattr(builtins, "open", open_espion)
    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(urllib.request, "urlopen", refuse)
    piege = "<img src=/etc/hosts>"
    assert len(piege) == 20
    octets = construire_images(numero=piege, feuilles=[feuille([])])
    assert piege in texte(octets)
    assert not any("hosts" in chemin for chemin in ouverts)
    assert nombre_images(octets) == 1  # le logo seul


@pytest.mark.parametrize("numero", ["N" * 20, "<b>" * 5 + "<i>xx", "&amp;" * 4])
def test_numero_de_vingt_caracteres_sans_espace_avec_logo_aucune_layout_error(numero):
    assert len(numero) == 20
    octets = construire_images(numero=numero, feuilles=[feuille([])])
    assert numero in texte(octets).replace("\n", "").replace(" ", "")
