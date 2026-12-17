"""Purge automatique en navigateur réel, sur le vrai serveur uvicorn (étape 6, tâche T10, `docs/conception.md` 14).

Parcours : (1) formation échue avec candidats, signatures de taille réelle et jeton QR : après le démarrage, ses
pages et son QR répondent 404 et ses octets sont absents des fichiers `*.sqlite3` et `*-wal` lus sur le disque
(la voisine conservée, au jour près, est intacte) ; (2) formation créée par l'interface avec une date de fin proche
du seuil : bandeau de rappel avec l'échéance de G2, et ligne de la page de la formation ; (3) kiosque ouvert sur
une demi-journée devenue échue, serveur redémarré (même clé de session) : retour à `/connexion`, reconnexion
possible ; (4) journaux du serveur : une ligne de purge, rien d'interdit (`hygiene_e2e`) ; (5) alerte d'échec de
la purge et bandeau dans le même écran : rendu visuel, disparition de l'alerte à la purge suivante.

Les données échues sont écrites dans la base temporaire par le crochet `preparer` de `_serveur`, après la création
du schéma par `create_app` et avant le démarrage du serveur : la purge de démarrage les trouve. Données fictives,
octets écrits à la main (aucune bibliothèque d'image), secrets aléatoires. Les captures du rendu sont écrites dans
le dossier donné par la variable d'environnement `CAPTURES_E2E` (aucune par défaut).
"""

from __future__ import annotations

import os
import re
import secrets
import sqlite3
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

pytest.importorskip("playwright.sync_api", reason="Playwright n'est pas installé (extra « navigateur »)")

from playwright.sync_api import expect  # noqa: E402

from tests.conftest import (  # noqa: E402
    FORMATION_PURGEE_TEST,
    FORMATION_RAPPEL_TEST,
    MARQUEUR_PURGE_OCTETS,
    NOM_AUTRE_FORMATION_TEST,
    NOM_PURGE_TEST,
    PRENOM_AUTRE_FORMATION_TEST,
    PRENOM_PURGE_TEST,
    enregistrements_du_test,
)
from tests.e2e.conftest import (  # noqa: E402
    DETAIL_ECHEC_PURGE_E2E,
    DONNEES_PURGE_E2E,
    FORMATION_CONSERVEE_E2E,
    SUITE_SIGNATURE_CONSERVEE_E2E,
    SUITE_SIGNATURE_PURGEE_E2E,
    _serveur,
    connecter_en_mode_normal,
)
from tests.e2e.test_emargement_navigateur import heure_de_seance  # noqa: E402
from tests.e2e.test_gestion_formations_navigateur import (  # noqa: E402
    ajouter_candidat,
    ajouter_demi_journee,
    creer_formation,
)

pytestmark = pytest.mark.navigateur

PARIS = ZoneInfo("Europe/Paris")
ENTETE_PNG = b"\x89PNG\r\n\x1a\n"
TAILLE_SIGNATURE = 20_000  # forme réelle d'une signature de canvas : plusieurs pages de 4096 octets
LIGNE_PURGE = "Purge automatique : {n} formation(s) supprimée(s)."
TEXTE_ALERTE = (
    "La suppression automatique des données anciennes n'a pas pu se faire ; elle sera retentée dans l'heure. "
    "Si ce message reste affiché plus d'un jour, prévenez la personne qui gère l'hébergement."
)


# --- dates (calcul indépendant du code de l'application) ---------------------------------------


def aujourd_hui_paris() -> date:
    return datetime.now(timezone.utc).astimezone(PARIS).date()


def moins_cinq_ans(jour: date) -> date:
    try:
        return jour.replace(year=jour.year - 5)
    except ValueError:  # 29 février
        return jour.replace(year=jour.year - 5, day=28)


def echeance_par_essais(date_fin: date) -> date:
    """Premier jour J où `date_fin < J - 5 ans` : définition de G2, cherchée jour par jour."""
    jour = date_fin
    while not date_fin < moins_cinq_ans(jour):
        jour += timedelta(days=1)
    return jour


def jjmmaaaa(jour: date) -> str:
    return jour.strftime("%d/%m/%Y")


# --- base temporaire : données écrites avant le démarrage du serveur -----------------------------


