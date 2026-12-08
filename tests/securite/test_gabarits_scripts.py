"""Garde des gabarits et de `signature.js` (E12, CSP `script-src 'self'`, M5) : aucun JavaScript en ligne.

`hygiene_sortie` est active (conftest du dossier). Chaque détecteur a son test : il échoue sur un cas fautif
connu et passe sur un témoin (`test_detecteurs`).
"""

import re
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parents[2] / "app"
DOSSIER_GABARITS = RACINE / "templates"
GABARITS = sorted(f for f in DOSSIER_GABARITS.rglob("*.html"))
SIGNATURE_JS = RACINE / "static" / "js" / "signature.js"
SOURCE_AUTORISEE = "/static/js/signature.js"

BALISE_SCRIPT = re.compile(r"<script\b([^>]*)>(.*?)</script\s*>|<script\b[^>]*>?", re.I | re.S)
ATTRIBUT_SRC = re.compile(r"""\bsrc\s*=\s*(?:"([^"]*)"|'([^']*)')""", re.I)
GESTIONNAIRE = re.compile(r"<[^>]*[\s/]on[a-z]+\s*=", re.I)
STYLE_EN_LIGNE = re.compile(r"[\s/]style\s*=", re.I)
PSEUDO_URL = re.compile(r"javascript\s*:", re.I)
INTERDITS_JS = {
    "eval": re.compile(r"\beval\b"),
    "Function(": re.compile(r"\bFunction\s*\("),
    "innerHTML": re.compile(r"\binnerHTML\b"),
    "outerHTML": re.compile(r"\bouterHTML\b"),
    "document.write": re.compile(r"\bdocument\s*\.\s*write"),
    "fetch": re.compile(r"\bfetch\b"),
    "XMLHttpRequest": re.compile(r"\bXMLHttpRequest\b"),
    "WebSocket": re.compile(r"\bWebSocket\b"),
    "sendBeacon": re.compile(r"\bsendBeacon\b"),
    "localStorage": re.compile(r"\blocalStorage\b"),
    "sessionStorage": re.compile(r"\bsessionStorage\b"),
    "indexedDB": re.compile(r"\bindexedDB\b"),
    "import(": re.compile(r"\bimport\s*\("),
    "URL absolue": re.compile(r"(?:https?:)?//[A-Za-z0-9.-]+\.[A-Za-z]|https?://", re.I),
}


def fautes_gabarit(contenu: str) -> list[str]:
    """Problèmes d'un gabarit : script en ligne ou externe, gestionnaire `on…=`, `style=`, `javascript:`."""
    fautes = []
    for correspondance in BALISE_SCRIPT.finditer(contenu):
        attributs, corps = correspondance.group(1), correspondance.group(2)
        source = ATTRIBUT_SRC.search(attributs or "")
        if corps is None or corps.strip() or source is None:
            fautes.append("script en ligne")
        elif (source.group(1) or source.group(2)) != SOURCE_AUTORISEE:
            fautes.append("script externe")
    if GESTIONNAIRE.search(contenu):
        fautes.append("gestionnaire on…=")
    if STYLE_EN_LIGNE.search(contenu):
        fautes.append("style en ligne")
    if PSEUDO_URL.search(contenu):
        fautes.append("javascript:")
    return fautes


def fautes_javascript(source: str) -> list[str]:
    return [nom for nom, motif in INTERDITS_JS.items() if motif.search(source)]


