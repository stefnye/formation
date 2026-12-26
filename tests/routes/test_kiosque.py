"""Mode kiosque (signature assistée), routes 27 à 33 (conception 3, 4.3, 5.2, E13 à E17 ; menaces M1, M4, M8, M10, M21, M22).

`hygiene_sortie` est active (conftest du dossier). Horloge figée : la demi-journée du matin commence le
11/01/2027 à 09:00 Paris (= 08:00 UTC) ; la plage assistée est [08:00 UTC le 11, 23:00 UTC le 12[ (la formation
finit le 12/01/2027 : lendemain 00:00 Paris).
"""

import html
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.modeles import candidats, evaluations, formations, parametres
from app.securite import attente, limitation, mots_de_passe, sessions
from tests.conftest import (
    AUTRE_PRENOM_CANDIDAT_TEST,
    CHAMP_SIGNATURE_TEST,
    CONTACT_DONNEES_TEST,
    IDENTIFIANT_TEST,
    MDP_FAUX_KIOSQUE_TEST,
    MDP_INITIAL_TEST,
    NOM_AUTRE_FORMATION_TEST,
    NOM_FORMATEUR_ENTETE_TEST,
    ORGANISME_ENTETE_TEST,
    PRENOM_AUTRE_FORMATION_TEST,
    PRENOM_CANDIDAT_TEST,
    URL_HTTPS_TEST,
    URL_PUBLIQUE_TEST,
    champ_signature,
)

DEBUT = datetime(2027, 1, 11, 8, 0, tzinfo=timezone.utc)  # 09:00 Paris
FIN_PLAGE = datetime(2027, 1, 12, 23, 0, tzinfo=timezone.utc)  # 13/01/2027 00:00 Paris
SECONDE = timedelta(seconds=1)
MINUTE = timedelta(minutes=1)
INSTANT = DEBUT + 5 * MINUTE
LIBELLE_PREMIER = "TESTNOM-CANDIDAT P."
LIBELLE_SECOND = "AUTRENOM-CANDIDAT A."
MESSAGE_DEJA = "Un émargement est déjà enregistré pour ce nom."
MESSAGE_TERMINEE = "La signature assistée est terminée pour cette formation."
MESSAGE_VIDE = "La signature est vide."
MESSAGE_ENTREE_REFUSEE = "pas possible maintenant"
SORTIE = "/formateur/kiosque/sortie"


def texte(reponse) -> str:
    """Texte de la page sans l'échappement HTML des apostrophes (`&#39;`)."""
    return html.unescape(reponse.text)


def emargements_en_base(connexion):
    return [
        tuple(ligne)
        for ligne in connexion.execute(
            "SELECT id, formation_id, demi_journee_id, candidat_id, signe_le, mode, signature_png "
            "FROM emargements ORDER BY id"
        ).fetchall()
    ]


def sessions_en_base(connexion):
    return connexion.execute(
        "SELECT jeton_hash, csrf, cree_le, derniere_activite, expire_le, kiosque_demi_journee_id FROM sessions ORDER BY cree_le"
    ).fetchall()


def lignes_tentatives(connexion, prefixe: str) -> int:
    return connexion.execute("SELECT COUNT(*) FROM tentatives_connexion WHERE cle LIKE ?", (prefixe + "%",)).fetchone()[0]


def oublier_le_cookie_d_appareil(kiosque):
    """L'appareil n'est plus reconnu : les seuils « compte » et « IP » s'appliquent (la connexion du formateur,
    à l'entrée, lui avait posé le cookie)."""
    kiosque.client.cookies.delete(limitation.NOM_COOKIE_APPAREIL)


def compteurs(connexion) -> tuple[int, int, int]:
    return tuple(lignes_tentatives(connexion, prefixe) for prefixe in ("compte:", "appareil:", "ip:"))


@pytest.fixture
def autre_formation(connexion):
    """Une seconde formation, avec un candidat qui ne doit jamais apparaître ni être atteint depuis le kiosque."""
    formation = formations.creer(connexion, "Autre formation de test", date(2027, 1, 11), date(2027, 1, 12))
    candidat = candidats.creer(connexion, formation.id, NOM_AUTRE_FORMATION_TEST, PRENOM_AUTRE_FORMATION_TEST)
    return SimpleNamespace(formation=formation, candidat=candidat)


@pytest.fixture
def k(application, connexion, configuration, donnees, horloge_figee, client_dans_l_etat, outils):
    """Fabrique `demarrer(instant)` : formateur connecté à `instant`, puis entrée en kiosque (matin du 11/01/2027)."""

    def demarrer(instant: datetime = INSTANT, seance=donnees.matin):
        horloge_figee(instant)
        client, csrf = client_dans_l_etat(application, "normal")
        ancien_cookie = client.cookies.get(sessions.NOM_COOKIE)
        reponse = client.post(
            f"/formateur/demi-journees/{seance.id}/kiosque", data={"csrf": csrf}, follow_redirects=False
        )
        assert reponse.status_code == 303 and reponse.headers["location"] == "/formateur/kiosque"
        return SimpleNamespace(
            client=client,
            reponse_entree=reponse,
            ancien_cookie=ancien_cookie,
            ancien_csrf=csrf,
            cookie=client.cookies.get(sessions.NOM_COOKIE),
            csrf=outils.jeton_de_page(client, SORTIE),
        )

    def signer(kiosque, cid, signature=CHAMP_SIGNATURE_TEST, csrf=None, **parasites):
        return kiosque.client.post(
            f"/formateur/kiosque/candidats/{cid}",
            data={"csrf": kiosque.csrf if csrf is None else csrf, "signature": signature, **parasites},
            follow_redirects=False,
        )

    def sortir(kiosque, mot_de_passe, client=None, csrf=None):
        return (client or kiosque.client).post(
            SORTIE,
            data={"csrf": kiosque.csrf if csrf is None else csrf, "mot_de_passe": mot_de_passe},
            follow_redirects=False,
        )

    return SimpleNamespace(demarrer=demarrer, signer=signer, sortir=sortir, horloge=horloge_figee, d=donnees)


# --- 2. Entrée en mode assisté (E13) -----------------------------------------------------------------


def test_entree_cree_une_nouvelle_session_kiosque_et_supprime_l_ancienne(k, connexion, configuration):
    kiosque = k.demarrer(DEBUT)
    assert kiosque.cookie and kiosque.cookie != kiosque.ancien_cookie
    lignes = sessions_en_base(connexion)
    assert len(lignes) == 1  # l'ancienne session est supprimée (mutation « sans suppression de l'ancienne »)
    assert lignes[0]["kiosque_demi_journee_id"] == k.d.matin.id
    assert lignes[0]["jeton_hash"] == sessions.hacher_jeton(kiosque.cookie)
    assert lignes[0]["expire_le"] == int(DEBUT.timestamp()) + configuration.duree_max_heures * 3600


def test_l_expiration_d_origine_est_conservee_meme_si_l_entree_a_lieu_plus_tard(
    application, k, connexion, configuration, client_dans_l_etat, outils
):
    """Mutation « `expire_le` recalculé » : connexion à T, entrée à T + 5 min, `expire_le` reste T + 8 h."""
    k.horloge(DEBUT)
    client, csrf = client_dans_l_etat(application, "normal")
    attendu = int(DEBUT.timestamp()) + configuration.duree_max_heures * 3600
    assert sessions_en_base(connexion)[0]["expire_le"] == attendu
    k.horloge(DEBUT + 5 * MINUTE)
    reponse = client.post(
        f"/formateur/demi-journees/{k.d.matin.id}/kiosque", data={"csrf": csrf}, follow_redirects=False
    )
    assert reponse.status_code == 303
    (ligne,) = sessions_en_base(connexion)
    assert ligne["expire_le"] == attendu  # pas DEBUT + 5 min + 8 h
    assert ligne["cree_le"] == int((DEBUT + 5 * MINUTE).timestamp())
    assert ligne["derniere_activite"] == ligne["cree_le"]


def test_entree_rotation_cookie_et_csrf_ancien_cookie_et_ancien_csrf_refuses(k, connexion, outils):
    kiosque = k.demarrer()
    assert kiosque.cookie and kiosque.cookie != kiosque.ancien_cookie
    assert kiosque.csrf != kiosque.ancien_csrf
    # l'ancien cookie ne donne plus aucun accès (ni normal ni kiosque)
    ancien = TestClient(kiosque.client.app, base_url=URL_HTTPS_TEST)
    ancien.cookies.set(sessions.NOM_COOKIE, kiosque.ancien_cookie)
    for chemin in ("/formateur", "/formateur/kiosque"):
        reponse = ancien.get(chemin, follow_redirects=False)
        assert (reponse.status_code, reponse.headers["location"]) == (303, "/connexion"), chemin
    # l'ancien jeton CSRF (de la page normale restée ouverte dans un autre onglet) est refusé par le nouveau cookie
    avant = emargements_en_base(connexion)
    assert k.signer(kiosque, k.d.premier.id, csrf=kiosque.ancien_csrf).status_code == 403
    assert emargements_en_base(connexion) == avant
    assert k.signer(kiosque, k.d.premier.id).status_code == 303


