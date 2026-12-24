import logging

import pytest
from fastapi.testclient import TestClient

from app import db
from app.config import ErreurConfiguration
from app.modeles import formateur
from app.securite import compte_initial as ci
from app.securite import mots_de_passe as mdp

IDENT = "formatrice-marie"
MDP1 = "mot-de-passe-initial-1"
MDP2 = "mot-de-passe-initial-2"
MDP3 = "mot-de-passe-initial-3"
SECRETS = (IDENT, MDP1, MDP2, MDP3)


def env(mdp_init=None, ident=IDENT, reinit=None):
    e = {}
    if ident is not None:
        e[ci.VAR_IDENTIFIANT] = ident
    if mdp_init is not None:
        e[ci.VAR_MOT_DE_PASSE] = mdp_init
    if reinit is not None:
        e[ci.VAR_REINITIALISER] = reinit
    return e


def demarrer(connexion, e):
    ci.appliquer_au_demarrage(connexion, e)


def sans_secret(caplog, *extra):
    for s in (*SECRETS, *extra, "$argon2id"):
        assert s not in caplog.text


def ajouter_donnees(connexion):
    connexion.execute(
        "INSERT INTO sessions (jeton_hash, formateur_id, csrf, cree_le, derniere_activite, expire_le) "
        "VALUES ('h1', 1, 'c', 1, 1, 9999999999)"
    )
    connexion.execute(
        "INSERT INTO tentatives_connexion (cle, instant) VALUES ('compte:abc', 1), ('ip:def', 1)"
    )


def messages_depuis(caplog, debut):
    """Messages journalisés à partir de l'indice `debut` : les journaux ne sont jamais effacés (L7)."""
    return "\n".join(r.getMessage() for r in caplog.records[debut:])


def nb(connexion, requete):
    return connexion.execute(requete).fetchone()[0]


@pytest.fixture(autouse=True)
def _niveau(caplog):
    caplog.set_level(logging.DEBUG)


# --- n°2 : démarrage ---
def test_creation_du_compte(connexion, caplog):
    demarrer(connexion, env(MDP1))
    f = formateur.lire(connexion)
    assert f.identifiant == IDENT and f.doit_changer_mdp is True
    assert mdp.verifier(f.mot_de_passe_hash, MDP1)
    assert mdp.verifier(f.mdp_env_hash, MDP1)
    assert f.mdp_env_hash != f.mot_de_passe_hash  # autre sel
    assert "Compte formateur créé" in caplog.text
    sans_secret(caplog)


@pytest.mark.parametrize(
    "e, variable",
    [
        (env(MDP1, ident=None), ci.VAR_IDENTIFIANT),
        (env(MDP1, ident="ab"), ci.VAR_IDENTIFIANT),
        (env(MDP1, ident="x" * 65), ci.VAR_IDENTIFIANT),
        (env(None), ci.VAR_MOT_DE_PASSE),
        (env("court"), ci.VAR_MOT_DE_PASSE),
        (env(IDENT), ci.VAR_MOT_DE_PASSE),
        (env("x" * 257), ci.VAR_MOT_DE_PASSE),
    ],
)
def test_creation_refusee(connexion, e, variable, caplog):
    with pytest.raises(ErreurConfiguration) as exc:
        demarrer(connexion, e)
    message = str(exc.value)
    assert variable in message
    for valeur in e.values():
        assert not valeur or valeur not in message
    assert formateur.lire(connexion) is None
    sans_secret(caplog)


def test_compte_existant_variables_differentes_ignorees(connexion, caplog):
    demarrer(connexion, env(MDP1))
    avant = formateur.lire(connexion)
    debut = len(caplog.records)
    demarrer(connexion, env(MDP2, ident="autre-identifiant"))
    demarrer(connexion, env(MDP3, ident="autre-identifiant", reinit="0"))
    assert formateur.lire(connexion) == avant
    nouveaux = messages_depuis(caplog, debut)
    assert ci.VAR_MOT_DE_PASSE in nouveaux and "toujours définie" in nouveaux
    sans_secret(caplog, "autre-identifiant")


def test_compte_existant_sans_variables_aucun_avertissement(connexion, caplog):
    demarrer(connexion, env(MDP1))
    debut = len(caplog.records)
    demarrer(connexion, {})
    assert caplog.records[debut:] == []
    sans_secret(caplog)


