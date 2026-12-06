from pathlib import Path

import pytest

from app.config import ErreurConfiguration, charger_configuration

CLE = "x" * 40
RACINE = Path(__file__).resolve().parent.parent


def _charger(tmp_path, contenu: str | None, cle: str | None = CLE):
    env = {}
    if cle is not None:
        env["EMARGEMENT_CLE_SECRETE"] = cle
    fichier = tmp_path / "emargement.toml"
    if contenu is not None:
        fichier.write_text(contenu, encoding="utf-8")
    env["EMARGEMENT_CONFIG"] = str(fichier)
    return charger_configuration(env)


MINIMAL = '[application]\nurl_publique = "http://localhost:8000"\n'


def test_defauts(tmp_path):
    c = _charger(tmp_path, MINIMAL)
    assert c.url_publique == "http://localhost:8000"
    assert c.tolerance_qr_minutes == 0
    assert c.inactivite_minutes == 30
    assert c.duree_max_heures == 8
    assert c.kiosque_inactivite_minutes == 10
    assert c.rappel_jours == 30
    assert c.hsts is False and c.proxy_de_confiance is False
    assert c.origines_supplementaires == ()
    assert c.chemin_base == Path("data/emargement.sqlite3")
    assert c.origines_autorisees == {"http://localhost:8000"}


def test_cle_absente_refus(tmp_path):
    with pytest.raises(ErreurConfiguration, match="EMARGEMENT_CLE_SECRETE"):
        _charger(tmp_path, MINIMAL, cle=None)


def test_cle_courte_refus_sans_valeur_dans_message(tmp_path):
    with pytest.raises(ErreurConfiguration, match="EMARGEMENT_CLE_SECRETE") as e:
        _charger(tmp_path, MINIMAL, cle="courte-cle-31-octets-0123456789")  # 31
    assert "courte-cle" not in str(e.value)


def test_cle_32_octets_acceptee(tmp_path):
    assert _charger(tmp_path, MINIMAL, cle="y" * 32)


def test_cle_non_affichee_dans_repr(tmp_path):
    assert CLE not in repr(_charger(tmp_path, MINIMAL))


def test_fichier_absent_refus(tmp_path):
    with pytest.raises(ErreurConfiguration, match="introuvable"):
        _charger(tmp_path, None)


def test_toml_illisible_refus(tmp_path):
    with pytest.raises(ErreurConfiguration, match="illisible"):
        _charger(tmp_path, "[application\n")


def test_cle_inconnue_refus(tmp_path):
    with pytest.raises(ErreurConfiguration, match=r"application\.inconnue"):
        _charger(tmp_path, MINIMAL + "inconnue = 1\n")


def test_section_inconnue_refus(tmp_path):
    with pytest.raises(ErreurConfiguration, match="mystere"):
        _charger(tmp_path, MINIMAL + "[mystere]\na = 1\n")


@pytest.mark.parametrize("nom", ["cle_api", "secret_x", "mot_de_passe", "mon_token", "SECRET"])
def test_cle_de_type_secret_refus(tmp_path, nom):
    with pytest.raises(ErreurConfiguration, match="secret") as e:
        _charger(tmp_path, MINIMAL + f'{nom} = "valeur-confidentielle"\n')
    assert "valeur-confidentielle" not in str(e.value)


def test_cle_de_type_secret_dans_autre_section_refus(tmp_path):
    with pytest.raises(ErreurConfiguration, match="secret"):
        _charger(tmp_path, MINIMAL + "[sessions]\nsecret_session = 1\n")


def test_url_publique_obligatoire(tmp_path):
    with pytest.raises(ErreurConfiguration, match=r"application\.url_publique"):
        _charger(tmp_path, "[base]\nchemin = 'x.db'\n")


@pytest.mark.parametrize(
    "url",
    [
        "ftp://exemple.fr",
        "localhost:8000",
        "http://exemple.fr/chemin",
        "http://exemple.fr/",
        "http://exemple.fr?a=1",
        "http://exemple.fr#x",
        "http://u:p@exemple.fr",
        "http://exemple.fr:99999",
        "",
    ],
)
def test_url_publique_invalide_refus(tmp_path, url):
    with pytest.raises(ErreurConfiguration, match=r"application\.url_publique"):
        _charger(tmp_path, f'[application]\nurl_publique = "{url}"\n')


def test_origines_supplementaires_valides_et_normalisees(tmp_path):
    c = _charger(
        tmp_path,
        '[application]\nurl_publique = "https://Exemple.FR"\n'
        'origines_supplementaires = ["http://localhost:8000"]\n',
    )
    assert c.url_publique == "https://exemple.fr"
    assert c.origines_autorisees == {"https://exemple.fr", "http://localhost:8000"}


def test_origine_supplementaire_invalide_refus(tmp_path):
    with pytest.raises(ErreurConfiguration, match="origines_supplementaires"):
        _charger(tmp_path, MINIMAL + 'origines_supplementaires = ["http://a/b"]\n')


