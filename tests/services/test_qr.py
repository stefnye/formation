"""Jetons et image du QR code."""

import re
import secrets
import xml.etree.ElementTree as ET

import qrcode

from app.services import qr
from tests.conftest import URL_PUBLIQUE_TEST

MOTIF = re.compile(r"[A-Za-z0-9_-]{43}")


def test_nouveau_jeton_utilise_32_octets(monkeypatch):
    appels = []
    reel = secrets.token_urlsafe
    monkeypatch.setattr(secrets, "token_urlsafe", lambda *a, **k: appels.append((a, k)) or reel(*a, **k))
    qr.nouveau_jeton()
    assert appels == [((32,), {})]


def test_jeton_43_caracteres_et_distincts():
    jetons = {qr.nouveau_jeton() for _ in range(1000)}
    assert len(jetons) == 1000
    assert all(MOTIF.fullmatch(j) for j in jetons)


def test_url_evaluation_chemin_distinct_de_l_emargement():
    jeton = "B" * 43
    assert qr.url_evaluation("https://ex.test", jeton) == f"https://ex.test/ev/{jeton}"


def test_url_emargement():
    jeton = "A" * 43
    assert qr.url_emargement("https://emargement.example", jeton) == f"https://emargement.example/e/{jeton}"
    assert qr.url_emargement(URL_PUBLIQUE_TEST, jeton) == f"{URL_PUBLIQUE_TEST}/e/{jeton}"


def test_svg_encode_exactement_l_url_avec_correction_m(monkeypatch):
    donnees, corrections = [], []
    ajout = qrcode.QRCode.add_data
    init = qrcode.QRCode.__init__

    def espion_ajout(self, data, *a, **k):
        donnees.append(data)
        return ajout(self, data, *a, **k)

    def espion_init(self, *a, **k):
        corrections.append(k.get("error_correction"))
        return init(self, *a, **k)

    monkeypatch.setattr(qrcode.QRCode, "add_data", espion_ajout)
    monkeypatch.setattr(qrcode.QRCode, "__init__", espion_init)
    url = qr.url_emargement(URL_PUBLIQUE_TEST, qr.nouveau_jeton())
    qr.svg(url)
    assert donnees == [url]
    assert corrections == [qrcode.constants.ERROR_CORRECT_M]


def test_svg_valide_et_inerte():
    contenu = qr.svg(qr.url_emargement(URL_PUBLIQUE_TEST, qr.nouveau_jeton()))
    racine = ET.fromstring(contenu)  # noqa: S314 - SVG produit par l'application dans le test, jamais une donnée extérieure
    assert racine.tag.endswith("svg")
    texte = contenu.decode("utf-8").lower()
    assert "<script" not in texte and "href" not in texte
    for element in racine.iter():
        assert not [a for a in element.attrib if a.lower().startswith("on")]
        assert "http" not in "".join(element.attrib.values()).lower()


def test_deux_urls_deux_svg():
    assert qr.svg(qr.url_emargement(URL_PUBLIQUE_TEST, "A" * 43)) != qr.svg(qr.url_emargement(URL_PUBLIQUE_TEST, "B" * 43))