# --- n°3 : réinitialisation ---
def test_reinitialisation_appliquee(connexion, caplog):
    demarrer(connexion, env(MDP1))
    formateur.mettre_a_jour_mot_de_passe(connexion, mdp.hacher("mot-de-passe-du-formateur"), False)
    ajouter_donnees(connexion)
    debut = len(caplog.records)
    demarrer(connexion, env(MDP2, reinit="1"))
    f = formateur.lire(connexion)
    assert f.identifiant == IDENT
    assert mdp.verifier(f.mot_de_passe_hash, MDP2)
    assert not mdp.verifier(f.mot_de_passe_hash, MDP1)
    assert not mdp.verifier(f.mot_de_passe_hash, "mot-de-passe-du-formateur")
    assert mdp.verifier(f.mdp_env_hash, MDP2)
    assert f.doit_changer_mdp is True
    assert nb(connexion, "SELECT COUNT(*) FROM sessions") == 0
    cles = [r[0] for r in connexion.execute("SELECT cle FROM tentatives_connexion")]
    assert cles == ["ip:def"]
    assert "réinitialisé depuis l'environnement" in messages_depuis(caplog, debut)
    sans_secret(caplog)


def test_reinitialisation_supprime_session_kiosque(connexion):
    demarrer(connexion, env(MDP1))
    ajouter_donnees(connexion)
    formation = connexion.execute(
        "INSERT INTO formations (nom, date_debut, date_fin) VALUES ('F', '2026-12-01', '2026-12-02')"
    ).lastrowid
    dj = connexion.execute(
        "INSERT INTO demi_journees (formation_id, date, creneau, heure_debut) "
        "VALUES (?, '2026-12-01', 'matin', '09:00')",
        (formation,),
    ).lastrowid
    connexion.execute(
        "INSERT INTO sessions (jeton_hash, formateur_id, csrf, cree_le, derniere_activite, expire_le, "
        "kiosque_demi_journee_id) VALUES ('h2', 1, 'c', 1, 1, 9999999999, ?)",
        (dj,),
    )
    assert nb(connexion, "SELECT COUNT(*) FROM sessions") == 2
    demarrer(connexion, env(MDP2, reinit="1"))
    assert nb(connexion, "SELECT COUNT(*) FROM sessions") == 0
    assert nb(connexion, "SELECT COUNT(*) FROM demi_journees") == 1  # données métier intactes


# --- n°4 : même démarrage répété ---
def test_reinitialisation_une_seule_fois(connexion, caplog):
    demarrer(connexion, env(MDP1))
    demarrer(connexion, env(MDP2, reinit="1"))
    avant = formateur.lire(connexion)
    connexion.execute(
        "INSERT INTO sessions (jeton_hash, formateur_id, csrf, cree_le, derniere_activite, expire_le) "
        "VALUES ('apres', 1, 'c', 1, 1, 9999999999)"
    )
    debut = len(caplog.records)
    demarrer(connexion, env(MDP2, reinit="1"))
    assert formateur.lire(connexion) == avant
    assert nb(connexion, "SELECT COUNT(*) FROM sessions WHERE jeton_hash = 'apres'") == 1
    assert (
        "Réinitialisation déjà appliquée : retirez FORMATEUR_REINITIALISER et "
        "FORMATEUR_MOT_DE_PASSE_INITIAL de la configuration. Pour une nouvelle réinitialisation, "
        "utilisez un nouveau mot de passe jamais employé."
    ) in messages_depuis(caplog, debut)
    sans_secret(caplog)


def test_creation_puis_reinitialisation_meme_mdp_sans_effet(connexion, caplog):
    demarrer(connexion, env(MDP1))
    avant = formateur.lire(connexion)
    demarrer(connexion, env(MDP1, reinit="1"))
    assert formateur.lire(connexion) == avant
    assert "déjà appliquée" in caplog.text


# --- n°5 : mot de passe changé par le formateur ---
def test_mot_de_passe_du_formateur_conserve(connexion):
    demarrer(connexion, env(MDP1))
    demarrer(connexion, env(MDP2, reinit="1"))
    nouveau = mdp.hacher("choisi-par-le-formateur")
    formateur.mettre_a_jour_mot_de_passe(connexion, nouveau, False)
    demarrer(connexion, env(MDP2, reinit="1"))
    f = formateur.lire(connexion)
    assert f.mot_de_passe_hash == nouveau and f.doit_changer_mdp is False


# --- n°6 : valeurs invalides ---
@pytest.mark.parametrize("valeur", ["oui", "true", "", "2", " 1", "yes"])
@pytest.mark.parametrize("avec_compte", [True, False])
def test_reinitialiser_valeur_invalide(connexion, valeur, avec_compte, caplog):
    if avec_compte:
        demarrer(connexion, env(MDP1))
    avant = formateur.lire(connexion)
    with pytest.raises(ErreurConfiguration) as exc:
        demarrer(connexion, env(MDP2, reinit=valeur))
    assert ci.VAR_REINITIALISER in str(exc.value)
    assert MDP2 not in str(exc.value)
    assert formateur.lire(connexion) == avant
    sans_secret(caplog)


