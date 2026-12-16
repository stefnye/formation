"""Routes publiques d'émargement par QR, 36 à 39 (conception 3, 5.1, E5 à E12, E22 à E25 ; menaces M4, M7 à M12, M14, M18).

`hygiene_sortie` est active (conftest du dossier). Horloge figée : la demi-journée du matin commence le
11/01/2027 à 09:00 Paris (= 08:00 UTC) ; la fenêtre QR est [08:00 UTC, 09:00 UTC + tolérance[.
"""

import dataclasses
import io
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import db
from app.main import create_app
from app.modeles import candidats, demi_journees, jetons_qr, parametres
from app.securite import csrf
from app.services import emargement, signatures
from tests.conftest import (
    AUTRE_NOM_CANDIDAT_TEST,
    AUTRE_PRENOM_CANDIDAT_TEST,
    CHAMP_SIGNATURE_TEST,
    CONTACT_DONNEES_TEST,
    NOM_FORMATEUR_ENTETE_TEST,
    ORGANISME_ENTETE_TEST,
    PNG_CANVAS_TEST,
    PRENOM_CANDIDAT_TEST,
    URL_PUBLIQUE_TEST,
    champ_signature,
    enregistrements_du_test,
)

DEBUT = datetime(2027, 1, 11, 8, 0, tzinfo=timezone.utc)  # 09:00 Paris
FIN = DEBUT + timedelta(minutes=60)
SECONDE = timedelta(seconds=1)
LIBELLE_PREMIER = "TESTNOM-CANDIDAT P."
LIBELLE_SECOND = "AUTRENOM-CANDIDAT A."
MESSAGE_DEJA = "Un émargement est déjà enregistré pour ce nom."
MESSAGE_FERME = "L'émargement par QR code est fermé pour cette demi-journée."
MESSAGE_PAS_OUVERT = "n'est pas encore ouvert"
MESSAGE_VIDE = "La signature est vide."
JETON_INCONNU = "Zz9" + "k" * 30 + "_-" + "Q" * 8  # 43 caractères URL-safe, absent de la base
assert len(JETON_INCONNU) == 43
ENTETES_PUBLICS = {"referrer-policy": "same-origin", "cache-control": "no-store"}


def jeton_de(connexion, seance) -> str:
    return jetons_qr.lire_par_demi_journee(connexion, seance.id).jeton


def instantane(connexion):
    return connexion.execute(
        "SELECT id, formation_id, demi_journee_id, candidat_id, signe_le, mode, signature_png FROM emargements ORDER BY id"
    ).fetchall()


def champ_valide(configuration, jeton: str, candidat_id: int, expiration: datetime) -> str:
    return csrf.champ_emargement(configuration.cle_secrete, jeton, candidat_id, int(expiration.timestamp()))


def controler_entetes(reponse):
    """M18 et M10 : en-têtes de chaque réponse publique, aucun cookie, aucune signature ni prénom complet."""
    for nom, valeur in ENTETES_PUBLICS.items():
        assert reponse.headers.get(nom) == valeur, (nom, reponse.status_code)
    assert "set-cookie" not in reponse.headers
    if "text/html" in reponse.headers.get("content-type", ""):
        texte = reponse.text.casefold()
        assert PRENOM_CANDIDAT_TEST.casefold() not in texte and AUTRE_PRENOM_CANDIDAT_TEST.casefold() not in texte
        assert "data:image" not in texte and "signature.png" not in texte and "\x89png" not in texte


@pytest.fixture
def p(client, connexion, configuration, donnees, horloge_figee, outils):
    """Parcours public : horloge à l'ouverture, jeton réel du matin, aides GET/POST."""
    horloge_figee(DEBUT)

    def get(chemin, **kw):
        reponse = client.get(chemin, follow_redirects=False, **kw)
        controler_entetes(reponse)
        return reponse

    jeton = jeton_de(connexion, donnees.matin)

    def poster(cid, champ, signature=CHAMP_SIGNATURE_TEST, jeton=jeton, client=client, entetes=None, **parasites):
        donnees_formulaire = {"csrf": champ, "signature": signature, **parasites}
        reponse = client.post(
            f"/e/{jeton}/candidats/{cid}", data=donnees_formulaire, headers=entetes, follow_redirects=False
        )
        controler_entetes(reponse)
        return reponse

    def champ_de_page(candidat_id, jeton=jeton) -> str:
        reponse = get(f"/e/{jeton}/candidats/{candidat_id}")
        assert reponse.status_code == 200
        return outils.jeton_csrf(reponse.text)

    return SimpleNamespace(
        client=client,
        jeton=jeton,
        d=donnees,
        get=get,
        poster=poster,
        champ=champ_de_page,
        url_signer=lambda cid, jeton=jeton: f"/e/{jeton}/candidats/{cid}",
    )


