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
