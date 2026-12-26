"""Questionnaire, validation et synthèse de l'évaluation (M40). `hygiene_sortie` : `tests/services/conftest.py`."""

import dataclasses
import unicodedata

import pytest

from app.modeles.evaluations import ReponseEnregistree, ReponseEvaluation
from app.services import evaluation
from app.services.evaluation import ERREUR_GENERALE, QUESTIONNAIRE_V1, synthese, valider
from tests.conftest import PRECISION_TEST, REMARQUE_TEST

CODES_NOTES = [f"note_{lettre}" for lettre in "abcdefghij"]
CODES_TEXTES = [("suite_precision", 500), ("remarques", 2000)]
CARACTERES_REFUSES = [
    chr(c)
    for c in [
        *range(0x20),
        *range(0x7F, 0xA0),
        *range(0x202A, 0x202F),
        *range(0x2066, 0x206A),
        0xD800,
        0xDFFF,
    ]
    if c != 0x0A
]


def _champs(code, valeur):
    """Un envoi valide portant `valeur` dans le champ `code`."""
    champs = [(code, valeur)]
    if code == "suite_precision":
        champs.append(("suite", "oui"))
    return champs


# --- questionnaire ---


def test_questionnaire_v1_codes_libelles_et_ordre_exacts():
    lu = [(bloc.titre, [(q.code, q.lettre, q.libelle) for q in bloc.questions]) for bloc in QUESTIONNAIRE_V1]
    assert lu == [
        (
            "Nous aimerions savoir",
            [
                ("suite", "", "Souhaitez-vous une suite à cette formation ?"),
                ("suite_precision", "", "Si oui, laquelle ? Si non, pourquoi ?"),
            ],
        ),
        ("Satisfaction générale", [("satisfaction", "", "Êtes-vous satisfait de la formation ?")]),
        (
            "Module de formation — Pédagogie et transférabilité",
            [
                ("note_a", "A", "Animation (prestation du formateur)"),
                ("note_b", "B", "Documentation remise"),
                ("note_c", "C", "Intérêt du contenu du programme"),
                ("note_d", "D", "Conformité aux objectifs annoncés"),
                ("note_e", "E", "Réponses aux attentes personnelles"),
                ("note_f", "F", "Utilité professionnelle proche ou future"),
                ("note_g", "G", "Qualité des matériels et outils"),
            ],
        ),
        (
            "Module de formation — Accueil et structure",
            [
                ("note_h", "H", "Structure d'accueil"),
                ("note_i", "I", "Équipement et confort des locaux"),
                ("note_j", "J", "Information dans le centre de formation"),
            ],
        ),
        ("Remarques et suggestions", [("remarques", "", "Remarques et suggestions")]),
    ]


def test_questionnaire_v1_echelles():
    questions = {q.code: q for q in evaluation.QUESTIONS}
    paires = {code: [(c.valeur, c.libelle) for c in q.choix] for code, q in questions.items()}
    assert paires["suite"] == [("oui", "Oui"), ("non", "Non")]
    assert paires["satisfaction"] == [
        ("1", "Pas du tout satisfait"),
        ("2", "Pas satisfait"),
        ("3", "Moyennement satisfait"),
        ("4", "Satisfait"),
        ("5", "Très satisfait"),
    ]
    critere = [
        ("1", "Pas du tout satisfaisant"),
        ("2", "Pas satisfaisant"),
        ("3", "Moyennement satisfaisant"),
        ("4", "Satisfaisant"),
        ("5", "Très satisfaisant"),
    ]
    for code in CODES_NOTES[:7]:
        assert paires[code] == critere, code
    for code in CODES_NOTES[7:]:
        assert paires[code] == [*critere, ("0", "Sans objet")], code
    assert {c: q.longueur_max for c, q in questions.items() if not q.choix} == dict(CODES_TEXTES)


def test_les_codes_sont_exactement_les_champs_de_la_reponse():
    assert [q.code for q in evaluation.QUESTIONS] == [f.name for f in dataclasses.fields(ReponseEvaluation)]


# --- validation : choix ---


def test_reponse_complete():
    champs = [("suite", "non"), ("suite_precision", PRECISION_TEST), ("satisfaction", "5")]
    champs += [(code, str(1 + rang % 5)) for rang, code in enumerate(CODES_NOTES[:7])]
    champs += [("note_h", "0"), ("note_i", "1"), ("note_j", "5"), ("remarques", REMARQUE_TEST)]
    resultat = valider(champs)
    assert resultat.erreurs == {}
    assert resultat.valeurs == dict(champs)
    assert resultat.reponse == ReponseEvaluation(
        "non", PRECISION_TEST, 5, 1, 2, 3, 4, 5, 1, 2, 0, 1, 5, REMARQUE_TEST
    )


