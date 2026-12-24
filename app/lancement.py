"""Lanceur `python -m app` : les options de sécurité d'uvicorn sont fixées dans le code (docs/conception.md 15.15.5).

Lancé sans elles, uvicorn peut remplacer l'adresse du client par une entrée de `X-Forwarded-For` choisie par ce
client (variable `FORWARDED_ALLOW_IPS`), ce qui contourne la limitation par adresse, et écrire son propre journal
d'accès. La réécriture ne laisse aucune trace détectable par l'application : `create_app` refuse donc le mode
`en_ligne` quand le processus n'a pas été lancé par ce module (`PAR_LE_LANCEUR`).

`--exiger-en-ligne` (sans valeur), porté par le `CMD` de l'image (15.22.4, décision 2), fait refuser le démarrage
par `create_app` si `application.en_ligne` est faux (`EN_LIGNE_EXIGE`) : derrière le frontal, un oubli donnerait à
tous les visiteurs la même adresse et un seul compteur « IP ».

Seuls `--host`, `--port` et `--exiger-en-ligne` sont lus ; toute autre option est refusée.
"""

from __future__ import annotations

import argparse
import re
from collections.abc import Sequence
from typing import NoReturn

import uvicorn

HOTE_PAR_DEFAUT = "127.0.0.1"
PORT_PAR_DEFAUT = 8000
MESSAGE_ARGUMENTS = (
    "Lancement refusé : seules les options « --host <adresse> », « --port <1 à 65535> » "
    "et « --exiger-en-ligne » (sans valeur) sont acceptées."
)

# Posé par `principal` avant `uvicorn.run` (un seul processus : `workers=1`, pas de rechargement), lu par `create_app`.
PAR_LE_LANCEUR = False
EN_LIGNE_EXIGE = False


class _Analyseur(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        raise SystemExit(MESSAGE_ARGUMENTS)  # message constant : l'argument refusé n'est pas recopié


def _hote(valeur: str) -> str:
    if not valeur:  # une adresse vide ferait écouter sur toutes les interfaces
        raise argparse.ArgumentTypeError("adresse vide")
    return valeur


def _port(valeur: str) -> int:
    if not re.fullmatch(r"[0-9]{1,5}", valeur) or not 1 <= int(valeur) <= 65535:
        raise argparse.ArgumentTypeError("port hors bornes")
    return int(valeur)


def principal(argv: Sequence[str] | None = None) -> None:
    """Démarre le serveur ; `argv` vaut par défaut les arguments de la ligne de commande."""
    global PAR_LE_LANCEUR, EN_LIGNE_EXIGE
    analyseur = _Analyseur(add_help=False, allow_abbrev=False)
    analyseur.add_argument("--host", type=_hote, default=HOTE_PAR_DEFAUT)
    analyseur.add_argument("--port", type=_port, default=PORT_PAR_DEFAUT)
    analyseur.add_argument("--exiger-en-ligne", action="store_true")
    options = analyseur.parse_args(argv)

    PAR_LE_LANCEUR = True
    EN_LIGNE_EXIGE = options.exiger_en_ligne
    uvicorn.run(
        "app.main:create_app",
        factory=True,
        host=options.host,
        port=options.port,
        workers=1,
        proxy_headers=False,  # l'adresse du client reste celle de la connexion (limitation par adresse)
        forwarded_allow_ips="",  # la variable d'environnement FORWARDED_ALLOW_IPS est ignorée
        access_log=False,  # il écrirait le jeton QR, la chaîne de requête et l'IP
        server_header=False,
    )
