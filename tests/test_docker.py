"""Image Docker, Compose et Caddy (M12) : contrôles statiques, sans construction d'image.

Chaque vérificateur renvoie la liste des codes d'écart. Le fichier réel doit donner une liste vide ; chaque témoin
fautif (le fichier réel avec une seule altération) doit donner exactement le code de la branche qu'il vise, et un
test exige un témoin pour chaque code. Sans PyYAML (aucune dépendance ajoutée), `compose.yaml` est lu par un lecteur
strict d'un sous-ensemble de YAML, recoupé avec `docker compose config` quand il est disponible.
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import shutil
import subprocess
import sys
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

from app import lancement
from app.config import charger_configuration
from app.securite.entetes import DELAI_LECTURE_CORPS_S, TAILLE_MAX_REQUETE
from app.securite.limitation import ip_client
from tests.conftest import CLE_DE_TEST

pytestmark = pytest.mark.usefixtures("hygiene_sortie")

RACINE = Path(__file__).resolve().parents[1]


def texte(nom: str) -> str:
    return (RACINE / nom).read_text(encoding="utf-8")


def alterer(source: str, ancien: str, nouveau: str) -> str:
    """Témoin fautif : une seule altération, dont la cible doit exister (sinon le témoin ne prouve rien)."""
    assert source.count(ancien) >= 1, f"cible absente : {ancien!r}"
    return source.replace(ancien, nouveau, 1)


class Ecarts(list):
    def __init__(self, codes: frozenset[str]) -> None:
        super().__init__()
        self.codes = codes

    def si(self, condition: object, code: str) -> None:
        assert code in self.codes
        if condition and code not in self:
            self.append(code)


# --- Dockerfile -------------------------------------------------------------------------------------------------

CODES_DOCKERFILE = frozenset({
    "syntaxe", "base", "paquets", "installation", "projet", "copie", "secret", "reseau-proxy", "bytecode",
    "utilisateur", "donnees", "commande", "point-d-entree", "sante-options", "sante-commande",
})
BASE = re.compile(r"python:3\.(1[1-9]|[2-9][0-9])\.[0-9]+-slim[a-z-]*@sha256:[0-9a-f]{64}")
PIP_ATTENDU = ["pip", "install", "--require-hashes", "--no-deps", "--only-binary=:all:", "-r", "contraintes.txt"]
NOM_SECRET = re.compile(r"(?i)(cle|secret|mot_de_passe|password|passwd|token|jeton|api_key|FORMATEUR_|EMARGEMENT_CLE)")
CMD_ATTENDUE = ["python", "-m", "app", "--host", "0.0.0.0", "--port", "8000", "--exiger-en-ligne"]
OPTIONS_SANTE = ["--interval=30s", "--timeout=5s", "--start-period=20s", "--retries=3"]


def lire_dockerfile(source: str) -> list[tuple[str, str]]:
    instructions, courante = [], ""
    for ligne in source.splitlines():
        if ligne.lstrip().startswith("#"):
            continue
        if ligne.rstrip().endswith("\\"):
            courante += ligne.rstrip()[:-1] + " "
            continue
        courante = (courante + ligne).strip()
        if courante:
            nom, _, reste = courante.partition(" ")
            instructions.append((nom.upper(), reste.strip()))
        courante = ""
    return instructions


def verifier_dockerfile(source: str) -> list[str]:
    e = Ecarts(CODES_DOCKERFILE)
    instructions = lire_dockerfile(source)

    def toutes(nom):
        return [args for n, args in instructions if n == nom]

    # Une directive « syntax » ferait télécharger un interpréteur de Dockerfile.
    e.si(re.search(r"(?im)^\s*#\s*syntax\s*=", source), "syntaxe")
    depuis = toutes("FROM")
    e.si(len(depuis) != 1 or not BASE.fullmatch(depuis[0]), "base")

    commandes = [c.split() for args in toutes("RUN") for c in re.split(r"&&|\|\||;|\|", args)]
    interdits = {"apt", "apt-get", "apk", "curl", "wget", "easy_install"}
    e.si(any(c and c[0] in interdits for c in commandes) or toutes("ADD"), "paquets")
    pips = [c for c in commandes if "install" in c and any(mot in ("pip", "pip3") for mot in c)]
    options_exigees = {"--require-hashes", "--no-deps"}
    e.si(any(not options_exigees <= set(c) for c in pips) or PIP_ATTENDU not in pips, "installation")
    # Ni « pip install . » ni « -e . » : setuptools serait téléchargé sans empreinte (15.20, décision 5).
    e.si(any({".", "-e", "./", "/app"} & set(c) for c in pips), "projet")

    sources = [mot for args in toutes("COPY") for mot in args.split()[:-1]]
    e.si(sorted(sources) != ["app", "contraintes.txt"], "copie")

    variables = [
        nom for args in toutes("ENV") + toutes("ARG") for nom in re.findall(r"(?:^|\s)([A-Za-z_][A-Za-z0-9_]*)=", args)
    ]
    variables += [args.split()[0] for args in toutes("ARG")]
    e.si(any(NOM_SECRET.search(v) for v in variables), "secret")
    # L'adresse du visiteur n'est réécrite que par l'application (15.15.5).
    e.si("FORWARDED_ALLOW_IPS" in variables, "reseau-proxy")
    e.si(not any("PYTHONDONTWRITEBYTECODE=1" in args.split() for args in toutes("ENV")), "bytecode")

    utilisateurs = toutes("USER")
    e.si(not utilisateurs or not re.fullmatch(r"[1-9][0-9]*(:[1-9][0-9]*)?", utilisateurs[-1]), "utilisateur")
    donnees = [["mkdir", "/data"], ["chown", "10001:10001", "/data"], ["chmod", "0700", "/data"]]
    e.si(any(c not in commandes for c in donnees), "donnees")

    cmd = toutes("CMD")
    e.si(len(cmd) != 1 or _json(cmd[0]) != CMD_ATTENDUE, "commande")
    e.si(toutes("ENTRYPOINT"), "point-d-entree")

    sante = toutes("HEALTHCHECK")
    options, _, commande = sante[-1].partition("CMD ") if sante else ("", "", "")
    e.si(options.split() != OPTIONS_SANTE, "sante-options")
    argv = _json(commande)
    e.si(
        not argv
        or argv[:2] != ["python", "-c"]
        or "http://127.0.0.1:8000/sante'" not in argv[-1]
        or "b'ok'" not in argv[-1],
        "sante-commande",
    )
    return e


def _json(valeur: str):
    try:
        return json.loads(valeur)
    except ValueError:
        return None


DF = texte("Dockerfile")
LIGNE_PIP = "pip install --require-hashes --no-deps --only-binary=:all: -r contraintes.txt"
TEMOINS_DOCKERFILE = [
    ("syntaxe", "syntaxe", "# Image de", "# syntax=docker/dockerfile:1\n# Image de"),
    ("sans-empreinte", "base", "-trixie@sha256:", "-trixie #"),
    ("python-3.10", "base", "python:3.13.18", "python:3.10.9"),
    ("deux-bases", "base", "\nENV PYTHON", "\nFROM alpine\nENV PYTHON"),
    ("apt", "paquets", "&& pip check", "&& apt-get update"),
    ("add-url", "paquets", "COPY app /app", "COPY app /app\nADD https://exemple.invalid/x /x"),
    ("sans-empreintes-pip", "installation", "--require-hashes ", ""),
    ("avec-dependances", "installation", "--no-deps ", ""),
    ("second-pip-libre", "installation", "&& pip check", "&& pip install gunicorn"),
    ("source-autorisee", "installation", "--only-binary=:all: ", ""),
    ("pip-absent", "installation", LIGNE_PIP, "true"),
    ("projet-installe", "projet", "&& pip check", "&& pip install --require-hashes --no-deps ."),
    ("projet-editable", "projet", "&& pip check", "&& pip install --require-hashes --no-deps -e /app"),
    ("copie-totale", "copie", "COPY app /app", "COPY . /app"),
    ("copie-env", "copie", "COPY app /app", "COPY app /app\nCOPY .env /"),
    ("secret-env", "secret", "PIP_NO_CACHE_DIR=1", "PIP_NO_CACHE_DIR=1 EMARGEMENT_CLE_SECRETE=abc"),
    ("secret-arg", "secret", "WORKDIR /", "ARG MOT_DE_PASSE\nWORKDIR /"),
    ("forwarded", "reseau-proxy", "PIP_NO_CACHE_DIR=1", "PIP_NO_CACHE_DIR=1 FORWARDED_ALLOW_IPS=*"),
    ("bytecode", "bytecode", "PYTHONDONTWRITEBYTECODE=1 ", ""),
    ("root", "utilisateur", "USER 10001:10001", "USER 0:0"),
    ("root-nomme", "utilisateur", "USER 10001:10001", "USER root"),
    ("sans-user", "utilisateur", "USER 10001:10001", ""),
    ("retour-root", "utilisateur", "EXPOSE 8000", "USER root\nEXPOSE 8000"),
    ("data-755", "donnees", "chmod 0700 /data", "chmod 0755 /data"),
    ("data-root", "donnees", "chown 10001:10001 /data", "chown 0:0 /data"),
    ("data-absent", "donnees", "&& mkdir /data", "&& true"),
    ("uvicorn-direct", "commande", '"-m", "app"', '"-m", "uvicorn"'),
    ("forme-shell", "commande",
     'CMD ["python", "-m", "app", "--host", "0.0.0.0", "--port", "8000", "--exiger-en-ligne"]',
     "CMD python -m app --host 0.0.0.0 --port 8000 --exiger-en-ligne"),
    ("en-ligne-non-exige", "commande", ', "--exiger-en-ligne"', ""),
    ("boucle-locale", "commande", '"0.0.0.0"', '"127.0.0.1"'),
    ("deux-cmd", "commande", "EXPOSE 8000",
     'EXPOSE 8000\nCMD ["python", "-m", "app", "--host", "0.0.0.0", "--port", "8000", "--exiger-en-ligne"]'),
    ("sante-forme-shell", "sante-commande", 'CMD ["python", "-c",', "CMD python -c"),
    ("entrypoint", "point-d-entree", "EXPOSE 8000", 'ENTRYPOINT ["sh", "-c"]\nEXPOSE 8000'),
    ("intervalle", "sante-options", "--interval=30s", "--interval=5m"),
    ("reprises", "sante-options", " --retries=3", ""),
    ("sante-absente", "sante-commande", "CMD [\"python\", \"-c\"", "CMD [\"curl\", \"-f\""),
    ("corps-non-verifie", "sante-commande", "== b'ok'", "!= None"),
    ("autre-chemin", "sante-commande", ":8000/sante'", ":8000/connexion'"),
]


def test_dockerfile_conforme():
    assert verifier_dockerfile(DF) == []


@pytest.mark.parametrize("nom, code, ancien, nouveau", TEMOINS_DOCKERFILE, ids=[t[0] for t in TEMOINS_DOCKERFILE])
def test_temoin_dockerfile(nom, code, ancien, nouveau):
    assert verifier_dockerfile(alterer(DF, ancien, nouveau)) == [code]


def test_chaque_ecart_du_dockerfile_a_un_temoin():
    assert {t[1] for t in TEMOINS_DOCKERFILE} == CODES_DOCKERFILE


def test_cmd_acceptee_telle_quelle_par_le_lanceur(monkeypatch):
    appels = []
    monkeypatch.setattr(lancement, "PAR_LE_LANCEUR", False)
    monkeypatch.setattr(lancement, "EN_LIGNE_EXIGE", False)
    monkeypatch.setattr(lancement.uvicorn, "run", lambda *a, **k: appels.append(k))
    cmd = next(json.loads(a) for n, a in lire_dockerfile(DF) if n == "CMD")
    lancement.principal(cmd[3:])
    assert (appels[0]["host"], appels[0]["port"]) == ("0.0.0.0", 8000)
    assert lancement.EN_LIGNE_EXIGE is True


# --- Contrôle de santé, exécuté -----------------------------------------------------------------------------------


@contextmanager
def serveur_sante(statut: int, corps: bytes):
    class Reponse(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(statut if self.path == "/sante" else 404)
            self.send_header("Content-Length", str(len(corps)))
            self.end_headers()
            self.wfile.write(corps)

        def log_message(self, *args):
            pass

    serveur = ThreadingHTTPServer(("127.0.0.1", 0), Reponse)
    fil = threading.Thread(target=serveur.serve_forever, daemon=True)
    fil.start()
    try:
        yield serveur.server_address[1]
    finally:
        serveur.shutdown()
        serveur.server_close()


def executer_sante(code: str, port: int) -> int:
    """Lance la commande de santé sur `port`, avec un proxy d'environnement mort (Docker peut en injecter un)."""
    env = {k: v for k, v in os.environ.items() if not k.lower().endswith("_proxy")}
    env["http_proxy"] = "http://127.0.0.1:9"
    commande = [sys.executable, "-c", alterer(code, ":8000/", f":{port}/")]
    return subprocess.run(commande, env=env, capture_output=True, timeout=30, check=False).returncode  # noqa: S603 - code du Dockerfile


