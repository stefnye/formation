"""Garde (analyse du source) de l'évaluation (M39, docs/evaluation.md 8.4 et 8.6).

- seul `app/modeles/evaluations.py` écrit dans `evaluations`, `participations_evaluation`, `reponses_evaluation` ;
- l'insertion d'une réponse ne nomme ni un candidat ni une colonne de date ;
- aucune requête ne nomme à la fois la table des participations et celle des réponses.

Limite : seul le texte composé de littéraux et de constantes de module est reconstitué (la garde M6,
`test_sql_parametre.py`, refuse toute autre construction).
"""

import ast
import re
from pathlib import Path

RACINE = Path(__file__).resolve().parents[2] / "app"
MODELE = "modeles/evaluations.py"
TABLES = r"(?:evaluations|participations_evaluation|reponses_evaluation)"
VERBES = r"(?:INSERT(?:\s+OR\s+\w+)?\s+INTO|REPLACE\s+INTO|UPDATE(?:\s+OR\s+\w+)?|DELETE\s+FROM)"
PREFIXE = r"(?:main\s*\.\s*)?[\"`\[]?"
ECRITURE = re.compile(rf"\b{VERBES}\s+{PREFIXE}{TABLES}\b", re.IGNORECASE)
INSERTION_REPONSE = re.compile(
    rf"\b(?:INSERT(?:\s+OR\s+\w+)?|REPLACE)\s+INTO\s+{PREFIXE}reponses_evaluation\b", re.IGNORECASE
)
INTERDIT_DANS_LA_REPONSE = re.compile(r"candidat|_le\b|date|instant", re.IGNORECASE)
PARTICIPATIONS = re.compile(r"\bparticipations_evaluation\b", re.IGNORECASE)
REPONSES = re.compile(r"\breponses_evaluation\b", re.IGNORECASE)


def _constantes_de_module(arbre: ast.Module) -> dict[str, ast.expr]:
    return {
        n.targets[0].id: n.value
        for n in arbre.body
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name)
    }


def _texte(n: ast.expr, constantes: dict[str, ast.expr], vus: frozenset = frozenset()) -> str | None:
    """Valeur textuelle d'une expression fixe ; `None` si elle ne se reconstitue pas."""
    if isinstance(n, ast.Constant):
        return n.value if isinstance(n.value, str) else None
    if isinstance(n, ast.Name):
        if n.id in vus or n.id not in constantes:
            return None
        return _texte(constantes[n.id], constantes, vus | {n.id})
    if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add):
        gauche, droite = _texte(n.left, constantes, vus), _texte(n.right, constantes, vus)
        return None if gauche is None or droite is None else gauche + droite
    if isinstance(n, ast.JoinedStr):
        morceaux = [
            _texte(v.value if isinstance(v, ast.FormattedValue) else v, constantes, vus) for v in n.values
        ]
        return "".join("?" if m is None else m for m in morceaux)
    if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "format":
        modele = _texte(n.func.value, constantes, vus)
        if modele is None:
            return None
        arguments = [_texte(a, constantes, vus) or "?" for a in n.args]
        nommes = {k.arg: _texte(k.value, constantes, vus) or "?" for k in n.keywords if k.arg}
        try:
            return modele.format(*arguments, **nommes)
        except (IndexError, KeyError, ValueError):
            return None  # gabarit dont les arguments ne se reconstituent pas (`**valeurs`)
    return None


def requetes(source: str) -> list[str]:
    """Instructions SQL (découpées sur `;`) des textes du source, littéraux ou composés."""
    arbre = ast.parse(source)
    constantes = _constantes_de_module(arbre)
    textes = [_texte(n, constantes) for n in ast.walk(arbre) if isinstance(n, ast.expr) and not isinstance(n, ast.Name)]
    return [instruction for t in textes if t is not None for instruction in t.split(";")]


def ecritures(source: str) -> list[str]:
    return [r for r in requetes(source) if ECRITURE.search(r)]


def reponses_rattachables(source: str) -> list[str]:
    return [r for r in requetes(source) if INSERTION_REPONSE.search(r) and INTERDIT_DANS_LA_REPONSE.search(r)]


def requetes_croisees(source: str) -> list[str]:
    return [r for r in requetes(source) if PARTICIPATIONS.search(r) and REPONSES.search(r)]


def _sources() -> dict[str, str]:
    fichiers = {str(f.relative_to(RACINE)): f.read_text(encoding="utf-8") for f in sorted(RACINE.rglob("*.py"))}
    assert len(fichiers) >= 20 and MODELE in fichiers and "db.py" in fichiers
    return fichiers


def _appel(sql: str) -> str:
    return f"c.execute({sql!r})"


