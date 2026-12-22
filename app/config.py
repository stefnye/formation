"""Configuration : secrets (variables d'environnement) et paramètres (fichier TOML).

Règles (docs/conception.md 4.7) :
- les secrets ne viennent que de l'environnement ;
- les paramètres non secrets viennent du fichier TOML ;
- toute anomalie provoque un refus de démarrer. Les messages nomment la clé ou la
  variable fautive, jamais sa valeur.
"""

from __future__ import annotations

import ipaddress
import os
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

VARIABLE_CLE = "EMARGEMENT_CLE_SECRETE"
VARIABLE_CONFIG = "EMARGEMENT_CONFIG"
CONFIG_PAR_DEFAUT = "./emargement.toml"
TAILLE_MIN_CLE = 32  # octets

# Un nom de clé contenant l'un de ces fragments est refusé : aucun secret dans le TOML.
FRAGMENTS_SECRETS = ("cle", "secret", "mot_de_passe", "token")


Reseau = ipaddress.IPv4Network | ipaddress.IPv6Network


class ErreurConfiguration(Exception):
    """Configuration invalide : l'application refuse de démarrer."""


@dataclass(frozen=True)
class Configuration:
    cle_secrete: bytes = field(repr=False)
    url_publique: str
    origines_supplementaires: tuple[str, ...] = ()
    en_ligne: bool = False
    adresses_proxy: tuple[Reseau, ...] = ()
    hsts: bool = False
    chemin_base: Path = Path("data/emargement.sqlite3")
    tolerance_qr_minutes: int = 0
    inactivite_minutes: int = 30
    duree_max_heures: int = 8
    kiosque_inactivite_minutes: int = 10
    rappel_jours: int = 30

    @property
    def origines_autorisees(self) -> frozenset[str]:
        return frozenset((self.url_publique, *self.origines_supplementaires))


# Schéma : section -> clé -> (type, défaut, borne min, borne max). `None` = obligatoire.
_OBLIGATOIRE = object()
_SCHEMA: dict[str, dict[str, tuple[type, Any, int | None, int | None]]] = {
    "application": {
        "url_publique": (str, _OBLIGATOIRE, None, None),
        "origines_supplementaires": (list, [], None, None),
        "en_ligne": (bool, False, None, None),
        "adresses_proxy": (list, [], None, None),
        "hsts": (bool, False, None, None),
    },
    "base": {
        "chemin": (str, "data/emargement.sqlite3", None, None),
    },
    "emargement": {
        "tolerance_qr_minutes": (int, 0, 0, 30),
    },
    "sessions": {
        "inactivite_minutes": (int, 30, 5, 120),
        "duree_max_heures": (int, 8, 1, 12),
        "kiosque_inactivite_minutes": (int, 10, 2, 30),
    },
    "purge": {
        "rappel_jours": (int, 30, 1, 180),
    },
}


def _verifier_noms_sans_secret(donnees: Mapping[str, Any], prefixe: str = "") -> None:
    for nom, valeur in donnees.items():
        chemin = f"{prefixe}{nom}"
        minuscule = nom.lower()
        if any(fragment in minuscule for fragment in FRAGMENTS_SECRETS):
            raise ErreurConfiguration(
                f"Clé « {chemin} » refusée : le fichier de configuration ne doit contenir "
                "aucun secret (utiliser une variable d'environnement)."
            )
        if isinstance(valeur, dict):
            _verifier_noms_sans_secret(valeur, f"{chemin}.")


def normaliser_origine(valeur: object, nom_cle: str) -> str:
    """Valide une origine `http(s)://hôte[:port]` sans chemin et la renvoie normalisée."""
    modele = f"« {nom_cle} » doit être une origine http ou https sans chemin ni paramètres"
    if not isinstance(valeur, str) or not valeur:
        raise ErreurConfiguration(f"{modele} (ex. http://localhost:8000).")
    try:
        morceaux = urlsplit(valeur)
        port = morceaux.port  # lève ValueError si le port est invalide
    except ValueError:
        raise ErreurConfiguration(f"{modele} (ex. http://localhost:8000).") from None
    if (
        morceaux.scheme not in ("http", "https")
        or not morceaux.hostname
        or morceaux.path
        or morceaux.query
        or morceaux.fragment
        or morceaux.username is not None
        or morceaux.password is not None
        or valeur.endswith("/")
        or "?" in valeur
        or "#" in valeur
    ):
        raise ErreurConfiguration(f"{modele} (ex. http://localhost:8000).")
    hote = morceaux.hostname
    if ":" in hote:  # IPv6
        hote = f"[{hote}]"
    return f"{morceaux.scheme}://{hote}" + (f":{port}" if port is not None else "")