# --- 1. Fenêtre (M7) ------------------------------------------------------------------------------


def test_liste_selon_la_fenetre(p, horloge_figee):
    horloge_figee(DEBUT - SECONDE)
    avant = p.get(f"/e/{p.jeton}")
    assert avant.status_code == 403 and MESSAGE_PAS_OUVERT in avant.text and "Ouverture à 09:00." in avant.text
    assert "TESTNOM" not in avant.text and "AUTRENOM" not in avant.text and "<li>" not in avant.text
    horloge_figee(DEBUT)
    ouverte = p.get(f"/e/{p.jeton}")
    assert ouverte.status_code == 200 and LIBELLE_PREMIER in ouverte.text and LIBELLE_SECOND in ouverte.text
    assert "Choisissez votre nom" in ouverte.text
    horloge_figee(FIN - SECONDE)
    assert p.get(f"/e/{p.jeton}").status_code == 200
    horloge_figee(FIN)
    fermee = p.get(f"/e/{p.jeton}")
    assert fermee.status_code == 403 and MESSAGE_FERME in fermee.text
    assert "TESTNOM" not in fermee.text and "AUTRENOM" not in fermee.text and "<li>" not in fermee.text


def test_page_de_signature_selon_la_fenetre(p, horloge_figee):
    horloge_figee(DEBUT - SECONDE)
    reponse = p.get(p.url_signer(p.d.premier.id))
    assert reponse.status_code == 403 and MESSAGE_PAS_OUVERT in reponse.text and "<canvas" not in reponse.text
    horloge_figee(FIN)
    reponse = p.get(p.url_signer(p.d.premier.id))
    assert reponse.status_code == 403 and MESSAGE_FERME in reponse.text and "<canvas" not in reponse.text


def test_post_a_fin_moins_une_seconde_accepte_puis_a_la_fin_refuse(p, horloge_figee, connexion):
    champ_premier = p.champ(p.d.premier.id)  # émis à l'ouverture
    champ_second = p.champ(p.d.second.id)
    horloge_figee(FIN - SECONDE)
    reponse = p.poster(p.d.premier.id, champ_premier)
    assert reponse.status_code == 303 and reponse.headers["location"] == f"/e/{p.jeton}/confirmation"
    assert len(instantane(connexion)) == 1
    horloge_figee(FIN)
    avant = instantane(connexion)
    reponse = p.poster(p.d.second.id, champ_second)
    assert reponse.status_code == 403 and MESSAGE_FERME in reponse.text
    assert instantane(connexion) == avant


def test_la_fenetre_est_controlee_par_le_service_meme_avec_un_champ_authentique(p, horloge_figee, configuration, connexion):
    """Champ HMAC valide (expiration < 90 min) mais fenêtre fermée : le contrôle du service refuse, rien n'est écrit."""
    horloge_figee(FIN)
    champ = champ_valide(configuration, p.jeton, p.d.premier.id, FIN + timedelta(minutes=30))
    reponse = p.poster(p.d.premier.id, champ)
    assert reponse.status_code == 403 and MESSAGE_FERME in reponse.text
    assert instantane(connexion) == []
    horloge_figee(DEBUT - SECONDE)
    champ = champ_valide(configuration, p.jeton, p.d.premier.id, FIN)
    reponse = p.poster(p.d.premier.id, champ)
    assert reponse.status_code == 403 and MESSAGE_PAS_OUVERT in reponse.text
    assert instantane(connexion) == []