def test_cookie_de_la_session_kiosque(k):
    """Attributs du cookie posé à l'entrée : HttpOnly, Secure, SameSite=Strict, Path=/, sans Domain, préfixe __Host-."""
    ligne = k.demarrer().reponse_entree.headers["set-cookie"]
    attributs = [a.strip().lower() for a in ligne.split(";")]
    assert ligne.startswith("__Host-session=")
    assert {"httponly", "secure", "samesite=strict", "path=/"} <= set(attributs)
    assert not any(a.startswith("domain") for a in attributs)
    assert any(a.startswith("max-age=") for a in attributs)


def test_entree_refusee_hors_plage(k, application, client_dans_l_etat, connexion):
    for instant in (DEBUT - SECONDE, FIN_PLAGE, FIN_PLAGE + timedelta(days=1)):
        k.horloge(instant)
        client, csrf = client_dans_l_etat(application, "normal")
        cookie = client.cookies.get(sessions.NOM_COOKIE)
        reponse = client.post(
            f"/formateur/demi-journees/{k.d.matin.id}/kiosque", data={"csrf": csrf}, follow_redirects=False
        )
        assert reponse.status_code == 409, instant
        assert MESSAGE_ENTREE_REFUSEE in texte(reponse) and "<canvas" not in reponse.text
        assert all(ligne["kiosque_demi_journee_id"] is None for ligne in sessions_en_base(connexion))
        assert client.cookies.get(sessions.NOM_COOKIE) == cookie  # aucun nouveau cookie
        assert client.get("/formateur", follow_redirects=False).status_code == 200  # toujours en mode normal


def test_entree_acceptee_aux_bornes_de_la_plage(k):
    for instant in (DEBUT, DEBUT + timedelta(days=1), FIN_PLAGE - SECONDE):
        kiosque = k.demarrer(instant)
        assert kiosque.client.get("/formateur/kiosque").status_code == 200, instant


def test_entree_sans_csrf_ou_avec_un_csrf_invalide_refusee(k, application, client_dans_l_etat, connexion):
    k.horloge(INSTANT)
    client, csrf = client_dans_l_etat(application, "normal")
    autre, csrf_autre = client_dans_l_etat(application, "normal")
    assert csrf_autre != csrf
    cookie = client.cookies.get(sessions.NOM_COOKIE)
    chemin = f"/formateur/demi-journees/{k.d.matin.id}/kiosque"
    for donnees, entetes in (
        ({}, {}),
        ({"csrf": "0" * 43}, {}),
        ({"csrf": csrf_autre}, {}),
        ({"csrf": csrf}, {"Origin": "https://evil.example"}),
        ({"csrf": csrf}, {"Origin": "null"}),
    ):
        reponse = client.post(chemin, data=donnees, headers=entetes, follow_redirects=False)
        assert reponse.status_code == 403, (donnees, entetes)
        assert client.cookies.get(sessions.NOM_COOKIE) == cookie
        assert all(ligne["kiosque_demi_journee_id"] is None for ligne in sessions_en_base(connexion))
    assert client.get("/formateur", follow_redirects=False).status_code == 200  # session normale inchangée


def test_entree_demi_journee_inexistante_ou_invalide(k, application, client_dans_l_etat, connexion):
    k.horloge(INSTANT)
    client, csrf = client_dans_l_etat(application, "normal")
    for identifiant, attendu in (("999999", 404), ("abc", 422), ("0", 422), ("9223372036854775808", 422)):
        reponse = client.post(
            f"/formateur/demi-journees/{identifiant}/kiosque", data={"csrf": csrf}, follow_redirects=False
        )
        assert reponse.status_code == attendu, identifiant
    assert all(ligne["kiosque_demi_journee_id"] is None for ligne in sessions_en_base(connexion))


def test_page_de_la_demi_journee_propose_la_signature_assistee_selon_la_plage(
    k, application, client_dans_l_etat, connexion
):
    chemin = f"/formateur/demi-journees/{k.d.matin.id}"
    k.horloge(INSTANT)
    client, _ = client_dans_l_etat(application, "normal")
    page = client.get(chemin)
    assert "Signature assistée possible jusqu'au 12/01/2027 à 23:59." in texte(page)
    assert f'action="{chemin}/kiosque"' in page.text and "Remettez l'appareil au candidat" in texte(page)
    k.horloge(DEBUT - SECONDE)
    avant = client.get(chemin)
    assert f"{chemin}/kiosque" not in avant.text and "n'a pas encore commencé" in texte(avant)
    k.horloge(FIN_PLAGE)
    client, _ = client_dans_l_etat(application, "normal")  # la session précédente a expiré par inactivité
    apres = client.get(chemin)
    assert f"{chemin}/kiosque" not in apres.text and "la formation est terminée" in texte(apres)


# --- 3. Pages et signature en kiosque (M21, M22) ------------------------------------------------------


def test_liste_du_kiosque(k, autre_formation):
    kiosque = k.demarrer()
    reponse = kiosque.client.get("/formateur/kiosque")
    assert reponse.status_code == 200
    assert LIBELLE_PREMIER in reponse.text and LIBELLE_SECOND in reponse.text
    for interdit in (PRENOM_CANDIDAT_TEST, AUTRE_PRENOM_CANDIDAT_TEST, NOM_AUTRE_FORMATION_TEST.upper(), "Etranger"):
        assert interdit.casefold() not in reponse.text.casefold(), interdit
    assert "Sortie formateur" in reponse.text and "conservés 5 ans" in reponse.text
    assert reponse.headers["cache-control"] == "no-store" and reponse.headers["referrer-policy"] == "same-origin"
    assert "set-cookie" not in reponse.headers


def test_lien_de_sortie_de_la_liste_porte_la_classe_lien_sortie(k):
    """C7 point 8 : contrat H4 (`.lien-sortie`)."""
    page = k.demarrer().client.get("/formateur/kiosque").text
    assert '<a class="lien-sortie" href="/formateur/kiosque/sortie">' in page


def test_page_de_sortie_champ_new_password_et_jamais_current_password(k):
    """C7 point 1 : le navigateur ne propose pas le mot de passe enregistré (`off` serait ignoré)."""
    page = k.demarrer().client.get(SORTIE).text
    champ = re.search(r'<input[^>]*type="password"[^>]*>', page).group(0)
    assert 'autocomplete="new-password"' in champ
    assert "current-password" not in page


def test_echappement_des_noms_dans_la_liste_et_la_page_de_signature_du_kiosque(k, connexion):
    """C7 point 6 (M5) : nom et prénom hostiles affichés comme du texte, jamais comme des balises."""
    hostile = candidats.creer(connexion, k.d.formation.id, "<script>alert(1)</script>", "<b>x")
    kiosque = k.demarrer()
    pages = [
        kiosque.client.get("/formateur/kiosque"),
        kiosque.client.get(f"/formateur/kiosque/candidats/{hostile.id}"),
    ]
    for page in pages:
        assert page.status_code == 200
        minuscules = page.text.casefold()
        assert "<script>alert" not in minuscules and "<b>" not in minuscules
        assert "&lt;script&gt;alert(1)&lt;/script&gt;" in minuscules
        assert len(re.findall(r"<script\b", minuscules)) <= 1  # seul le script de signature.js, jamais le nom


def test_la_liste_n_indique_pas_qui_a_signe(k, connexion):
    kiosque = k.demarrer()
    avant = kiosque.client.get("/formateur/kiosque").text
    assert k.signer(kiosque, k.d.premier.id).status_code == 303
    assert kiosque.client.get("/formateur/kiosque").text == avant


def test_candidat_d_une_autre_formation_404_et_rien_d_ecrit(k, autre_formation, connexion):
    kiosque = k.demarrer()
    cid = autre_formation.candidat.id
    reponse = kiosque.client.get(f"/formateur/kiosque/candidats/{cid}")
    assert reponse.status_code == 404 and "<canvas" not in reponse.text
    assert k.signer(kiosque, cid).status_code == 404
    assert emargements_en_base(connexion) == []
    inconnu = kiosque.client.get("/formateur/kiosque/candidats/999999")
    assert inconnu.status_code == 404 and inconnu.text == reponse.text  # aucun oracle entre « inconnu » et « autre formation »


def test_identifiants_invalides_en_kiosque(k):
    kiosque = k.demarrer()
    for identifiant in ("abc", "0", "-1", "9223372036854775808"):
        assert kiosque.client.get(f"/formateur/kiosque/candidats/{identifiant}").status_code == 422, identifiant