def code_de_sante() -> str:
    args = next(a for n, a in lire_dockerfile(DF) if n == "HEALTHCHECK")
    return json.loads(args.partition("CMD ")[2])[-1]


@pytest.mark.parametrize("statut, corps, sain", [(200, b"ok", True), (200, b"ko", False), (500, b"ok", False)])
def test_controle_de_sante(statut, corps, sain):
    with serveur_sante(statut, corps) as port:
        assert (executer_sante(code_de_sante(), port) == 0) is sain


def test_controle_de_sante_sans_serveur():
    with serveur_sante(200, b"ok") as port:
        pass
    assert executer_sante(code_de_sante(), port) != 0


def test_temoin_sante_qui_suivrait_le_proxy_d_environnement():
    fautif = alterer(code_de_sante(), "u.build_opener(u.ProxyHandler({})).open(", "u.urlopen(")
    with serveur_sante(200, b"ok") as port:
        assert executer_sante(fautif, port) != 0


# --- .dockerignore ------------------------------------------------------------------------------------------------


def _motif(motif: str) -> re.Pattern:
    morceaux = re.split(r"(\*\*/|\*\*|\*|\?|\[[^\]]*\])", motif)
    traduction = {"**/": "(?:.*/)?", "**": ".*", "*": "[^/]*", "?": "[^/]"}
    return re.compile("".join(traduction.get(m, m if m.startswith("[") else re.escape(m)) for m in morceaux))