def test_tolerance_de_15_minutes(configuration, connexion, donnees, horloge_figee, outils):
    horloge_figee(DEBUT)
    tolerante = dataclasses.replace(configuration, tolerance_qr_minutes=15)
    client = TestClient(create_app(tolerante), base_url=URL_PUBLIQUE_TEST)
    jeton = jeton_de(connexion, donnees.matin)
    page = client.get(f"/e/{jeton}/candidats/{donnees.premier.id}")
    champ = outils.jeton_csrf(page.text)
    assert int(champ.split(".")[0]) == int((FIN + timedelta(minutes=15)).timestamp())  # fin de fenêtre, tolérance comprise
    horloge_figee(FIN + timedelta(minutes=15) - SECONDE)
    assert client.get(f"/e/{jeton}").status_code == 200
    reponse = client.post(
        f"/e/{jeton}/candidats/{donnees.premier.id}",
        data={"csrf": champ, "signature": CHAMP_SIGNATURE_TEST},
        follow_redirects=False,
    )
    assert reponse.status_code == 303
    horloge_figee(FIN + timedelta(minutes=15))
    assert client.get(f"/e/{jeton}").status_code == 403


# --- 2. Jeton et identifiants (M12, E9) -----------------------------------------------------------

JETONS_MAL_FORMES = [JETON_INCONNU[:42], JETON_INCONNU[:-1] + "+", JETON_INCONNU + "a", "abc", JETON_INCONNU[:-1] + "é"]


@pytest.mark.parametrize("jeton", [JETON_INCONNU, *JETONS_MAL_FORMES])
def test_jeton_inconnu_ou_mal_forme_404_sur_les_quatre_routes(p, configuration, connexion, jeton):
    avant = instantane(connexion)
    assert p.get(f"/e/{jeton}").status_code == 404
    assert p.get(f"/e/{jeton}/candidats/{p.d.premier.id}").status_code == 404
    assert p.get(f"/e/{jeton}/confirmation").status_code == 404
    champ = champ_valide(configuration, jeton, p.d.premier.id, FIN)  # authentique : seul le jeton est en cause
    reponse = p.poster(p.d.premier.id, champ, jeton=jeton)
    assert reponse.status_code == 404 and "Page introuvable." in reponse.text
    assert instantane(connexion) == avant


def test_reponse_404_identique_pour_jeton_inconnu_et_mal_forme(p):
    corps = {p.get(f"/e/{j}").text for j in (JETON_INCONNU, *JETONS_MAL_FORMES)}
    assert len(corps) == 1


def test_ancien_jeton_apres_regeneration(p, connexion, configuration):
    champ_ancien = p.champ(p.d.premier.id)
    ancien = p.jeton
    nouveau = jetons_qr.regenerer(connexion, p.d.matin.id)
    assert nouveau != ancien
    avant = instantane(connexion)
    assert p.get(f"/e/{ancien}").status_code == 404
    assert p.get(f"/e/{ancien}/candidats/{p.d.premier.id}").status_code == 404
    assert p.get(f"/e/{ancien}/confirmation").status_code == 404
    reponse = p.poster(p.d.premier.id, champ_ancien, jeton=ancien)  # champ authentique pour l'ancien jeton
    assert reponse.status_code == 404
    assert instantane(connexion) == avant
    # champ émis avant la régénération présenté sur le nouveau jeton : refusé (lié au jeton)
    reponse = p.poster(p.d.premier.id, champ_ancien, jeton=nouveau)
    assert reponse.status_code == 403
    assert instantane(connexion) == avant
    assert p.get(f"/e/{nouveau}").status_code == 200


@pytest.mark.parametrize(
    "candidat_id", ["abc", "0", "-1", "9223372036854775808", "99999999999999999999", "+1", "01", "1.0", "%201", "١"]
)
def test_identifiant_de_candidat_invalide_404_jamais_422(p, connexion, candidat_id):
    avant = instantane(connexion)
    assert p.get(f"/e/{p.jeton}/candidats/{candidat_id}").status_code == 404
    reponse = p.poster(candidat_id, "0" * 11 + "." + "0" * 64)
    assert reponse.status_code == 404
    assert instantane(connexion) == avant


def test_candidat_inexistant_ou_d_une_autre_formation_404(p, connexion, configuration):
    from datetime import date

    from app.modeles import formations

    autre_formation = formations.creer(connexion, "Autre formation", date(2027, 1, 11), date(2027, 1, 12))
    etranger = candidats.creer(connexion, autre_formation.id, "Etranger", "Paul")
    avant = instantane(connexion)
    for cid in (etranger.id, 9223372036854775807):
        assert p.get(p.url_signer(cid)).status_code == 404
        champ = champ_valide(configuration, p.jeton, cid, FIN)  # authentique : seul le candidat est en cause
        reponse = p.poster(cid, champ)
        assert reponse.status_code == 404
    assert instantane(connexion) == avant
    assert "ETRANGER" not in p.get(f"/e/{p.jeton}").text  # la liste ne montre que la formation de la demi-journée


