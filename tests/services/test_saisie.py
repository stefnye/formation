"""Validation des entrées (D2, D3, D4, D9) : chaque borne des deux côtés, aucune valeur dans les messages."""

from datetime import date

import pytest

from app.services import saisie
from app.services.conservation import seuil_de_purge

AUJOURD_HUI = date(2026, 12, 6)


def refuse(fonction, *arguments):
    with pytest.raises(saisie.ErreurSaisie) as erreur:
        fonction(*arguments)
    return erreur.value


class TestCreneauEtHeure:
    """Q21 : matin avant 13:00, après-midi à 12:00 ou plus tard."""

    @pytest.mark.parametrize(
        "creneau,heure",
        [("matin", "00:00"), ("matin", "09:00"), ("matin", "12:59"),
         ("apres_midi", "12:00"), ("apres_midi", "14:00"), ("apres_midi", "23:59")],
    )
    def test_acceptes(self, creneau, heure):
        assert saisie.creneau_et_heure(creneau, heure) is None

    @pytest.mark.parametrize(
        "creneau,heure,message",
        [("matin", "13:00", "Le matin doit commencer avant 13:00."),
         ("matin", "18:00", "Le matin doit commencer avant 13:00."),
         ("apres_midi", "11:59", "L'après-midi doit commencer à 12:00 ou plus tard."),
         ("apres_midi", "00:00", "L'après-midi doit commencer à 12:00 ou plus tard.")],
    )
    def test_refuses_message_exact(self, creneau, heure, message):
        erreur = refuse(saisie.creneau_et_heure, creneau, heure)
        assert erreur.champ == "heure" and erreur.message == message

    @pytest.mark.parametrize("creneau,heure", [("matin", "13:07"), ("apres_midi", "11:58")])
    def test_la_valeur_saisie_n_apparait_pas_dans_le_message(self, creneau, heure):
        assert heure not in refuse(saisie.creneau_et_heure, creneau, heure).message


class TestTexte:
    @pytest.mark.parametrize("longueur,maximum", [(200, 200), (100, 100), (1, 100)])
    def test_longueur_acceptee_a_la_borne(self, longueur, maximum):
        assert saisie.texte("a" * longueur, "nom", maximum) == "a" * longueur

    @pytest.mark.parametrize("longueur,maximum", [(201, 200), (101, 100)])
    def test_longueur_refusee_au_dela_de_la_borne(self, longueur, maximum):
        assert refuse(saisie.texte, "a" * longueur, "nom", maximum).champ == "nom"

    def test_la_longueur_est_mesuree_apres_normalisation(self):
        assert saisie.texte("  " + "a" * 100 + "   ", "nom", 100) == "a" * 100
        # 100 « a » séparés par des suites d'espaces : 199 caractères après réduction, refusés à 100.
        refuse(saisie.texte, "  ".join("a" * 60), "nom", 100)
        # « e » + accent combinant (2 points de code) devient « é » (1) : NFC avant le comptage.
        assert saisie.texte("é" * 100, "nom", 100) == "é" * 100

    @pytest.mark.parametrize("valeur", ["", "   ", "\t\n", None, 12, b"abc"])
    def test_vide_ou_non_texte_refuse(self, valeur):
        refuse(saisie.texte, valeur, "nom", 100)

    @pytest.mark.parametrize("valeur", ["a\x00b", "a\x7fb", "a\u202eb", "a\u200bb", "a\ue000b", "a\u0378b"])
    def test_caracteres_c_refuses(self, valeur):
        # contrôle, DEL, inversion bidirectionnelle, espace de largeur nulle, usage privé, non attribué
        refuse(saisie.texte, valeur, "nom", 100)

    def test_espaces_reduits(self):
        assert saisie.texte("  Jean   Pierre ", "prenom", 100) == "Jean Pierre"

    @pytest.mark.parametrize("valeur", ["a\tb", "a\x85b", "a\nb"])
    def test_autres_espaces_normalises(self, valeur):
        assert saisie.texte(valeur, "nom", 100) == "a b"

    @pytest.mark.parametrize("valeur", ["<script>", "O'Brien", 'a"b', "a&b"])
    def test_autres_caracteres_acceptes_tels_quels(self, valeur):
        assert saisie.texte(valeur, "nom", 100) == valeur

    def test_message_sans_la_valeur(self):
        for valeur, maximum in (("x" * 150 + "SECRETVALEUR", 100), ("SECRET\x00VALEUR", 100), ("", 100)):
            assert "SECRET" not in refuse(saisie.texte, valeur, "nom", maximum).message
            assert "xxxx" not in refuse(saisie.texte, valeur, "nom", maximum).message


