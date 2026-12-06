# Application d'émargement de formation

Application web locale qui permet au formateur de gérer les formations, les demi-journées et les candidats, de recueillir les émargements par QR code (signature sur l'appareil du candidat) ou en mode assisté (signature sur l'appareil du formateur), et d'exporter les feuilles d'émargement en PDF.

Interface en français. Les données sont stockées dans un fichier SQLite local.

---

## 1. Prérequis

- Un Mac sous macOS.
- Python 3.11 ou plus récent. Pour vérifier la version installée :

  ```
  python3 --version
  ```

  Si la version est inférieure à 3.11, installer Python depuis python.org ou avec Homebrew (`brew install python`).

Aucune autre dépendance système n'est à installer.

---

## 2. Installation

Ouvrir le Terminal, puis aller dans le dossier du projet :

```
cd chemin/vers/formation
```

Créer et activer un environnement virtuel :

```
python3 -m venv .venv
source .venv/bin/activate
```

Installer l'application et ses dépendances :

```
python3 -m pip install -e .
```

L'environnement virtuel doit être activé (`source .venv/bin/activate`) à chaque nouvelle session de Terminal.

---

## 3. Configuration

### 3.1 Paramètres non secrets (fichier `emargement.toml`)

Copier le modèle fourni, puis le modifier :

```
cp emargement.exemple.toml emargement.toml
```

Dans `emargement.toml` :

1. Renseigner `url_publique` avec l'adresse que les candidats utiliseront pour atteindre l'application sur le réseau local, sous la forme `http://ADRESSE:8000`. Pour connaître l'adresse IP du Mac sur le Wi-Fi :

   ```
   ipconfig getifaddr en0
   ```

2. Pour que le formateur puisse aussi utiliser l'application depuis le Mac lui-même, remplacer `origines_supplementaires = []` par :

   ```
   origines_supplementaires = ["http://localhost:8000"]
   ```

Le fichier `emargement.toml` est ignoré par git. Il ne doit contenir aucun mot de passe ni aucune clé : les secrets se placent uniquement dans les variables d'environnement (section 3.2).

### 3.2 Secrets (variables d'environnement)

Les noms suivants sont ceux du fichier `.env.exemple`.

| Variable | Rôle | Règle |
|---|---|---|
| `EMARGEMENT_CLE_SECRETE` | Clé secrète de l'application | Obligatoire. Au moins 32 octets, aléatoire. Ne pas la changer sans raison. |
| `FORMATEUR_IDENTIFIANT` | Identifiant du compte formateur | Lue uniquement à la création du compte. 3 à 64 caractères. |
| `FORMATEUR_MOT_DE_PASSE_INITIAL` | Mot de passe initial, ou mot de passe de réinitialisation | 12 à 256 caractères, différent de l'identifiant. Aléatoire, généré par un gestionnaire de mots de passe. |
| `FORMATEUR_REINITIALISER` | Demande de réinitialisation du mot de passe | `1` pour demander, `0` ou absente sinon. Toute autre valeur empêche le démarrage. |
| `EMARGEMENT_CONFIG` | Chemin du fichier `emargement.toml` | Facultative. Par défaut, `emargement.toml` dans le dossier où l'on lance l'application. |

Générer une clé secrète, une seule fois, et la conserver dans un gestionnaire de mots de passe :

```
python3 -c "import secrets; print(secrets.token_urlsafe(48))"
```

Les variables sont lues dans l'environnement du Terminal. Le plus simple est de copier le modèle en `.env`, de le remplir, puis de le charger dans le Terminal avant chaque lancement :

```
cp .env.exemple .env
chmod 600 .env
```

Dans `.env` :

- renseigner `EMARGEMENT_CLE_SECRETE`, `FORMATEUR_IDENTIFIANT` et `FORMATEUR_MOT_DE_PASSE_INITIAL` ;
- mettre `FORMATEUR_REINITIALISER=0`, ou supprimer la ligne : une valeur vide (`FORMATEUR_REINITIALISER=`) empêche le démarrage ;
- `EMARGEMENT_CONFIG` peut rester vide.

