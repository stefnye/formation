"""Limitation des tentatives de connexion (docs/conception.md 4.4).

Seuils et durées : constantes du code, non configurables. Les clés stockées sont des
empreintes HMAC (jamais l'identifiant ni l'IP en clair). Un blocage cesse seul : il n'y a
blocage que tant que le nombre d'échecs de la fenêtre glissante atteint le seuil. Une
requête refusée pour blocage n'est pas enregistrée (le blocage ne se prolonge pas).

Appareil reconnu (M9, conception 15.3 I2) : après une connexion réussie, l'appareil reçoit un jeton
aléatoire (cookie `__Host-appareil`) dont la base ne garde que le SHA-256. Un jeton reconnu (en base,
non expiré) soumet cet appareil à son seul compteur (5 échecs, comme le compte), et à aucun autre seuil :
il est exempté des blocages « compte » et « IP » (un tiers ne peut pas le bloquer). Compteurs séparés
(M9b, conception 15.20) : ni ses échecs ni ses succès ne modifient le compteur du compte ; ses échecs
comptent aussi pour l'IP. Jeton absent, inconnu, expiré ou démesuré : seuils « compte » et « IP ».
Le jeton n'ouvre aucun accès.
"""

from __future__ import annotations

import hashlib
import ipaddress
import secrets
import sqlite3
from dataclasses import dataclass, field

from fastapi import Request

from app import db, horloge
from app.config import Configuration, Reseau
from app.securite.csrf import empreinte_hmac

SEUIL_COMPTE = 5
SEUIL_IP = 20
FENETRE_SECONDES = 15 * 60
CONSERVATION_SECONDES = 24 * 3600  # les échecs plus anciens sont supprimés

TAILLE_MAX_X_FORWARDED_FOR = 1000  # caractères ; au-delà l'en-tête est ignoré
CLE_IP_INCONNUE = "inconnue"

PREFIXE_COMPTE = "compte:"
PREFIXE_IP = "ip:"
PREFIXE_APPAREIL = "appareil:"

NOM_COOKIE_APPAREIL = "__Host-appareil"
DUREE_APPAREIL_SECONDES = 90 * 24 * 3600
TAILLE_MAX_JETON_APPAREIL = 128  # un jeton valide en fait 43 ; au-delà, inutile de consulter la base


@dataclass(frozen=True)
class Cles:
    compte: str = field(repr=False)
    ip: str = field(repr=False)


def _est_proxy(valeur: str, reseaux: tuple[Reseau, ...]) -> bool:
    try:
        adresse = ipaddress.ip_address(valeur)
    except ValueError:
        return False
    if isinstance(adresse, ipaddress.IPv6Address) and adresse.ipv4_mapped is not None:
        adresse = adresse.ipv4_mapped  # écoute double pile : le proxy IPv4 apparaît en ::ffff:a.b.c.d
    return any(adresse in reseau for reseau in reseaux)


def ip_client(request: Request, configuration: Configuration) -> str:
    """Adresse du client (constats B3 et I5) : seule source de vérité de l'application.

    `X-Forwarded-For` n'est lu que si la connexion vient d'une adresse de `application.adresses_proxy`.
    On remonte alors l'en-tête depuis la droite et on retient la première adresse qui n'est pas un
    proxy de confiance (les entrées plus à gauche sont fournies par le client, donc falsifiables) ;
    chaîne entièrement de confiance : l'entrée la plus à gauche. En-tête absent ou démesuré : l'adresse
    de la connexion. Même algorithme qu'uvicorn : résultat identique s'il a déjà réécrit `client`.
    """
    connexion = request.client.host if request.client else CLE_IP_INCONNUE
    reseaux = configuration.adresses_proxy
    if not _est_proxy(connexion, reseaux):
        return connexion
    # Plusieurs en-têtes sont réunis dans l'ordre : le premier seul pourrait être celui du client.
    transmis = ",".join(request.headers.getlist("x-forwarded-for"))
    if not transmis or len(transmis) > TAILLE_MAX_X_FORWARDED_FOR:
        return connexion
    entrees = [entree.strip() for entree in transmis.split(",")]
    for entree in reversed(entrees):
        if not _est_proxy(entree, reseaux):
            return entree
    return entrees[0]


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


def est_bloque(connexion: sqlite3.Connection, cles: Cles, cle_appareil: str | None = None) -> bool:
    """Vrai si le compte ou l'IP a atteint son seuil d'échecs dans la fenêtre.

    Pour un appareil reconnu (`cle_appareil`), son seul compteur décide (ni compte, ni IP).
    """
    maintenant = horloge.horodatage()
    if cle_appareil is not None:
        return _nombre_echecs(connexion, cle_appareil, maintenant) >= SEUIL_COMPTE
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


def _hacher_jeton_appareil(jeton: str | None) -> str | None:
    """SHA-256 du jeton présenté, ou None s'il est absent ou démesuré (traité comme absent)."""
    if not isinstance(jeton, str) or not jeton or len(jeton) > TAILLE_MAX_JETON_APPAREIL:
        return None
    return hashlib.sha256(jeton.encode("utf-8")).hexdigest()


def appareil_reconnu(connexion: sqlite3.Connection, jeton: str | None) -> bool:
    """Vrai si le jeton présenté est en base et non expiré."""
    empreinte = _hacher_jeton_appareil(jeton)
    return empreinte is not None and connexion.execute(
        "SELECT 1 FROM appareils_reconnus WHERE jeton_hash = ? AND expire_le > ?",
        (empreinte, horloge.horodatage()),
    ).fetchone() is not None