@pytest.mark.parametrize(
    ("code", "valeur", "attendu"),
    [
        ("suite", "oui", "oui"),
        ("satisfaction", "1", 1),
        *[(code, "5", 5) for code in CODES_NOTES],
        *[(code, "0", 0) for code in CODES_NOTES[7:]],
    ],
)
def test_une_seule_reponse_suffit_et_les_champs_absents_sont_sans_reponse(code, valeur, attendu):
    resultat = valider([(code, valeur)])
    assert resultat.erreurs == {}
    vide = ReponseEvaluation(None, "", None, *[None] * 10, "")
    assert resultat.reponse == dataclasses.replace(vide, **{code: attendu})


@pytest.mark.parametrize(
    ("code", "valeur"),
    [
        ("suite", "Oui"),
        ("suite", "peut-être"),
        ("satisfaction", "0"),
        ("satisfaction", "6"),
        ("satisfaction", " 4"),
        ("satisfaction", "4\n"),
        ("satisfaction", "04"),
        ("satisfaction", "\u0664"),  # chiffre arabe-indien
        *[(code, "0") for code in CODES_NOTES[:7]],
        *[(code, "6") for code in CODES_NOTES],
        ("note_h", "-1"),
    ],
)
def test_valeur_hors_liste_refusee_sur_son_champ(code, valeur):
    resultat = valider([(code, valeur), ("remarques", "Bien")])
    assert resultat.reponse is None
    assert resultat.erreurs == {code: evaluation.MESSAGE_CHOIX_INVALIDE}
    assert resultat.valeurs == {code: valeur, "remarques": "Bien"}


@pytest.mark.parametrize(
    "champs",
    [
        [],
        [("suite", ""), ("satisfaction", ""), ("remarques", ""), ("suite_precision", "")],
        [("remarques", "   \r\n \n ")],
        [("remarques", "\u3000\u00a0")],
    ],
)
def test_aucune_reponse(champs):
    resultat = valider(champs)
    assert resultat.reponse is None
    assert resultat.erreurs == {ERREUR_GENERALE: evaluation.MESSAGE_AUCUNE_REPONSE}


def test_texte_blanc_seul_enregistre_vide():
    resultat = valider([("satisfaction", "4"), ("remarques", " \n "), ("suite_precision", "  ")])
    assert resultat.erreurs == {}
    assert (resultat.reponse.remarques, resultat.reponse.suite_precision) == ("", "")


@pytest.mark.parametrize("champs", [[], [("suite", "")]])
def test_precision_sans_oui_ni_non(champs):
    resultat = valider([*champs, ("suite_precision", PRECISION_TEST), ("satisfaction", "4")])
    assert resultat.reponse is None
    assert resultat.erreurs == {"suite_precision": "Choisissez Oui ou Non avant de préciser."}
    assert resultat.valeurs["suite_precision"] == PRECISION_TEST


def test_precision_avec_suite_invalide_un_seul_message():
    resultat = valider([("suite", "bof"), ("suite_precision", "car")])
    assert resultat.erreurs == {"suite": evaluation.MESSAGE_CHOIX_INVALIDE}


@pytest.mark.parametrize(
    "en_trop",
    [
        ("note_k", "1"),
        ("candidat", "1"),
        ("champ_formulaire", "x"),
        ("id", "1"),
        ("formation_id", "1"),
        ("", ""),
        ("satisfaction", "4"),  # répété à l'identique
        ("satisfaction", "1"),  # répété avec une autre valeur
        ("satisfaction", ""),
    ],
)
def test_champ_inconnu_ou_repete_refuse(en_trop):
    resultat = valider([("satisfaction", "4"), en_trop])
    assert resultat.reponse is None
    assert resultat.erreurs == {ERREUR_GENERALE: evaluation.MESSAGE_FORMULAIRE_INVALIDE}
    assert resultat.valeurs == {"satisfaction": "4"}  # première valeur, aucun champ inconnu


def test_les_messages_ne_reprennent_ni_la_saisie_ni_le_nom_recu():
    resultat = valider(
        [("CHAMP-HOSTILE", "x"), ("suite", "VALEUR-HOSTILE"), ("remarques", "TEXTE-HOSTILE\u202e")]
    )
    assert len(resultat.erreurs) == 3
    assert not any("HOSTILE" in texte for paire in resultat.erreurs.items() for texte in paire)