def test_origines_supplementaires_mauvais_type_refus(tmp_path):
    with pytest.raises(ErreurConfiguration, match="origines_supplementaires"):
        _charger(tmp_path, MINIMAL + 'origines_supplementaires = "http://a"\n')


def test_hsts_sans_https_refus(tmp_path):
    with pytest.raises(ErreurConfiguration, match="hsts"):
        _charger(tmp_path, MINIMAL + "hsts = true\n")


def test_hsts_avec_https_accepte(tmp_path):
    c = _charger(tmp_path, '[application]\nurl_publique = "https://exemple.fr"\nhsts = true\n')
    assert c.hsts is True


@pytest.mark.parametrize(
    "section,cle,valeur",
    [
        ("emargement", "tolerance_qr_minutes", 31),
        ("emargement", "tolerance_qr_minutes", -1),
        ("sessions", "inactivite_minutes", 4),
        ("sessions", "inactivite_minutes", 121),
        ("sessions", "duree_max_heures", 0),
        ("sessions", "duree_max_heures", 13),
        ("sessions", "kiosque_inactivite_minutes", 1),
        ("sessions", "kiosque_inactivite_minutes", 31),
        ("purge", "rappel_jours", 0),
        ("purge", "rappel_jours", 181),
    ],
)
def test_bornes_refus(tmp_path, section, cle, valeur):
    with pytest.raises(ErreurConfiguration, match=f"{section}.{cle}"):
        _charger(tmp_path, MINIMAL + f"[{section}]\n{cle} = {valeur}\n")


@pytest.mark.parametrize(
    "section,cle,valeur",
    [
        ("emargement", "tolerance_qr_minutes", '"5"'),
        ("emargement", "tolerance_qr_minutes", "true"),
        ("emargement", "tolerance_qr_minutes", "5.5"),
        ("sessions", "duree_max_heures", '"8"'),
    ],
)
def test_types_invalides_refus(tmp_path, section, cle, valeur):
    with pytest.raises(ErreurConfiguration, match=f"{section}.{cle}"):
        _charger(tmp_path, MINIMAL + f"[{section}]\n{cle} = {valeur}\n")


@pytest.mark.parametrize("cle", ["hsts", "proxy_de_confiance"])
def test_booleen_invalide_refus(tmp_path, cle):
    with pytest.raises(ErreurConfiguration, match=cle):
        _charger(tmp_path, MINIMAL + f'{cle} = "oui"\n')


def test_base_chemin_mauvais_type_refus(tmp_path):
    with pytest.raises(ErreurConfiguration, match=r"base\.chemin"):
        _charger(tmp_path, MINIMAL + "[base]\nchemin = 3\n")


def test_kiosque_superieur_a_inactivite_refus(tmp_path):
    with pytest.raises(ErreurConfiguration, match="kiosque_inactivite_minutes"):
        _charger(tmp_path, MINIMAL + "[sessions]\ninactivite_minutes = 5\nkiosque_inactivite_minutes = 10\n")


def test_fichier_exemple_valide_une_fois_url_renseignee(tmp_path):
    exemple = (RACINE / "emargement.exemple.toml").read_text(encoding="utf-8")
    # Tel quel : url_publique obligatoire non renseignée.
    with pytest.raises(ErreurConfiguration, match=r"application\.url_publique"):
        _charger(tmp_path, exemple)
    ligne = '# url_publique = "http://192.168.1.20:8000"'
    assert ligne in exemple
    c = _charger(tmp_path, exemple.replace(ligne, ligne[2:]))
    assert c.url_publique == "http://192.168.1.20:8000"
    assert c.tolerance_qr_minutes == 0 and c.rappel_jours == 30


def test_fichier_exemple_contient_toutes_les_cles():
    exemple = (RACINE / "emargement.exemple.toml").read_text(encoding="utf-8")
    for cle in (
        "url_publique", "origines_supplementaires", "proxy_de_confiance", "hsts", "chemin",
        "tolerance_qr_minutes", "inactivite_minutes", "duree_max_heures",
        "kiosque_inactivite_minutes", "rappel_jours",
    ):
        assert cle in exemple


def test_gitignore_exclut_les_fichiers_sensibles():
    lignes = (RACINE / ".gitignore").read_text(encoding="utf-8").splitlines()
    for motif in (".venv/", ".env", "emargement.toml", "*.db", "data/"):
        assert motif in lignes


def test_env_exemple_sans_valeur():
    for ligne in (RACINE / ".env.exemple").read_text(encoding="utf-8").splitlines():
        if ligne and not ligne.startswith("#"):
            nom, _, valeur = ligne.partition("=")
            # Seule FORMATEUR_REINITIALISER (non secrète) a une valeur : « 0 », acceptée telle quelle.
            assert valeur == ("0" if nom == "FORMATEUR_REINITIALISER" else ""), nom