# --- 3. CSRF signé (M4) ---------------------------------------------------------------------------


def test_champ_csrf_refuse_dans_tous_les_cas_fautifs(p, connexion, configuration, horloge_figee):
    valide_premier = p.champ(p.d.premier.id)
    champ_du_second = p.champ(p.d.second.id)
    jeton_apres_midi = jeton_de(connexion, p.d.apres_midi)
    horloge_figee(datetime(2027, 1, 11, 13, 0, tzinfo=timezone.utc))  # 14:00 Paris : l'après-midi est ouvert
    champ_autre_jeton = champ_valide(configuration, jeton_apres_midi, p.d.premier.id, datetime(2027, 1, 11, 14, 0, tzinfo=timezone.utc))
    horloge_figee(DEBUT)
    expire = champ_valide(configuration, p.jeton, p.d.premier.id, DEBUT - SECONDE)
    altere = valide_premier[:-1] + ("0" if valide_premier[-1] != "0" else "1")
    expiration_modifiee = str(int(valide_premier.split(".")[0]) + 60) + "." + valide_premier.split(".", 1)[1]
    avant = instantane(connexion)
    cas = {
        "sans champ": None,
        "vide": "",
        "champ d'un autre candidat": champ_du_second,
        "champ d'un autre jeton": champ_autre_jeton,
        "altéré": altere,
        "expiration modifiée": expiration_modifiee,
        "sans point": valide_premier.replace(".", ""),
        "suffixe": valide_premier + "\n",
        "expiré": expire,
    }
    for nom, champ in cas.items():
        if champ is None:
            reponse = p.client.post(p.url_signer(p.d.premier.id), data={"signature": CHAMP_SIGNATURE_TEST}, follow_redirects=False)
            controler_entetes(reponse)
        else:
            reponse = p.poster(p.d.premier.id, champ)
        assert reponse.status_code == 403, nom
        assert instantane(connexion) == avant, nom
    assert p.poster(p.d.premier.id, valide_premier).status_code == 303  # le champ authentique, lui, passe


def test_champ_expire_affiche_la_page_fermee(p, configuration):
    expire = champ_valide(configuration, p.jeton, p.d.premier.id, DEBUT - SECONDE)
    reponse = p.poster(p.d.premier.id, expire)
    assert reponse.status_code == 403 and MESSAGE_FERME in reponse.text


def test_champ_de_la_demi_journee_de_l_apres_midi_refuse_sur_le_matin(p, connexion, configuration, horloge_figee):
    horloge_figee(datetime(2027, 1, 11, 13, 0, tzinfo=timezone.utc))
    jeton_apres_midi = jeton_de(connexion, p.d.apres_midi)
    champ = p.champ(p.d.premier.id, jeton=jeton_apres_midi)
    assert p.poster(p.d.premier.id, champ).status_code == 403  # jeton du matin, champ lié à l'après-midi


def test_origine_etrangere_refusee_origine_publique_acceptee(p, connexion):
    champ = p.champ(p.d.premier.id)
    avant = instantane(connexion)
    for origine in ("https://evil.example", "null", URL_PUBLIQUE_TEST + ".evil.example"):
        reponse = p.poster(p.d.premier.id, champ, entetes={"Origin": origine})
        assert reponse.status_code == 403, origine
        assert instantane(connexion) == avant
    reponse = p.poster(p.d.premier.id, champ, entetes={"Origin": URL_PUBLIQUE_TEST})
    assert reponse.status_code == 303 and len(instantane(connexion)) == 1


def test_coherence_politique_de_referent_et_controle_d_origine(p):
    """Cohérence en-tête servi / contrôle serveur (4.5, 4.6) : sous `same-origin`, le navigateur envoie l'origine de
    l'application dans `Origin` ; ce contrôle l'accepte et refuse `null` (produit par `no-referrer`)."""
    page = p.client.get(p.url_signer(p.d.premier.id))
    assert page.headers["referrer-policy"] == "same-origin"
    assert 'name="referrer"' not in page.text and "referrerpolicy" not in page.text
    champ = p.champ(p.d.premier.id)
    assert p.poster(p.d.premier.id, champ, entetes={"Origin": "null"}).status_code == 403
    assert p.poster(p.d.premier.id, champ, entetes={"Origin": URL_PUBLIQUE_TEST}).status_code == 303