def exclu(source: str, chemin: str) -> bool:
    """Règle de Docker : la dernière ligne qui vise le chemin, ou l'un de ses dossiers parents, l'emporte."""
    parties = chemin.split("/")
    candidats = ["/".join(parties[: i + 1]) for i in range(len(parties))]
    resultat = False
    for ligne in source.splitlines():
        ligne = ligne.strip()
        if not ligne or ligne.startswith("#"):
            continue
        negation = ligne.startswith("!")
        motif = _motif(ligne.lstrip("!").strip("/"))
        if any(motif.fullmatch(c) for c in candidats):
            resultat = not negation
    return resultat


CHEMINS_INTERDITS = [
    ".git/config", ".venv/bin/python", "data/emargement.sqlite3", ".env", ".env.exemple", "emargement.toml",
    "Caddyfile", "compose.yaml", "tests/conftest.py", "docs/conception.md", "scratchpad/essai.py",
    "nouveau-dossier/secret.txt", "app/.env", "app/services/.env.local", "app/x.db", "app/data/y.sqlite3",
    "app/data/y.sqlite3-wal", "app/__pycache__/main.cpython-313.pyc", "app/routes/x.pyc",
]


def verifier_dockerignore(source: str) -> list[str]:
    necessaires = ["contraintes.txt"] + [
        f.relative_to(RACINE).as_posix()
        for f in (RACINE / "app").rglob("*")
        if f.is_file() and "__pycache__" not in f.parts
    ]
    assert len(necessaires) > 20
    return [f"inclus:{c}" for c in CHEMINS_INTERDITS if not exclu(source, c)] + [
        f"exclu:{c}" for c in necessaires if exclu(source, c)
    ]


DI = texte(".dockerignore")


def test_dockerignore_conforme():
    assert verifier_dockerignore(DI) == []


@pytest.mark.parametrize(
    "ancien, nouveau, attendu",
    [
        ("\n*\n", "\n.git\n", "inclus:.venv/bin/python"),
        ("!app\n", "!app\n!tests\n", "inclus:tests/conftest.py"),
        ("**/.env*", "", "inclus:app/.env"),
        ("**/*.db", "", "inclus:app/x.db"),
        ("**/*.sqlite3*", "", "inclus:app/data/y.sqlite3-wal"),
        ("**/__pycache__\n**/*.py[cod]", "", "inclus:app/__pycache__/main.cpython-313.pyc"),
        ("**/*.py[cod]", "", "inclus:app/routes/x.pyc"),
        ("!contraintes.txt\n", "", "exclu:contraintes.txt"),
        ("!app\n", "", "exclu:app/main.py"),
    ],
)
def test_temoin_dockerignore(ancien, nouveau, attendu):
    assert attendu in verifier_dockerignore(alterer(DI, ancien, nouveau))


# --- Lecteur YAML strict -------------------------------------------------------------------------------------------


