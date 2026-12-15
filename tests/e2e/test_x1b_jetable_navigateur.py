"""JETABLE (X1b, à supprimer) : envoi multipart réel en Chromium."""
import io

import pytest

pytest.importorskip("playwright.sync_api")
from PIL import Image

from tests.e2e.conftest import connecter_en_mode_normal

pytestmark = pytest.mark.navigateur


def png(taille, couleur, bruit=False):
    sortie = io.BytesIO()
    if bruit:
        import random
        a = random.Random(1)
        Image.frombytes("RGB", taille, bytes(a.randrange(256) for _ in range(taille[0] * taille[1] * 3))).save(sortie, "PNG")
    else:
        Image.new("RGB", taille, couleur).save(sortie, "PNG")
    return sortie.getvalue()


def test_envoi_multipart_reel(page, site, tmp_path):
    connecter_en_mode_normal(page, site)
    posts = []
    page.on("request", lambda r: posts.append(r) if r.method == "POST" else None)
    reponses = []
    page.on("response", lambda r: reponses.append((r.request.method, r.url, r.status)) if r.request.method == "POST" else None)
    page.goto(f"{site.origine}/formateur/parametres")
    page.get_by_label("Numéro de déclaration d'activité").fill("11 75 12345 75")
    page.get_by_label("Contact pour les données personnelles").fill("x@exemple.invalid")
    page.get_by_label("Imprimer le cachet sur les feuilles").check()
    page.get_by_role("button", name="Enregistrer").click()
    page.wait_for_url("**/formateur/parametres?enregistre=1")
    assert page.get_by_label("Numéro de déclaration d'activité").input_value() == "11 75 12345 75"
    assert page.get_by_label("Imprimer le cachet sur les feuilles").is_checked()

    fichier = tmp_path / "photo-cachet.png"
    fichier.write_bytes(png((300, 150), "navy"))
    page.set_input_files("#fichier-logo", str(fichier))
    page.get_by_role("button", name="Envoyer le logo").click()
    page.wait_for_url("**/formateur/parametres?enregistre=1")
    post = [r for r in posts if r.url.endswith("/images/logo")][0]
    assert post.all_headers()["origin"] == site.origine
    assert "multipart/form-data" in post.all_headers()["content-type"]
    assert [x for x in reponses if x[1].endswith("/images/logo")][0][2] == 303
    assert not [x for x in reponses if x[2] == 403]
    assert page.evaluate("document.querySelector('img[alt=\"Logo enregistré\"]').naturalWidth") > 0

    # JPEG pour le cachet
    j = tmp_path / "c.jpg"
    Image.new("RGB", (100, 100), "red").save(j, "JPEG")
    page.set_input_files("#fichier-cachet", str(j))
    page.get_by_role("button", name="Envoyer le cachet").click()
    page.wait_for_url("**/formateur/parametres?enregistre=1")
    assert page.evaluate("document.querySelector('img[alt=\"Cachet enregistré\"]').naturalWidth") > 0

    # 450 Kio : message de la route
    gros = tmp_path / "gros.png"
    gros.write_bytes(b"\x89PNG\r\n\x1a\n" + bytes(450 * 1024))
    page.set_input_files("#fichier-logo", str(gros))
    page.get_by_role("button", name="Envoyer le logo").click()
    page.get_by_role("alert").wait_for()
    assert "L'image dépasse 400 Kio." in page.get_by_role("alert").inner_text()

    # sans fichier choisi
    page.get_by_role("button", name="Envoyer le cachet").click()
    page.get_by_role("alert").wait_for()
    assert "Choisissez un fichier." in page.get_by_role("alert").inner_text()

    # suppression
    page.get_by_role("button", name="Supprimer le logo").click()
    page.wait_for_url("**/formateur/parametres?enregistre=1")
    assert page.locator('img[alt="Logo enregistré"]').count() == 0
    assert page.locator('img[alt="Cachet enregistré"]').count() == 1

    # 600 Kio : observation sans contournement
    enorme = tmp_path / "enorme.png"
    enorme.write_bytes(b"\x89PNG\r\n\x1a\n" + bytes(600 * 1024))
    page.set_input_files("#fichier-logo", str(enorme))
    evenements = []
    page.on("requestfailed", lambda r: evenements.append(("requestfailed", r.failure)))
    page.get_by_role("button", name="Envoyer le logo").click()
    page.wait_for_timeout(1500)
    print("OBSERVE_600KIO", page.url, evenements, [x for x in reponses if x[1].endswith("/images/logo")][-1], page.locator("body").inner_text()[:120].replace("\n", " | "))