@pytest.mark.parametrize(
    "mdp_init, variable_attendue",
    [(None, ci.VAR_MOT_DE_PASSE), ("x" * 11, ci.VAR_MOT_DE_PASSE), (IDENT, ci.VAR_MOT_DE_PASSE)],
)
def test_reinitialisation_refusee_mot_de_passe_invalide(connexion, mdp_init, variable_attendue, caplog):
    demarrer(connexion, env(MDP1))
    avant = formateur.lire(connexion)
    with pytest.raises(ErreurConfiguration) as exc:
        demarrer(connexion, env(mdp_init, reinit="1"))
    assert variable_attendue in str(exc.value)
    assert IDENT not in str(exc.value)
    assert mdp_init is None or mdp_init not in str(exc.value)
    assert formateur.lire(connexion) == avant
    sans_secret(caplog)


# --- n°7 : base vide + REINITIALISER=1 ---
def test_base_vide_avec_reinitialiser(connexion, caplog):
    demarrer(connexion, env(MDP1, reinit="1"))
    f = formateur.lire(connexion)
    assert f.identifiant == IDENT and f.doit_changer_mdp is True
    assert mdp.verifier(f.mot_de_passe_hash, MDP1)
    assert "sans effet" in caplog.text and "Compte formateur créé" in caplog.text
    sans_secret(caplog)


# --- n°8 : atomicité ---
def test_erreur_en_cours_de_reinitialisation_aucune_modification(connexion, caplog):
    demarrer(connexion, env(MDP1))
    ajouter_donnees(connexion)
    avant = formateur.lire(connexion)
    connexion.execute("DROP TABLE tentatives_connexion")  # fait échouer la dernière étape
    with pytest.raises(Exception) as exc:
        demarrer(connexion, env(MDP2, reinit="1"))
    assert not isinstance(exc.value, ErreurConfiguration)
    assert not connexion.in_transaction
    assert formateur.lire(connexion) == avant
    assert nb(connexion, "SELECT COUNT(*) FROM sessions") == 1
    assert MDP2 not in str(exc.value)
    sans_secret(caplog)


# --- n°9 : démarrage de l'application (lifespan) ---
def test_lifespan_refuse_sans_variables(configuration):
    from fastapi.testclient import TestClient

    from app.main import create_app

    application = create_app(configuration, env={})
    with pytest.raises(ErreurConfiguration):
        with TestClient(application):
            pass


def test_lifespan_cree_le_compte_et_ne_journalise_rien_de_secret(configuration, caplog):
    from fastapi.testclient import TestClient

    from app.main import create_app

    application = create_app(configuration, env=env(MDP1))
    with TestClient(application):
        pass
    c = db.connecter(configuration.chemin_base)
    try:
        assert formateur.lire(c).identifiant == IDENT
    finally:
        c.close()
    sans_secret(caplog)


# --- corrections de relecture ---
def test_reinitialisation_ne_change_pas_l_identifiant(connexion):
    demarrer(connexion, env(MDP1))
    demarrer(connexion, env(MDP2, ident="autre-identifiant", reinit="1"))
    f = formateur.lire(connexion)
    assert f.identifiant == IDENT
    assert mdp.verifier(f.mot_de_passe_hash, MDP2)


def test_reinitialisation_mot_de_passe_egal_identifiant_existant_refuse(connexion):
    demarrer(connexion, env(MDP1))
    avant = formateur.lire(connexion)
    with pytest.raises(ErreurConfiguration) as exc:
        demarrer(connexion, env(IDENT, ident="autre-identifiant", reinit="1"))
    assert ci.VAR_MOT_DE_PASSE in str(exc.value) and IDENT not in str(exc.value)
    assert formateur.lire(connexion) == avant


def test_reinitialisation_mot_de_passe_commencant_par_autre_identifiant_accepte(connexion):
    demarrer(connexion, env(MDP1))
    nouveau = "autre-identifiant"  # commence par l'identifiant fourni (ignoré), différent de l'identifiant du compte
    assert len(nouveau) >= 12
    demarrer(connexion, env(nouveau, ident="autre-identifiant", reinit="1"))
    assert mdp.verifier(formateur.lire(connexion).mot_de_passe_hash, nouveau)


class EnvEspion(dict):
    def __init__(self, *args):
        super().__init__(*args)
        self.lues = []

    def get(self, cle, defaut=None):
        self.lues.append(cle)
        return super().get(cle, defaut)

    def __getitem__(self, cle):
        self.lues.append(cle)
        return super().__getitem__(cle)