def test_page_de_signature_porte_le_champ_signe_attendu(p, configuration):
    champ = p.champ(p.d.premier.id)
    attendu = champ_valide(configuration, p.jeton, p.d.premier.id, FIN)
    assert champ == attendu
    assert re.fullmatch(r"[0-9]{10}\.[0-9a-f]{64}", champ)


# --- 4. Double signature (M8, M9, E11) ------------------------------------------------------------


def test_deuxieme_post_409_et_une_seule_ligne(p, connexion):
    champ = p.champ(p.d.premier.id)
    assert p.poster(p.d.premier.id, champ).status_code == 303
    avant = instantane(connexion)
    reponse = p.poster(p.d.premier.id, champ)
    assert reponse.status_code == 409 and MESSAGE_DEJA in reponse.text
    assert instantane(connexion) == avant and len(avant) == 1


def test_assiste_puis_qr_409(p, connexion):
    champ = p.champ(p.d.premier.id)
    resultat = emargement.enregistrer_assiste(connexion, p.d.matin.id, p.d.premier.id, signatures.valider(CHAMP_SIGNATURE_TEST))
    assert resultat is emargement.Resultat.ENREGISTRE
    avant = instantane(connexion)
    reponse = p.poster(p.d.premier.id, champ)
    assert reponse.status_code == 409 and MESSAGE_DEJA in reponse.text
    assert instantane(connexion) == avant and avant[0]["mode"] == "assiste"


def test_get_de_la_page_d_un_candidat_deja_emarge_409_sans_canvas(p, connexion):
    assert p.poster(p.d.premier.id, p.champ(p.d.premier.id)).status_code == 303
    reponse = p.get(p.url_signer(p.d.premier.id))
    assert reponse.status_code == 409 and MESSAGE_DEJA in reponse.text
    assert "<canvas" not in reponse.text and 'name="csrf"' not in reponse.text
    assert p.get(p.url_signer(p.d.second.id)).status_code == 200  # l'autre candidat peut toujours signer


def test_la_liste_n_indique_pas_qui_a_signe(p):
    avant = p.get(f"/e/{p.jeton}").text
    assert p.poster(p.d.premier.id, p.champ(p.d.premier.id)).status_code == 303
    assert p.get(f"/e/{p.jeton}").text == avant


# --- 5. Signatures (M11) --------------------------------------------------------------------------


def jpeg_en_champ(prefixe="data:image/jpeg;base64,") -> str:
    import base64

    sortie = io.BytesIO()
    Image.new("RGB", (600, 200), "white").save(sortie, format="JPEG")
    return prefixe + base64.b64encode(sortie.getvalue()).decode("ascii")


def test_signature_vide_400_avec_message_et_nouveau_csrf(p, connexion, outils):
    champ = p.champ(p.d.premier.id)
    reponse = p.poster(p.d.premier.id, champ, signature=outils.signature_vide())
    assert reponse.status_code == 400 and MESSAGE_VIDE in reponse.text and 'role="alert"' in reponse.text
    nouveau = outils.jeton_csrf(reponse.text)
    assert nouveau == champ  # même fin de fenêtre : champ ré-émis, valable
    assert instantane(connexion) == []
    assert p.poster(p.d.premier.id, nouveau).status_code == 303  # on peut signer ensuite
    assert LIBELLE_PREMIER in reponse.text and "<canvas" in reponse.text


@pytest.mark.parametrize(
    "signature",
    [
        "",
        "pas une image",
        jpeg_en_champ(),
        jpeg_en_champ("data:image/png;base64,"),
        "data:image/png;base64,@@@@",
        "data:image/svg+xml;base64,PHN2Zy8+",
        "data:text/html;base64,PHNjcmlwdD4=",
        "data:image/png;base64," + "A" * 200_000,
    ],
    ids=["vide", "texte", "jpeg", "jpeg-prefixe-png", "base64-invalide", "svg", "html", "trop-long"],
)
def test_signatures_refusees_400_rien_d_ecrit(p, connexion, signature):
    champ = p.champ(p.d.premier.id)
    reponse = p.poster(p.d.premier.id, champ, signature=signature)
    assert reponse.status_code == 400 and 'role="alert"' in reponse.text
    assert instantane(connexion) == []


def test_corps_de_600_kio_413(p, connexion):
    champ = p.champ(p.d.premier.id)
    reponse = p.poster(p.d.premier.id, champ, signature="data:image/png;base64," + "A" * (600 * 1024))
    assert reponse.status_code == 413
    assert instantane(connexion) == []


