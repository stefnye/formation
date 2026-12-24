from ipaddress import ip_network
from pathlib import Path

import pytest

from app.config import ErreurConfiguration, charger_configuration

CLE = "x" * 40
RACINE = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.usefixtures("hygiene_sortie")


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
    assert c.hsts is False and c.en_ligne is False
    assert c.adresses_proxy == ()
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


@pytest.mark.parametrize("cle", ["hsts", "en_ligne"])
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
        "url_publique", "origines_supplementaires", "en_ligne", "adresses_proxy", "hsts", "chemin",
        "tolerance_qr_minutes", "inactivite_minutes", "duree_max_heures",
        "kiosque_inactivite_minutes", "rappel_jours",
    ):
        assert cle in exemple


def test_fichier_exemple_en_ligne_accepte_avec_les_valeurs_qu_il_montre(tmp_path):
    exemple = (RACINE / "emargement.exemple.toml").read_text(encoding="utf-8")
    remplacements = {
        '# url_publique = "http://192.168.1.20:8000"': 'url_publique = "https://emargement.exemple.fr"',
        "en_ligne = false": "en_ligne = true",
        "hsts = false": "hsts = true",
        "adresses_proxy = []\n": "",
        '# adresses_proxy = ["172.30.0.0/24"]': 'adresses_proxy = ["172.30.0.0/24"]',
    }
    for ancien, neuf in remplacements.items():
        assert ancien in exemple, ancien
        exemple = exemple.replace(ancien, neuf)
    c = _charger(tmp_path, exemple)
    assert c.en_ligne is True and c.adresses_proxy == (ip_network("172.30.0.0/24"),)


# --- M3 : proxys de confiance ---
def test_adresses_proxy_adresses_et_reseaux(tmp_path):
    c = _charger(tmp_path, MINIMAL + 'adresses_proxy = ["127.0.0.1", "172.30.0.0/24", "2001:db8::/48", "::1"]\n')
    assert c.adresses_proxy == (
        ip_network("127.0.0.1/32"), ip_network("172.30.0.0/24"), ip_network("2001:db8::/48"), ip_network("::1/128")
    )


def _erreur_adresses_proxy(tmp_path):
    with pytest.raises(ErreurConfiguration) as e:
        _charger(tmp_path, MINIMAL + 'adresses_proxy = ["valeur-fautive-distinctive"]\n')
    assert "distinctive" not in str(e.value)
    return e.value


@pytest.mark.parametrize(
    "valeur",
    [
        '"proxy.interne"',
        '"172.30.0.5/24"',  # bits d'hôte : sans doute une erreur
        '"*"',
        '""',
        "2130706433",  # ip_network accepterait un entier
        "true",
        '"fe80::1%eth0"',
        '"0.0.0.0/0"',
        '"::/0"',
    ],
)
def test_adresses_proxy_invalide_refus_sans_valeur(tmp_path, valeur):
    with pytest.raises(ErreurConfiguration, match=r"application\.adresses_proxy") as e:
        _charger(tmp_path, MINIMAL + f"adresses_proxy = [{valeur}]\n")
    assert str(e.value) == str(_erreur_adresses_proxy(tmp_path))  # message constant : aucune valeur reprise


def test_adresses_proxy_pas_une_liste_refus(tmp_path):
    with pytest.raises(ErreurConfiguration, match=r"application\.adresses_proxy.*liste"):
        _charger(tmp_path, MINIMAL + 'adresses_proxy = "127.0.0.1"\n')


@pytest.mark.parametrize("valeur", ["true", "false"])
def test_ancienne_cle_proxy_de_confiance_refusee_avec_la_marche_a_suivre(tmp_path, valeur):
    with pytest.raises(ErreurConfiguration, match="supprimer cette ligne.*adresses_proxy"):
        _charger(tmp_path, MINIMAL + f"proxy_de_confiance = {valeur}\n")


