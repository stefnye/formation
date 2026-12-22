"""Limitation des tentatives de connexion (docs/conception.md 4.4).

Seuils et durées : constantes du code, non configurables. Les clés stockées sont des
empreintes HMAC (jamais l'identifiant ni l'IP en clair). Un blocage cesse seul : il n'y a
blocage que tant que le nombre d'échecs de la fenêtre glissante atteint le seuil. Une
requête refusée pour blocage n'est pas enregistrée (le blocage ne se prolonge pas).
"""

from __future__ import annotations

import ipaddress
import sqlite3
from dataclasses import dataclass, field

from fastapi import Request

from app import db, horloge
from app.config import Configuration
from app.securite.csrf import empreinte_hmac

SEUIL_COMPTE = 5
SEUIL_IP = 20
FENETRE_SECONDES = 15 * 60
CONSERVATION_SECONDES = 24 * 3600  # les échecs plus anciens sont supprimés

PREFIXE_COMPTE = "compte:"
PREFIXE_IP = "ip:"


@dataclass(frozen=True)
class Cles:
    compte: str = field(repr=False)
    ip: str = field(repr=False)


def ip_client(request: Request, configuration: Configuration) -> str:
    """Adresse du client. `X-Forwarded-For` n'est lu que derrière un proxy de confiance.

    On retient la dernière entrée (celle ajoutée par le proxy de confiance) : les entrées
    précédentes sont fournies par le client et falsifiables.
    """
    if configuration.proxy_de_confiance:
        transmis = request.headers.get("x-forwarded-for", "")
        derniere = transmis.split(",")[-1].strip()
        if derniere:
            return derniere
    return request.client.host if request.client else "inconnue"


CLE_IP_INCONNUE = "inconnue"


def agreger_ip(ip: str) -> str:
    """Valeur retenue pour la limitation par adresse (M1, constats B2 et I1).

    IPv4 entière ; IPv4 mappée en IPv6 (`::ffff:a.b.c.d`) ramenée à l'IPv4 ; IPv6 regroupée au /64
    (un abonné reçoit au moins un /64 : une adresse par requête ne contourne pas le seuil) ;
    adresse illisible : une clé « inconnue » unique.
    """
    try:
        adresse = ipaddress.ip_address(ip.strip())
    except ValueError:
        return CLE_IP_INCONNUE
    if isinstance(adresse, ipaddress.IPv6Address):
        if adresse.ipv4_mapped is not None:
            return str(adresse.ipv4_mapped)
        return str(ipaddress.IPv6Address((int(adresse) >> 64) << 64)) + "/64"
    return str(adresse)


def construire_cles(configuration: Configuration, identifiant: str, ip: str) -> Cles:
    cle = configuration.cle_secrete
    ip = agreger_ip(ip)
    return Cles(
        compte=PREFIXE_COMPTE + empreinte_hmac(cle, "compte|" + identifiant.strip().lower()),
        ip=PREFIXE_IP + empreinte_hmac(cle, "ip|" + ip),
    )


def _nombre_echecs(connexion: sqlite3.Connection, cle: str, maintenant: int) -> int:
    return connexion.execute(
        "SELECT COUNT(*) FROM tentatives_connexion WHERE cle = ? AND instant > ?",
        (cle, maintenant - FENETRE_SECONDES),
    ).fetchone()[0]


def est_bloque(connexion: sqlite3.Connection, cles: Cles) -> bool:
    """Vrai si le compte ou l'IP a atteint son seuil d'échecs dans la fenêtre."""
    maintenant = horloge.horodatage()
    return (
        _nombre_echecs(connexion, cles.compte, maintenant) >= SEUIL_COMPTE
        or _nombre_echecs(connexion, cles.ip, maintenant) >= SEUIL_IP
    )


def enregistrer_echec(connexion: sqlite3.Connection, cles: Cles) -> None:
    maintenant = horloge.horodatage()
    connexion.execute("DELETE FROM tentatives_connexion WHERE instant <= ?", (maintenant - CONSERVATION_SECONDES,))
    connexion.executemany(
        "INSERT INTO tentatives_connexion (cle, instant) VALUES (?, ?)",
        [(cles.compte, maintenant), (cles.ip, maintenant)],
    )


def enregistrer_succes(connexion: sqlite3.Connection, cles: Cles) -> None:
    """Efface les échecs de la clé « compte » (pas ceux de l'IP)."""
    connexion.execute("DELETE FROM tentatives_connexion WHERE cle = ?", (cles.compte,))


@dataclass(frozen=True)
class Reservation:
    """Lignes d'échec insérées d'avance par une tentative (id des lignes « compte » et « ip »)."""

    compte_id: int
    ip_id: int


def reserver_tentative(connexion: sqlite3.Connection, cles: Cles) -> Reservation | None:
    """Contrôle du blocage ET enregistrement d'avance de l'échec, dans une seule transaction.

    `BEGIN IMMEDIATE` sérialise les requêtes simultanées : il est impossible de dépasser le seuil
    en lançant N tentatives en parallèle. Renvoie None si bloqué (rien n'est enregistré). Le calcul
    argon2 se fait APRÈS, hors transaction. Le succès supprime ensuite les lignes réservées
    (`confirmer_succes`, `annuler_reservation`).
    """
    with db.transaction(connexion):
        if est_bloque(connexion, cles):
            return None
        maintenant = horloge.horodatage()
        connexion.execute("DELETE FROM tentatives_connexion WHERE instant <= ?", (maintenant - CONSERVATION_SECONDES,))
        compte_id = connexion.execute(
            "INSERT INTO tentatives_connexion (cle, instant) VALUES (?, ?)", (cles.compte, maintenant)
        ).lastrowid
        ip_id = connexion.execute(
            "INSERT INTO tentatives_connexion (cle, instant) VALUES (?, ?)", (cles.ip, maintenant)
        ).lastrowid
    return Reservation(compte_id, ip_id)


def confirmer_succes(connexion: sqlite3.Connection, cles: Cles, reservation: Reservation) -> None:
    """Connexion réussie : efface les échecs « compte » et la seule ligne « ip » réservée."""
    connexion.execute("DELETE FROM tentatives_connexion WHERE cle = ?", (cles.compte,))
    connexion.execute("DELETE FROM tentatives_connexion WHERE id = ?", (reservation.ip_id,))


def annuler_reservation(connexion: sqlite3.Connection, reservation: Reservation) -> None:
    """Vérification réussie sans connexion (ex. ancien mot de passe correct) : supprime les deux lignes."""
    connexion.execute(
        "DELETE FROM tentatives_connexion WHERE id IN (?, ?)", (reservation.compte_id, reservation.ip_id)
    )


def abandonner_reservation(connexion: sqlite3.Connection, reservation: Reservation) -> None:
    """Aucune vérification n'a eu lieu (service occupé, 503) : supprime les deux lignes, atomiquement.

    Le 503 ne compte donc ni comme un échec ni comme une tentative. Transaction `BEGIN IMMEDIATE` propre.
    """
    with db.transaction(connexion):
        annuler_reservation(connexion, reservation)