def signature(suite: str) -> bytes:
    """Signature de 20 000 octets écrite à la main : en-tête PNG puis une suite reconnaissable répétée."""
    corps = suite.encode()
    return (ENTETE_PNG + corps * (TAILLE_SIGNATURE // len(corps) + 1))[:TAILLE_SIGNATURE]


@dataclass
class Formation:
    id: int
    demi_journee_id: int
    jeton: str
    emargement_ids: list[int] = field(default_factory=list)


def inserer_formation(base: sqlite3.Connection, nom, debut, fin, candidats, suite=None) -> Formation:
    """Formation, une demi-journée avec jeton QR, des candidats, et un émargement signé par candidat."""
    formation_id = base.execute(
        "INSERT INTO formations (nom, date_debut, date_fin) VALUES (?, ?, ?)", (nom, debut.isoformat(), fin.isoformat())
    ).lastrowid
    demi_journee_id = base.execute(
        "INSERT INTO demi_journees (formation_id, date, creneau, heure_debut) VALUES (?, ?, 'matin', '09:00')",
        (formation_id, fin.isoformat()),
    ).lastrowid
    jeton = secrets.token_urlsafe(32)
    base.execute(
        "INSERT INTO jetons_qr (demi_journee_id, jeton, cree_le) VALUES (?, ?, 1)", (demi_journee_id, jeton)
    )
    resultat = Formation(formation_id, demi_journee_id, jeton)
    for nom_candidat, prenom in candidats:
        candidat_id = base.execute(
            "INSERT INTO candidats (formation_id, nom, prenom) VALUES (?, ?, ?)", (formation_id, nom_candidat, prenom)
        ).lastrowid
        if suite is not None:
            resultat.emargement_ids.append(
                base.execute(
                    "INSERT INTO emargements (formation_id, demi_journee_id, candidat_id, signature_png, signe_le, mode)"
                    " VALUES (?, ?, ?, ?, 1000, 'qr')",
                    (formation_id, demi_journee_id, candidat_id, signature(suite)),
                ).lastrowid
            )
    return resultat


def octets_du_disque(base: Path) -> tuple[bytes, bytes]:
    """Fichier principal et journal WAL, lus tels quels sur le disque (le WAL peut ne pas exister)."""
    wal = Path(f"{base}-wal")
    return base.read_bytes(), (wal.read_bytes() if wal.exists() else b"")


def occurrences(base: Path, motif: str) -> int:
    return sum(contenu.count(motif.encode()) for contenu in octets_du_disque(base))


@dataclass
class Donnees:
    purgee: Formation
    conservee: Formation
    avant: dict[str, int]  # occurrences relevées sur le disque avant le démarrage du serveur


@pytest.fixture(params=[False, True], ids=["connexion_fermee", "connexion_voisine_ouverte"])
def site_purge(tmp_path, hygiene_e2e, request):
    """Site dont la base contient, avant le démarrage : une formation échue (fin = seuil - 1 jour) et sa voisine
    conservée (fin = seuil, dernier jour de conservation), toutes deux avec signatures de 20 000 octets.

    Variante « connexion voisine ouverte » : la connexion qui a écrit ces données reste ouverte (au repos) pendant
    tout le test, comme un outil tiers qui garde la base ouverte. Aucune fermeture de connexion ne vide alors le
    journal WAL : seuls les octets effacés par le point de contrôle de la purge disparaissent du disque, et les
    données écrites (donc l'ancien contenu) sont encore dans le journal au démarrage."""
    voisine = request.param
    ouvertes: list[sqlite3.Connection] = []
    seuil = moins_cinq_ans(aujourd_hui_paris())
    base_temporaire = tmp_path / "e2e.sqlite3"
    donnees: dict[str, Donnees] = {}

    def preparer(_application):  # le schéma existe déjà (`create_app` l'a créé), le serveur n'a pas démarré
        base = sqlite3.connect(base_temporaire, isolation_level=None)
        base.execute("PRAGMA foreign_keys = ON")
        try:
            purgee = inserer_formation(
                base, FORMATION_PURGEE_TEST, seuil - timedelta(days=3), seuil - timedelta(days=1),
                [(MARQUEUR_PURGE_OCTETS, PRENOM_PURGE_TEST), (NOM_PURGE_TEST, PRENOM_PURGE_TEST),
                 ("PURGE-NOM-TEST-DEUX", "Prenom-Purge-Test")],
                SUITE_SIGNATURE_PURGEE_E2E,
            )
            conservee = inserer_formation(
                base, FORMATION_CONSERVEE_E2E, seuil - timedelta(days=2), seuil,
                [(NOM_AUTRE_FORMATION_TEST, PRENOM_AUTRE_FORMATION_TEST)],
                SUITE_SIGNATURE_CONSERVEE_E2E,
            )
        finally:
            if voisine:
                ouvertes.append(base)
            else:
                base.close()
        donnees["d"] = Donnees(
            purgee, conservee,
            {
                "marqueur": occurrences(base_temporaire, MARQUEUR_PURGE_OCTETS),
                "suite_purgee": occurrences(base_temporaire, SUITE_SIGNATURE_PURGEE_E2E),
                "suite_conservee": occurrences(base_temporaire, SUITE_SIGNATURE_CONSERVEE_E2E),
            },
        )

    try:
        with _serveur(tmp_path, 0, hygiene_e2e, preparer) as s:
            yield s, donnees["d"]
    finally:
        for connexion in ouvertes:
            connexion.close()


def statut(page, chemin: str, origine: str) -> int:
    reponse = page.goto(f"{origine}{chemin}")
    return reponse.status


# --- 1. formation échue : routes, QR, octets ------------------------------------------------------


def test_formation_echue_disparait_avec_ses_octets_et_la_voisine_est_intacte(page, site_purge, hygiene_e2e):
    site, d = site_purge
    # Le scénario porte bien ce qu'il doit détruire : la suite de la signature occupe plusieurs pages.
    assert d.avant["marqueur"] >= 1
    assert d.avant["suite_purgee"] >= 4 and d.avant["suite_conservee"] >= 4

    # Octets lus sur le disque juste après le démarrage (la purge de démarrage a eu lieu avant la première requête).
    assert occurrences(site.base, MARQUEUR_PURGE_OCTETS) == 0
    assert occurrences(site.base, SUITE_SIGNATURE_PURGEE_E2E) == 0
    assert occurrences(site.base, "PURGE-NOM-TEST-DEUX") == 0
    assert occurrences(site.base, FORMATION_PURGEE_TEST) == 0
    assert occurrences(site.base, SUITE_SIGNATURE_CONSERVEE_E2E) >= 4  # la voisine est toujours là, entière
    assert occurrences(site.base, NOM_AUTRE_FORMATION_TEST) >= 1

    hygiene_e2e.append(connecter_en_mode_normal(page, site))
    o = site.origine
    # Page 10 et pages qui en dépendent : 404 pour la formation purgée, 200 pour la conservée.
    assert statut(page, f"/formateur/formations/{d.purgee.id}", o) == 404
    assert statut(page, f"/formateur/demi-journees/{d.purgee.demi_journee_id}", o) == 404
    assert statut(page, f"/formateur/demi-journees/{d.purgee.demi_journee_id}/qr", o) == 404
    assert statut(page, f"/formateur/demi-journees/{d.purgee.demi_journee_id}/feuille.pdf", o) == 404
    assert statut(page, f"/formateur/formations/{d.purgee.id}/feuilles.pdf", o) == 404
    assert statut(page, f"/formateur/emargements/{d.purgee.emargement_ids[0]}/signature.png", o) == 404
    assert statut(page, f"/formateur/formations/{d.conservee.id}", o) == 200
    expect(page.get_by_role("heading", name=FORMATION_CONSERVEE_E2E, level=1)).to_be_visible()
    assert statut(page, f"/formateur/emargements/{d.conservee.emargement_ids[0]}/signature.png", o) == 200

    # QR scanné (page publique) : jeton purgé = 404, jeton conservé = une page « fermé » (le QR est expiré), pas 404.
    assert statut(page, f"/e/{d.purgee.jeton}", o) == 404
    assert "Page introuvable" in page.locator("body").inner_text()
    assert statut(page, f"/e/{d.conservee.jeton}", o) != 404

    # Tableau de bord : seule la formation conservée est listée.
    page.goto(f"{o}/formateur")
    expect(page.get_by_role("link", name=FORMATION_CONSERVEE_E2E, exact=True)).to_be_visible()
    assert FORMATION_PURGEE_TEST not in page.content()

    # Après tout ce trafic, les octets sont toujours absents des deux fichiers.
    for motif in (MARQUEUR_PURGE_OCTETS, SUITE_SIGNATURE_PURGEE_E2E, "PURGE-NOM-TEST-DEUX", NOM_PURGE_TEST):
        assert occurrences(site.base, motif) == 0, motif
    assert occurrences(site.base, SUITE_SIGNATURE_CONSERVEE_E2E) >= 4


def test_journaux_une_ligne_de_purge_sans_donnee(page, site_purge, caplog):
    """(4) Une seule ligne `emargement.purge`, le nombre exact, rien d'autre ; `hygiene_e2e` contrôle le reste."""
    site, _ = site_purge
    lignes = [r for r in enregistrements_du_test(caplog) if r.name == "emargement.purge"]
    assert [(r.levelname, r.getMessage()) for r in lignes] == [("INFO", LIGNE_PURGE.format(n=1))]


def test_le_site_de_purge_ajoute_les_donnees_de_purge_aux_interdits(site_purge, hygiene_e2e):
    """Branchement `_serveur` -> `hygiene_e2e` pour les données de T10 (sinon une fuite passerait inaperçue)."""
    assert set(DONNEES_PURGE_E2E) <= set(hygiene_e2e)
    assert {FORMATION_PURGEE_TEST, NOM_PURGE_TEST, PRENOM_PURGE_TEST, MARQUEUR_PURGE_OCTETS} <= set(hygiene_e2e)


# --- 2. bandeau de rappel, créé par l'interface ----------------------------------------------------


def test_bandeau_de_rappel_pour_une_formation_creee_par_l_interface(page, site, hygiene_e2e):
    hygiene_e2e.append(connecter_en_mode_normal(page, site))
    aujourd_hui = aujourd_hui_paris()
    seuil = moins_cinq_ans(aujourd_hui)
    # fin = seuil + 10 jours : permis par D4 ; échéance dans une dizaine de jours. J-30 et J-31 : selon G2.
    cas = {
        f"{FORMATION_RAPPEL_TEST}-UI-A": seuil + timedelta(days=10),
        f"{FORMATION_RAPPEL_TEST}-UI-B": seuil + timedelta(days=29),
        f"{FORMATION_RAPPEL_TEST}-UI-C": seuil + timedelta(days=30),
    }
    for nom, fin in cas.items():
        creer_formation(page, site, nom, (fin - timedelta(days=2)).isoformat(), fin.isoformat())
    page.goto(f"{site.origine}/formateur")

    attendus = {
        nom: echeance_par_essais(fin) for nom, fin in cas.items() if (echeance_par_essais(fin) - aujourd_hui).days <= 30
    }
    assert f"{FORMATION_RAPPEL_TEST}-UI-A" in attendus  # le cas du parcours est bien dans le bandeau
    bandeau = page.locator(".message-avertissement")
    expect(bandeau).to_have_count(1)
    expect(bandeau).to_be_visible()
    paragraphes = [re.sub(r"\s+", " ", t).strip() for t in bandeau.locator("p").all_inner_texts()]
    voulus = [
        f"La formation {nom} sera supprimée automatiquement le {jjmmaaaa(echeance)}. "
        "Exportez ses feuilles d'émargement si nécessaire."
        for nom, echeance in sorted(attendus.items(), key=lambda x: (x[1], x[0]))
    ]
    assert paragraphes == voulus
    # Les trois formations sont bien créées et listées (la troisième peut ne pas être rappelée).
    for nom in cas:
        expect(page.get_by_role("link", name=nom, exact=True)).to_be_visible()
    assert page.locator(".message-erreur").count() == 0  # aucune alerte d'échec : la purge n'a pas échoué

    # Page de la formation A : même date de suppression (Q36), au même format.
    page.get_by_role("link", name=f"{FORMATION_RAPPEL_TEST}-UI-A", exact=True).click()
    page.wait_for_url(re.compile(r"/formateur/formations/\d+$"))
    echeance_a = echeance_par_essais(cas[f"{FORMATION_RAPPEL_TEST}-UI-A"])
    expect(page.get_by_text(f"Suppression automatique prévue le {jjmmaaaa(echeance_a)}.", exact=True)).to_be_visible()


def test_formation_deja_echue_refusee_par_l_interface(page, site, hygiene_e2e):
    """D4 en navigateur : fin = seuil - 1 jour refusée avec un message qui dit pourquoi ; rien n'est créé."""
    hygiene_e2e.append(connecter_en_mode_normal(page, site))
    fin = moins_cinq_ans(aujourd_hui_paris()) - timedelta(days=1)
    page.goto(f"{site.origine}/formateur/formations/nouvelle")
    page.get_by_label("Nom de la formation").fill(f"{FORMATION_RAPPEL_TEST}-Refusee")
    page.get_by_label("Date de début").fill((fin - timedelta(days=1)).isoformat())
    page.get_by_label("Date de fin").fill(fin.isoformat())
    page.get_by_role("button", name="Enregistrer").click()
    expect(page.get_by_text("Cette formation serait supprimée immédiatement (conservation de 5 ans dépassée).")).to_be_visible()
    page.goto(f"{site.origine}/formateur")
    expect(page.get_by_text("Aucune formation pour le moment.")).to_be_visible()


# --- 3. kiosque ouvert sur une demi-journée devenue échue, serveur redémarré ----------------------


def test_kiosque_d_une_demi_journee_purgee_retour_a_la_connexion_puis_reconnexion(chromium, tmp_path, hygiene_e2e):
    contexte = chromium.new_context(locale="fr-FR", viewport={"width": 1280, "height": 720})
    page = contexte.new_page()
    posts = []
    page.on("request", lambda r: posts.append((r.url, r.all_headers().get("origin"))) if r.method == "POST" else None)
    base_du_site = tmp_path / "e2e.sqlite3"
    try:
        with _serveur(tmp_path, 0, hygiene_e2e) as s1:
            cles = (s1.secrets_factices[0], s1.mot_de_passe_initial)
            mot_de_passe = connecter_en_mode_normal(page, s1)
            hygiene_e2e.append(mot_de_passe)
            debut, fin, creneau, heure = heure_de_seance()
            creer_formation(page, s1, f"{FORMATION_PURGEE_TEST}-Kiosque", debut, fin)
            ajouter_demi_journee(page, debut, creneau, heure)
            ajouter_candidat(page, "DUPONT", "Marie")
            page.get_by_role("link", name="Détail").click()
            page.wait_for_url(re.compile(r"/formateur/demi-journees/\d+$"))
            page.get_by_role("button", name="Signature assistée").click()
            page.wait_for_url(f"{s1.origine}/formateur/kiosque")
            expect(page.get_by_role("link", name="DUPONT M.")).to_be_visible()

        base = sqlite3.connect(base_du_site, isolation_level=None)
        try:
            assert base.execute("SELECT count(*) FROM sessions WHERE kiosque_demi_journee_id IS NOT NULL").fetchone()[0] == 1
        finally:
            base.close()

        # Témoin : même base, même clé, formation non échue -> la session kiosque survit à un redémarrage.
        with _serveur(tmp_path, 0, hygiene_e2e, cles=cles) as s2:
            page.goto(f"{s2.origine}/formateur/kiosque")
            assert page.url == f"{s2.origine}/formateur/kiosque"
            expect(page.get_by_role("link", name="DUPONT M.")).to_be_visible()
            assert page.locator("input[type=password]").count() == 0

        # La formation devient échue pendant que le serveur est arrêté (dates seulement, rien d'autre).
        base = sqlite3.connect(base_du_site, isolation_level=None)
        try:
            base.execute("UPDATE formations SET date_debut = '2019-01-01', date_fin = '2020-01-01'")
            assert base.execute("SELECT count(*) FROM sessions WHERE kiosque_demi_journee_id IS NOT NULL").fetchone()[0] == 1
        finally:
            base.close()

        with _serveur(tmp_path, 0, hygiene_e2e, cles=cles) as s3:
            page.goto(f"{s3.origine}/formateur/kiosque")
            assert page.url == f"{s3.origine}/connexion"
            expect(page.get_by_role("button", name="Se connecter")).to_be_visible()
            assert "DUPONT" not in page.content()
            page.goto(f"{s3.origine}/formateur")
            assert page.url == f"{s3.origine}/connexion"
            # Reconnexion du formateur avec son mot de passe.
            page.get_by_label("Identifiant").fill(s3.identifiant)
            page.get_by_label("Mot de passe").fill(mot_de_passe)
            page.get_by_role("button", name="Se connecter").click()
            page.wait_for_url(f"{s3.origine}/formateur")
            expect(page.get_by_text("Aucune formation pour le moment.")).to_be_visible()
            assert page.locator(".message-erreur").count() == 0

        base = sqlite3.connect(base_du_site, isolation_level=None)
        try:
            assert base.execute("SELECT count(*) FROM formations").fetchone()[0] == 0
            assert base.execute("SELECT count(*) FROM sessions WHERE kiosque_demi_journee_id IS NOT NULL").fetchone()[0] == 0
        finally:
            base.close()
        # Chaque POST du navigateur portait l'origine exacte du serveur auquel il s'adressait.
        assert posts
        for url, origine in posts:
            assert origine == re.match(r"http://localhost:\d+", url).group(0), url
    finally:
        contexte.close()


# --- 5. alerte d'échec de la purge et bandeau : rendu, puis disparition à la purge suivante ----------


def contraste(couleur_texte: str, couleur_fond: str) -> float:
    def luminance(rvb: str) -> float:
        composantes = [int(x) / 255 for x in re.findall(r"\d+", rvb)[:3]]
        lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in composantes]
        return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]

    a, b = sorted((luminance(couleur_texte), luminance(couleur_fond)), reverse=True)
    return (a + 0.05) / (b + 0.05)