@pytest.mark.parametrize("reinit", [None, "0"])
def test_compte_existant_ne_lit_ni_identifiant_ni_mot_de_passe(connexion, reinit):
    demarrer(connexion, env(MDP1))
    e = EnvEspion(env(MDP2, ident="autre-identifiant", reinit=reinit))
    demarrer(connexion, e)
    assert ci.VAR_IDENTIFIANT not in e.lues
    assert ci.VAR_MOT_DE_PASSE not in e.lues


@pytest.mark.parametrize("variable", [ci.VAR_IDENTIFIANT, ci.VAR_MOT_DE_PASSE])
def test_creation_variable_vide_refusee(connexion, variable):
    e = env(MDP1)
    e[variable] = ""
    with pytest.raises(ErreurConfiguration) as exc:
        demarrer(connexion, e)
    assert variable in str(exc.value)
    assert formateur.lire(connexion) is None


def test_identifiant_non_encodable_refuse_sans_valeur(connexion):
    with pytest.raises(ErreurConfiguration) as exc:
        demarrer(connexion, env(MDP1, ident="abc\udcffdef"))
    assert ci.VAR_IDENTIFIANT in str(exc.value)
    assert "\udcff" not in str(exc.value) and "abc" not in str(exc.value)
    assert formateur.lire(connexion) is None


def test_mot_de_passe_non_encodable_refuse_sans_valeur(connexion):
    mauvais = "mot-de-passe-\udcff-long"
    with pytest.raises(ErreurConfiguration) as exc:
        demarrer(connexion, env(mauvais))
    assert ci.VAR_MOT_DE_PASSE in str(exc.value)
    assert "\udcff" not in str(exc.value) and "mot-de-passe" not in str(exc.value)
    assert formateur.lire(connexion) is None


def test_reinitialisation_concurrente_rien_ecrase(connexion, caplog, monkeypatch):
    demarrer(connexion, env(MDP1))
    ajouter_donnees(connexion)
    autre_hash = mdp.hacher(MDP3)
    reel = mdp.hacher
    appels = []

    def hacher_puis_concurrent(valeur):
        appels.append(1)
        resultat = reel(valeur)
        if len(appels) == 2:  # l'autre processus applique sa réinitialisation pendant le calcul
            formateur.mettre_a_jour_mot_de_passe(connexion, autre_hash, True)
            formateur.mettre_a_jour_mdp_env_hash(connexion, autre_hash)
        return resultat

    monkeypatch.setattr(mdp, "hacher", hacher_puis_concurrent)
    debut = len(caplog.records)
    demarrer(connexion, env(MDP2, reinit="1"))
    f = formateur.lire(connexion)
    assert f.mot_de_passe_hash == autre_hash and f.mdp_env_hash == autre_hash
    assert nb(connexion, "SELECT COUNT(*) FROM sessions") == 1
    assert nb(connexion, "SELECT COUNT(*) FROM tentatives_connexion") == 2
    assert "déjà appliquée" in messages_depuis(caplog, debut)
    assert not connexion.in_transaction
    sans_secret(caplog)


def test_creation_concurrente_rien_ecrase(connexion, caplog, monkeypatch):
    autre_hash = mdp.hacher(MDP3)
    reel = mdp.hacher
    appels = []

    def hacher_puis_concurrent(valeur):
        appels.append(1)
        resultat = reel(valeur)
        if len(appels) == 2:
            formateur.inserer(connexion, "premier-arrive", autre_hash, autre_hash)
        return resultat

    monkeypatch.setattr(mdp, "hacher", hacher_puis_concurrent)
    demarrer(connexion, env(MDP1))
    f = formateur.lire(connexion)
    assert f.identifiant == "premier-arrive" and f.mot_de_passe_hash == autre_hash
    assert "Compte déjà créé par un autre processus" in caplog.text
    assert "Compte formateur créé" not in caplog.text
    assert not connexion.in_transaction


# --- M1b : aucune place de calcul au démarrage : échec fermé (décision 2 de 15.13.5) ---
def test_demarrage_sans_place_de_calcul_echoue_sans_rien_ecrire(application, connexion, monkeypatch):
    monkeypatch.setattr(mdp, "DELAI_ATTENTE_S", 0.0)
    pris = 0
    try:
        for _ in range(2):
            assert mdp._SEMAPHORE.acquire(blocking=False)
            pris += 1
        with pytest.raises(mdp.Occupe) as erreur:
            with TestClient(application):
                pass
    finally:
        for _ in range(pris):
            mdp._SEMAPHORE.release()
    assert str(erreur.value) == ""  # aucune donnée dans le message
    assert formateur.lire(connexion) is None
    with TestClient(application):  # témoin : la place rendue, le même démarrage crée le compte
        pass
    assert formateur.lire(connexion) is not None