def _lire_adresses_proxy(valeurs: list[Any]) -> tuple[Reseau, ...]:
    """Adresses ou réseaux CIDR des proxys inverses de confiance (une adresse seule vaut un /32 ou /128).

    Refusés : autre chose qu'une chaîne, bits d'hôte après le préfixe, zone IPv6, et le préfixe 0
    (« tout le monde est un proxy » rendrait `X-Forwarded-For` librement falsifiable).
    """
    message = (
        "« application.adresses_proxy » doit contenir des adresses IP ou des réseaux précis "
        "(exemple : 172.30.0.0/24), jamais « tout Internet » (préfixe /0)."
    )
    reseaux: list[Reseau] = []
    for valeur in valeurs:
        if not isinstance(valeur, str) or "%" in valeur:
            raise ErreurConfiguration(message)
        try:
            reseau = ipaddress.ip_network(valeur)
        except ValueError:
            raise ErreurConfiguration(message) from None
        if reseau.prefixlen == 0:
            raise ErreurConfiguration(message)
        reseaux.append(reseau)
    return tuple(reseaux)


def _hote_local_ou_prive(origine: str) -> bool:
    """Vrai pour `localhost`, `*.localhost` et toute adresse IP qui n'est pas publique."""
    hote = (urlsplit(origine).hostname or "").rstrip(".")
    if hote == "localhost" or hote.endswith(".localhost"):
        return True
    try:
        adresse = ipaddress.ip_address(hote)
    except ValueError:
        return False  # un nom de domaine
    return not adresse.is_global


def _verifier_en_ligne(
    url_publique: str, supplementaires: tuple[str, ...], hsts: bool, adresses_proxy: tuple[Reseau, ...]
) -> None:
    """`en_ligne = true` (Q46) : refuse toute configuration de test. Les messages nomment la clé seule."""
    prefixe = "« application.en_ligne » exige"
    if not url_publique.startswith("https://"):
        raise ErreurConfiguration(f"{prefixe} que « application.url_publique » soit en https.")
    if not hsts:
        raise ErreurConfiguration(f"{prefixe} « application.hsts = true ».")
    if not all(origine.startswith("https://") for origine in supplementaires):
        raise ErreurConfiguration(f"{prefixe} que « application.origines_supplementaires » soient toutes en https.")
    if _hote_local_ou_prive(url_publique):
        raise ErreurConfiguration(
            f"{prefixe} que « application.url_publique » soit une adresse publique (ni localhost ni réseau privé)."
        )
    if any(_hote_local_ou_prive(origine) for origine in supplementaires):
        raise ErreurConfiguration(
            f"{prefixe} que « application.origines_supplementaires » ne contienne ni localhost ni adresse privée."
        )
    if not adresses_proxy:
        raise ErreurConfiguration(
            f"{prefixe} « application.adresses_proxy » non vide (adresse ou réseau du proxy inverse)."
        )


def _lire_section(
    donnees: Mapping[str, Any], section: str
) -> dict[str, Any]:
    brut = donnees.get(section, {})
    if not isinstance(brut, dict):
        raise ErreurConfiguration(f"« {section} » doit être une section du fichier de configuration.")
    schema = _SCHEMA[section]
    if section == "application" and "proxy_de_confiance" in brut:
        # Ancienne clé (fichier copié d'un ancien modèle) : le refus dit quoi faire.
        raise ErreurConfiguration(
            "« application.proxy_de_confiance » n'existe plus : supprimer cette ligne. Derrière un proxy "
            "inverse, indiquer son adresse dans « application.adresses_proxy »."
        )
    for cle in brut:
        if cle not in schema:
            raise ErreurConfiguration(f"Clé inconnue « {section}.{cle} » dans le fichier de configuration.")
    resultat: dict[str, Any] = {}
    for cle, (type_attendu, defaut, minimum, maximum) in schema.items():
        nom = f"{section}.{cle}"
        if cle not in brut:
            if defaut is _OBLIGATOIRE:
                raise ErreurConfiguration(f"Clé obligatoire absente : « {nom} ».")
            resultat[cle] = defaut
            continue
        valeur = brut[cle]
        # bool est une sous-classe de int : on les distingue explicitement.
        if type_attendu is int and (isinstance(valeur, bool) or not isinstance(valeur, int)):
            raise ErreurConfiguration(f"« {nom} » doit être un nombre entier.")
        if type_attendu is bool and not isinstance(valeur, bool):
            raise ErreurConfiguration(f"« {nom} » doit être vrai ou faux (true ou false).")
        if type_attendu is str and not isinstance(valeur, str):
            raise ErreurConfiguration(f"« {nom} » doit être une chaîne de caractères.")
        if type_attendu is list and not isinstance(valeur, list):
            raise ErreurConfiguration(f"« {nom} » doit être une liste.")
        if minimum is not None and maximum is not None and not minimum <= valeur <= maximum:
            raise ErreurConfiguration(f"« {nom} » doit être compris entre {minimum} et {maximum}.")
        resultat[cle] = valeur
    return resultat


