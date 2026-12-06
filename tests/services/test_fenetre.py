"""Fenêtre du QR (M7) : déterministe, aux secondes près."""

from datetime import date, datetime, timedelta, timezone

import pytest

from app.services import fenetre

UTC = timezone.utc


@pytest.mark.parametrize("tolerance", [0, 15, 30])
def test_bornes_hiver(tolerance):
    debut, fin = fenetre.fenetre_qr(date(2027, 1, 11), "09:00", tolerance)
    assert debut == datetime(2027, 1, 11, 8, 0, tzinfo=UTC)  # Paris = UTC+1
    assert fin == debut + timedelta(minutes=60 + tolerance)
    seconde = timedelta(seconds=1)
    ouvert = lambda t: fenetre.qr_ouvert(date(2027, 1, 11), "09:00", tolerance, t)  # noqa: E731
    assert not ouvert(debut - seconde)
    assert ouvert(debut)
    assert ouvert(fin - seconde)
    assert not ouvert(fin)


@pytest.mark.parametrize("tolerance", [0, 15, 30])
def test_bornes_ete(tolerance):
    debut, fin = fenetre.fenetre_qr("2027-07-12", "14:00", tolerance)  # Paris = UTC+2
    assert debut == datetime(2027, 7, 12, 12, 0, tzinfo=UTC)
    assert fin == datetime(2027, 7, 12, 13, tolerance, tzinfo=UTC)  # 12:00 + 60 min + tolérance
    seconde = timedelta(seconds=1)
    assert not fenetre.qr_ouvert("2027-07-12", "14:00", tolerance, debut - seconde)
    assert fenetre.qr_ouvert("2027-07-12", "14:00", tolerance, debut)
    assert fenetre.qr_ouvert("2027-07-12", "14:00", tolerance, fin - seconde)
    assert not fenetre.qr_ouvert("2027-07-12", "14:00", tolerance, fin)


def test_la_fenetre_ne_depend_pas_du_fuseau_de_l_instant_compare():
    debut, _ = fenetre.fenetre_qr(date(2027, 7, 12), "14:00", 0)
    paris = debut.astimezone(timezone(timedelta(hours=2)))
    assert fenetre.qr_ouvert(date(2027, 7, 12), "14:00", 0, paris)
    assert not fenetre.qr_ouvert(date(2027, 7, 12), "14:00", 0, paris - timedelta(seconds=1))


def test_heure_inexistante_au_passage_a_l_heure_d_ete():
    # 2027-03-28 02:30 n'existe pas à Paris (02:00 -> 03:00) : fold=0 garde le décalage d'avant (+01:00).
    debut, _ = fenetre.fenetre_qr(date(2027, 3, 28), "02:30", 0)
    assert debut == datetime(2027, 3, 28, 1, 30, tzinfo=UTC)


def test_heure_ambigue_au_passage_a_l_heure_d_hiver():
    # 2027-10-31 02:30 existe deux fois ; fold=0 = première occurrence (+02:00).
    debut, _ = fenetre.fenetre_qr(date(2027, 10, 31), "02:30", 0)
    assert debut == datetime(2027, 10, 31, 0, 30, tzinfo=UTC)


@pytest.mark.parametrize("tolerance", [-1, 31, 1000, 1.5, "15", None, True])
def test_tolerance_invalide(tolerance):
    with pytest.raises(ValueError):
        fenetre.fenetre_qr(date(2027, 1, 11), "09:00", tolerance)
    with pytest.raises(ValueError):
        fenetre.qr_ouvert(date(2027, 1, 11), "09:00", tolerance, datetime(2027, 1, 11, 8, 30, tzinfo=UTC))


def test_instant_sans_fuseau_refuse():
    with pytest.raises(ValueError):
        fenetre.qr_ouvert(date(2027, 1, 11), "09:00", 0, datetime(2027, 1, 11, 8, 30))


def test_duree_constante():
    assert fenetre.DUREE_QR == timedelta(minutes=60)
