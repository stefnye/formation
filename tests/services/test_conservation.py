from datetime import date, timedelta

import pytest

from app.services import conservation


@pytest.mark.parametrize(
    "aujourd_hui,attendu",
    [
        (date(2026, 12, 6), date(2021, 12, 6)),
        (date(2028, 2, 29), date(2023, 2, 28)),
        (date(2025, 3, 1), date(2020, 3, 1)),
        (date(2024, 2, 29), date(2019, 2, 28)),
    ],
)
def test_seuil_de_purge(aujourd_hui, attendu):
    assert conservation.seuil_de_purge(aujourd_hui) == attendu


def test_duree_constante():
    assert conservation.DUREE_CONSERVATION_ANS == 5


class TestEcheance:
    """G2 : premier jour J tel que `date_fin < seuil_de_purge(J)`."""

    def test_exhaustif_2000_2099(self):
        jour = date(2000, 1, 1)
        verifies = 0
        while jour <= date(2099, 12, 31):
            e = conservation.echeance(jour)
            # J est bien le premier jour de suppression : la veille encore conservée, J supprimée.
            assert conservation.seuil_de_purge(e - timedelta(days=1)) <= jour < conservation.seuil_de_purge(e), jour
            verifies += 1
            jour += timedelta(days=1)
        assert verifies == 36525

    @pytest.mark.parametrize(
        "date_fin,attendu",
        [
            (date(2023, 2, 28), date(2028, 3, 1)),  # la formule naïve donnerait le 29/02/2028
            (date(2024, 2, 29), date(2029, 3, 1)),
            (date(2021, 12, 16), date(2026, 12, 17)),
        ],
    )
    def test_cas_nommes(self, date_fin, attendu):
        assert conservation.echeance(date_fin) == attendu


class _Formation:
    def __init__(self, nom, date_fin):
        self.nom = nom
        self.date_fin = date_fin


AUJOURD_HUI = date(2026, 12, 17)


def _fin_pour_echeance(jours: int) -> str:
    """Date de fin dont l'échéance tombe `jours` jours après AUJOURD_HUI (cherchée avec `echeance`, pas recopiée)."""
    cible = AUJOURD_HUI + timedelta(days=jours)
    candidate = date(cible.year - 5, cible.month, 15)
    for decalage in range(-20, 21):
        d = candidate + timedelta(days=decalage)
        if conservation.echeance(d) == cible:
            return d.isoformat()
    raise AssertionError("aucune date de fin pour cette échéance")


class TestFormationsARappeler:
    def test_j_moins_30_rappelee_j_moins_31_non(self):
        formations = [_Formation("A", _fin_pour_echeance(30)), _Formation("B", _fin_pour_echeance(31))]
        rappels = conservation.formations_a_rappeler(formations, AUJOURD_HUI, 30)
        assert [r.nom for r in rappels] == ["A"]
        assert rappels[0].echeance == AUJOURD_HUI + timedelta(days=30) and rappels[0].atteinte is False

    @pytest.mark.parametrize("jours", [0, -1, -400])
    def test_echeance_atteinte_ou_passee_marquee_aujourd_hui(self, jours):
        rappels = conservation.formations_a_rappeler([_Formation("A", _fin_pour_echeance(jours))], AUJOURD_HUI, 30)
        assert len(rappels) == 1 and rappels[0].atteinte is True

    def test_avant_l_echeance_non_atteinte(self):
        rappels = conservation.formations_a_rappeler([_Formation("A", _fin_pour_echeance(1))], AUJOURD_HUI, 30)
        assert rappels[0].atteinte is False

    @pytest.mark.parametrize("rappel_jours", [1, 180])
    def test_rappel_jours_a_la_borne(self, rappel_jours):
        formations = [_Formation("A", _fin_pour_echeance(rappel_jours)), _Formation("B", _fin_pour_echeance(rappel_jours + 1))]
        assert [r.nom for r in conservation.formations_a_rappeler(formations, AUJOURD_HUI, rappel_jours)] == ["A"]

    def test_tri_par_echeance_puis_nom_et_echeance_exacte(self):
        formations = [
            _Formation("Z", _fin_pour_echeance(5)),
            _Formation("B", _fin_pour_echeance(10)),
            _Formation("A", _fin_pour_echeance(10)),
            _Formation("M", _fin_pour_echeance(2)),
        ]
        rappels = conservation.formations_a_rappeler(formations, AUJOURD_HUI, 30)
        assert [r.nom for r in rappels] == ["M", "Z", "A", "B"]

    def test_utilise_echeance_pas_la_formule_naive(self):
        # 2023-02-28 : échéance réelle 2028-03-01 (la formule naïve donnerait le 29/02/2028).
        rappels = conservation.formations_a_rappeler([_Formation("A", "2023-02-28")], date(2028, 2, 20), 30)
        assert rappels[0].echeance == date(2028, 3, 1)

    def test_aucune_formation(self):
        assert conservation.formations_a_rappeler([], AUJOURD_HUI, 30) == []

    def test_repr_sans_le_nom(self):
        rappel = conservation.formations_a_rappeler([_Formation("Nom-Secret-Rappel", "2021-12-16")], AUJOURD_HUI, 30)[0]
        assert "Nom-Secret-Rappel" not in repr(rappel)
