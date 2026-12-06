from datetime import date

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