def test_signature_enregistree_en_mode_assiste_a_l_instant_fige(k, connexion):
    kiosque = k.demarrer()
    page = kiosque.client.get(f"/formateur/kiosque/candidats/{k.d.premier.id}")
    assert page.status_code == 200 and "<canvas" in page.text and "Vous signez pour : <span" in page.text
    assert LIBELLE_PREMIER in page.text and "/static/js/signature.js" in page.text
    k.horloge(INSTANT + 2 * MINUTE)
    reponse = k.signer(kiosque, k.d.premier.id)
    assert reponse.status_code == 303 and reponse.headers["location"] == "/formateur/kiosque/confirmation"
    (ligne,) = emargements_en_base(connexion)
    _, formation_id, demi_journee_id, candidat_id, signe_le, mode, png = ligne
    assert (formation_id, demi_journee_id, candidat_id) == (k.d.formation.id, k.d.matin.id, k.d.premier.id)
    assert mode == "assiste" and signe_le == int((INSTANT + 2 * MINUTE).timestamp())
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    confirmation = kiosque.client.get("/formateur/kiosque/confirmation")
    assert confirmation.status_code == 200 and "Émargement enregistré. Rendez l'appareil au formateur." in texte(confirmation)
    assert 'href="/formateur/kiosque"' in confirmation.text and "Retour à la liste" in confirmation.text


def test_champs_parasites_ignores_la_demi_journee_de_la_session_fait_foi(k, autre_formation, connexion):
    """Mutation « demi-journée prise dans le formulaire » : le POST désigne l'après-midi (plage aussi ouverte)."""
    kiosque = k.demarrer()
    reponse = k.signer(
        kiosque,
        k.d.premier.id,
        mode="qr",
        signe_le="1",
        demi_journee_id=str(k.d.apres_midi.id),
        formation_id=str(autre_formation.formation.id),
        candidat_id=str(k.d.second.id),
    )
    assert reponse.status_code == 303
    (ligne,) = emargements_en_base(connexion)
    assert (ligne[1], ligne[2], ligne[3], ligne[5]) == (k.d.formation.id, k.d.matin.id, k.d.premier.id, "assiste")
    assert ligne[4] == int(INSTANT.timestamp()) != 1


def test_double_signature_qr_puis_assiste(k, connexion):
    kiosque = k.demarrer()
    k.d.emarger(k.d.premier.id, k.d.matin.id, mode="qr", signe_le=1_800_000_000)
    avant = emargements_en_base(connexion)
    page = kiosque.client.get(f"/formateur/kiosque/candidats/{k.d.premier.id}")
    assert page.status_code == 409 and MESSAGE_DEJA in page.text and "<canvas" not in page.text
    reponse = k.signer(kiosque, k.d.premier.id)
    assert reponse.status_code == 409 and MESSAGE_DEJA in reponse.text
    assert emargements_en_base(connexion) == avant


def test_double_signature_assiste_puis_assiste(k, connexion):
    kiosque = k.demarrer()
    assert k.signer(kiosque, k.d.premier.id).status_code == 303
    apres_la_premiere = emargements_en_base(connexion)
    assert len(apres_la_premiere) == 1
    k.horloge(INSTANT + MINUTE)
    reponse = k.signer(kiosque, k.d.premier.id, signature=champ_signature(open_png_autre()))
    assert reponse.status_code == 409 and MESSAGE_DEJA in reponse.text
    assert kiosque.client.get(f"/formateur/kiosque/candidats/{k.d.premier.id}").status_code == 409
    assert emargements_en_base(connexion) == apres_la_premiere  # ni nouvelle ligne, ni signature remplacée


def open_png_autre() -> bytes:
    """Un second tracé valide, différent du premier."""
    from io import BytesIO

    from PIL import Image, ImageDraw

    image = Image.new("RGBA", (600, 200), (0, 0, 0, 0))
    ImageDraw.Draw(image).line([(20, 20), (580, 180)], fill=(0, 0, 0, 255), width=6)
    sortie = BytesIO()
    image.save(sortie, format="PNG")
    return sortie.getvalue()


def test_deux_signatures_simultanees_un_303_et_un_409(k, connexion):
    kiosque = k.demarrer()
    barriere = threading.Barrier(2)

    def envoyer(_):
        client = TestClient(kiosque.client.app, base_url=URL_HTTPS_TEST)
        client.cookies.set(sessions.NOM_COOKIE, kiosque.cookie)
        barriere.wait()
        return client.post(
            f"/formateur/kiosque/candidats/{k.d.premier.id}",
            data={"csrf": kiosque.csrf, "signature": CHAMP_SIGNATURE_TEST},
            follow_redirects=False,
        ).status_code

    with ThreadPoolExecutor(2) as pool:
        statuts = sorted(pool.map(envoyer, range(2)))
    assert statuts == [303, 409]
    assert len(emargements_en_base(connexion)) == 1


def test_signature_invalide_refusee_avec_message_et_meme_csrf(k, connexion):
    kiosque = k.demarrer()
    absente = k.signer(kiosque, k.d.premier.id, signature="")
    assert absente.status_code == 400 and "pas pu être lue" in texte(absente) and "<canvas" in absente.text
    assert f'value="{kiosque.csrf}"' in absente.text  # même jeton de session
    page_vide = k.signer(kiosque, k.d.premier.id, signature=champ_signature_vide())
    assert page_vide.status_code == 400 and MESSAGE_VIDE in page_vide.text
    jpeg = k.signer(kiosque, k.d.premier.id, signature="data:image/jpeg;base64,/9j/4AAQ")
    assert jpeg.status_code == 400 and "n'a pas pu être lue" in texte(jpeg)
    assert emargements_en_base(connexion) == []
    assert k.signer(kiosque, k.d.premier.id).status_code == 303  # le candidat peut ensuite signer


def champ_signature_vide() -> str:
    from tests.conftest import _png_canvas

    return champ_signature(_png_canvas(trait=False))


def test_plage_fermee_pendant_le_kiosque(k, connexion):
    """Mutation « contrôle de plage retiré du POST » : le POST après la fermeture ne doit rien écrire."""
    kiosque = k.demarrer(FIN_PLAGE - 5 * MINUTE)
    k.horloge(FIN_PLAGE - SECONDE)
    assert k.signer(kiosque, k.d.premier.id).status_code == 303  # dernière seconde : acceptée
    assert len(emargements_en_base(connexion)) == 1
    k.horloge(FIN_PLAGE)
    avant = emargements_en_base(connexion)
    liste = kiosque.client.get("/formateur/kiosque")
    assert liste.status_code == 200 and MESSAGE_TERMINEE in liste.text and "Sortie formateur" in liste.text
    assert "<li>" not in liste.text and "TESTNOM" not in liste.text and "AUTRENOM" not in liste.text
    page = kiosque.client.get(f"/formateur/kiosque/candidats/{k.d.second.id}")
    assert page.status_code == 403 and "<canvas" not in page.text
    reponse = k.signer(kiosque, k.d.second.id)
    assert reponse.status_code == 403 and MESSAGE_TERMINEE in reponse.text
    assert emargements_en_base(connexion) == avant
    # la session reste en kiosque : jamais de retour à l'interface formateur
    assert kiosque.client.get("/formateur/kiosque").status_code == 200
    reponse = kiosque.client.get("/formateur", follow_redirects=False)
    assert (reponse.status_code, reponse.headers["location"]) == (303, "/formateur/kiosque")
    assert any(ligne["kiosque_demi_journee_id"] == k.d.matin.id for ligne in sessions_en_base(connexion))


def test_signature_avant_le_debut_refusee(k, connexion):
    """Horloge reculée après l'entrée : le POST relit la plage dans la transaction du service."""
    kiosque = k.demarrer()
    k.horloge(DEBUT - SECONDE)
    reponse = k.signer(kiosque, k.d.premier.id)
    assert reponse.status_code == 403 and "pas possible pour le moment" in reponse.text
    assert emargements_en_base(connexion) == []


def test_inactivite_du_kiosque_de_10_minutes(k, connexion):
    """Mutation « inactivité normale (30 min) » : à 11 minutes la session doit être supprimée."""
    kiosque = k.demarrer()
    k.horloge(INSTANT + 10 * MINUTE)
    assert kiosque.client.get("/formateur/kiosque").status_code == 200  # 10 min exactement : encore valide
    k.horloge(INSTANT + 10 * MINUTE + 10 * MINUTE + SECONDE)  # 10 min 1 s après la dernière activité
    reponse = kiosque.client.get("/formateur/kiosque", follow_redirects=False)
    assert (reponse.status_code, reponse.headers["location"]) == (303, "/connexion")
    assert sessions_en_base(connexion) == []  # supprimée, jamais « rétrogradée » en session normale
    for chemin in ("/formateur", "/formateur/kiosque"):
        reponse = kiosque.client.get(chemin, follow_redirects=False)
        assert (reponse.status_code, reponse.headers["location"]) == (303, "/connexion"), chemin


def test_inactivite_au_dela_de_10_minutes_des_la_premiere_requete(k, connexion):
    kiosque = k.demarrer()
    k.horloge(INSTANT + 11 * MINUTE)  # 30 min d'inactivité normale non atteintes : seule la règle kiosque refuse
    reponse = kiosque.client.get("/formateur/kiosque", follow_redirects=False)
    assert (reponse.status_code, reponse.headers["location"]) == (303, "/connexion")
    assert sessions_en_base(connexion) == []