def test_chaque_verbe_et_chaque_table_sont_reconnus():
    for sql in (
        "INSERT INTO evaluations (a) VALUES (?)",
        "insert  into participations_evaluation (a) VALUES (?)",
        "INSERT OR IGNORE INTO reponses_evaluation (a) VALUES (?)",
        "REPLACE INTO evaluations (a) VALUES (?)",
        "UPDATE evaluations SET a = ?",
        "UPDATE OR REPLACE evaluations SET a = ?",
        "DELETE FROM reponses_evaluation",
        "DELETE FROM main.evaluations",
        'DELETE FROM "evaluations"',
        "DELETE FROM [evaluations]",
        "DELETE FROM `evaluations`",
    ):
        assert ecritures(_appel(sql)), sql
    for sql in (
        "SELECT a FROM evaluations",
        "DELETE FROM formations",
        "DELETE FROM evaluations_archivees",
        "CREATE TABLE evaluations (a INTEGER REFERENCES x ON DELETE CASCADE)",
    ):
        assert not ecritures(_appel(sql)), sql


def test_chaque_construction_fixe_est_reconstituee():
    for source in (
        'T = "evaluations"\nc.execute("DELETE FROM " + T)',
        'T = "evaluations"\nc.execute(f"DELETE FROM {T}")',
        'T = "evaluations"\nc.execute("DELETE FROM {}".format(T))',
        'c.execute("DELETE FROM {table}".format(table="evaluations"))',
        'T = "evaluations"\nU = T\nc.execute("DELETE FROM " + U)',
        'c.execute(f"DELETE FROM evaluations WHERE formation_id = {inconnu}")',
    ):
        assert ecritures(source), source
    assert not ecritures('T = "formations"\nc.execute("DELETE FROM " + T)')
    assert not ecritures('T = T\nc.execute("DELETE FROM " + T)')  # constante circulaire : pas de boucle
    assert not ecritures('c.execute("DELETE FROM " + nom)')  # non fixe : refusé par la garde M6
    assert not ecritures('c.execute("{absent}".format(**valeurs))')  # gabarit non reconstitué : pas d'erreur


def test_l_insertion_rattachable_est_reconnue_branche_par_branche():
    for colonne in ("candidat_id", "cree_le", "date", "instant"):
        sql = f"INSERT INTO reponses_evaluation (id, {colonne}) VALUES (?, ?)"
        assert reponses_rattachables(_appel(sql)), colonne
    assert reponses_rattachables(_appel("REPLACE INTO reponses_evaluation (candidat_id) VALUES (?)"))
    for sql in (
        "INSERT OR IGNORE INTO reponses_evaluation (candidat_id) VALUES (?)",
        "insert into reponses_evaluation (candidat_id) VALUES (?)",
        "INSERT INTO reponses_evaluation (CANDIDAT_ID) VALUES (?)",
    ):
        assert reponses_rattachables(_appel(sql)), sql
    assert not reponses_rattachables(_appel("INSERT INTO reponses_evaluation (id, remarques) VALUES (?, ?)"))
    assert not reponses_rattachables(_appel("INSERT INTO participations_evaluation (candidat_id) VALUES (?)"))
    assert not reponses_rattachables(_appel("SELECT candidat_id FROM candidats"))


def test_la_requete_croisee_est_reconnue_et_un_script_de_deux_instructions_admis():
    croisee = "SELECT 1 FROM participations_evaluation p, reponses_evaluation r"
    assert requetes_croisees(_appel(croisee))
    assert requetes_croisees(_appel("SELECT 1; " + croisee))
    assert requetes_croisees(_appel(croisee.upper()))
    assert not requetes_croisees(_appel("SELECT 1 FROM participations_evaluation; SELECT 1 FROM reponses_evaluation"))
    assert not requetes_croisees(_appel("SELECT 1 FROM reponses_evaluation"))


def test_seul_le_modele_ecrit_dans_les_trois_tables():
    assert [nom for nom, source in _sources().items() if ecritures(source)] == [MODELE]
    ecrites = " ".join(ecritures(_sources()[MODELE]))
    for table in ("evaluations", "participations_evaluation", "reponses_evaluation"):
        assert re.search(rf"\b{table}\b", ecrites), table  # le modèle est bien vu : la garde ne passe pas à vide


def test_l_insertion_d_une_reponse_ne_designe_ni_candidat_ni_date():
    source = _sources()[MODELE]
    assert any(INSERTION_REPONSE.search(r) for r in requetes(source))  # l'insertion est bien vue
    assert {nom: v for nom, s in _sources().items() if (v := reponses_rattachables(s))} == {}


def test_aucune_requete_ne_nomme_participations_et_reponses():
    assert {nom: v for nom, s in _sources().items() if (v := requetes_croisees(s))} == {}