def charger_configuration(env: Mapping[str, str] | None = None) -> Configuration:
    """Lit l'environnement et le fichier TOML ; lève ErreurConfiguration au moindre défaut."""
    env = os.environ if env is None else env

    cle = env.get(VARIABLE_CLE, "")
    if not cle:
        raise ErreurConfiguration(f"Variable d'environnement {VARIABLE_CLE} absente ou vide.")
    cle_octets = cle.encode("utf-8")
    if len(cle_octets) < TAILLE_MIN_CLE:
        raise ErreurConfiguration(
            f"Variable d'environnement {VARIABLE_CLE} trop courte (au moins {TAILLE_MIN_CLE} octets requis)."
        )

    chemin = Path(env.get(VARIABLE_CONFIG) or CONFIG_PAR_DEFAUT)
    try:
        with chemin.open("rb") as fichier:
            donnees = tomllib.load(fichier)
    except FileNotFoundError:
        raise ErreurConfiguration(
            f"Fichier de configuration introuvable : {chemin} "
            f"(copier emargement.exemple.toml ou renseigner {VARIABLE_CONFIG})."
        ) from None
    except tomllib.TOMLDecodeError as erreur:
        raise ErreurConfiguration(f"Fichier de configuration {chemin} illisible : {erreur}") from None
    except OSError:
        raise ErreurConfiguration(f"Fichier de configuration {chemin} illisible.") from None

    _verifier_noms_sans_secret(donnees)
    for section in donnees:
        if section not in _SCHEMA:
            raise ErreurConfiguration(f"Section inconnue « {section} » dans le fichier de configuration.")

    application = _lire_section(donnees, "application")
    base = _lire_section(donnees, "base")
    emargement = _lire_section(donnees, "emargement")
    sessions = _lire_section(donnees, "sessions")
    purge = _lire_section(donnees, "purge")

    url_publique = normaliser_origine(application["url_publique"], "application.url_publique")
    supplementaires = tuple(
        normaliser_origine(valeur, "application.origines_supplementaires")
        for valeur in application["origines_supplementaires"]
    )
    adresses_proxy = _lire_adresses_proxy(application["adresses_proxy"])
    if application["en_ligne"]:
        _verifier_en_ligne(url_publique, supplementaires, application["hsts"], adresses_proxy)
    if application["hsts"] and not url_publique.startswith("https://"):
        raise ErreurConfiguration("« application.hsts » exige que « application.url_publique » soit en https.")
    if not base["chemin"].strip():
        raise ErreurConfiguration("« base.chemin » ne doit pas être vide.")
    if sessions["kiosque_inactivite_minutes"] > sessions["inactivite_minutes"]:
        raise ErreurConfiguration(
            "« sessions.kiosque_inactivite_minutes » doit être inférieur ou égal à « sessions.inactivite_minutes »."
        )

    return Configuration(
        cle_secrete=cle_octets,
        url_publique=url_publique,
        origines_supplementaires=supplementaires,
        en_ligne=application["en_ligne"],
        adresses_proxy=adresses_proxy,
        hsts=application["hsts"],
        chemin_base=Path(base["chemin"]),
        tolerance_qr_minutes=emargement["tolerance_qr_minutes"],
        inactivite_minutes=sessions["inactivite_minutes"],
        duree_max_heures=sessions["duree_max_heures"],
        kiosque_inactivite_minutes=sessions["kiosque_inactivite_minutes"],
        rappel_jours=purge["rappel_jours"],
    )