def test_demi_journee_supprimee_supprime_la_session_kiosque(k, connexion):
    kiosque = k.demarrer()
    connexion.execute("DELETE FROM demi_journees WHERE id = ?", (k.d.matin.id,))
    reponse = kiosque.client.get("/formateur/kiosque", follow_redirects=False)
    assert (reponse.status_code, reponse.headers["location"]) == (303, "/connexion")
    assert sessions_en_base(connexion) == []


def test_session_normale_ne_peut_pas_signer_en_kiosque(k, application, client_dans_l_etat, connexion):
    """Mutation « `kiosque_requis` remplacé par `session_quelconque` sur la route 30 » (et sur 33)."""
    k.horloge(INSTANT)
    client, csrf = client_dans_l_etat(application, "normal")
    reponse = client.post(
        f"/formateur/kiosque/candidats/{k.d.premier.id}",
        data={"csrf": csrf, "signature": CHAMP_SIGNATURE_TEST},
        follow_redirects=False,
    )
    assert reponse.status_code == 403
    assert emargements_en_base(connexion) == []
    reponse = client.post(SORTIE, data={"csrf": csrf, "mot_de_passe": MDP_INITIAL_TEST}, follow_redirects=False)
    assert reponse.status_code == 403 and lignes_tentatives(connexion, "") == 0
    for chemin in ("/formateur/kiosque", f"/formateur/kiosque/candidats/{k.d.premier.id}", SORTIE):
        reponse = client.get(chemin, follow_redirects=False)
        assert (reponse.status_code, reponse.headers["location"]) == (303, "/formateur"), chemin


def test_session_kiosque_n_atteint_aucune_page_formateur(k, connexion):
    kiosque = k.demarrer()
    chemins = (
        "/formateur",
        "/formateur/mot-de-passe",
        "/formateur/formations/nouvelle",
        f"/formateur/formations/{k.d.formation.id}",
        f"/formateur/demi-journees/{k.d.matin.id}",
        f"/formateur/demi-journees/{k.d.matin.id}/qr",
        f"/formateur/demi-journees/{k.d.matin.id}/qr.svg",
        f"/formateur/candidats/{k.d.premier.id}/modifier",
    )
    for chemin in chemins:
        reponse = kiosque.client.get(chemin, follow_redirects=False)
        assert (reponse.status_code, reponse.headers["location"]) == (303, "/formateur/kiosque"), chemin
        assert "TESTNOM" not in reponse.text
    for chemin in (f"/formateur/demi-journees/{k.d.matin.id}/kiosque", f"/formateur/demi-journees/{k.d.matin.id}/qr/regenerer"):
        reponse = kiosque.client.post(chemin, data={"csrf": kiosque.csrf}, follow_redirects=False)
        assert reponse.status_code == 403, chemin


def test_deconnexion_depuis_le_kiosque_supprime_la_session(k, connexion):
    kiosque = k.demarrer()
    reponse = kiosque.client.post("/deconnexion", data={"csrf": kiosque.csrf}, follow_redirects=False)
    assert (reponse.status_code, reponse.headers["location"]) == (303, "/connexion")
    assert sessions_en_base(connexion) == []


def test_get_connexion_en_kiosque_redirige_sans_cookie(k, connexion):
    """C7 point 2 : le formulaire que le navigateur remplirait n'est jamais servi en kiosque."""
    kiosque = k.demarrer()
    avant = sessions_en_base(connexion)
    reponse = kiosque.client.get("/connexion", follow_redirects=False)
    assert reponse.status_code == 303
    assert reponse.headers.get("location") == "/formateur/kiosque"
    assert "set-cookie" not in reponse.headers and "csrf" not in reponse.text
    assert sessions_en_base(connexion) == avant and kiosque.client.cookies.get(sessions.NOM_COOKIE) == kiosque.cookie


def _formulaire_connexion_prealable(application, kiosque, outils):
    """Jeton et cookie CSRF de connexion obtenus AVANT l'entrée en kiosque (formulaire ouvert dans un autre onglet)."""
    from app.securite import csrf as csrf_connexion

    vierge = TestClient(application, base_url=URL_HTTPS_TEST)
    jeton = outils.jeton_de_page(vierge, "/connexion")
    kiosque.client.cookies.set(csrf_connexion.NOM_COOKIE_CONNEXION, vierge.cookies.get(csrf_connexion.NOM_COOKIE_CONNEXION))
    return jeton


def test_post_connexion_en_kiosque_403_sans_verification_ni_tentative(k, application, connexion, monkeypatch, outils):
    """C7 point 3 : identifiants exacts et CSRF valide, mais la session kiosque est valide : refus, rien d'écrit."""
    kiosque = k.demarrer()
    jeton = _formulaire_connexion_prealable(application, kiosque, outils)
    appels = []
    monkeypatch.setattr(mots_de_passe, "verifier", lambda *args: appels.append(args) or True)
    monkeypatch.setattr(mots_de_passe, "verifier_factice", lambda *args: appels.append(args))
    avant = sessions_en_base(connexion)
    reponse = kiosque.client.post(
        "/connexion",
        data={"identifiant": IDENTIFIANT_TEST, "mot_de_passe": MDP_INITIAL_TEST, "csrf": jeton},
        follow_redirects=False,
    )
    assert reponse.status_code == 403
    assert appels == []  # aucun calcul argon2 (mot de passe jamais vérifié)
    assert lignes_tentatives(connexion, "") == 0
    assert sessions_en_base(connexion) == avant
    assert avant[0]["kiosque_demi_journee_id"] == k.d.matin.id
    assert not [c for c in reponse.headers.get_list("set-cookie") if c.startswith(sessions.NOM_COOKIE + "=")]
    assert kiosque.client.cookies.get(sessions.NOM_COOKIE) == kiosque.cookie
    assert kiosque.client.get("/formateur/kiosque").status_code == 200  # toujours verrouillé


def test_post_connexion_en_kiosque_refuse_avant_la_limitation(k, application, connexion, outils):
    """Après 5 échecs de sortie : 403 (et non 429) et aucun échec de plus ; le contrôle précède la réservation."""
    kiosque = k.demarrer()
    for _ in range(5):
        assert k.sortir(kiosque, MDP_FAUX_KIOSQUE_TEST).status_code == 401
    jeton = _formulaire_connexion_prealable(application, kiosque, outils)
    reponse = kiosque.client.post(
        "/connexion",
        data={"identifiant": IDENTIFIANT_TEST, "mot_de_passe": MDP_FAUX_KIOSQUE_TEST, "csrf": jeton},
        follow_redirects=False,
    )
    assert reponse.status_code == 403
    assert compteurs(connexion) == (0, 5, 5)


def test_post_connexion_en_kiosque_sans_csrf_valide_reste_403(k, connexion):
    kiosque = k.demarrer()
    reponse = kiosque.client.post(
        "/connexion",
        data={"identifiant": IDENTIFIANT_TEST, "mot_de_passe": MDP_INITIAL_TEST, "csrf": "x"},
        follow_redirects=False,
    )
    assert reponse.status_code == 403 and lignes_tentatives(connexion, "") == 0


def test_apres_la_deconnexion_du_kiosque_la_connexion_normale_est_possible(k, outils):
    kiosque = k.demarrer()
    assert kiosque.client.post("/deconnexion", data={"csrf": kiosque.csrf}, follow_redirects=False).status_code == 303
    reponse = outils.se_connecter(kiosque.client)
    assert (reponse.status_code, reponse.headers["location"]) == (303, "/formateur")


# --- 4. Sortie du kiosque (E16, M1, M21) ----------------------------------------------------------------


@pytest.mark.parametrize("reconnu", [True, False], ids=["appareil-reconnu", "sans-cookie-d-appareil"])
def test_mauvais_mot_de_passe_reste_en_kiosque_et_compte_un_echec(k, connexion, reconnu):
    kiosque = k.demarrer()
    if not reconnu:
        oublier_le_cookie_d_appareil(kiosque)
    reponse = k.sortir(kiosque, MDP_FAUX_KIOSQUE_TEST)
    assert reponse.status_code == 401 and "Mot de passe incorrect." in reponse.text
    assert MDP_FAUX_KIOSQUE_TEST not in reponse.text
    assert compteurs(connexion) == ((0, 1, 1) if reconnu else (1, 0, 1))
    assert kiosque.client.cookies.get(sessions.NOM_COOKIE) == kiosque.cookie
    assert kiosque.client.get("/formateur/kiosque").status_code == 200
    (ligne,) = sessions_en_base(connexion)
    assert ligne["kiosque_demi_journee_id"] == k.d.matin.id


@pytest.mark.parametrize("reconnu", [True, False], ids=["appareil-reconnu", "sans-cookie-d-appareil"])
def test_cinq_echecs_puis_429_meme_avec_le_bon_mot_de_passe(k, connexion, reconnu):
    kiosque = k.demarrer()
    if not reconnu:
        oublier_le_cookie_d_appareil(kiosque)
    attendus = (0, 5, 5) if reconnu else (5, 0, 5)
    for _ in range(5):
        assert k.sortir(kiosque, MDP_FAUX_KIOSQUE_TEST).status_code == 401
    assert compteurs(connexion) == attendus
    reponse = k.sortir(kiosque, MDP_INITIAL_TEST)  # le bon mot de passe est refusé pendant le blocage
    assert reponse.status_code == 429 and "Trop de tentatives" in reponse.text
    assert 'href="/formateur"' not in reponse.text
    assert compteurs(connexion) == attendus  # une requête bloquée n'est pas enregistrée
    assert kiosque.client.get("/formateur/kiosque").status_code == 200  # toujours verrouillé
    reponse = kiosque.client.get("/formateur", follow_redirects=False)
    assert (reponse.status_code, reponse.headers["location"]) == (303, "/formateur/kiosque")