def mesures(page, selecteur: str) -> dict:
    return page.locator(selecteur).first.evaluate(
        """e => {
            const s = getComputedStyle(e), r = e.getBoundingClientRect();
            const ps = [...e.querySelectorAll('p')].map(p => {
                const b = p.getBoundingClientRect(), c = getComputedStyle(p);
                return {haut: b.top, bas: b.bottom, taille: parseFloat(c.fontSize), couleur: c.color};
            });
            return {fond: s.backgroundColor, couleur: s.color, largeur: r.width, haut: r.top, bas: r.bottom,
                    gauche: r.left, droite: r.right, sw: e.scrollWidth, cw: e.clientWidth, ps: ps,
                    vw: document.documentElement.clientWidth, dw: document.documentElement.scrollWidth};
        }"""
    )


@pytest.fixture
def site_en_echec(tmp_path, hygiene_e2e):
    """Base avec une formation échue que la purge ne peut pas supprimer (un déclencheur refuse le `DELETE`), et deux
    formations à rappeler : le tableau de bord porte l'alerte d'échec ET un bandeau à trois paragraphes."""
    seuil = moins_cinq_ans(aujourd_hui_paris())
    base_temporaire = tmp_path / "e2e.sqlite3"

    def preparer(_application):
        base = sqlite3.connect(base_temporaire, isolation_level=None)
        base.execute("PRAGMA foreign_keys = ON")
        try:
            for suffixe, fin in (("Echue", seuil - timedelta(days=1)), ("A", seuil + timedelta(days=3)),
                                 ("B", seuil + timedelta(days=12))):
                inserer_formation(base, f"{FORMATION_RAPPEL_TEST}-{suffixe}", fin - timedelta(days=2), fin,
                                  [(NOM_AUTRE_FORMATION_TEST, PRENOM_AUTRE_FORMATION_TEST)])
            base.execute(
                f"CREATE TRIGGER bloque_purge_e2e BEFORE DELETE ON formations BEGIN "
                f"SELECT RAISE(ABORT, '{DETAIL_ECHEC_PURGE_E2E}'); END"
            )
        finally:
            base.close()

    with _serveur(tmp_path, 0, hygiene_e2e, preparer) as s:
        yield s