class TestDate:
    def test_date_valide(self):
        assert saisie.date_iso("2027-01-11", "date") == date(2027, 1, 11)

    @pytest.mark.parametrize(
        "valeur",
        ["2027-1-11", "20270111", "2027-02-30", "٢٠٢٧-٠١-١١", "2027-01-11T00:00", "1999-12-31", "2100-01-01",
         "2027-01-11\n", " 2027-01-11", "", None, 20270111],
    )
    def test_dates_refusees(self, valeur):
        refuse(saisie.date_iso, valeur, "date")

    @pytest.mark.parametrize("valeur", ["", "   ", "\t", "\n"])
    def test_date_vide_ou_espaces_message_obligatoire(self, valeur):
        assert refuse(saisie.date_iso, valeur, "date").message == "Ce champ est obligatoire."

    def test_date_non_vide_invalide_garde_le_message_actuel(self):
        assert refuse(saisie.date_iso, "2027-1-11", "date").message == "La date n'est pas valide."

    def test_message_hors_bornes_unique(self):
        assert saisie.message_hors_bornes("2027-01-11", "2027-01-12") == (
            "La date doit être comprise entre le 11/01/2027 et le 12/01/2027 (dates de la formation)."
        )

    def test_bornes_acceptees(self):
        assert saisie.date_iso("2000-01-01", "d") == date(2000, 1, 1)
        assert saisie.date_iso("2099-12-31", "d") == date(2099, 12, 31)

    def test_l_expression_refuse_les_chiffres_non_ascii(self):
        # défense en profondeur : l'expression elle-même (et non seulement le calcul de date) refuse
        assert not saisie._DATE.fullmatch("٢٠٢٧-٠١-١١")


class TestHeureEtCreneau:
    @pytest.mark.parametrize("valeur", ["00:00", "23:59", "09:00", "14:30"])
    def test_heures_acceptees(self, valeur):
        assert saisie.heure(valeur) == valeur

    @pytest.mark.parametrize("valeur", ["24:00", "9:00", "09:60", "09:00:00", "０９:００", "09:00\n", "", None])
    def test_heures_refusees(self, valeur):
        refuse(saisie.heure, valeur)

    @pytest.mark.parametrize("valeur", ["", "   ", "\t"])
    def test_heure_vide_ou_espaces_message_obligatoire(self, valeur):
        assert refuse(saisie.heure, valeur).message == "Ce champ est obligatoire."

    def test_heure_non_vide_invalide_garde_le_message_actuel(self):
        assert refuse(saisie.heure, "9:00").message == "L'heure n'est pas valide."

    @pytest.mark.parametrize("valeur", ["matin", "apres_midi"])
    def test_creneaux_acceptes(self, valeur):
        assert saisie.creneau(valeur) == valeur

    @pytest.mark.parametrize("valeur", ["Matin", "après-midi", "", "apres_midi ", None])
    def test_creneaux_refuses(self, valeur):
        refuse(saisie.creneau, valeur)