def lire_yaml(source: str):
    """Sous-ensemble de YAML : dictionnaires et listes en bloc, scalaires, `{}`. Tout le reste est refusé."""
    lignes = []
    for brut in source.splitlines():
        # Un « # » ouvre un commentaire en début de ligne ou après un blanc, hors guillemets.
        utile = "" if brut.lstrip().startswith("#") else re.match(r"""(?:"[^"]*"|'[^']*'|(?!\s#).)*""", brut)[0]
        ligne = utile.rstrip()
        if "\t" in ligne:
            raise ValueError("tabulation")
        if ligne:
            lignes.append((len(ligne) - len(ligne.lstrip()), ligne.lstrip()))

    def scalaire(v):
        if v == "{}":
            return {}
        if len(v) > 1 and v[0] == v[-1] and v[0] in "\"'":
            return v[1:-1]
        if v[0] in "&*|>[{!%@`\"'":
            raise ValueError(f"forme non admise : {v}")
        if v in ("true", "false"):
            return v == "true"
        return int(v) if re.fullmatch(r"[0-9]+", v) else v

    def bloc(i, retrait):
        if lignes[i][1].startswith("- "):
            liste = []
            while i < len(lignes) and lignes[i][0] == retrait and lignes[i][1].startswith("- "):
                reste = lignes[i][1][2:].strip()
                if re.match(r"[A-Za-z_][\w.-]*:(\s|$)", reste):  # élément dictionnaire, ouvert sur la ligne du tiret
                    lignes[i] = (retrait + 2, reste)
                    valeur, i = bloc(i, retrait + 2)
                else:
                    valeur, i = scalaire(reste), i + 1
                liste.append(valeur)
            return liste, i
        dico = {}
        while i < len(lignes) and lignes[i][0] == retrait and not lignes[i][1].startswith("- "):
            m = re.fullmatch(r"([A-Za-z_][\w.-]*):(?:\s+(.+))?", lignes[i][1])
            if not m or m[1] in dico:
                raise ValueError(f"ligne refusée ou clé répétée : {lignes[i][1]}")
            i += 1
            if m[2] is not None:
                dico[m[1]] = scalaire(m[2])
            elif i < len(lignes) and lignes[i][0] > retrait:
                dico[m[1]], i = bloc(i, lignes[i][0])
            else:
                dico[m[1]] = None
        return dico, i

    valeur, fin = bloc(0, 0)
    if fin != len(lignes):
        raise ValueError("retrait incohérent")
    return valeur


@pytest.mark.parametrize(
    "fautif",
    ["a:\n\tb: 1", "a: &x 1", "a: *x", "a: |\n  b", "a: [1, 2]", "a: {b: 1}", "a: 1\na: 2", "a:\n    b: 1\n  c: 2"],
)
def test_le_lecteur_yaml_refuse(fautif):
    with pytest.raises(ValueError):
        lire_yaml(fautif)


def test_le_lecteur_yaml_lit_un_temoin():
    source = 'a: # c\n  - "0.0.0.0:80:80"\n  - path: .env # c\n    format: raw\nb: {}\nc: true\nd: 3\ne: "# non"\n'
    assert lire_yaml(source) == {
        "a": ["0.0.0.0:80:80", {"path": ".env", "format": "raw"}], "b": {}, "c": True, "d": 3, "e": "# non",
    }


# --- compose.yaml --------------------------------------------------------------------------------------------------

CODES_COMPOSE = frozenset({
    "services", "port-publie", "privilege", "construction", "secrets-env", "environnement",
    "secret-en-clair", "racine", "tmpfs", "droits", "volumes", "remplacement", "arret", "repliques",
    "image-caddy", "ports-caddy", "volumes-caddy", "droits-caddy", "reseaux", "adresses",
})
SOUS_RESEAU = "172.30.0.0/24"
IMAGE_CADDY = re.compile(r"caddy:2\.[0-9]+\.[0-9]+@sha256:[0-9a-f]{64}")


def _liaison(source: str, cible: str) -> dict:
    return {"type": "bind", "source": source, "target": cible, "read_only": True, "bind": {"create_host_path": False}}


def verifier_compose(source: str) -> list[str]:
    e = Ecarts(CODES_COMPOSE)
    doc = lire_yaml(source)
    services = doc.get("services", {})
    if sorted(services) != ["application", "caddy"]:
        return ["services"]
    app, caddy = services["application"], services["caddy"]

    e.si("ports" in app or "network_mode" in app, "port-publie")
    e.si(any({"privileged", "pid", "devices"} & set(s) for s in services.values()), "privilege")
    e.si(app.get("build") != ".", "construction")
    # `format: raw` : un « $ » d'un mot de passe n'est pas interprété par Compose. Caddy ne reçoit aucun secret.
    e.si(app.get("env_file") != [{"path": ".env", "format": "raw"}] or "env_file" in caddy, "secrets-env")
    e.si(app.get("environment") != {"EMARGEMENT_CONFIG": "/emargement.toml"} or "environment" in caddy,
         "environnement")
    e.si(re.search(r"(?im)^[^#\n]*(EMARGEMENT_CLE_SECRETE|FORMATEUR_[A-Z_]+)\s*[:=]", source), "secret-en-clair")
    e.si(app.get("read_only") is not True or caddy.get("read_only") is not True, "racine")
    e.si(app.get("tmpfs") != ["/tmp"], "tmpfs")  # noqa: S108 - dossier en mémoire du conteneur
    durci = {"cap_drop": ["ALL"], "security_opt": ["no-new-privileges:true"]}
    e.si(any(app.get(k) != v for k, v in durci.items()) or "cap_add" in app, "droits")
    e.si(app.get("volumes") != ["donnees:/data", _liaison("./emargement.toml", "/emargement.toml")]
         or "donnees" not in (doc.get("volumes") or {}), "volumes")
    e.si({"command", "entrypoint", "user", "healthcheck"} & set(app), "remplacement")
    e.si(app.get("stop_grace_period") != "20s", "arret")
    e.si("deploy" in app or "scale" in app, "repliques")

    e.si(not IMAGE_CADDY.fullmatch(str(caddy.get("image"))) or "build" in caddy, "image-caddy")
    e.si(caddy.get("ports") != ["0.0.0.0:80:80", "0.0.0.0:443:443"], "ports-caddy")
    e.si(caddy.get("volumes") != [
        _liaison("./Caddyfile", "/etc/caddy/Caddyfile"), "certificats:/data", "configuration_caddy:/config",
    ], "volumes-caddy")
    e.si(any(caddy.get(k) != v for k, v in durci.items()) or caddy.get("cap_add") != ["NET_BIND_SERVICE"]
         or {"command", "entrypoint"} & set(caddy), "droits-caddy")

    reseaux = doc.get("networks") or {}
    interne = reseaux.get("interne") or {}
    e.si(interne.get("internal") is not True or interne.get("ipam") != {"config": [{"subnet": SOUS_RESEAU}]}
         or sorted(app.get("networks", {})) != ["interne"]
         or sorted(caddy.get("networks", {})) != ["interne", "public"], "reseaux")
    # Les deux adresses sont fixes : sinon l'application, démarrée la première, peut prendre celle de Caddy.
    adresses = [((s.get("networks") or {}).get("interne") or {}).get("ipv4_address") for s in (app, caddy)]
    e.si(adresses != ["172.30.0.3", "172.30.0.2"], "adresses")
    return e