def test_png_valide_enregistre_en_mode_qr_a_l_instant_fige_et_reencode(p, connexion):
    reponse = p.poster(p.d.premier.id, p.champ(p.d.premier.id))
    assert reponse.status_code == 303 and reponse.headers["location"] == f"/e/{p.jeton}/confirmation"
    (ligne,) = instantane(connexion)
    assert (ligne["formation_id"], ligne["demi_journee_id"], ligne["candidat_id"], ligne["mode"]) == (
        p.d.formation.id,
        p.d.matin.id,
        p.d.premier.id,
        "qr",
    )
    assert ligne["signe_le"] == int(DEBUT.timestamp())  # l'instant contrôlé est l'instant enregistré
    stocke = bytes(ligne["signature_png"])
    assert stocke != PNG_CANVAS_TEST and stocke.startswith(b"\x89PNG\r\n\x1a\n")
    image = Image.open(io.BytesIO(stocke))
    assert (image.format, image.mode, image.size) == ("PNG", "LA", (600, 200))


def test_champs_parasites_ignores(p, connexion):
    reponse = p.poster(
        p.d.premier.id,
        p.champ(p.d.premier.id),
        mode="assiste",
        signe_le="1",
        demi_journee_id=str(p.d.apres_midi.id),
        formation_id="999",
        candidat_id=str(p.d.second.id),
        id="1",
    )
    assert reponse.status_code == 303
    (ligne,) = instantane(connexion)
    assert (ligne["mode"], ligne["signe_le"], ligne["demi_journee_id"], ligne["formation_id"], ligne["candidat_id"]) == (
        "qr",
        int(DEBUT.timestamp()),
        p.d.matin.id,
        p.d.formation.id,
        p.d.premier.id,
    )


def test_le_csrf_est_controle_avant_la_validation_png_puis_la_validation_avant_l_ecriture(p, monkeypatch, configuration):
    """Pillow n'est jamais exposé sans champ signé valide ; la validation précède la transaction d'écriture."""
    ordre = []
    valider, enregistrer = signatures.valider, emargement.enregistrer_qr
    monkeypatch.setattr(signatures, "valider", lambda champ: (ordre.append("valider"), valider(champ))[1])
    monkeypatch.setattr(emargement, "enregistrer_qr", lambda *a, **k: (ordre.append("ecrire"), enregistrer(*a, **k))[1])
    assert p.poster(p.d.premier.id, "0" * 11 + "." + "0" * 64).status_code == 403
    assert ordre == []
    assert p.poster(p.d.premier.id, p.champ(p.d.premier.id)).status_code == 303
    assert ordre == ["valider", "ecrire"]


# --- 6. M10 : aucune signature ni prénom complet ; confirmation -----------------------------------


def test_parcours_complet_aucune_fuite(p, connexion, outils):
    reponses = [
        p.get(f"/e/{p.jeton}"),
        p.get(p.url_signer(p.d.premier.id)),
        p.poster(p.d.premier.id, p.champ(p.d.premier.id), signature=outils.signature_vide()),  # 400
        p.poster(p.d.premier.id, p.champ(p.d.premier.id)),  # 303
        p.get(p.url_signer(p.d.premier.id)),  # 409
        p.poster(p.d.premier.id, p.champ(p.d.second.id)),  # 403 : champ d'un autre candidat
        p.get(f"/e/{p.jeton}/confirmation"),
        p.get(f"/e/{JETON_INCONNU}"),  # 404
    ]
    assert [r.status_code for r in reponses] == [200, 200, 400, 303, 409, 403, 200, 404]
    assert LIBELLE_PREMIER in reponses[0].text and LIBELLE_PREMIER in reponses[1].text
    assert "Vous signez pour" in reponses[1].text and "Votre émargement est enregistré." in reponses[6].text
    confirmation = reponses[6].text
    assert "TESTNOM" not in confirmation and "Formation-Journal-Test" not in confirmation


def test_le_jeton_n_apparait_que_dans_les_action_et_les_liens(p, connexion):
    pages = [p.get(f"/e/{p.jeton}"), p.get(p.url_signer(p.d.premier.id))]
    assert p.poster(p.d.premier.id, p.champ(p.d.premier.id)).status_code == 303
    pages += [p.get(p.url_signer(p.d.premier.id)), p.get(f"/e/{p.jeton}/confirmation")]
    for page in pages:
        reste = re.sub(r'(action|href)="/e/' + re.escape(p.jeton) + r'[^"]*"', "", page.text)
        assert p.jeton not in reste