class TestFormation:
    def test_formation_valide(self):
        validee = saisie.formation("  Sécurité  incendie ", "2027-01-11", "2027-01-12", AUJOURD_HUI)
        assert (validee.nom, validee.date_debut, validee.date_fin) == (
            "Sécurité incendie", date(2027, 1, 11), date(2027, 1, 12))
        assert "Sécurité" not in repr(validee)

    def test_fin_avant_debut_refusee_et_meme_jour_accepte(self):
        assert refuse(saisie.formation, "F", "2027-01-12", "2027-01-11", AUJOURD_HUI).champ == "date_fin"
        saisie.formation("F", "2027-01-11", "2027-01-11", AUJOURD_HUI)

    def test_seuil_de_purge_inclus_et_veille_refusee(self):
        seuil = seuil_de_purge(AUJOURD_HUI)
        assert seuil == date(2021, 12, 6)
        assert saisie.formation("F", "2021-12-01", seuil.isoformat(), AUJOURD_HUI).date_fin == seuil
        erreur = refuse(saisie.formation, "F", "2021-12-01", "2021-12-05", AUJOURD_HUI)
        assert erreur.champ == "date_fin" and "supprimée immédiatement" in erreur.message

    def test_le_seuil_suit_la_date_du_jour_fournie(self):
        # Si le seuil était figé ou calculé avec une autre date, l'un des deux appels échouerait.
        saisie.formation("F", "2021-12-01", "2022-06-01", date(2027, 6, 1))
        refuse(saisie.formation, "F", "2021-12-01", "2022-05-31", date(2027, 6, 1))

    def test_valeurs_invalides_propagees(self):
        refuse(saisie.formation, "", "2027-01-11", "2027-01-12", AUJOURD_HUI)
        refuse(saisie.formation, "F", "2027-1-11", "2027-01-12", AUJOURD_HUI)
        refuse(saisie.formation, "F", "2027-01-11", "2100-01-01", AUJOURD_HUI)


class TestConfirmation:
    def test_oui_accepte(self):
        assert saisie.confirmation("oui") is True

    @pytest.mark.parametrize("valeur", [None, "", "1", "Oui", "on", "oui "])
    def test_autres_valeurs_refusees(self, valeur):
        refuse(saisie.confirmation, valeur)


class TestTexteFacultatif:
    """F12 : même normalisation que `texte`, chaîne vide permise."""

    @pytest.mark.parametrize("valeur", ["", "   ", "\t \n"])
    def test_vide_permis(self, valeur):
        assert saisie.texte_facultatif(valeur, "organisme", 200) == ""

    def test_nfc_et_espaces(self):
        assert saisie.texte_facultatif("  Rémi   Durand ", "nom_formateur", 120) == "Rémi Durand"

    @pytest.mark.parametrize("maximum", [120, 200])
    def test_bornes_apres_normalisation(self, maximum):
        assert saisie.texte_facultatif("a" * maximum, "x", maximum) == "a" * maximum
        assert saisie.texte_facultatif("  " + "a" * maximum + "  ", "x", maximum) == "a" * maximum
        erreur = refuse(saisie.texte_facultatif, "a" * (maximum + 1), "x", maximum)
        assert erreur.champ == "x" and str(maximum) in erreur.message
        # l'accent combinant se compose avant le compte : 120 « é » décomposés = 120 caractères, pas 240
        assert saisie.texte_facultatif("é" * maximum, "x", maximum) == "é" * maximum

    @pytest.mark.parametrize("interdit", ["\x00", "\x7f", "\u202e", "\u200b", "\x1b"])
    def test_categories_c_refusees(self, interdit):
        valeur = f"Nom{interdit}piégé"
        erreur = refuse(saisie.texte_facultatif, valeur, "organisme", 200)
        assert erreur.champ == "organisme" and "non autorisé" in erreur.message
        assert "piégé" not in erreur.message and interdit not in erreur.message

    @pytest.mark.parametrize("valeur", [None, 12, b"abc", ["a"]])
    def test_non_chaine_refusee(self, valeur):
        refuse(saisie.texte_facultatif, valeur, "organisme", 200)