CO = texte("compose.yaml")
TEMOINS_COMPOSE = [
    ("service-de-plus", "services", "  caddy:\n", "  autre:\n    image: x\n\n  caddy:\n"),
    ("port-8000", "port-publie", "    env_file:", '    ports:\n      - "8000:8000"\n    env_file:'),
    ("reseau-hote", "port-publie", "    env_file:", "    network_mode: host\n    env_file:"),
    ("privilegie", "privilege", "    env_file:", "    privileged: true\n    env_file:"),
    ("image-tierce", "construction", "    build: .\n", "    build: ./ailleurs\n"),
    ("env-interpole", "secrets-env", "        format: raw\n", ""),
    ("env-a-caddy", "secrets-env", "    depends_on:", "    env_file:\n      - path: .env\n    depends_on:"),
    ("variable-proxy", "environnement", "      EMARGEMENT_CONFIG: /emargement.toml\n",
     "      EMARGEMENT_CONFIG: /emargement.toml\n      FORWARDED_ALLOW_IPS: tous\n"),
    ("variable-caddy", "environnement", "    depends_on:", "    environment:\n      X: y\n    depends_on:"),
    ("cle-ecrite", "secret-en-clair", "name: emargement\n",
     "name: emargement\nx-secrets:\n  EMARGEMENT_CLE_SECRETE: abcdef\n"),
    ("ecriture-libre", "racine", "    read_only: true\n    tmpfs:", "    tmpfs:"),
    ("ecriture-libre-caddy", "racine", "        ipv4_address: 172.30.0.2\n      public: {}\n    read_only: true\n",
     "        ipv4_address: 172.30.0.2\n      public: {}\n"),
    ("sans-tmpfs", "tmpfs", "    tmpfs:\n      - /tmp\n    cap_drop:", "    cap_drop:"),
    ("capacites", "droits", "    cap_drop:\n      - ALL\n", ""),
    ("capacite-ajoutee", "droits", "    stop_grace_period", "    cap_add:\n      - SYS_ADMIN\n    stop_grace_period"),
    ("sans-volume", "volumes", "      - donnees:/data\n", ""),
    ("volume-non-declare", "volumes", "  donnees: {}\n", ""),
    ("config-inscriptible", "volumes", "        target: /emargement.toml\n        read_only: true\n",
     "        target: /emargement.toml\n"),
    ("commande", "remplacement", "    env_file:", "    command: uvicorn app.main:create_app\n    env_file:"),
    ("utilisateur", "remplacement", "    env_file:", '    user: "0"\n    env_file:'),
    ("arret", "arret", "    stop_grace_period: 20s\n", ""),
    ("repliques", "repliques", "    env_file:", "    deploy:\n      replicas: 3\n    env_file:"),
    ("sans-volumes-declares", "volumes", "\nvolumes:\n  donnees: {}\n  certificats: {}\n  configuration_caddy: {}\n", ""),
    ("echelle", "repliques", "    env_file:", "    scale: 3\n    env_file:"),
    ("caddy-construit", "image-caddy", "    depends_on:", "    build: .\n    depends_on:"),
    ("caddy-toutes-capacites", "droits-caddy", "    cap_drop:\n      - ALL\n    cap_add:", "    cap_add:"),
    ("caddy-commande", "droits-caddy", "    depends_on:", "    command: caddy run\n    depends_on:"),
    ("caddy-sans-public", "reseaux", "      public: {}\n    read_only", "    read_only"),
    ("caddy-sans-empreinte", "image-caddy", "caddy:2.11.9@sha256:", "caddy:2.11.9 #"),
    ("ipv6", "ports-caddy", '"0.0.0.0:443:443"', '"443:443"'),
    ("caddyfile-inscriptible", "volumes-caddy", "        target: /etc/caddy/Caddyfile\n        read_only: true\n",
     "        target: /etc/caddy/Caddyfile\n"),
    ("donnees-a-caddy", "volumes-caddy", "      - certificats:/data\n",
     "      - certificats:/data\n      - donnees:/srv\n"),
    ("caddy-capacites", "droits-caddy", "      - NET_BIND_SERVICE\n", "      - NET_ADMIN\n"),
    ("internet", "reseaux", "    internal: true\n", ""),
    ("application-exposee", "reseaux", "        ipv4_address: 172.30.0.3\n",
     "        ipv4_address: 172.30.0.3\n      public: {}\n"),
    ("autre-sous-reseau", "reseaux", "subnet: 172.30.0.0/24", "subnet: 172.31.0.0/16"),
    ("sous-reseau-libre", "reseaux", "    internal: true\n    ipam:\n      config:\n        - subnet: 172.30.0.0/24\n",
     "    internal: true\n"),
    ("adresse-libre", "adresses", "        ipv4_address: 172.30.0.3\n", "        aliases: {}\n"),
    ("caddy-deplace", "adresses", "ipv4_address: 172.30.0.2\n", "ipv4_address: 172.30.0.9\n"),
]


def test_compose_conforme():
    assert verifier_compose(CO) == []


@pytest.mark.parametrize("nom, code, ancien, nouveau", TEMOINS_COMPOSE, ids=[t[0] for t in TEMOINS_COMPOSE])
def test_temoin_compose(nom, code, ancien, nouveau):
    assert verifier_compose(alterer(CO, ancien, nouveau)) == [code]


def test_chaque_ecart_du_compose_a_un_temoin():
    assert {t[1] for t in TEMOINS_COMPOSE} == CODES_COMPOSE


