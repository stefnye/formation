# Image de l'application d'émargement (docs/conception.md 15.10, 15.15.8, 15.18.6, 15.20 décision 5).
# Construite et lancée par compose.yaml. Aucun secret dans l'image : ils viennent du fichier .env à l'exécution.
#
# Base figée par empreinte (index multi-architecture relevé sur Docker Hub le 2026-12-24). La mettre à jour
# au moins une fois par trimestre, avec les dépendances : docker buildx imagetools inspect python:3.13-slim
FROM python:3.13.18-slim-trixie@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1

# Utilisateur sans droits, à identifiant fixe (le volume de données lui appartient). /data est créé en 700 :
# un volume nommé neuf reprend ce propriétaire et ces droits.
RUN groupadd --gid 10001 emargement \
    && useradd --uid 10001 --gid 10001 --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin emargement \
    && mkdir /data \
    && chown 10001:10001 /data \
    && chmod 0700 /data

# Depuis « / » : le code est dans /app, et le chemin par défaut « data/emargement.sqlite3 » désigne /data.
WORKDIR /

# Dépendances d'exécution seules, chaque fichier vérifié par son empreinte. Le projet n'est pas installé
# (aucun moteur de construction téléchargé sans empreinte) : le code est copié et lancé depuis son dossier.
COPY contraintes.txt /contraintes.txt
RUN pip install --require-hashes --no-deps --only-binary=:all: -r contraintes.txt \
    && pip check

# Droits fixés ici : ils ne dépendent pas de l'umask du poste qui construit l'image.
COPY app /app
RUN chmod -R a+rX,go-w /app

USER 10001:10001

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import sys, urllib.request as u; r = u.build_opener(u.ProxyHandler({})).open('http://127.0.0.1:8000/sante', timeout=4); sys.exit(0 if r.read() == b'ok' else 1)"]

# Lanceur obligatoire en ligne : les options de sécurité d'uvicorn sont fixées dans app/lancement.py.
# « --exiger-en-ligne » : l'image refuse de démarrer sans « application.en_ligne = true ».
CMD ["python", "-m", "app", "--host", "0.0.0.0", "--port", "8000", "--exiger-en-ligne"]