def test_pages_fermees_sans_nom_de_formation_ni_jeton(p, horloge_figee):
    for instant in (DEBUT - SECONDE, FIN):
        horloge_figee(instant)
        page = p.get(f"/e/{p.jeton}")
        assert page.status_code == 403
        assert p.jeton not in page.text and "Formation-Journal-Test" not in page.text


def test_confirmation_pour_tout_jeton_existant_meme_fenetre_fermee(p, horloge_figee):
    horloge_figee(FIN + timedelta(days=3))
    reponse = p.get(f"/e/{p.jeton}/confirmation")
    assert reponse.status_code == 200 and "Votre émargement est enregistré." in reponse.text


def test_mention_d_information_sur_la_liste(p):
    texte = p.get(f"/e/{p.jeton}").text
    assert "conservés 5 ans après la fin de la formation" in texte and "adressez-vous au formateur" in texte


def test_ordre_et_libelles_allonges_en_cas_d_homonymie(p, connexion):
    jacques = candidats.creer(connexion, p.d.formation.id, NOM_HOMONYME, "Jacques")
    jean = candidats.creer(connexion, p.d.formation.id, NOM_HOMONYME, "Jean")
    texte = p.get(f"/e/{p.jeton}").text
    assert "DUPONT Ja." in texte and "DUPONT Je." in texte
    assert texte.index("AUTRENOM-CANDIDAT") < texte.index("DUPONT Ja.") < texte.index("DUPONT Je.") < texte.index("TESTNOM-CANDIDAT")
    assert "Jacques" not in texte and "Jean" not in texte
    assert p.get(p.url_signer(jean.id)).status_code == 200


NOM_HOMONYME = "Dupont"


# --- 7. XSS (M5) ----------------------------------------------------------------------------------


def test_nom_piege_echappe_sur_la_liste_et_la_page_de_signature(p, connexion):
    piege = candidats.creer(connexion, p.d.formation.id, "<script>alert(1)</script>", "<b>x")
    liste = p.get(f"/e/{p.jeton}")
    signer = p.get(p.url_signer(piege.id))
    for page in (liste, signer):
        assert page.status_code == 200
        assert "&lt;SCRIPT&gt;ALERT(1)&lt;/SCRIPT&gt;" in page.text
        assert "<SCRIPT>" not in page.text and "<script>alert" not in page.text and "<b>x" not in page.text
    erreur = p.poster(piege.id, p.champ(piege.id), signature="x")
    assert erreur.status_code == 400 and "<SCRIPT>" not in erreur.text and "&lt;SCRIPT&gt;" in erreur.text


# --- 9. M14 : journaux ----------------------------------------------------------------------------


def test_journaux_sans_jeton_et_journal_d_acces_masque(p, caplog, outils):
    assert p.get(f"/e/{p.jeton}").status_code == 200
    assert p.poster(p.d.premier.id, p.champ(p.d.premier.id)).status_code == 303
    assert p.get(f"/e/{p.jeton}/confirmation").status_code == 200
    enregistrements = enregistrements_du_test(caplog)
    textes = [f"{r.name} {r.getMessage()} {r.exc_text or ''}" for r in enregistrements if r.name.split(".")[0] not in ("httpx", "httpcore")]
    assert textes and all(p.jeton not in t and p.jeton[:20] not in t for t in textes)
    acces = [r.getMessage() for r in enregistrements if r.name == "emargement.acces"]
    assert any(m.startswith("GET /e/*** 200 ") for m in acces)
    assert any(m.startswith(f"POST /e/***/candidats/{p.d.premier.id} 303 ") for m in acces)
    assert any(m.startswith("GET /e/***/confirmation 200 ") for m in acces)
    assert any(r.name == "emargement.emargement" and r.getMessage() == "Émargement enregistré (mode qr)" for r in enregistrements)


# --- 11. Concurrence au niveau HTTP ---------------------------------------------------------------