@pytest.mark.skipif(shutil.which("docker") is None, reason="docker absent")
def test_compose_accepte_tel_quel_par_docker(tmp_path):
    env = {"PATH": os.environ["PATH"], "HOME": str(tmp_path)}
    if subprocess.run(["docker", "compose", "version"], env=env, capture_output=True, check=False).returncode:  # noqa: S607 - outil du poste
        pytest.skip("docker compose absent")
    shutil.copy(RACINE / "compose.yaml", tmp_path)
    shutil.copy(RACINE / ".env.exemple", tmp_path / ".env")
    sortie = subprocess.run(
        ["docker", "compose", "config", "--format", "json"],  # noqa: S607 - outil du poste
        cwd=tmp_path, env=env, capture_output=True, text=True, check=False,
    )
    assert sortie.returncode == 0, sortie.stderr
    services = json.loads(sortie.stdout)["services"]
    lu = lire_yaml(CO)["services"]
    assert "ports" not in services["application"]
    assert [p["host_ip"] for p in services["caddy"]["ports"]] == ["0.0.0.0", "0.0.0.0"]
    for nom in ("application", "caddy"):
        assert services[nom]["networks"]["interne"]["ipv4_address"] == lu[nom]["networks"]["interne"]["ipv4_address"]
    assert services["application"]["environment"]["EMARGEMENT_CONFIG"] == "/emargement.toml"


# --- Caddyfile.exemple ---------------------------------------------------------------------------------------------

CODES_CADDY = frozenset({
    "site", "directive", "globale", "admin", "journal", "protocoles", "delais", "taille", "amont",
    "adresse-client", "confiance", "repli",
})
MIO = 1024 * 1024
# Bornes de `request_body` : en dessous, la page de l'application serait remplacée par celle de Caddy pour un envoi
# qu'un usage normal produit (photo de téléphone) ; au-dessus, ce ne serait plus un garde-fou.
TAILLE_MIN_FRONTAL = 32 * MIO
TAILLE_MAX_FRONTAL = 100 * MIO
# Pages de repli : codes d'erreur de Caddy attrapés -> statut répondu.
REPLIS = {("413",): "413", ("502", "503", "504"): "503"}


def lire_caddyfile(source: str) -> list[tuple[list[str], list | None]]:
    """Arbre `(mots, sous-bloc)` ; une accolade ouvrante termine sa ligne, une fermante est seule."""
    pile: list[list] = [[]]
    for brut in source.splitlines():
        mots = re.sub(r"(^|\s)#.*$", "", brut).split()
        if not mots:
            continue
        if mots == ["}"]:
            pile.pop()
        elif mots[-1] == "{":
            enfants: list = []
            pile[-1].append((mots[:-1], enfants))
            pile.append(enfants)
        else:
            pile[-1].append((mots, None))
    assert len(pile) == 1, "accolades non équilibrées"
    return pile[0]


def _plat(noeuds):
    for mots, enfants in noeuds:
        yield mots
        yield from _plat(enfants or [])


def _taille(valeur: str) -> int:
    m = re.fullmatch(r"([0-9]+)(KiB|MiB)", valeur)
    return int(m[1]) * {"KiB": 1024, "MiB": 1024 * 1024}[m[2]] if m else 0


def _repli_conforme(contenu: list | None, statut: str) -> bool:
    """Un seul `respond "texte constant" statut` : ni sous-bloc, ni accolade (donc aucune variable de Caddy)."""
    if len(contenu or []) != 1:
        return False
    mots, enfants = contenu[0]
    return enfants is None and re.fullmatch(rf'respond "[^"{{}}]+" {statut}', " ".join(mots)) is not None


def verifier_caddyfile(source: str) -> list[str]:
    e = Ecarts(CODES_CADDY)
    arbre = lire_caddyfile(source)
    globales = {tuple(m): c for mots, c_ in arbre if not mots for m, c in c_}
    sites = [(mots, c) for mots, c in arbre if mots]

    # Un seul nom de domaine, sans « http:// » ni port : HTTPS et redirection sont alors automatiques.
    e.si(len(sites) != 1 or len(sites[0][0]) != 1 or not re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", sites[0][0][0]),
         "site")
    directives = [(tuple(m), c) for _, contenu in sites[:1] for m, c in contenu]
    # Liste fermée : ni `log` (journal d'accès, IP), ni `header` (HSTS et en-têtes à l'application), ni `tls`.
    e.si({m[0] for m, _ in directives} - {"request_body", "reverse_proxy", "handle_errors"}, "directive")
    replis = [(tuple(sorted(m[1:])), contenu) for m, contenu in directives if m[0] == "handle_errors"]
    e.si(sorted(codes for codes, _ in replis) != sorted(REPLIS)
         or not all(_repli_conforme(contenu, REPLIS[codes]) for codes, contenu in replis), "repli")
    e.si({m[0] for m in globales} - {"admin", "log", "servers"}, "globale")
    e.si(("admin", "off") not in globales, "admin")
    # Erreurs du proxy et messages HTTP de Go : ils portent l'adresse du visiteur et le jeton du QR code.
    exclus = {mot for m, *_ in globales.get(("log",), []) if m[0] == "exclude" for mot in m[1:]}
    e.si(not {"http.log", "http.handlers", "http.stdlog"} <= exclus
         or any(m[0] != "exclude" for m, _ in globales.get(("log",), [])), "journal")
    serveurs = {tuple(m): c for m, c in globales.get(("servers",)) or []}
    e.si(("protocols", "h1", "h2") not in serveurs, "protocoles")
    delais = {m[0]: m[1] for m, _ in serveurs.get(("timeouts",)) or [] if len(m) == 2}
    secondes = {k: int(v[:-1]) for k, v in delais.items() if re.fullmatch(r"[0-9]+s", v)}
    # `read_body` au-dessus du délai de l'application, qui répond alors elle-même (page 408).
    e.si(not 0 < secondes.get("read_header", 0) <= 10
         or not DELAI_LECTURE_CORPS_S < secondes.get("read_body", 0) <= 30, "delais")
    corps = [m for nom, contenu in directives if nom == ("request_body",) for m, _ in contenu or []]
    # Au-dessus de la limite de l'application, qui répond alors elle-même (page 413), mais bornée.
    e.si(len(corps) != 1 or corps[0][0] != "max_size"
         or not TAILLE_MIN_FRONTAL <= _taille(corps[0][-1]) <= TAILLE_MAX_FRONTAL, "taille")
    proxys = [(m, c) for m, c in directives if m[0] == "reverse_proxy"]
    e.si(len(proxys) != 1 or proxys[0][0] != ("reverse_proxy", "application:8000"), "amont")
    reglages = [m for _, contenu in proxys for m, _ in contenu or []]
    e.si(reglages != [["header_up", "X-Forwarded-For", "{remote_host}"]], "adresse-client")
    e.si(any("trusted_proxies" in m for m in _plat(arbre)), "confiance")
    return e