def test_quatre_echecs_puis_bon_mot_de_passe_accepte(k, connexion):
    kiosque = k.demarrer()
    for _ in range(4):
        assert k.sortir(kiosque, MDP_FAUX_KIOSQUE_TEST).status_code == 401
    assert k.sortir(kiosque, MDP_INITIAL_TEST).status_code == 303


def test_bon_mot_de_passe_nouvelle_session_normale(k, connexion, configuration, outils):
    kiosque = k.demarrer()
    assert k.sortir(kiosque, MDP_FAUX_KIOSQUE_TEST).status_code == 401
    assert k.sortir(kiosque, MDP_FAUX_KIOSQUE_TEST).status_code == 401
    k.horloge(INSTANT + 3 * MINUTE)
    reponse = k.sortir(kiosque, MDP_INITIAL_TEST)
    assert reponse.status_code == 303 and reponse.headers["location"] == f"/formateur/demi-journees/{k.d.matin.id}"
    nouveau = kiosque.client.cookies.get(sessions.NOM_COOKIE)
    assert nouveau and nouveau != kiosque.cookie and nouveau != kiosque.ancien_cookie
    attributs = [a.strip().lower() for a in reponse.headers["set-cookie"].split(";")]
    assert reponse.headers["set-cookie"].startswith(sessions.NOM_COOKIE + "=")
    assert {"httponly", "secure", "samesite=strict", "path=/"} <= set(attributs)
    (ligne,) = sessions_en_base(connexion)  # une seule session : l'ancienne est supprimée
    assert ligne["jeton_hash"] == sessions.hacher_jeton(nouveau) and ligne["kiosque_demi_journee_id"] is None
    assert ligne["expire_le"] == int((INSTANT + 3 * MINUTE).timestamp()) + configuration.duree_max_heures * 3600  # durée pleine
    assert ligne["csrf"] != kiosque.csrf
    # l'ancien cookie kiosque est refusé
    ancien = TestClient(kiosque.client.app, base_url=URL_HTTPS_TEST)
    ancien.cookies.set(sessions.NOM_COOKIE, kiosque.cookie)
    assert ancien.get("/formateur/kiosque", follow_redirects=False).headers["location"] == "/connexion"
    # la nouvelle session est normale
    page = kiosque.client.get(f"/formateur/demi-journees/{k.d.matin.id}")
    assert page.status_code == 200 and k.d.premier.nom in page.text
    # le compteur de l'appareil reconnu est remis à zéro, la ligne « ip » de la tentative réussie est supprimée ;
    # les deux échecs restent comptés pour l'IP
    assert compteurs(connexion) == (0, 0, 2)


def test_limitation_reservee_avant_le_calcul_argon2(k, connexion, monkeypatch):
    """Mutation « sortie sans `reserver_tentative` » ou « réservation après argon2 »."""
    kiosque = k.demarrer()
    vues = []
    vraie = mots_de_passe.verifier

    def espion(empreinte, mot_de_passe):
        vues.append(compteurs(connexion))
        return vraie(empreinte, mot_de_passe)

    monkeypatch.setattr(mots_de_passe, "verifier", espion)
    assert k.sortir(kiosque, MDP_FAUX_KIOSQUE_TEST).status_code == 401
    assert vues == [(0, 1, 1)]  # l'échec était déjà enregistré quand argon2 a été appelé


def test_mot_de_passe_hors_bornes_sans_calcul_et_compte_comme_un_echec(k, connexion, monkeypatch):
    kiosque = k.demarrer()
    appels = []
    monkeypatch.setattr(mots_de_passe, "verifier", lambda *args: appels.append(args) or True)
    for valeur in ("", "x" * 257):
        assert k.sortir(kiosque, valeur).status_code == 401
    assert appels == [] and compteurs(connexion) == (0, 2, 2)


def test_course_c1_mot_de_passe_change_pendant_la_verification(k, connexion, monkeypatch):
    """Le hash change pendant le calcul argon2 : échec générique, aucune session créée, kiosque conservé."""
    kiosque = k.demarrer()
    vraie = mots_de_passe.verifier
    nouveau = mots_de_passe.hacher("mot-de-passe-de-la-course-c1-test")

    def espion(empreinte, mot_de_passe):
        resultat = vraie(empreinte, mot_de_passe)
        connexion.execute("UPDATE formateur SET mot_de_passe_hash = ? WHERE id = 1", (nouveau,))
        return resultat

    monkeypatch.setattr(mots_de_passe, "verifier", espion)
    reponse = k.sortir(kiosque, MDP_INITIAL_TEST)  # correct au moment de la vérification
    assert reponse.status_code == 401 and "Mot de passe incorrect." in reponse.text
    (ligne,) = sessions_en_base(connexion)
    assert ligne["kiosque_demi_journee_id"] == k.d.matin.id  # toujours verrouillé, aucune session normale
    assert kiosque.client.cookies.get(sessions.NOM_COOKIE) == kiosque.cookie
    assert compteurs(connexion) == (0, 1, 1)  # la tentative reste comptée comme un échec


def test_deux_sorties_simultanees_une_seule_session_normale(k, connexion, monkeypatch):
    """Mutation « `DELETE` de sortie non conditionnel » : la sortie A, vérifiée avant la sortie B, ne crée rien."""
    kiosque = k.demarrer()
    vraie = mots_de_passe.verifier
    concurrent = TestClient(kiosque.client.app, base_url=URL_HTTPS_TEST)
    concurrent.cookies.set(sessions.NOM_COOKIE, kiosque.cookie)
    etat = SimpleNamespace(appels=0, reponse_b=None)

    def espion(empreinte, mot_de_passe):
        resultat = vraie(empreinte, mot_de_passe)
        etat.appels += 1
        if etat.appels == 1:  # pendant la vérification de A, B sort complètement
            etat.reponse_b = k.sortir(kiosque, MDP_INITIAL_TEST, client=concurrent)
        return resultat

    monkeypatch.setattr(mots_de_passe, "verifier", espion)
    reponse_a = k.sortir(kiosque, MDP_INITIAL_TEST)
    assert etat.reponse_b.status_code == 303
    assert reponse_a.status_code == 403  # session kiosque déjà supprimée : rien n'est créé
    lignes = sessions_en_base(connexion)
    assert len(lignes) == 1 and lignes[0]["kiosque_demi_journee_id"] is None  # une seule session normale
    assert "set-cookie" not in reponse_a.headers


# --- 5. M10 : aucune signature, aucun prénom complet, aucun lien hors kiosque -----------------------------


def controler_page_kiosque(reponse):
    texte = reponse.text.casefold()
    for interdit in (PRENOM_CANDIDAT_TEST, AUTRE_PRENOM_CANDIDAT_TEST, PRENOM_AUTRE_FORMATION_TEST, "etranger"):
        assert interdit.casefold() not in texte, interdit
    assert "data:image" not in texte and "signature.png" not in texte and "\x89png" not in texte
    for lien in re.findall(r'(?:href|action)="([^"]*)"', reponse.text):
        assert lien.startswith("/formateur/kiosque") or lien == "/static/css/style.css", lien
    assert "/deconnexion" not in reponse.text and "Déconnexion" not in reponse.text
    assert reponse.headers["cache-control"] == "no-store" and reponse.headers["referrer-policy"] == "same-origin"


def test_aucune_page_du_kiosque_n_expose_de_signature_de_prenom_ou_de_lien_hors_kiosque(k, autre_formation, connexion):
    kiosque = k.demarrer()
    reponses = [
        kiosque.client.get("/formateur/kiosque"),
        kiosque.client.get(f"/formateur/kiosque/candidats/{k.d.premier.id}"),
        kiosque.client.get(f"/formateur/kiosque/candidats/{autre_formation.candidat.id}"),  # 404
        kiosque.client.get(SORTIE),
        k.signer(kiosque, k.d.premier.id, signature=""),  # 400
        k.sortir(kiosque, MDP_FAUX_KIOSQUE_TEST),  # 401
    ]
    assert k.signer(kiosque, k.d.premier.id).status_code == 303
    reponses += [
        kiosque.client.get("/formateur/kiosque/confirmation"),
        kiosque.client.get(f"/formateur/kiosque/candidats/{k.d.premier.id}"),  # 409
        k.signer(kiosque, k.d.premier.id),  # 409
    ]
    for _ in range(4):
        k.sortir(kiosque, MDP_FAUX_KIOSQUE_TEST)
    reponses.append(k.sortir(kiosque, MDP_FAUX_KIOSQUE_TEST))  # 429
    tardif = k.demarrer(FIN_PLAGE - 5 * MINUTE)  # plage fermée pendant le kiosque
    k.horloge(FIN_PLAGE)
    reponses += [
        tardif.client.get("/formateur/kiosque"),
        tardif.client.get(f"/formateur/kiosque/candidats/{k.d.second.id}"),  # 403
    ]
    statuts = [r.status_code for r in reponses]
    assert set(statuts) >= {200, 400, 401, 403, 404, 409, 429}
    for reponse in reponses:
        controler_page_kiosque(reponse)
    # la page de signature ne contient aucun trait déjà tracé : le canvas est vide à chaque chargement
    assert 'id="champ-signature" value=""' in reponses[1].text