Après avoir rempli `.env` :

```
set -a
source .env
set +a
```

Le fichier `.env` contient des secrets : il est ignoré par git, ne doit jamais être copié dans le dépôt ni partagé.

---

## 4. Premier démarrage

Le compte formateur est créé au premier démarrage, à partir de `FORMATEUR_IDENTIFIANT` et `FORMATEUR_MOT_DE_PASSE_INITIAL`. Si une variable manque ou n'est pas valide, l'application refuse de démarrer et indique le nom de la variable en cause, jamais sa valeur.

Lancer l'application (voir section 6 pour le détail des options) :

```
uvicorn --factory app.main:create_app --host 0.0.0.0 --port 8000 --no-access-log --workers 1
```

Ouvrir ensuite `http://localhost:8000/connexion`, puis :

1. se connecter avec l'identifiant et le mot de passe initial ;
2. l'application impose alors le changement du mot de passe : choisir un nouveau mot de passe, long et aléatoire ;
3. une fois la connexion réussie, arrêter l'application, supprimer la ligne `FORMATEUR_MOT_DE_PASSE_INITIAL` de `.env` (et de la configuration de l'hébergement, si l'application y est déployée), puis **fermer la fenêtre du Terminal** et en ouvrir une nouvelle avant de recharger les variables et de relancer (voir l'encadré ci-dessous).

> Supprimer une ligne de `.env` puis relancer `source .env` ne retire pas la variable du Terminal déjà ouvert : elle reste définie jusqu'à la fermeture de la fenêtre. Après tout retrait de variable, fermer le Terminal, en ouvrir un nouveau, puis : `cd chemin/vers/formation`, `source .venv/bin/activate`, `set -a`, `source .env`, `set +a`.

Tant que `FORMATEUR_MOT_DE_PASSE_INITIAL` reste définie, l'application affiche un avertissement au démarrage. Le mot de passe initial n'est plus lu une fois le compte créé.

> Les étapes de connexion et de changement de mot de passe ne sont disponibles qu'une fois les pages correspondantes développées. Si elles ne sont pas encore présentes dans l'application, ces instructions ne s'appliquent pas encore.

---

## 5. Mot de passe oublié