CF = texte("Caddyfile.exemple")
EXCLUSION = "exclude http.log http.handlers http.stdlog"
XFF = "header_up X-Forwarded-For {remote_host}"
# Lignes `respond` du fichier réel, pour les témoins des pages de repli.
REPONSE_413, REPONSE_503 = (re.search(rf'respond "{debut}[^\n]*', CF)[0] for debut in ("Envoi", "Application"))


def _texte_413(texte_fautif: str) -> str:
    return f'respond "{texte_fautif}" 413'
TEMOINS_CADDY = [
    ("http-seul", "site", "emargement.exemple.fr {", "http://emargement.exemple.fr {"),
    ("port-seul", "site", "emargement.exemple.fr {", ":80 {"),
    ("second-site", "site", f"{REPONSE_503}\n\t}}\n}}\n", f"{REPONSE_503}\n\t}}\n}}\nautre.exemple.fr {{\n}}\n"),
    ("deux-noms", "site", "emargement.exemple.fr {", "emargement.exemple.fr autre.exemple.fr {"),
    ("journal-d-acces", "directive", "\trequest_body {", "\tlog\n\trequest_body {"),
    ("hsts-en-double", "directive", "\trequest_body {", "\theader Strict-Transport-Security max-age=1\n\trequest_body {"),
    ("certificat-manuel", "directive", "\trequest_body {", "\ttls internal\n\trequest_body {"),
    ("https-coupe", "globale", "\tadmin off", "\tadmin off\n\tauto_https off"),
    ("admin", "admin", "\tadmin off\n", ""),
    ("fuite-proxy", "journal", EXCLUSION, "exclude http.log http.stdlog"),
    ("fuite-tls", "journal", EXCLUSION, "exclude http.log http.handlers"),
    ("journal-inclus", "journal", EXCLUSION, EXCLUSION + "\n\t\tlevel DEBUG"),
    ("http3", "protocoles", "protocols h1 h2", "protocols h1 h2 h3"),
    ("sans-read-header", "delais", "read_header 10s", ""),
    ("read-header-long", "delais", "read_header 10s", "read_header 90s"),
    ("sans-read-body", "delais", "read_body 15s", ""),
    ("read-body-egal", "delais", "read_body 15s", "read_body 10s"),
    ("read-body-long", "delais", "read_body 15s", "read_body 90s"),
    ("sans-journal", "journal", "\tlog {\n\t\t" + EXCLUSION + "\n\t}\n", ""),
    ("autre-reglage-de-corps", "taille", "max_size 64MiB", "autre 64MiB"),
    ("deux-amonts", "amont", "{remote_host}\n\t}\n", "{remote_host}\n\t}\n\treverse_proxy /x ailleurs:1\n"),
    ("sans-taille", "taille", "max_size 64MiB", ""),
    ("taille-512", "taille", "max_size 64MiB", "max_size 512KiB"),
    ("taille-enorme", "taille", "max_size 64MiB", "max_size 500MiB"),
    ("taille-10", "taille", "max_size 64MiB", "max_size 10MiB"),
    ("taille-sous-la-borne", "taille", "max_size 64MiB", "max_size 31MiB"),
    ("taille-sur-la-borne", "taille", "max_size 64MiB", "max_size 101MiB"),
    ("read-body-a-l-application", "delais", "read_body 15s", "read_body 12s"),
    # Pages de repli : un témoin par branche.
    ("repli-absent", "repli", f"\thandle_errors 413 {{\n\t\t{REPONSE_413}\n\t}}\n", ""),
    ("repli-sans-413", "repli", "handle_errors 413 {", "handle_errors {"),
    ("repli-404-en-plus", "repli", "handle_errors 413 {", "handle_errors 404 413 {"),
    ("repli-sans-504", "repli", "handle_errors 502 503 504", "handle_errors 502 503"),
    ("repli-en-double", "repli", "\thandle_errors 413 {",
     f"\thandle_errors 413 {{\n\t\t{REPONSE_413}\n\t}}\n\thandle_errors 413 {{"),
    ("repli-vide", "repli", REPONSE_413, ""),
    ("repli-seconde-directive", "repli", REPONSE_503, REPONSE_503 + "\n\t\treverse_proxy ailleurs:1"),
    ("repli-autre-directive", "repli", REPONSE_413, REPONSE_413.replace("respond", "error")),
    ("repli-sous-bloc", "repli", REPONSE_413, REPONSE_413 + " {\n\t\t\tclose\n\t\t}"),
    ("repli-adresse-demandee", "repli", REPONSE_413, _texte_413("Refusé : {http.request.uri}")),
    ("repli-message-d-erreur", "repli", REPONSE_503, 'respond "{err.message}" 503'),
    ("repli-accolade-ouvrante", "repli", REPONSE_413, _texte_413("Refusé { ici")),
    ("repli-accolade-fermante", "repli", REPONSE_413, _texte_413("Refusé } ici")),
    ("repli-second-argument", "repli", REPONSE_413, _texte_413('Refusé" "encore')),
    ("repli-texte-vide", "repli", REPONSE_413, _texte_413("")),
    ("repli-argument-apres-le-statut", "repli", REPONSE_413, REPONSE_413 + " close"),
    ("repli-statut-de-l-erreur", "repli", REPONSE_503, REPONSE_503.removesuffix("503") + "{err.status_code}"),
    ("repli-statut-200", "repli", REPONSE_503, REPONSE_503.removesuffix("503") + "200"),
    ("repli-statuts-croises", "repli", REPONSE_413, REPONSE_413.removesuffix("413") + "503"),
    ("autre-amont", "amont", "reverse_proxy application:8000", "reverse_proxy application:8001"),
    ("xff-ajoute", "adresse-client", XFF, "header_up +X-Forwarded-For {remote_host}"),
    ("xff-du-client", "adresse-client", XFF, "header_up X-Forwarded-For {header.X-Forwarded-For}"),
    ("xff-absent", "adresse-client", XFF, ""),
    ("proxy-de-confiance", "confiance", "protocols h1 h2", "protocols h1 h2\n\t\ttrusted_proxies static private_ranges"),
]