# --- M3 : mode en ligne (Q46) ---
def _en_ligne(tmp_path, url="https://emargement.exemple.fr", hsts="true", origines="", proxys='"172.30.0.0/24"',
              en_ligne="true"):
    return _charger(
        tmp_path,
        f'[application]\nurl_publique = "{url}"\nen_ligne = {en_ligne}\nhsts = {hsts}\n'
        f"origines_supplementaires = [{origines}]\nadresses_proxy = [{proxys}]\n",
    )


@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"origines": '"https://autre.exemple.fr"'},
        {"url": "https://93.184.216.34"},
        {"url": "https://[2606:2800:220:1::1]:8443"},
        {"url": "https://localhost.exemple.fr"},
    ],
)
def test_en_ligne_configuration_correcte_acceptee(tmp_path, arguments):
    c = _en_ligne(tmp_path, **arguments)
    assert c.en_ligne is True and c.hsts is True and c.adresses_proxy


@pytest.mark.parametrize(
    "arguments,message",
    [
        ({"url": "http://emargement.exemple.fr", "hsts": "false"}, r"en_ligne.*url_publique » soit en https"),
        ({"url": "http://emargement.exemple.fr"}, r"en_ligne.*url_publique » soit en https"),
        ({"hsts": "false"}, r"en_ligne.*application\.hsts"),
        ({"origines": '"http://autre.exemple.fr"'}, r"en_ligne.*origines_supplementaires » soient toutes en https"),
        ({"origines": '"http://localhost:8000"'}, r"en_ligne.*origines_supplementaires"),
        ({"origines": '"https://autre.exemple.fr", "https://localhost:8000"'},
         r"en_ligne.*origines_supplementaires » ne contienne"),
        ({"proxys": ""}, r"en_ligne.*application\.adresses_proxy » non vide"),
    ],
)
def test_en_ligne_refus_de_demarrer(tmp_path, arguments, message):
    with pytest.raises(ErreurConfiguration, match=message):
        _en_ligne(tmp_path, **arguments)


@pytest.mark.parametrize(
    "hote",
    [
        "localhost",
        "LOCALHOST",
        "localhost.",
        "app.localhost",
        "127.0.0.1",
        "127.8.9.10",
        "10.1.2.3",
        "172.16.0.1",
        "192.168.1.20",
        "169.254.1.1",
        "100.64.0.1",
        "0.0.0.0",
        "[::1]",
        "[fd00::1]",
        "[fe80::1]",
        "[::ffff:192.168.1.20]",
    ],
)
@pytest.mark.parametrize("cle", ["url", "origines"])
def test_en_ligne_refuse_hote_local_ou_prive(tmp_path, cle, hote):
    origine = f"https://{hote}:8443"
    arguments = {"url": origine} if cle == "url" else {"origines": f'"{origine}"'}
    nom = "url_publique" if cle == "url" else "origines_supplementaires"
    with pytest.raises(ErreurConfiguration, match=f"en_ligne.*{nom}") as e:
        _en_ligne(tmp_path, **arguments)
    assert "8443" not in str(e.value)  # la valeur fautive n'est pas reprise


def test_mode_local_inchange_avec_une_configuration_de_test(tmp_path):
    c = _en_ligne(tmp_path, url="http://localhost:8000", hsts="false", proxys="", en_ligne="false",
                  origines='"http://192.168.1.20:8000"')
    assert c.en_ligne is False and c.adresses_proxy == ()


def test_gitignore_exclut_les_fichiers_sensibles():
    lignes = (RACINE / ".gitignore").read_text(encoding="utf-8").splitlines()
    for motif in (".venv/", ".env", "emargement.toml", "Caddyfile", "*.db", "data/"):
        assert motif in lignes


def test_env_exemple_sans_valeur():
    for ligne in (RACINE / ".env.exemple").read_text(encoding="utf-8").splitlines():
        if ligne and not ligne.startswith("#"):
            nom, _, valeur = ligne.partition("=")
            # Seule FORMATEUR_REINITIALISER (non secrète) a une valeur : « 0 », acceptée telle quelle.
            assert valeur == ("0" if nom == "FORMATEUR_REINITIALISER" else ""), nom