La réinitialisation ne se fait pas depuis le site : seule une personne qui contrôle la configuration (le Mac, ou le panneau de l'hébergeur) peut la déclencher.

1. Dans `.env`, mettre `FORMATEUR_REINITIALISER=1` et remplacer `FORMATEUR_MOT_DE_PASSE_INITIAL` par un **nouveau** mot de passe, long et aléatoire, jamais utilisé auparavant.
2. Recharger les variables (`set -a`, `source .env`, `set +a`), puis redémarrer l'application.
3. Se connecter avec l'identifiant habituel et le nouveau mot de passe, puis choisir un autre mot de passe lorsque l'application le demande.
4. Arrêter l'application, supprimer les lignes `FORMATEUR_REINITIALISER` et `FORMATEUR_MOT_DE_PASSE_INITIAL` de `.env` (et de l'hébergement), fermer la fenêtre du Terminal, en ouvrir une nouvelle, recharger les variables, puis relancer (voir l'encadré de la section 4).

Points importants :

- La réinitialisation n'est appliquée qu'une seule fois par mot de passe. Un mot de passe déjà utilisé pour une réinitialisation ne sera pas réappliqué : générer un nouveau mot de passe à chaque fois.
- Une réinitialisation déconnecte toutes les sessions ouvertes.
- Si un doute existe sur la confidentialité du mot de passe, considérer le compte comme compromis et procéder à une réinitialisation.
- Sur le compte de l'hébergeur, activer l'authentification forte (double facteur), car quiconque contrôle la configuration peut réinitialiser le mot de passe.

---

## 6. Lancer l'application

Depuis le dossier du projet, environnement virtuel activé et variables chargées (section 3.2) :

```
uvicorn --factory app.main:create_app --host 0.0.0.0 --port 8000 --no-access-log --workers 1
```

- `--factory app.main:create_app` : l'application est construite par la fabrique `create_app`.
- `--host 0.0.0.0` : l'application écoute sur le réseau local, pour que les candidats puissent scanner le QR code et signer depuis leur appareil. Tout appareil connecté au même Wi-Fi peut alors l'atteindre, y compris la page de connexion : n'utiliser que sur un réseau privé (voir « Phase de test ») et arrêter l'application en dehors des séances.
- `--port 8000` : port utilisé dans `url_publique` et `origines_supplementaires`. Garder ces trois valeurs identiques.
- `--no-access-log` : aucun journal d'accès, car les adresses des QR codes contiennent un jeton.
- `--workers 1` : un seul processus. Ne pas modifier cette valeur.

Arrêter l'application avec `Ctrl+C`.

Accès :

- **Formateur** : `http://localhost:8000` sur le Mac qui exécute l'application, écrit exactement ainsi. Les adresses `http://127.0.0.1:8000` ou `http://localhost` (sans port) sont refusées lors de l'envoi des formulaires ; l'adresse IP du Mac ne permet pas de rester connecté en HTTP. Le mode assisté (kiosque) s'utilise aussi sur ce Mac, à cette adresse.
- **Candidats** : scan du QR code affiché par l'application, qui pointe vers `url_publique`.

Si macOS demande d'autoriser les connexions entrantes pour Python, accepter : sans cela, les candidats ne peuvent pas atteindre l'application.

Vérifier que l'horloge du Mac est synchronisée : Réglages Système, Général, Date et heure, option « Régler automatiquement ». La fenêtre de signature repose sur l'heure du serveur.

### Phase de test

- Tester uniquement sur un réseau privé Wi-Fi protégé en WPA2 ou WPA3, le sien, jamais sur un Wi-Fi public ou partagé.
- En phase de test, les candidats se connectent en HTTP sur ce réseau privé.
- **HTTPS est obligatoire avant toute mise en ligne.** Avant cette étape, ne pas exposer l'application sur Internet.

---

## 7. Tests

Installer les dépendances de test, puis lancer la suite :

```
python3 -m pip install -e ".[test]"
python3 -m pytest
```

### Tests en navigateur (facultatif)

Ces tests lancent le vrai serveur et pilotent Chromium (connexion, en-tête `Origin`, politique de référent). Ils sont ignorés si Playwright ou Chromium est absent.

```
python3 -m pip install -e ".[navigateur]"
python3 -m playwright install chromium
python3 -m pytest -m navigateur
```

Les secrets utilisés sont factices, aléatoires et jamais écrits dans le dépôt.

---

## 8. Données personnelles (RGPD)

- Données collectées : nom, prénom, signature, date et heure de signature, présence, mode d'émargement (QR code ou assisté). Aucun autre champ.
- Durée de conservation : 5 ans après la fin de la formation. Les données sont ensuite supprimées automatiquement : l'application lance la purge au démarrage, puis chaque jour.
- Registre des traitements : y reporter les données ci-dessus, la durée de 5 ans et sa justification. Y mentionner aussi les empreintes techniques de connexion (adresse IP et identifiant, sous forme HMAC, conservées 24 h) et le nom du formateur figurant sur les feuilles.
- Le dossier `data/` contient la base de données : limiter son accès et ne pas le partager.

---

## 9. Avant toute mise en ligne

- Servir l'application uniquement en HTTPS, avec `url_publique` en `https://`.
- Activer `hsts = true` dans `emargement.toml` seulement une fois HTTPS en place.
- Faire relire la configuration et les routes par une revue de sécurité avant mise en ligne.
- Vérifier que `.env`, `emargement.toml` et `data/` ne sont jamais versionnés.