def test_deux_post_simultanes_un_303_et_un_409(p, app, connexion):
    champ = p.champ(p.d.premier.id)
    barriere = threading.Barrier(2)

    def envoyer(_):
        client = TestClient(app, base_url=URL_PUBLIQUE_TEST)
        barriere.wait()
        return client.post(
            p.url_signer(p.d.premier.id), data={"csrf": champ, "signature": CHAMP_SIGNATURE_TEST}, follow_redirects=False
        ).status_code

    with ThreadPoolExecutor(2) as pool:
        statuts = sorted(pool.map(envoyer, range(2)))
    assert statuts == [303, 409]
    assert len(instantane(connexion)) == 1


# --- Statique -------------------------------------------------------------------------------------


def test_signature_js_servi_sans_cookie(p):
    reponse = p.client.get("/static/js/signature.js")
    assert reponse.status_code == 200 and "javascript" in reponse.headers["content-type"]
    assert "set-cookie" not in reponse.headers


# --- 8. Identité et contact du responsable (X7, F39, F40, F44, M21) ---------------------------------------

BALISE_FORMAT_DETECTION = '<meta name="format-detection" content="telephone=no, email=no, address=no">'


def regler_identite(connexion, nom=NOM_FORMATEUR_ENTETE_TEST, organisme=ORGANISME_ENTETE_TEST, contact=CONTACT_DONNEES_TEST):
    parametres.modifier(connexion, nom, organisme, False, contact_donnees=contact)


def test_liste_ouverte_recoit_responsable_et_contact_exacts(p, connexion):
    regler_identite(connexion)
    reponse = p.get(f"/e/{p.jeton}")
    assert reponse.status_code == 200
    assert reponse.context["responsable"] == f"{NOM_FORMATEUR_ENTETE_TEST}, {ORGANISME_ENTETE_TEST}"
    assert reponse.context["contact"] == CONTACT_DONNEES_TEST


def test_liste_ouverte_contact_vide_donne_none_et_identite_partielle(p, connexion):
    regler_identite(connexion, nom="", contact="")
    reponse = p.get(f"/e/{p.jeton}")
    assert reponse.context["responsable"] == ORGANISME_ENTETE_TEST  # un seul champ : lui seul
    assert reponse.context["contact"] is None
    regler_identite(connexion, nom="", organisme="", contact="")
    reponse = p.get(f"/e/{p.jeton}")
    assert reponse.context["responsable"] is None and reponse.context["contact"] is None


def test_page_ferme_sans_identite_ni_lecture(p, connexion, horloge_figee, monkeypatch):
    regler_identite(connexion)
    appels = []
    monkeypatch.setattr(parametres, "lire_identite", lambda *a, **k: appels.append(1))
    for instant in (DEBUT - SECONDE, FIN):  # pas encore ouvert, puis fermé
        horloge_figee(instant)
        reponse = p.get(f"/e/{p.jeton}")
        assert reponse.status_code == 403
        assert "responsable" not in reponse.context and "contact" not in reponse.context
        assert NOM_FORMATEUR_ENTETE_TEST not in reponse.text and CONTACT_DONNEES_TEST not in reponse.text
    assert appels == []


def test_pages_de_signature_et_de_confirmation_sans_identite_ni_lecture(p, connexion, monkeypatch):
    regler_identite(connexion)
    champ = p.champ(p.d.premier.id)  # avant l'espion : la page de signature lit déjà les données du test
    appels = []
    monkeypatch.setattr(parametres, "lire_identite", lambda *a, **k: appels.append(1))
    signature = p.get(p.url_signer(p.d.premier.id))  # 37
    assert signature.status_code == 200
    envoi = p.poster(p.d.premier.id, champ)  # 38
    assert envoi.status_code == 303
    p.get(p.url_signer(p.d.premier.id))  # 409 « déjà émargé »
    confirmation = p.get(f"/e/{p.jeton}/confirmation")  # 39
    assert confirmation.status_code == 200
    for page in (signature, confirmation):
        assert "responsable" not in page.context and "contact" not in page.context
        assert NOM_FORMATEUR_ENTETE_TEST not in page.text and CONTACT_DONNEES_TEST not in page.text
    assert appels == []


def test_format_detection_et_aucun_nouveau_lien_sur_la_liste(p, connexion):
    sans = p.get(f"/e/{p.jeton}")
    regler_identite(connexion)
    avec = p.get(f"/e/{p.jeton}")
    assert BALISE_FORMAT_DETECTION in sans.text and BALISE_FORMAT_DETECTION in avec.text
    assert avec.text.count("<a") == sans.text.count("<a") == 2  # un lien par candidat, rien d'autre
    assert "mailto:" not in avec.text and "tel:" not in avec.text