def enregistrer(page, nom: str) -> None:
    dossier = os.environ.get("CAPTURES_E2E")
    if dossier:
        Path(dossier).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(Path(dossier) / f"{nom}.png"), full_page=True)


@pytest.mark.parametrize("largeur,hauteur", [(1280, 720), (360, 640)], ids=["bureau", "mobile360"])
def test_alerte_d_echec_et_bandeau_rendu_et_disparition(chromium, site_en_echec, hygiene_e2e, caplog, largeur, hauteur):
    site = site_en_echec
    contexte = chromium.new_context(locale="fr-FR", viewport={"width": largeur, "height": hauteur})
    page = contexte.new_page()
    try:
        mot_de_passe = connecter_en_mode_normal(page, site)
        hygiene_e2e.append(mot_de_passe)
        page.goto(f"{site.origine}/formateur")

        # L'alerte : texte exact, rôle `alert`, avant le bandeau, rien d'autre (aucune cause).
        alerte = page.get_by_role("alert")
        expect(alerte).to_have_count(1)
        assert re.sub(r"\s+", " ", alerte.inner_text()).strip() == TEXTE_ALERTE
        assert DETAIL_ECHEC_PURGE_E2E not in page.content() and "IntegrityError" not in page.content()
        bandeau = page.locator(".message-avertissement")
        expect(bandeau).to_have_count(1)
        textes = [re.sub(r"\s+", " ", t).strip() for t in bandeau.locator("p").all_inner_texts()]
        assert len(textes) == 3
        assert textes[0].startswith(f"La formation {FORMATION_RAPPEL_TEST}-Echue doit être supprimée automatiquement aujourd'hui.")
        assert all(t.endswith("Exportez ses feuilles d'émargement si nécessaire.") for t in textes)
        a, b = (mesures(page, ".message-erreur"), mesures(page, ".message-avertissement"))
        enregistrer(page, f"alerte_et_bandeau_{largeur}")

        # Ordre à l'écran : l'alerte au-dessus du bandeau, deux cadres distincts qui ne se chevauchent pas.
        assert a["bas"] <= b["haut"]
        for m in (a, b):
            assert m["sw"] <= m["cw"] and m["dw"] <= m["vw"]  # rien de coupé, aucun défilement horizontal
            assert m["gauche"] >= 0 and m["droite"] <= m["vw"]
            assert all(p["taille"] >= 14 for p in m["ps"])
            assert contraste(m["couleur"], m["fond"]) >= 4.5
        # Les paragraphes du bandeau sont dans le cadre, dans l'ordre, sans se chevaucher.
        ps = b["ps"]
        assert all(b["haut"] <= p["haut"] and p["bas"] <= b["bas"] for p in ps)
        assert all(ps[i]["bas"] <= ps[i + 1]["haut"] + 0.5 for i in range(len(ps) - 1))
        # Journal : l'échec par nom de classe, aucune cause ni donnée ; pas de ligne de succès.
        lignes = [r for r in enregistrements_du_test(caplog) if r.name == "emargement.purge"]
        assert [(r.levelname, r.getMessage()) for r in lignes] == [
            ("ERROR", "Purge automatique en échec (IntegrityError) : nouvelle tentative dans l'heure.")
        ]
        assert all(r.exc_info is None and not r.exc_text for r in lignes)
    finally:
        contexte.close()


