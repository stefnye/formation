"""Modèle des images d'en-tête (X5 ; F33) : une ligne par nature, dimensions sans octets, `repr` sans octets."""

import sqlite3
from io import BytesIO

import pytest
from PIL import Image

from app.modeles import images_entete
from app.services.images_entete import ImageValidee, valider


def _image(couleur="red", taille=(64, 48)) -> ImageValidee:
    sortie = BytesIO()
    Image.new("RGB", taille, couleur).save(sortie, format="PNG")
    return valider(sortie.getvalue())


def test_enregistrer_deux_fois_la_meme_nature_garde_une_ligne_la_seconde_image(connexion):
    premiere, seconde = _image("red", (64, 48)), _image("blue", (100, 30))
    images_entete.enregistrer(connexion, "logo", premiere)
    images_entete.enregistrer(connexion, "logo", seconde)
    assert connexion.execute("SELECT count(*) FROM images_entete").fetchone()[0] == 1
    assert images_entete.lire_png(connexion, "logo") == seconde.png != premiere.png
    assert images_entete.presentes(connexion) == {"logo": (100, 30)}
    assert not connexion.in_transaction


def test_les_deux_natures_sont_independantes(connexion):
    images_entete.enregistrer(connexion, "logo", _image("red", (64, 48)))
    images_entete.enregistrer(connexion, "cachet", _image("blue", (40, 40)))
    assert images_entete.presentes(connexion) == {"logo": (64, 48), "cachet": (40, 40)}
    assert images_entete.supprimer(connexion, "logo") is True
    assert images_entete.presentes(connexion) == {"cachet": (40, 40)}


def test_supprimer_present_vrai_absent_faux(connexion):
    images_entete.enregistrer(connexion, "cachet", _image())
    assert images_entete.supprimer(connexion, "cachet") is True
    assert images_entete.supprimer(connexion, "cachet") is False
    assert images_entete.lire_png(connexion, "cachet") is None
    assert not connexion.in_transaction


def test_lire_png_absent_et_octets_exacts(connexion):
    assert images_entete.lire_png(connexion, "logo") is None
    image = _image()
    images_entete.enregistrer(connexion, "logo", image)
    lu = images_entete.lire_png(connexion, "logo")
    assert type(lu) is bytes and lu == image.png


def test_presentes_ne_lit_jamais_la_colonne_png(connexion):
    images_entete.enregistrer(connexion, "logo", _image())
    requetes: list[str] = []
    connexion.set_trace_callback(requetes.append)
    assert images_entete.presentes(connexion) == {"logo": (64, 48)}
    connexion.set_trace_callback(None)
    selections = [r for r in requetes if r.lstrip().upper().startswith("SELECT")]
    assert selections, "aucune requête observée : l'espion ne voit rien"
    assert all("png" not in r.lower() and "*" not in r for r in selections)


def test_nature_inconnue_refusee_sans_rien_ecrire(connexion):
    for appel in (
        lambda: images_entete.enregistrer(connexion, "photo", _image()),
        lambda: images_entete.supprimer(connexion, "photo"),
        lambda: images_entete.lire_png(connexion, "logo' OR '1'='1"),
    ):
        with pytest.raises(ValueError):
            appel()
    assert connexion.execute("SELECT count(*) FROM images_entete").fetchone()[0] == 0
    assert not connexion.in_transaction


def test_echec_d_ecriture_annule_et_garde_l_ancienne_image(connexion):
    ancienne = _image("red")
    images_entete.enregistrer(connexion, "logo", ancienne)
    with pytest.raises(sqlite3.IntegrityError):  # dimensions hors du CHECK : le remplacement échoue en entier
        images_entete.enregistrer(connexion, "logo", ImageValidee(ancienne.png + b"x", 601, 10))
    assert not connexion.in_transaction
    assert images_entete.lire_png(connexion, "logo") == ancienne.png
    assert images_entete.presentes(connexion) == {"logo": (64, 48)}


def test_repr_de_l_image_validee_sans_octets():
    image = _image()
    assert repr(image) == "ImageValidee(largeur=64, hauteur=48)"
    assert str(image.png[:20]) not in repr(image)
    assert images_entete.ImageValidee is ImageValidee