def test_pages_d_erreur_du_kiosque_renvoient_a_la_liste_du_kiosque(k):
    """C7 point 4 (E14) : « Retour à la liste », jamais le tableau de bord."""
    kiosque = k.demarrer()
    reponses = [
        (403, kiosque.client.post(f"/formateur/kiosque/candidats/{k.d.premier.id}", data={"signature": CHAMP_SIGNATURE_TEST})),
        (422, kiosque.client.get("/formateur/kiosque/candidats/abc")),
        (404, kiosque.client.get("/formateur/kiosque/inconnu")),
    ]
    for statut, reponse in reponses:
        assert reponse.status_code == statut
        controler_page_kiosque(reponse)
        assert '<a href="/formateur/kiosque">Retour à la liste</a>' in reponse.text
        assert "tableau de bord" not in reponse.text and 'href="/formateur"' not in reponse.text


def test_page_d_erreur_hors_kiosque_garde_le_lien_du_tableau_de_bord(k, application, client_dans_l_etat):
    normal, _ = client_dans_l_etat(application, "normal")
    reponse = normal.get("/formateur/inconnu")
    assert reponse.status_code == 404
    assert '<a href="/formateur">Retour au tableau de bord</a>' in reponse.text and "Retour à la liste" not in reponse.text


# --- 6. CSRF des POST K -----------------------------------------------------------------------------


def test_csrf_des_post_du_kiosque(k, application, client_dans_l_etat, connexion):
    kiosque = k.demarrer()
    k.horloge(INSTANT)
    autre, csrf_autre = client_dans_l_etat(application, "normal")  # une autre session (formateur normal)
    assert csrf_autre != kiosque.csrf
    cible = f"/formateur/kiosque/candidats/{k.d.premier.id}"
    avant = (emargements_en_base(connexion), lignes_tentatives(connexion, ""))
    for chemin, charge in (
        (cible, {"signature": CHAMP_SIGNATURE_TEST}),
        (SORTIE, {"mot_de_passe": MDP_INITIAL_TEST}),
    ):
        for envoye, entetes in (
            ({}, {}),
            ({"csrf": "0" * 43}, {}),
            ({"csrf": csrf_autre}, {}),
            ({"csrf": kiosque.ancien_csrf}, {}),
            ({"csrf": kiosque.csrf}, {"Origin": "https://evil.example"}),
            ({"csrf": kiosque.csrf}, {"Origin": "null"}),
        ):
            reponse = kiosque.client.post(chemin, data={**charge, **envoye}, headers=entetes, follow_redirects=False)
            assert reponse.status_code == 403, (chemin, envoye, entetes)
            assert (emargements_en_base(connexion), lignes_tentatives(connexion, "")) == avant
    # la session kiosque est intacte et le POST légitime fonctionne
    assert [l["kiosque_demi_journee_id"] for l in sessions_en_base(connexion)].count(k.d.matin.id) == 1
    assert kiosque.client.post(cible, data={"csrf": kiosque.csrf, "signature": CHAMP_SIGNATURE_TEST}, follow_redirects=False).status_code == 303


def test_coherence_entetes_servis_et_controle_origin(k, application, configuration, client_dans_l_etat, connexion):
    """Hors navigateur : la politique de référent servie (`same-origin`) est celle dont dépend le contrôle `Origin`.

    Un POST légitime du navigateur porte l'origine de la page : celle de `url_publique` (ou une origine
    supplémentaire configurée) ; `Origin: null` (produit par `no-referrer`) est refusé. Le test en navigateur
    réel du kiosque est dans T4.
    """
    kiosque = k.demarrer()
    for chemin in ("/formateur/kiosque", SORTIE, f"/formateur/kiosque/candidats/{k.d.premier.id}"):
        assert kiosque.client.get(chemin).headers["referrer-policy"] == "same-origin", chemin
    origine = URL_PUBLIQUE_TEST
    assert origine in configuration.origines_autorisees
    donnees_post = {"csrf": kiosque.csrf, "signature": CHAMP_SIGNATURE_TEST}
    cible = f"/formateur/kiosque/candidats/{k.d.premier.id}"
    assert kiosque.client.post(cible, data=donnees_post, headers={"Origin": "null"}, follow_redirects=False).status_code == 403
    assert emargements_en_base(connexion) == []
    assert kiosque.client.post(cible, data=donnees_post, headers={"Origin": origine}, follow_redirects=False).status_code == 303
    # entrée en kiosque : même contrôle, même origine
    k.horloge(INSTANT)
    client, csrf = client_dans_l_etat(application, "normal")
    chemin_entree = f"/formateur/demi-journees/{k.d.matin.id}/kiosque"
    assert client.post(chemin_entree, data={"csrf": csrf}, headers={"Origin": "null"}, follow_redirects=False).status_code == 403
    assert client.post(chemin_entree, data={"csrf": csrf}, headers={"Origin": origine}, follow_redirects=False).status_code == 303
    assert client.get("/formateur/kiosque").status_code == 200


# --- 8. Ajouts C7 (T4) : le refus du kiosque ne doit jamais empêcher le formateur de se reconnecter ----------


def _sessions_normales_et_kiosque(connexion):
    lignes = sessions_en_base(connexion)
    return (
        [ligne for ligne in lignes if ligne["kiosque_demi_journee_id"] is None],
        [ligne for ligne in lignes if ligne["kiosque_demi_journee_id"] is not None],
    )


def test_c7_session_kiosque_expiree_par_inactivite_la_connexion_est_normale(k, connexion, outils):
    """Après 11 minutes d'inactivité : GET `/connexion` 200 (et non 303 vers le kiosque), session supprimée."""
    kiosque = k.demarrer()
    k.horloge(INSTANT + 11 * MINUTE)
    reponse = kiosque.client.get("/connexion", follow_redirects=False)
    assert reponse.status_code == 200 and "mot_de_passe" in reponse.text
    assert sessions_en_base(connexion) == []  # supprimée par la lecture, jamais rétrogradée en session normale
    reponse = outils.se_connecter(kiosque.client)
    assert (reponse.status_code, reponse.headers["location"]) == (303, "/formateur")
    normales, en_kiosque = _sessions_normales_et_kiosque(connexion)
    assert (len(normales), en_kiosque) == (1, [])
    assert kiosque.client.get("/formateur", follow_redirects=False).status_code == 200


def test_c7_formulaire_obtenu_avant_l_entree_puis_session_expiree_la_connexion_aboutit(
    k, application, connexion, outils
):
    """Jeton CSRF de connexion pris avant l'entrée en kiosque ; session expirée : le POST exact est accepté."""
    kiosque = k.demarrer()
    jeton = _formulaire_connexion_prealable(application, kiosque, outils)
    k.horloge(INSTANT + 11 * MINUTE)
    reponse = kiosque.client.post(
        "/connexion",
        data={"identifiant": IDENTIFIANT_TEST, "mot_de_passe": MDP_INITIAL_TEST, "csrf": jeton},
        follow_redirects=False,
    )
    assert (reponse.status_code, reponse.headers["location"]) == (303, "/formateur")
    normales, en_kiosque = _sessions_normales_et_kiosque(connexion)
    assert (len(normales), en_kiosque) == (1, [])
    assert lignes_tentatives(connexion, "") == 0  # la réussite ne laisse aucun échec


@pytest.mark.parametrize("cookie_remplace", ["invalide", "x" * 5000], ids=["invalide", "5000-caracteres"])
def test_c7_cookie_de_session_invalide_connexion_normale_sans_promouvoir_le_kiosque(
    k, application, connexion, outils, cookie_remplace
):
    """Un cookie inconnu ou démesuré n'est pas une session kiosque : connexion normale, et la session kiosque
    d'origine reste kiosque (ni supprimée ni promue en session normale)."""
    kiosque = k.demarrer()
    (avant,) = sessions_en_base(connexion)
    autre = TestClient(application, base_url=URL_HTTPS_TEST)
    autre.cookies.set(sessions.NOM_COOKIE, cookie_remplace)
    assert autre.get("/connexion", follow_redirects=False).status_code == 200
    reponse = outils.se_connecter(autre)
    assert (reponse.status_code, reponse.headers["location"]) == (303, "/formateur")
    normales, en_kiosque = _sessions_normales_et_kiosque(connexion)
    assert len(normales) == 1 and normales[0]["jeton_hash"] != avant["jeton_hash"]
    assert [ligne["jeton_hash"] for ligne in en_kiosque] == [avant["jeton_hash"]]
    assert en_kiosque[0]["kiosque_demi_journee_id"] == k.d.matin.id
    # le cookie kiosque d'origine ouvre toujours le kiosque, et lui seul
    assert kiosque.client.get("/formateur/kiosque").status_code == 200
    reponse = kiosque.client.get("/formateur", follow_redirects=False)
    assert (reponse.status_code, reponse.headers["location"]) == (303, "/formateur/kiosque")