# --- détecteurs : cas fautifs, puis témoins ---
def test_detecteurs():
    tmoin = f'<script src="{SOURCE_AUTORISEE}" defer></script>'
    assert fautes_gabarit(tmoin) == []
    assert fautes_gabarit(f"<script src='{SOURCE_AUTORISEE}'></script>") == []
    assert fautes_gabarit('<p class="a" data-x="1">texte donné, action et option</p><form action="/x">') == []
    assert fautes_gabarit("<script>alert(1)</script>") == ["script en ligne"]
    assert fautes_gabarit(f'<script src="{SOURCE_AUTORISEE}">alert(1)</script>') == ["script en ligne"]
    assert fautes_gabarit("<SCRIPT >x()</SCRIPT>") == ["script en ligne"]
    assert fautes_gabarit('<script src="/static/js/autre.js"></script>') == ["script externe"]
    assert fautes_gabarit('<script src="https://cdn.example/x.js"></script>') == ["script externe"]
    assert fautes_gabarit("<script") == ["script en ligne"]
    assert fautes_gabarit('<button onclick="x()">') == ["gestionnaire on…="]
    assert fautes_gabarit('<img src=x onerror = "x()">') == ["gestionnaire on…="]
    assert fautes_gabarit('<img/src="x"/onerror="x()">') == ["gestionnaire on…="]
    assert fautes_gabarit('<p/style="a">') == ["style en ligne"]
    assert fautes_gabarit('<p style="color:red">') == ["style en ligne"]
    assert fautes_gabarit('<a href="JavaScript:alert(1)">') == ["javascript:"]
    for fautif, nom in [
        ("eval('1')", "eval"),
        ("new Function('x')", "Function("),
        ("a.innerHTML = b", "innerHTML"),
        ("a.outerHTML = b", "outerHTML"),
        ("document.write(1)", "document.write"),
        ("fetch('/x')", "fetch"),
        ("new XMLHttpRequest()", "XMLHttpRequest"),
        ("new WebSocket(u)", "WebSocket"),
        ("navigator.sendBeacon(u)", "sendBeacon"),
        ("localStorage.setItem(a, b)", "localStorage"),
        ("sessionStorage.x", "sessionStorage"),
        ("indexedDB.open(a)", "indexedDB"),
        ("import('x')", "import("),
        ("var u = 'http://x'", "URL absolue"),
        ("var u = 'https://x'", "URL absolue"),
        ("var u = '//cdn.example.com/x'", "URL absolue"),
    ]:
        assert fautes_javascript(fautif) == [nom], fautif
    assert fautes_javascript('var c = canvas.toDataURL("image/png"); // retrieval, evaluation, prefetched') == []
    assert fautes_javascript("var ratio = a / b; // 600 / 200") == []


def test_gabarits_trouves():
    assert len(GABARITS) >= 10, "peu de gabarits trouvés : la garde passerait à vide"
    assert any(g.name == "signer.html" and g.parent.name == "public" for g in GABARITS)
    assert any(g.name == "signer.html" and g.parent.name == "kiosque" for g in GABARITS)
    assert SIGNATURE_JS.is_file()


@pytest.mark.parametrize("gabarit", GABARITS, ids=lambda p: str(p.relative_to(DOSSIER_GABARITS)))
def test_aucun_javascript_en_ligne_dans_les_gabarits(gabarit):
    assert fautes_gabarit(gabarit.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize("dossier", ["public", "kiosque"])
def test_la_page_de_signature_charge_exactement_signature_js(dossier):
    contenu = (DOSSIER_GABARITS / dossier / "signer.html").read_text(encoding="utf-8")
    sources = [m.group(1) or m.group(2) for b in BALISE_SCRIPT.finditer(contenu) if (m := ATTRIBUT_SRC.search(b.group(1) or ""))]
    assert sources == [SOURCE_AUTORISEE]


def test_signature_js_sans_api_dangereuse_ni_reseau():
    source = SIGNATURE_JS.read_text(encoding="utf-8")
    assert len(source) > 500 and "pointerdown" in source and "toDataURL" in source  # le bon fichier, non vide
    assert fautes_javascript(source) == []


# --- cohérence avec la CSP servie ---
def test_csp_servie_et_page_de_signature_coherentes(client, connexion, donnees, horloge_figee):
    from datetime import datetime, timezone

    from app.modeles import jetons_qr

    horloge_figee(datetime(2027, 1, 11, 8, 0, tzinfo=timezone.utc))
    jeton = jetons_qr.lire_par_demi_journee(connexion, donnees.matin.id).jeton
    page = client.get(f"/e/{jeton}/candidats/{donnees.premier.id}")
    assert page.status_code == 200
    csp = page.headers["content-security-policy"]
    directive = next(d.strip() for d in csp.split(";") if d.strip().startswith("script-src"))
    assert directive == "script-src 'self'" and "unsafe-inline" not in csp and "unsafe-eval" not in csp
    sources = re.findall(r'<script\b[^>]*\bsrc="([^"]*)"', page.text)
    assert sources == [SOURCE_AUTORISEE]
    assert len(re.findall(r"<script\b", page.text, re.I)) == 1  # aucun autre script, en ligne ou non
    assert not GESTIONNAIRE.search(page.text) and not STYLE_EN_LIGNE.search(page.text)
    script = client.get(sources[0])
    assert script.status_code == 200 and "javascript" in script.headers["content-type"]
    assert script.text == SIGNATURE_JS.read_text(encoding="utf-8")