# --- validation : textes libres (M40) ---


@pytest.mark.parametrize(("code", "maximum"), CODES_TEXTES)
@pytest.mark.parametrize("caractere", CARACTERES_REFUSES, ids=lambda c: f"U+{ord(c):04X}")
def test_chaque_caractere_refuse_seul(code, maximum, caractere):
    saisie = f"avant{caractere}après"
    resultat = valider(_champs(code, saisie))
    assert resultat.reponse is None
    assert resultat.erreurs == {code: evaluation.MESSAGE_CARACTERE_INTERDIT}
    # La saisie est conservée ; seul un substitut isolé, impossible à encoder, est remplacé.
    attendu = "avant\ufffdaprès" if 0xD800 <= ord(caractere) <= 0xDFFF else saisie
    assert resultat.valeurs[code] == attendu


@pytest.mark.parametrize("caractere", ["\n", " ", "~", "\u00a0", "\u2029", "\u202f", "\u2065", "\u206a", "é", "😀"])
def test_caracteres_voisins_admis(caractere):
    resultat = valider([("remarques", f"a{caractere}b")])
    assert resultat.erreurs == {}
    assert resultat.reponse.remarques == unicodedata.normalize("NFC", f"a{caractere}b")


@pytest.mark.parametrize(("code", "maximum"), CODES_TEXTES)
def test_longueur_maximale_et_un_de_plus(code, maximum):
    admis = valider(_champs(code, "é" * maximum))
    assert admis.erreurs == {}
    assert getattr(admis.reponse, code) == "é" * maximum
    refuse = valider(_champs(code, "é" * (maximum + 1)))
    assert refuse.reponse is None
    assert refuse.erreurs == {code: f"Raccourcissez ce texte : {maximum} caractères au plus."}
    assert refuse.valeurs[code] == "é" * (maximum + 1)


def test_longueurs_de_valeur():
    assert (evaluation.LONGUEUR_PRECISION, evaluation.LONGUEUR_REMARQUES) == (500, 2000)