def test_c7_cookie_expire_et_mauvais_mot_de_passe_401_et_un_echec_compte(k, connexion, outils):
    kiosque = k.demarrer()
    k.horloge(INSTANT + 11 * MINUTE)
    reponse = outils.se_connecter(kiosque.client, mot_de_passe=MDP_FAUX_KIOSQUE_TEST)
    assert reponse.status_code == 401  # ni 403 (refus kiosque) ni 303
    assert sessions_en_base(connexion) == []
    assert compteurs(connexion) == (0, 1, 1)  # appareil reconnu : compteur de l'appareil et IP
    reponse = outils.se_connecter(kiosque.client)  # puis le bon mot de passe fonctionne
    assert (reponse.status_code, reponse.headers["location"]) == (303, "/formateur")


# --- 9. Identité et contact du responsable (X7, F39, F40, F44, M21) ---------------------------------------

BALISE_FORMAT_DETECTION = '<meta name="format-detection" content="telephone=no, email=no, address=no">'


def regler_identite(connexion, nom=NOM_FORMATEUR_ENTETE_TEST, organisme=ORGANISME_ENTETE_TEST, contact=CONTACT_DONNEES_TEST):
    parametres.modifier(connexion, nom, organisme, False, contact_donnees=contact)


def test_liste_du_kiosque_recoit_responsable_et_contact_exacts(k, connexion):
    kiosque = k.demarrer()
    regler_identite(connexion)
    reponse = kiosque.client.get("/formateur/kiosque")
    assert reponse.status_code == 200
    assert reponse.context["responsable"] == f"{NOM_FORMATEUR_ENTETE_TEST}, {ORGANISME_ENTETE_TEST}"
    assert reponse.context["contact"] == CONTACT_DONNEES_TEST
    regler_identite(connexion, nom="", contact="")
    reponse = kiosque.client.get("/formateur/kiosque")
    assert reponse.context["responsable"] == ORGANISME_ENTETE_TEST and reponse.context["contact"] is None
    regler_identite(connexion, nom="", organisme="", contact="")
    reponse = kiosque.client.get("/formateur/kiosque")
    assert reponse.context["responsable"] is None and reponse.context["contact"] is None


def test_pages_de_signature_et_de_confirmation_du_kiosque_sans_identite_ni_lecture(k, connexion, monkeypatch):
    kiosque = k.demarrer()
    regler_identite(connexion)
    appels = []
    monkeypatch.setattr(parametres, "lire_identite", lambda *a, **kw: appels.append(1))
    cid = k.d.premier.id
    signature = kiosque.client.get(f"/formateur/kiosque/candidats/{cid}")  # 29
    assert signature.status_code == 200
    assert k.signer(kiosque, cid).status_code == 303  # 30
    confirmation = kiosque.client.get("/formateur/kiosque/confirmation")  # 31
    assert confirmation.status_code == 200
    deja = kiosque.client.get(f"/formateur/kiosque/candidats/{cid}")  # 409
    for page in (signature, confirmation, deja):
        assert "responsable" not in page.context and "contact" not in page.context
        assert NOM_FORMATEUR_ENTETE_TEST not in page.text and CONTACT_DONNEES_TEST not in page.text
    assert appels == []


def test_format_detection_et_aucun_nouveau_lien_sur_la_liste_du_kiosque(k, connexion):
    kiosque = k.demarrer()
    sans = kiosque.client.get("/formateur/kiosque")
    regler_identite(connexion)
    avec = kiosque.client.get("/formateur/kiosque")
    assert BALISE_FORMAT_DETECTION in sans.text and BALISE_FORMAT_DETECTION in avec.text
    assert avec.text.count("<a") == sans.text.count("<a") == 3  # deux candidats et « Sortie formateur »
    assert "mailto:" not in avec.text and "tel:" not in avec.text


# --- M1 : service occupé (constat B2) : 503 à la sortie, sans calcul ni tentative comptée ---
@contextmanager
def places_prises(monkeypatch):
    """Tient les deux places de calcul argon2, sans attente (délai ramené à 0)."""
    monkeypatch.setattr(mots_de_passe, "DELAI_ATTENTE_S", 0.0)
    pris = 0
    try:
        for _ in range(2):
            assert mots_de_passe._SEMAPHORE.acquire(blocking=False)
            pris += 1
        yield
    finally:
        for _ in range(pris):
            mots_de_passe._SEMAPHORE.release()


def vite(fonction):
    """Réponse d'un appel exécuté dans un fil ; échoue (sans bloquer le test) si l'appel attend une place."""
    sortie = []
    fil = threading.Thread(target=lambda: sortie.append(fonction()), daemon=True)
    fil.start()
    fil.join(5)
    assert sortie, "l'appel a attendu une place de calcul au lieu de répondre"
    return sortie[0]


def test_sortie_service_occupe_503_sans_calcul_session_conservee(k, connexion, monkeypatch):
    """Mutations : acquisition bloquante (fil bloqué), calcul malgré le refus, réservation non annulée."""
    kiosque = k.demarrer()
    appels = []
    classe = type(mots_de_passe._HASHER)
    vraie = classe.verify
    monkeypatch.setattr(classe, "verify", lambda self, *a, **kw: appels.append(1) or vraie(self, *a, **kw))
    avant = sessions_en_base(connexion)
    sortie = []
    with places_prises(monkeypatch):
        fil = threading.Thread(target=lambda: sortie.append(k.sortir(kiosque, MDP_INITIAL_TEST)), daemon=True)
        fil.start()
        fil.join(5)
    fil.join(5)
    assert sortie and not fil.is_alive(), "la sortie a attendu une place au lieu de répondre 503"
    reponse = sortie[0]
    assert reponse.status_code == 503 and "Service momentanément occupé" in reponse.text
    assert 'name="mot_de_passe"' in reponse.text and reponse.headers["retry-after"] == "5"  # chemin de retour
    assert 'autocomplete="new-password"' in reponse.text
    assert appels == []
    assert lignes_tentatives(connexion, "") == 0
    assert sessions_en_base(connexion) == avant  # toujours en kiosque, aucune nouvelle session
    assert "set-cookie" not in reponse.headers


def test_sortie_six_503_ne_bloquent_pas_puis_la_sortie_aboutit(k, connexion, monkeypatch):
    """Mutation « réservation non annulée » : la 6ᵉ tentative suivante serait refusée en 429."""
    kiosque = k.demarrer()
    with places_prises(monkeypatch):
        for _ in range(6):
            assert vite(lambda: k.sortir(kiosque, MDP_INITIAL_TEST)).status_code == 503
        assert lignes_tentatives(connexion, "") == 0
    reponse = k.sortir(kiosque, MDP_INITIAL_TEST)  # charge passée
    assert reponse.status_code == 303 and reponse.headers["location"] == f"/formateur/demi-journees/{k.d.matin.id}"
    assert sessions_en_base(connexion)[0]["kiosque_demi_journee_id"] is None


def test_sortie_503_laisse_les_echecs_reels_comptes(k, connexion, monkeypatch):
    kiosque = k.demarrer()
    assert k.sortir(kiosque, MDP_FAUX_KIOSQUE_TEST).status_code == 401
    with places_prises(monkeypatch):
        assert vite(lambda: k.sortir(kiosque, MDP_INITIAL_TEST)).status_code == 503
    assert compteurs(connexion) == (0, 1, 1)


def test_sortie_non_bloquante_sous_charge_sans_session_ou_session_expiree(
    k, application, client_dans_l_etat, connexion, monkeypatch
):
    """Cookie absent, cookie invalide, session kiosque expirée : refus habituel, jamais 503, rien de compté."""
    kiosque = k.demarrer()
    absent = TestClient(application, base_url=URL_HTTPS_TEST)
    invalide = TestClient(application, base_url=URL_HTTPS_TEST)
    invalide.cookies.set(sessions.NOM_COOKIE, "z" * 5000)
    with places_prises(monkeypatch):
        for client in (absent, invalide):
            reponse = vite(lambda client=client: k.sortir(kiosque, MDP_INITIAL_TEST, client=client))
            assert reponse.status_code in (303, 401, 403), reponse.status_code
    k.horloge(INSTANT + 11 * MINUTE)  # inactivité du kiosque dépassée (10 minutes)
    with places_prises(monkeypatch):
        reponse = vite(lambda: k.sortir(kiosque, MDP_INITIAL_TEST))
        assert reponse.status_code in (303, 401, 403)
    assert lignes_tentatives(connexion, "") == 0