def renouveler_appareil(connexion: sqlite3.Connection, formateur_id: int, ancien: str | None) -> str:
    """Remplace le jeton présenté (s'il existe) par un nouveau, valable 90 jours ; renvoie le jeton à mettre
    dans le cookie. Supprime les appareils expirés. À appeler dans la transaction de l'appelant."""
    maintenant = horloge.horodatage()
    connexion.execute("DELETE FROM appareils_reconnus WHERE expire_le <= ?", (maintenant,))
    empreinte = _hacher_jeton_appareil(ancien)
    if empreinte is not None:
        connexion.execute("DELETE FROM appareils_reconnus WHERE jeton_hash = ?", (empreinte,))
    jeton = secrets.token_urlsafe(32)
    connexion.execute(
        "INSERT INTO appareils_reconnus (jeton_hash, formateur_id, expire_le) VALUES (?, ?, ?)",
        (_hacher_jeton_appareil(jeton), formateur_id, maintenant + DUREE_APPAREIL_SECONDES),
    )
    return jeton


def oublier_appareils(connexion: sqlite3.Connection, formateur_id: int) -> None:
    """Retire la reconnaissance de tous les appareils (changement de mot de passe)."""
    connexion.execute("DELETE FROM appareils_reconnus WHERE formateur_id = ?", (formateur_id,))


def poser_cookie_appareil(reponse, jeton: str) -> None:
    """HttpOnly, Secure, SameSite=Strict, Path=/, sans Domain (préfixe __Host-), 90 jours."""
    reponse.set_cookie(
        NOM_COOKIE_APPAREIL,
        jeton,
        max_age=DUREE_APPAREIL_SECONDES,
        path="/",
        secure=True,
        httponly=True,
        samesite="strict",
    )


@dataclass(frozen=True)
class Reservation:
    """Lignes d'échec insérées d'avance par une tentative : « ip », et soit « compte », soit « appareil »
    (appareil reconnu : aucune ligne « compte »)."""

    compte_id: int | None
    ip_id: int
    appareil_id: int | None = None
    cle_appareil: str | None = field(default=None, repr=False)


def reserver_tentative(
    connexion: sqlite3.Connection, cles: Cles, jeton_appareil: str | None = None
) -> Reservation | None:
    """Contrôle du blocage ET enregistrement d'avance de l'échec, dans une seule transaction.

    `BEGIN IMMEDIATE` sérialise les requêtes simultanées : il est impossible de dépasser le seuil
    en lançant N tentatives en parallèle. Renvoie None si bloqué (rien n'est enregistré). Le calcul
    argon2 se fait APRÈS, hors transaction. Le succès supprime ensuite les lignes réservées
    (`confirmer_succes`, `annuler_reservation`). La reconnaissance de l'appareil est lue dans la même
    transaction ; reconnu, seul son compteur décide du blocage et aucune ligne « compte » n'est écrite.
    """
    with db.transaction(connexion):
        cle_appareil = None
        if appareil_reconnu(connexion, jeton_appareil):
            cle_appareil = PREFIXE_APPAREIL + _hacher_jeton_appareil(jeton_appareil)
        if est_bloque(connexion, cles, cle_appareil):
            return None
        maintenant = horloge.horodatage()
        connexion.execute("DELETE FROM tentatives_connexion WHERE instant <= ?", (maintenant - CONSERVATION_SECONDES,))
        compte_id = appareil_id = None
        if cle_appareil is None:
            compte_id = connexion.execute(
                "INSERT INTO tentatives_connexion (cle, instant) VALUES (?, ?)", (cles.compte, maintenant)
            ).lastrowid
        ip_id = connexion.execute(
            "INSERT INTO tentatives_connexion (cle, instant) VALUES (?, ?)", (cles.ip, maintenant)
        ).lastrowid
        if cle_appareil is not None:
            appareil_id = connexion.execute(
                "INSERT INTO tentatives_connexion (cle, instant) VALUES (?, ?)", (cle_appareil, maintenant)
            ).lastrowid
    return Reservation(compte_id, ip_id, appareil_id, cle_appareil)


def confirmer_succes(connexion: sqlite3.Connection, cles: Cles, reservation: Reservation) -> None:
    """Connexion réussie : efface la seule ligne « ip » réservée, et les échecs « appareil » (appareil
    reconnu : le compteur du compte n'est jamais touché) ou « compte » (sinon)."""
    cle = cles.compte if reservation.cle_appareil is None else reservation.cle_appareil
    connexion.execute("DELETE FROM tentatives_connexion WHERE cle = ?", (cle,))
    connexion.execute("DELETE FROM tentatives_connexion WHERE id = ?", (reservation.ip_id,))


def annuler_reservation(connexion: sqlite3.Connection, reservation: Reservation) -> None:
    """Vérification réussie sans connexion (ex. ancien mot de passe correct) : supprime les lignes réservées.

    Un identifiant absent (`None`) ne désigne aucune ligne (`id IN (NULL, …)`).
    """
    connexion.execute(
        "DELETE FROM tentatives_connexion WHERE id IN (?, ?, ?)",
        (reservation.compte_id, reservation.ip_id, reservation.appareil_id),
    )


def abandonner_reservation(connexion: sqlite3.Connection, reservation: Reservation) -> None:
    """Aucune vérification n'a eu lieu (service occupé, 503) : supprime les lignes réservées, atomiquement.

    Le 503 ne compte donc ni comme un échec ni comme une tentative. Transaction `BEGIN IMMEDIATE` propre.
    """
    with db.transaction(connexion):
        annuler_reservation(connexion, reservation)