def test_caddyfile_conforme():
    assert verifier_caddyfile(CF) == []


@pytest.mark.parametrize("nom, code, ancien, nouveau", TEMOINS_CADDY, ids=[t[0] for t in TEMOINS_CADDY])
def test_temoin_caddyfile(nom, code, ancien, nouveau):
    assert verifier_caddyfile(alterer(CF, ancien, nouveau)) == [code]


def test_chaque_ecart_du_caddyfile_a_un_temoin():
    assert {t[1] for t in TEMOINS_CADDY} == CODES_CADDY


def test_bornes_de_taille_du_frontal():
    assert (TAILLE_MIN_FRONTAL, TAILLE_MAX_FRONTAL) == (32 * MIO, 100 * MIO)
    assert TAILLE_MAX_REQUETE < TAILLE_MIN_FRONTAL  # le frontal reste au-dessus de la limite de l'application
    for taille in ("32MiB", "100MiB"):
        assert verifier_caddyfile(alterer(CF, "max_size 64MiB", f"max_size {taille}")) == []


def _commande_caddy(dossier: Path) -> list[str] | None:
    """`caddy` installé, sinon l'image figée de compose.yaml si elle est déjà présente (rien n'est téléchargé)."""
    if shutil.which("caddy"):
        return ["caddy", "validate", "--adapter", "caddyfile", "--config", str(dossier / "Caddyfile")]
    image = lire_yaml(CO)["services"]["caddy"]["image"]
    if not shutil.which("docker") or subprocess.run(  # noqa: S603 - image lue dans compose.yaml
        ["docker", "image", "inspect", image], capture_output=True, check=False  # noqa: S607 - outil du poste
    ).returncode:
        return None
    return ["docker", "run", "--rm", "--network", "none", "-v", f"{dossier}:/essai:ro", image,
            "caddy", "validate", "--adapter", "caddyfile", "--config", "/essai/Caddyfile"]


def test_caddyfile_accepte_tel_quel_par_caddy(tmp_path):
    shutil.copy(RACINE / "Caddyfile.exemple", tmp_path / "Caddyfile")
    commande = _commande_caddy(tmp_path)
    if commande is None:
        pytest.skip("ni caddy ni son image figée disponibles")
    sortie = subprocess.run(commande, capture_output=True, text=True, check=False, timeout=120)  # noqa: S603 - commande fixe
    assert sortie.returncode == 0, sortie.stderr


# --- Chaîne du proxy et configuration en ligne ---------------------------------------------------------------------


def reglages_documentes(source_compose: str) -> list[str]:
    """Lignes de configuration que l'en-tête de compose.yaml demande d'écrire dans emargement.toml."""
    lignes = re.findall(r"(?m)^#\s+((?:url_publique|en_ligne|hsts|adresses_proxy) = [^(\n]+?)\s*(?:\(.*)?$",
                        source_compose)
    assert [ligne.split(" = ")[0] for ligne in lignes] == ["url_publique", "en_ligne", "hsts", "adresses_proxy"]
    return lignes


def test_reglages_documentes_acceptes_et_adresse_de_caddy_de_confiance(tmp_path):
    exemple = texte("emargement.exemple.toml")
    exemple = re.sub(r"(?m)^(en_ligne|hsts|adresses_proxy) = .*\n", "", exemple)
    ajout = "\n".join(reglages_documentes(CO))
    fichier = tmp_path / "emargement.toml"
    fichier.write_text(alterer(exemple, "[application]\n", f"[application]\n{ajout}\n"), encoding="utf-8")
    configuration = charger_configuration({"EMARGEMENT_CLE_SECRETE": CLE_DE_TEST, "EMARGEMENT_CONFIG": str(fichier)})

    lu = lire_yaml(CO)["services"]
    adresse_caddy = lu["caddy"]["networks"]["interne"]["ipv4_address"]
    adresse_app = lu["application"]["networks"]["interne"]["ipv4_address"]
    assert configuration.en_ligne
    assert configuration.adresses_proxy == (ipaddress.ip_network(f"{adresse_caddy}/32"),)
    # Le chemin par défaut de la base, lu depuis « / » (WORKDIR), désigne le volume /data.
    assert ("WORKDIR", "/") in lire_dockerfile(DF)
    assert Path("/") / configuration.chemin_base == Path("/data/emargement.sqlite3")
    assert Path("/") / "app" == Path(next(a for n, a in lire_dockerfile(DF) if a.startswith("app ")).split()[-1])

    def cle(connexion, transmis):
        requete = SimpleNamespace(client=SimpleNamespace(host=connexion),
                                  headers=SimpleNamespace(getlist=lambda nom: [transmis]))
        return ip_client(requete, configuration)

    visiteur = "203.0.113.7"
    assert cle(adresse_caddy, visiteur) == visiteur  # Caddy remplace l'en-tête : le visiteur réel
    assert cle(adresse_app, "198.51.100.9") == adresse_app  # toute autre machine du réseau n'est pas crue


def test_exemple_de_proxy_de_la_configuration_couvre_caddy():
    """Le réseau commenté dans emargement.exemple.toml reste cohérent avec celui de compose.yaml."""
    exemple = re.search(r'(?m)^# adresses_proxy = \["([^"]+)"\]$', texte("emargement.exemple.toml"))
    assert exemple and exemple[1] == SOUS_RESEAU
    caddy = lire_yaml(CO)["services"]["caddy"]["networks"]["interne"]["ipv4_address"]
    assert ipaddress.ip_address(caddy) in ipaddress.ip_network(exemple[1])


def test_variables_du_modele_env_lues_telles_quelles():
    """Format « raw » : chaque ligne de .env.exemple est `NOM=valeur`, sans guillemets ni « export »."""
    lignes = [ligne for ligne in texte(".env.exemple").splitlines() if ligne and not ligne.startswith("#")]
    assert len(lignes) >= 4
    for ligne in lignes:
        assert re.fullmatch(r"[A-Z_]+=[^\"']*", ligne)