# --- M1b : salle d'attente pleine à la sortie du mode assisté ---
def test_salle_d_attente_pleine_a_la_sortie_reste_en_kiosque_puis_aboutit(k, connexion, monkeypatch):
    kiosque = k.demarrer()
    avant = sessions_en_base(connexion)
    monkeypatch.setattr(attente, "PLACES", 0)
    reponse = k.sortir(kiosque, MDP_INITIAL_TEST)
    assert reponse.status_code == 503 and reponse.headers["retry-after"] == "5"
    assert 'href="/formateur/kiosque/sortie"' in reponse.text and 'href="/connexion"' not in reponse.text
    assert sessions_en_base(connexion) == avant and lignes_tentatives(connexion, "") == 0
    monkeypatch.undo()
    assert kiosque.client.get("/formateur/kiosque/sortie").status_code == 200  # le lien de retour fonctionne
    assert k.sortir(kiosque, MDP_INITIAL_TEST).status_code == 303


# --- M9 : appareil reconnu à la sortie du kiosque ----------------------------------------------------------------


def _bloquer_le_compte_depuis_ailleurs(client, outils):
    autre = TestClient(client.app, base_url=URL_HTTPS_TEST)
    for _ in range(5):
        assert outils.se_connecter(autre, mot_de_passe=MDP_FAUX_KIOSQUE_TEST).status_code == 401
    assert outils.se_connecter(TestClient(client.app, base_url=URL_HTTPS_TEST)).status_code == 429


def test_sortie_depuis_un_appareil_reconnu_malgre_le_blocage_du_compte(k, outils):
    kiosque = k.demarrer()
    jeton = kiosque.client.cookies.get(limitation.NOM_COOKIE_APPAREIL)
    assert jeton  # posé par la connexion, gardé à l'entrée en kiosque
    _bloquer_le_compte_depuis_ailleurs(kiosque.client, outils)
    reponse = k.sortir(kiosque, MDP_INITIAL_TEST)
    assert reponse.status_code == 303
    # la sortie ne pose ni ne renouvelle le cookie d'appareil
    assert not any(c.startswith("__Host-appareil") for c in reponse.headers.get_list("set-cookie"))
    assert kiosque.client.cookies.get(limitation.NOM_COOKIE_APPAREIL) == jeton


def test_sortie_par_l_appareil_reconnu_ne_debloque_pas_le_tiers(k, outils, connexion):
    """M9b : le succès de l'appareil reconnu ne remet pas à zéro le compteur du compte."""
    kiosque = k.demarrer()
    _bloquer_le_compte_depuis_ailleurs(kiosque.client, outils)
    assert k.sortir(kiosque, MDP_INITIAL_TEST).status_code == 303
    tiers = TestClient(kiosque.client.app, base_url=URL_HTTPS_TEST)
    assert outils.se_connecter(tiers).status_code == 429
    assert lignes_tentatives(connexion, "compte:") == 5


def test_sortie_depuis_un_appareil_reconnu_malgre_le_seuil_ip(k, outils):
    """M9b : vingt échecs de la même adresse (salle partagée) ne bloquent pas l'appareil reconnu."""
    kiosque = k.demarrer()
    voisin = TestClient(kiosque.client.app, base_url=URL_HTTPS_TEST)
    for i in range(limitation.SEUIL_IP):
        assert outils.se_connecter(voisin, identifiant=f"inconnu-{i}", mot_de_passe="x" * 14).status_code == 401
    assert outils.se_connecter(voisin).status_code == 429
    assert k.sortir(kiosque, MDP_INITIAL_TEST).status_code == 303


def test_sortie_sans_appareil_reconnu_reste_bloquee(k, outils):
    kiosque = k.demarrer()
    kiosque.client.cookies.delete(limitation.NOM_COOKIE_APPAREIL)
    _bloquer_le_compte_depuis_ailleurs(kiosque.client, outils)
    assert k.sortir(kiosque, MDP_INITIAL_TEST).status_code == 429
    assert kiosque.client.get("/formateur/kiosque").status_code == 200


def test_sortie_cinq_echecs_de_l_appareil_429_et_kiosque_verrouille(k, connexion):
    kiosque = k.demarrer()
    for _ in range(5):
        assert k.sortir(kiosque, MDP_FAUX_KIOSQUE_TEST).status_code == 401
    assert compteurs(connexion) == (0, 5, 5)
    assert k.sortir(kiosque, MDP_INITIAL_TEST).status_code == 429
    assert kiosque.client.get("/formateur/kiosque").status_code == 200


def test_cinq_echecs_au_kiosque_ne_bloquent_pas_un_autre_appareil(k, outils):
    """M9b : un candidat qui épuise les essais de l'appareil du formateur ne bloque que cet appareil."""
    kiosque = k.demarrer()
    for _ in range(5):
        assert k.sortir(kiosque, MDP_FAUX_KIOSQUE_TEST).status_code == 401
    autre = TestClient(kiosque.client.app, base_url=URL_HTTPS_TEST)
    assert outils.se_connecter(autre).status_code == 303


def test_le_cookie_d_appareil_ne_contourne_pas_le_kiosque(k, outils):
    """Le formulaire de connexion n'est jamais servi à une session kiosque, appareil reconnu ou non."""
    kiosque = k.demarrer()
    assert kiosque.client.cookies.get(limitation.NOM_COOKIE_APPAREIL)
    reponse = kiosque.client.get("/connexion", follow_redirects=False)
    assert (reponse.status_code, reponse.headers["location"]) == (303, "/formateur/kiosque")
    reponse = kiosque.client.post(
        "/connexion",
        data={"identifiant": IDENTIFIANT_TEST, "mot_de_passe": MDP_INITIAL_TEST, "csrf": "x"},
        follow_redirects=False,
    )
    assert reponse.status_code == 403 and not any(
        c.startswith("__Host-appareil") for c in reponse.headers.get_list("set-cookie")
    )


# --- Évaluation (EV4, M44) : pages et actions fermées en kiosque et hors session ----------------------


ROUTES_EVALUATION = (
    ("GET", ""),
    ("GET", "/qr"),
    ("POST", "/ouvrir"),
    ("POST", "/suspendre"),
    ("POST", "/qr/regenerer"),
    ("POST", "/clore"),
    ("POST", "/reponses/" + "a" * 32 + "/supprimer"),
)


def _evaluation_ouverte(connexion, formation_id):
    evaluations.ouvrir(connexion, formation_id, INSTANT)
    assert evaluations.lire_par_formation(connexion, formation_id).ouverte


def _etat_evaluation(connexion):
    return {
        table: [tuple(x) for x in connexion.execute(f"SELECT * FROM {table} ORDER BY 1, 2")]  # noms constants
        for table in ("evaluations", "participations_evaluation", "reponses_evaluation")
    }


def test_evaluation_fermee_en_kiosque_rien_d_ecrit(k, connexion):
    kiosque = k.demarrer()
    _evaluation_ouverte(connexion, k.d.formation.id)
    avant = _etat_evaluation(connexion)
    base = f"/formateur/formations/{k.d.formation.id}/evaluation"
    for methode, suffixe in ROUTES_EVALUATION:
        if methode == "GET":
            reponse = kiosque.client.get(base + suffixe, follow_redirects=False)
            assert (reponse.status_code, reponse.headers["location"]) == (303, "/formateur/kiosque"), suffixe
        else:
            reponse = kiosque.client.post(
                base + suffixe, data={"csrf": kiosque.csrf, "confirmation": "oui"}, follow_redirects=False
            )
            assert reponse.status_code == 403, suffixe
    assert _etat_evaluation(connexion) == avant


@pytest.mark.parametrize("cookie", [None, "invalide", "x" * 5000], ids=["expire", "invalide", "5000-caracteres"])
def test_evaluation_cookie_expire_invalide_ou_demesure_puis_connexion_possible(
    application, connexion, donnees, horloge_figee, client_dans_l_etat, outils, cookie
):
    """Non-blocage : session expirée, cookie invalide ou démesuré -> comportement normal, reconnexion possible."""
    horloge_figee(INSTANT)
    client, csrf = client_dans_l_etat(application, "normal")
    _evaluation_ouverte(connexion, donnees.formation.id)
    base = f"/formateur/formations/{donnees.formation.id}/evaluation"
    assert client.get(base).status_code == 200
    if cookie is None:
        horloge_figee(INSTANT + timedelta(days=30))  # session expirée (inactivité)
    else:
        client.cookies.set(sessions.NOM_COOKIE, cookie, domain="testserver.local")
    avant = _etat_evaluation(connexion)
    for methode, suffixe in ROUTES_EVALUATION:
        if methode == "GET":
            reponse = client.get(base + suffixe, follow_redirects=False)
            assert (reponse.status_code, reponse.headers["location"]) == (303, "/connexion"), suffixe
        else:
            reponse = client.post(base + suffixe, data={"csrf": csrf, "confirmation": "oui"}, follow_redirects=False)
            assert reponse.status_code == 403, suffixe
    assert _etat_evaluation(connexion) == avant
    horloge_figee(INSTANT)
    client.cookies.clear()
    assert outils.se_connecter(client).headers["location"] == "/formateur"
    assert client.get(base).status_code == 200