@pytest.mark.parametrize(("code", "maximum"), CODES_TEXTES)
def test_longueur_comptee_apres_normalisation(code, maximum):
    """NFD (2 points de code par lettre) et `\\r\\n` : trop longs tels que reçus, admis une fois normalisés."""
    saisie = "e\u0301\r\n" * (maximum // 2)
    resultat = valider(_champs(code, saisie))
    assert resultat.erreurs == {}
    assert getattr(resultat.reponse, code) == "é\n" * (maximum // 2)
    assert resultat.valeurs[code] == saisie  # conservée, non normalisée


def test_2000_caracteres_avec_des_fins_de_ligne_windows():
    resultat = valider([("remarques", "a\r\n" * 1000)])
    assert resultat.erreurs == {}
    assert resultat.reponse.remarques == "a\n" * 1000
    assert "remarques" in valider([("remarques", "a\r\n" * 1000 + "b")]).erreurs


def test_nfc_qui_allonge_un_texte_compte_apres():
    # U+0344 devient deux points de code en NFC : 500 reçus, 1 000 à enregistrer.
    resultat = valider(_champs("suite_precision", "\u0344" * 500))
    assert resultat.erreurs == {"suite_precision": evaluation.MESSAGE_TEXTE_TROP_LONG.format(maximum=500)}


def test_un_texte_non_blanc_n_est_pas_rogne():
    assert valider([("remarques", "  Bien.\n")]).reponse.remarques == "  Bien.\n"


@pytest.mark.parametrize(
    "hostile",
    [
        "\x00" * 10,
        "\ud800",
        "\udfff\ud800",
        "a" * (1024 * 1024),
        "a\u0301\u0316" * 30_000,
        "\u202e",
        "\r",
        "\n\r",
        "\ufeff\ufffe\uffff\U0010ffff",
        "<script>alert(1)</script>",
        "%00{0}{maximum}",
        None,
        b"octets",
        object(),
    ],
    ids=lambda h: type(h).__name__,
)
def test_aucune_exception_sur_une_entree_arbitraire(hostile):
    codes = [q.code for q in evaluation.QUESTIONS]
    for champs in ([(code, hostile)] for code in codes):
        resultat = valider(champs)
        for texte in resultat.valeurs.values():
            texte.encode("utf-8")  # réaffichable
        if resultat.reponse is not None:
            resultat.reponse.remarques.encode("utf-8")  # enregistrable
    valider([(code, hostile) for code in codes])


def test_le_repr_ne_montre_pas_la_saisie():
    resultat = valider([("suite", "oui"), ("suite_precision", PRECISION_TEST), ("remarques", REMARQUE_TEST)])
    assert "distinctive" not in repr(resultat)
    assert "distinctive" not in repr(synthese([_enregistree(1, remarques=REMARQUE_TEST)]))


# --- synthèse ---


def _enregistree(rang, **valeurs):
    base = dict.fromkeys([f.name for f in dataclasses.fields(ReponseEvaluation)])
    base.update(suite_precision="", remarques="")
    base.update(valeurs)
    return ReponseEnregistree(id=rang.to_bytes(16, "big"), **base)


def _jeu():
    # satisfaction : 1, 3, 3, 4, 5, sans réponse -> 2 satisfaits sur 5, moyenne 16 / 5
    # note_h : 0, 0, 5, 3, sans réponse, sans réponse -> 1 satisfait sur 2, moyenne 4
    return [
        _enregistree(1, suite="oui", satisfaction=1, note_h=0, remarques="zèbre"),
        _enregistree(2, suite="oui", satisfaction=3, note_h=0, remarques="Banane", suite_precision="b"),
        _enregistree(3, suite="non", satisfaction=3, note_h=5, remarques="abricot"),
        _enregistree(4, satisfaction=4, note_h=3, remarques="banane", suite_precision="A"),
        _enregistree(5, satisfaction=5),
        _enregistree(6, remarques="Banane"),
    ]


def test_synthese_repartitions_taux_et_moyenne():
    resultat = synthese(_jeu())
    assert resultat.nombre_reponses == 6
    assert list(resultat.questions) == ["suite", "satisfaction", *CODES_NOTES]

    satisfaction = resultat.questions["satisfaction"]
    assert list(satisfaction.repartition.items()) == [("1", 1), ("2", 0), ("3", 2), ("4", 1), ("5", 1)]
    assert (satisfaction.sans_reponse, satisfaction.exprimees) == (1, 5)
    assert satisfaction.taux_satisfaction == pytest.approx(2 / 5)
    assert satisfaction.moyenne == pytest.approx(16 / 5)

    accueil = resultat.questions["note_h"]
    assert list(accueil.repartition.items()) == [("1", 0), ("2", 0), ("3", 1), ("4", 0), ("5", 1), ("0", 2)]
    assert (accueil.sans_reponse, accueil.exprimees) == (2, 2)
    assert accueil.taux_satisfaction == pytest.approx(0.5)
    assert accueil.moyenne == pytest.approx(4.0)

    suite = resultat.questions["suite"]
    assert suite.repartition == {"oui": 2, "non": 1}
    assert (suite.sans_reponse, suite.exprimees) == (3, 3)
    assert suite.taux_satisfaction is None and suite.moyenne is None


def test_synthese_sans_reponse_exprimee_ni_taux_ni_moyenne():
    resultat = synthese([_enregistree(1, note_i=0)])
    for code in ("note_a", "note_i"):
        assert resultat.questions[code].exprimees == 0
        assert resultat.questions[code].taux_satisfaction is None
        assert resultat.questions[code].moyenne is None


def test_synthese_vide():
    resultat = synthese([])
    assert resultat.nombre_reponses == 0
    assert resultat.textes == {"suite_precision": (), "remarques": ()}
    assert all(sum(q.repartition.values()) == 0 and q.moyenne is None for q in resultat.questions.values())


def test_synthese_textes_tries_sans_vides_ni_dedoublonnage():
    textes = synthese(_jeu()).textes
    assert textes == {
        "suite_precision": ("A", "b"),
        "remarques": ("abricot", "Banane", "Banane", "banane", "zèbre"),
    }


def test_synthese_independante_de_l_ordre_recu():
    jeu = _jeu()
    assert synthese(jeu[::-1]) == synthese(jeu) == synthese(jeu[3:] + jeu[:3])


# --- petit effectif (M46) ---


def test_seuil_et_message_du_petit_effectif():
    assert evaluation.SEUIL_PETIT_EFFECTIF == 3
    assert evaluation.MESSAGE_PETIT_EFFECTIF == (
        "Peu de réponses : leurs auteurs peuvent être reconnus. Utilisez ces résultats avec discrétion."
    )
