from datetime import datetime, timezone

import pytest

from app import horloge


def test_fuseau_constant_europe_paris():
    assert horloge.FUSEAU.key == "Europe/Paris"


def test_maintenant_est_en_utc_avec_fuseau():
    assert horloge.maintenant().tzinfo is not None
    assert horloge.maintenant().utcoffset().total_seconds() == 0


def test_source_figee(horloge_figee):
    horloge_figee(datetime(2026, 7, 1, 22, 30, tzinfo=timezone.utc))
    assert horloge.maintenant() == datetime(2026, 7, 1, 22, 30, tzinfo=timezone.utc)
    # 22h30 UTC en été = 00h30 le lendemain à Paris (UTC+2).
    assert horloge.maintenant_paris().hour == 0
    assert horloge.aujourd_hui().isoformat() == "2026-07-02"
    assert horloge.horodatage() == int(datetime(2026, 7, 1, 22, 30, tzinfo=timezone.utc).timestamp())


def test_heure_d_hiver(horloge_figee):
    horloge_figee(datetime(2026, 12, 6, 23, 30, tzinfo=timezone.utc))
    assert horloge.aujourd_hui().isoformat() == "2026-12-07"  # UTC+1


def test_vers_paris():
    instant = int(datetime(2026, 1, 15, 8, 0, tzinfo=timezone.utc).timestamp())
    assert horloge.vers_paris(instant).hour == 9


def test_source_sans_fuseau_refusee():
    horloge.definir_source(lambda: datetime(2026, 1, 1))
    try:
        with pytest.raises(ValueError):
            horloge.maintenant()
    finally:
        horloge.definir_source(None)


def test_retablissement_horloge_systeme(horloge_figee):
    horloge.definir_source(None)
    assert horloge.maintenant().year >= 2026