def test_l_alerte_disparait_a_la_purge_suivante(chromium, tmp_path, hygiene_e2e):
    seuil = moins_cinq_ans(aujourd_hui_paris())
    base_du_site = tmp_path / "e2e.sqlite3"

    def preparer(_application):
        base = sqlite3.connect(base_du_site, isolation_level=None)
        base.execute("PRAGMA foreign_keys = ON")
        try:
            inserer_formation(base, f"{FORMATION_RAPPEL_TEST}-Echue", seuil - timedelta(days=3), seuil - timedelta(days=1),
                              [(NOM_AUTRE_FORMATION_TEST, PRENOM_AUTRE_FORMATION_TEST)])
            base.execute(
                f"CREATE TRIGGER bloque_purge_e2e BEFORE DELETE ON formations BEGIN "
                f"SELECT RAISE(ABORT, '{DETAIL_ECHEC_PURGE_E2E}'); END"
            )
        finally:
            base.close()

    contexte = chromium.new_context(locale="fr-FR")
    page = contexte.new_page()
    try:
        with _serveur(tmp_path, 0, hygiene_e2e, preparer) as s1:
            cles = (s1.secrets_factices[0], s1.mot_de_passe_initial)
            hygiene_e2e.append(connecter_en_mode_normal(page, s1))
            expect(page.get_by_role("alert")).to_have_count(1)
        # La cause disparaît : la purge du démarrage suivant réussit, l'alerte n'est plus affichée.
        base = sqlite3.connect(base_du_site, isolation_level=None)
        try:
            base.execute("DROP TRIGGER bloque_purge_e2e")
        finally:
            base.close()
        with _serveur(tmp_path, 0, hygiene_e2e, cles=cles) as s2:
            page.goto(f"{s2.origine}/formateur")
            assert page.url == f"{s2.origine}/formateur"
            expect(page.get_by_role("alert")).to_have_count(0)
            expect(page.locator(".message-avertissement")).to_have_count(0)
            expect(page.get_by_text("Aucune formation pour le moment.")).to_be_visible()
    finally:
        contexte.close()
