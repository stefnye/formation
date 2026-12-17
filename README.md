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

Les bibliothèques installées (dont ReportLab, qui fabrique les PDF) sont en Python pur ou livrées en version précompilée pour macOS, y compris avec Python 3.14 : aucune bibliothèque système et aucun paquet Homebrew à ajouter.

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

Lancer l'application (voir section 7 pour le détail des options) :

```
uvicorn --factory app.main:create_app --host 0.0.0.0 --port 8000 --no-access-log --workers 1
```

Ouvrir ensuite `http://localhost:8000/connexion`, puis :

1. se connecter avec l'identifiant et le mot de passe initial ;
2. l'application impose alors le changement du mot de passe : choisir un nouveau mot de passe, long et aléatoire ;
3. une fois la connexion réussie, arrêter l'application, supprimer la ligne `FORMATEUR_MOT_DE_PASSE_INITIAL` de `.env` (et de la configuration de l'hébergement, si l'application y est déployée), puis **fermer la fenêtre du Terminal** et en ouvrir une nouvelle avant de recharger les variables et de relancer (voir l'encadré ci-dessous).

> Supprimer une ligne de `.env` puis relancer `source .env` ne retire pas la variable du Terminal déjà ouvert : elle reste définie jusqu'à la fermeture de la fenêtre. Après tout retrait de variable, fermer le Terminal, en ouvrir un nouveau, puis : `cd chemin/vers/formation`, `source .venv/bin/activate`, `set -a`, `source .env`, `set +a`.

Tant que `FORMATEUR_MOT_DE_PASSE_INITIAL` reste définie, l'application affiche un avertissement au démarrage. Le mot de passe initial n'est plus lu une fois le compte créé.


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

## 6. Utilisation : formations, demi-journées, candidats et QR code

Toutes les pages sont accessibles après connexion, à l'adresse `http://localhost:8000`. Le tableau de bord liste les formations.

### 6.1 Créer une formation

1. Cliquer sur « Nouvelle formation ».
2. Renseigner le nom, la date de début et la date de fin, puis cliquer sur « Enregistrer ».

Une formation dont la date de fin est trop ancienne est refusée, avec le message « Cette formation serait supprimée immédiatement (conservation de 5 ans dépassée). » (conservation de 5 ans après la fin de la formation, section 9).

### 6.2 Ajouter les demi-journées

Sur la page de la formation, section « Ajouter une demi-journée » :

1. choisir la date, comprise entre le début et la fin de la formation ;
2. choisir le créneau : « Matin » ou « Après-midi » ;
3. saisir l'heure de début, puis cliquer sur « Ajouter ».

Une demi-journée déjà prévue à la même date et au même créneau est refusée.

L'heure de début doit correspondre au créneau :

- « Matin » : l'heure doit être avant 13:00 ;
- « Après-midi » : l'heure doit être à 12:00 ou plus tard.

Sinon, l'application refuse l'ajout et affiche, à côté du champ « Heure de début » : « Le matin doit commencer avant 13:00. » ou « L'après-midi doit commencer à 12:00 ou plus tard. ». Rien n'est enregistré dans ce cas.

### 6.3 Ajouter les candidats

Sur la page de la formation, section « Ajouter un candidat » : saisir le nom et le prénom, puis cliquer sur « Ajouter ». Le libellé affiché aux candidats ne montre que le nom et le début du prénom. Si deux candidats ont le même nom et le même prénom, un numéro les distingue.

Pour corriger un candidat, cliquer sur « Modifier » dans sa ligne. La suppression d'un candidat n'est possible que si aucun émargement n'est enregistré pour lui, et après avoir coché la case de confirmation.

### 6.4 Afficher le QR code d'une demi-journée

1. Sur la page de la formation, cliquer sur « QR code » dans la ligne de la demi-journée (ou sur « Détail », puis « QR code »).
2. Afficher la page à l'écran : les candidats scannent le QR code avec leur téléphone.
3. Si le scan ne fonctionne pas, le candidat peut saisir l'adresse affichée sous le QR code dans le navigateur de son téléphone.

Le QR code n'est accepté que pendant 60 minutes à partir de l'heure de début de la demi-journée, plus la tolérance fixée dans `emargement.toml` (`tolerance_qr_minutes`, de 0 à 30 minutes). La page QR indique la fenêtre d'ouverture exacte.

### 6.5 Régénérer un QR code

Si l'adresse ou l'image d'un QR code a été diffusée en dehors de la séance, cliquer sur « Régénérer le QR code » sur la page QR. L'ancien QR code ne fonctionne plus dès la régénération ; la nouvelle adresse et la nouvelle image s'affichent sur la même page. Les émargements déjà enregistrés ne sont pas touchés.

### 6.6 Modifier ou supprimer une demi-journée

Une demi-journée peut être modifiée ou supprimée tant qu'aucun émargement n'y est enregistré. Dès qu'un émargement existe, la page affiche « Modification impossible » : la modification et la suppression sont alors refusées.

### 6.7 Émargement des candidats

Chaque demi-journée a deux façons d'émarger. La page de la demi-journée affiche la colonne « Mode » : « QR » ou « Assisté ».

**Émargement par QR code.** Le candidat scanne le QR code (section 6.4), choisit son nom dans la liste, puis signe au doigt ou à la souris. Un candidat ne peut émarger qu'une seule fois par demi-journée. Le QR code n'est accepté que dans sa fenêtre (section 6.4).

**Signature assistée.** Pour un candidat sans téléphone ou arrivé en retard :

1. Sur la page de la demi-journée, section « Signature assistée », cliquer sur « Signature assistée ». Le bouton n'apparaît que pendant la plage autorisée : de l'heure de début de la demi-journée jusqu'à 23:59 le dernier jour de la formation. Sinon, la page indique pourquoi elle n'est pas possible.
2. Remettre l'appareil au candidat. Il choisit son nom dans la liste « Choisissez votre nom » et signe lui-même.
3. Après chaque signature, la page « Émargement enregistré » s'affiche : rendre l'appareil au formateur, qui peut ensuite revenir à la liste. L'heure de signature et le mode « Assisté » sont enregistrés et apparaissent sur la page de la demi-journée.
4. Pour quitter le mode assisté, cliquer sur « Sortie formateur » en bas de la liste, saisir son mot de passe et cliquer sur « Quitter le mode assisté ». Le formateur revient à la page de la demi-journée.

Le mode assisté se fait sur le Mac qui exécute l'application, à `http://localhost:8000` (section 7).

**Marquer absent.** Pour retirer un émargement enregistré par erreur, cliquer sur « Marquer absent » dans la ligne du candidat, cocher « Confirmer », puis valider. La ligne redevient une case vide, sans barre ni signature. Le candidat peut alors signer de nouveau, par QR code dans la fenêtre, ou en signature assistée pendant la plage autorisée.

**Recommandations avant la signature assistée :**

- Fermer les autres onglets du navigateur avant d'entrer dans le mode assisté, pour que le candidat ne voie que la liste et la page de signature.
- Une fois l'application en ligne (HTTPS, section 10), si la signature assistée se fait sur une tablette, activer l'Accès guidé (iPad) ou épingler l'écran (Android) pour que le candidat reste sur la page de signature.
- **N'enregistrez jamais le mot de passe formateur dans le navigateur de l'appareil utilisé pour la signature assistée.** Sinon, le candidat pourrait quitter le mode assisté grâce au remplissage automatique du mot de passe, et accéder à la session du formateur. Si le navigateur l'a déjà enregistré, supprimez-le dans les réglages du navigateur (rubrique des mots de passe enregistrés). Une fenêtre de navigation privée peut aussi proposer les mots de passe enregistrés.

**Mention d'information des candidats (RGPD).** Les listes publique et assistée affichent une mention indiquant ce qui est enregistré, sa durée de conservation et à qui s'adresser (le formateur) pour exercer leurs droits. Texte affiché, à reporter au registre des traitements (section 9) :

> Vos données personnelles : votre formateur, responsable du traitement, enregistre votre nom, votre prénom, votre signature, la date et l'heure de signature, votre présence et le mode d'émargement (QR code ou signature assistée). Ces éléments servent uniquement à justifier votre présence à la formation, y compris, le cas échéant, auprès de son financeur. Ils sont conservés 5 ans après la fin de la formation, puis supprimés. Pour demander à y accéder, à les faire rectifier ou effacer, ou à en limiter l'usage, adressez-vous au formateur. Vous pouvez aussi adresser une réclamation à la CNIL (cnil.fr).

### 6.8 Paramètres des feuilles PDF

Ouvrir « Paramètres » dans le menu, page « Paramètres des feuilles PDF ». Ces réglages servent à toutes les feuilles exportées.

- **Nom du formateur** (120 caractères au plus) et **Organisme** (200 caractères au plus) : imprimés en tête de chaque feuille.
- **Numéro de déclaration d'activité** (20 caractères au plus) : tel qu'il figure sur le récépissé. Aucun contrôle de forme : le numéro est imprimé tel que saisi.
- **Case de signature du formateur** : si la case « Imprimer une case de signature du formateur en bas de chaque feuille » est cochée, une case vide est imprimée à la fin de chaque feuille, avec le nom du formateur dessous. Le formateur y signe à la main.
- **Logo** : imprimé en haut de la première page de chaque feuille, dans un cadre de 45 × 20 mm.
- **Cachet** : imprimé dans le bloc de signature, à droite de la case du formateur si elle est imprimée (cadre de 35 × 35 mm), seulement si la case « Imprimer le cachet sur les feuilles » est cochée. Un cachet imprimé est une reproduction de votre cachet : ne cocher la case que si vous l'utilisez à cet usage.
- **Contact pour les données personnelles** (200 caractères au plus) : adresse électronique ou postale, sans contrôle de forme. Il s'affiche aux candidats sous la mention d'information, sur la liste publique et sur la liste du kiosque. Il n'est **pas** imprimé sur la feuille.

Le nom du formateur et l'organisme s'affichent aussi aux candidats, sous la mention d'information (« Responsable du traitement : … »). Le nom du formateur est une donnée personnelle : le mentionner au registre (section 9).

**Logo et cachet.** Choisir un fichier PNG ou JPEG, puis cliquer sur « Envoyer le logo » ou « Envoyer le cachet ». L'aperçu s'affiche ensuite. Pour retirer une image, cliquer sur « Supprimer le logo » ou « Supprimer le cachet ».

- Taille : 400 Kio au plus, 1 million de pixels au plus (par exemple 1000 × 1000), 16 à 4000 pixels de côté. Une image d'au moins 300 pixels de large s'imprime nettement.
- Les métadonnées (date de prise de vue, localisation, etc.) sont retirées à l'envoi : l'image enregistrée est une nouvelle image.
- Pour réduire une image trop lourde sur macOS : l'ouvrir dans Aperçu, menu « Outils », « Ajuster la taille », indiquer une largeur de 600 pixels, puis « Fichier », « Exporter… » : au format PNG pour un logo en aplats de couleur, au format JPEG pour une photo ou un scan (un scan enregistré en PNG dépasse facilement 400 Kio). Les libellés peuvent varier selon la version de macOS.

Messages possibles, tels qu'ils s'affichent :

| Situation | Message |
|---|---|
| Champ trop long | `Nom du formateur : Ce champ ne doit pas dépasser 120 caractères.` (ou `Organisme`, `Numéro de déclaration d'activité`, `Contact pour les données personnelles`, avec la limite du champ) |
| Caractère non admis (contrôle, format) | `Nom du formateur : Ce champ contient un caractère non autorisé.` (même principe pour chaque champ) |
| Case de signature modifiée à la main | `La case de signature n'est pas valide.` |
| Case du cachet modifiée à la main | `La case du cachet n'est pas valide.` |
| Envoi sans fichier | `Choisissez un fichier.` |
| Format autre que PNG ou JPEG | `Format non accepté : envoyez une image PNG ou JPEG.` |
| Fichier trop lourd | `L'image dépasse 400 Kio.` |
| Dimensions hors limites | `L'image est trop grande : 1 million de pixels au plus (par exemple 1000 × 1000), 16 à 4000 pixels de côté.` |
| Image illisible | `L'image n'a pas pu être lue.` |
| Fichier beaucoup trop lourd pour l'application (plus de 500 Kio environ) | Page « Erreur 413 » : `Requête trop volumineuse.` puis `L'image dépasse 400 Kio.`, avec un lien « Retour aux paramètres ». Réduire l'image (voir ci-dessus) puis l'envoyer de nouveau. |

Après un enregistrement réussi, la page affiche : `Paramètres enregistrés.`

En cas d'erreur, la page est réaffichée avec les valeurs saisies et rien n'est enregistré.

### 6.9 Exporter les feuilles (PDF)

- Sur la page d'une demi-journée : « Télécharger la feuille (PDF) ». Le fichier contient une feuille.
- Sur la page de la formation : « Télécharger toutes les feuilles (PDF) ». Le fichier contient une feuille par demi-journée, chacune sur une nouvelle page, dans l'ordre des demi-journées.

Noms des fichiers : la date, le créneau et l'identifiant seulement, jamais le nom d'une formation ou d'un candidat :

- `emargement-AAAA-MM-JJ-matin-djN.pdf` ou `emargement-AAAA-MM-JJ-apres-midi-djN.pdf` pour une demi-journée (exemple : `emargement-2027-01-11-matin-dj12.pdf`) ;
- `emargement-formation-N.pdf` pour toute la formation.

Chaque feuille indique la date et l'heure d'édition (« édité le … à … (heure de Paris) ») : elle reflète l'état de la base à cet instant. Une modification faite après le téléchargement n'y figure pas : télécharger de nouveau la feuille.

- Une demi-journée à venir s'exporte : la feuille est vierge.
- Une absence reste une case vide, sans barre ni signature.
- Pour un émargement, la feuille indique le mode (« QR » ou « Assisté ») et la date et l'heure réelles de la signature.

**Limites.** Un export ne peut pas dépasser 5 000 lignes, c'est-à-dire le nombre de candidats multiplié par le nombre de demi-journées. Au-delà, l'application affiche « Export trop volumineux : exportez les demi-journées une par une. ». Pour une formation sans demi-journée, elle affiche « Aucune demi-journée : rien à exporter. ». Si un autre export est déjà en cours et ne se termine pas dans les 30 secondes, elle affiche « Service momentanément occupé : réessayez dans un instant. ».

---

## 7. Lancer l'application

Depuis le dossier du projet, environnement virtuel activé et variables chargées (section 3.2) :

```
uvicorn --factory app.main:create_app --host 0.0.0.0 --port 8000 --no-access-log --workers 1
```

- `--factory app.main:create_app` : l'application est construite par la fabrique `create_app`.
- `--host 0.0.0.0` : l'application écoute sur le réseau local, pour que les candidats puissent scanner le QR code et signer depuis leur appareil. Tout appareil connecté au même Wi-Fi peut alors l'atteindre, y compris la page de connexion : n'utiliser que sur un réseau privé (voir « Phase de test ») et arrêter l'application en dehors des séances.
- `--port 8000` : port utilisé dans `url_publique` et `origines_supplementaires`. Garder ces trois valeurs identiques.
- `--no-access-log` : désactive le journal d'accès d'uvicorn, qui écrirait les adresses des QR codes, donc leur jeton. L'application écrit son propre journal, masqué (section « Journal d'accès dans le Terminal »).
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

#### Qui utilise quelle adresse

- **Formateur** : l'espace formateur s'utilise uniquement sur le Mac qui exécute l'application, à l'adresse exacte `http://localhost:8000`. Vérifier que `origines_supplementaires` dans `emargement.toml` contient `"http://localhost:8000"`, sinon la connexion est refusée, même sur le Mac.
- Depuis un téléphone, une tablette, ou par l'adresse IP du Mac en `http://`, la page de connexion s'affiche mais l'envoi du formulaire renvoie « Erreur 403 » (« Accès refusé »). **C'est attendu** : le cookie de connexion n'est envoyé qu'en connexion sûre (cookie `Secure`), et `http://localhost` est la seule adresse non chiffrée que le navigateur accepte comme sûre. Cela changera avec le HTTPS, à la mise en ligne.
- La signature assistée (mode kiosque) se fait donc sur le Mac, à `http://localhost:8000`.
- **Candidats** : ils ouvrent l'adresse du QR code, qui a la forme `http://192.168.1.20:8000/e/…` (exemple : `192.168.1.20` est l'adresse IP du Mac sur le réseau local). Aucun compte et aucun cookie : l'émargement fonctionne en `http` sur ce réseau.
- Dans `emargement.toml`, `url_publique` doit être exactement cette adresse, sans barre oblique finale :

  ```
  url_publique = "http://192.168.1.20:8000"
  ```

  Le QR code est construit à partir de cette valeur.

En `http`, hors de `localhost`, la console du navigateur affiche un avertissement sur l'en-tête `Cross-Origin-Opener-Policy`. Il n'a aucun effet et disparaît avec le HTTPS.

Pour connaître l'adresse IP du Mac sur le Wi-Fi, dans le Terminal :

```
ipconfig getifaddr en0
```

Elle est aussi affichée dans Réglages Système, Wi-Fi, bouton « Détails… » du réseau connecté.

#### Si la page ne s'affiche pas sur le téléphone

Vérifier dans l'ordre :

1. **Même Wi-Fi.** Le téléphone doit être sur le même Wi-Fi que le Mac. En 4G ou 5G, il ne peut pas atteindre le Mac.
2. **Pas de Wi-Fi invités.** Un Wi-Fi « invités », ou une option « isolation des clients » de la box, empêche les appareils de se joindre. Utiliser le Wi-Fi principal.
3. **Adresse IP du Mac changée.** Elle peut changer après un redémarrage de la box ou un changement de réseau. Relever la nouvelle adresse avec la commande ci-dessus, corriger `url_publique` dans `emargement.toml`, puis redémarrer l'application. Le QR code affiché ensuite contient la nouvelle adresse. Un QR code imprimé avant le changement ne fonctionne plus : le réimprimer.
4. **Coupe-feu macOS.** Dans Réglages Système, Réseau, Coupe-feu : s'il est activé, cliquer sur « Options… » et vérifier que les connexions entrantes sont autorisées pour Python. Si macOS demande d'autoriser Python au lancement, accepter.
5. **Option `--host 0.0.0.0`.** Sans cette option, l'application n'écoute que sur le Mac lui-même et le téléphone ne la trouve pas. La commande de la section « Lancer l'application » la contient.

Si le téléphone affiche la page « Erreur 403 » avec la phrase « Accès refusé. Si le problème persiste, prévenez le formateur. », l'adresse ouverte sur le téléphone ne correspond probablement pas à `url_publique` : c'est la cause la plus probable. Le plus souvent, le QR code a été imprimé avant un changement d'adresse IP (point 3 ci-dessus). Ce message n'est pas celui de la connexion en `http` décrite dans « Qui utilise quelle adresse ». Le diagnostic à suivre est celui du point 3 et la section « Journal d'accès dans le Terminal ».

#### Journal d'accès dans le Terminal

Dans le Terminal où l'application tourne, une ligne est écrite pour chaque requête reçue, par exemple :

```
2026-12-08 10:15:02,431 INFO emargement.acces GET /e/*** 200 3 ms
```

Cette ligne donne la date et l'heure, la méthode (`GET` ou `POST`), le chemin, le code de réponse (`200`, `403`, `404`…) et la durée. Le jeton du QR code est remplacé par `***` : il n'apparaît jamais dans le Terminal. L'adresse IP n'est pas écrite non plus. Le journal ne s'affiche que dans le Terminal : il n'est enregistré ni dans un fichier ni dans la base.

Pour vérifier qu'une requête du téléphone arrive bien :

- ouvrir le QR code sur le téléphone : une ligne `GET /e/***` doit apparaître dans le Terminal ;
- aucune ligne : la requête n'atteint pas le Mac, reprendre les points 1 à 5 ci-dessus ;
- `GET /e/*** 404` : le QR code est inconnu ou a été régénéré, réafficher le QR code depuis l'application ;
- `POST /e/*** 403` au moment de signer : le statut seul ne suffit pas, il faut lire la page affichée sur le téléphone :
  - « Accès refusé. Si le problème persiste, prévenez le formateur. » : l'adresse utilisée sur le téléphone ne correspond pas à `url_publique` (voir « Si la page ne s'affiche pas sur le téléphone », point 3) ;
  - « L'émargement par QR code est fermé pour cette demi-journée. Adressez-vous au formateur. » : l'émargement par QR code n'est plus accepté pour cette demi-journée ;
  - « Accès refusé. » seul : autre cas, prévenez le formateur.

Garder `--no-access-log` dans la commande de lancement : cette option évite un second journal, qui écrirait le chemin complet avec le jeton.

---

## 8. Tests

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

Les secrets utilisés sont factices, aléatoires et jamais écrits dans le dépôt. L'extra `test` installe aussi `pypdf`, qui relit les PDF produits par l'application dans les tests.

---

## 9. Données personnelles (RGPD)

- Données collectées : nom, prénom, signature, date et heure de signature, présence, mode d'émargement (QR code ou assisté). Aucun autre champ.
- Durée de conservation : 5 ans après la fin de la formation. La purge est faite par l'application elle-même, sans action du formateur :
  - elle a lieu au démarrage de l'application, puis chaque jour : l'application vérifie chaque heure, et la purge se fait au premier contrôle après minuit (heure de Paris) ;
  - une formation est supprimée le premier jour où sa date de fin a plus de 5 ans. Exemple : une formation finie le 28 février 2023 est supprimée le 1er mars 2028 ;
  - avec elle sont supprimées ses demi-journées, ses QR codes, ses candidats, ses émargements et leurs signatures, ainsi que les sessions de signature assistée rattachées à ses demi-journées ; les sessions expirées et les tentatives de connexion de plus de 24 h sont aussi supprimées ;
  - les données supprimées sont effacées du fichier de la base, et non seulement retirées de l'écran. Si la base est occupée au moment de l'effacement, l'opération est reprise au contrôle suivant, et le journal l'indique ;
  - les paramètres, le logo, le cachet et le compte du formateur ne sont pas supprimés (ils peuvent être supprimés depuis les paramètres) ;
  - aucun réglage ne désactive ni ne retarde la purge ;
  - la date de suppression suit l'heure de la machine : si l'horloge faisait un saut de plusieurs années dans le futur, des formations encore à conserver seraient supprimées sans retour. Garder l'horloge synchronisée automatiquement (section 7) ; ce risque est accepté par le formateur avec cette mesure et des sauvegardes bornées ;
  - le bandeau du tableau de bord prévient 30 jours avant la suppression d'une formation (valeur par défaut, réglable dans `emargement.toml`, section `[purge]`, clé `rappel_jours`) : « La formation {nom} sera supprimée automatiquement le {date}. Exportez ses feuilles d'émargement si nécessaire. » Une fois la date atteinte, le bandeau indique que la suppression doit se faire aujourd'hui ;
  - journal dans le Terminal : après chaque purge, une ligne « Purge automatique : {n} formation(s) supprimée(s). », y compris « 0 ». Elle ne contient ni nom, ni identifiant, ni date. En cas d'échec, la ligne « Purge automatique en échec ({nom de l'erreur technique}) : nouvelle tentative dans l'heure. » est écrite ; si le vidage de la base est incomplet, la ligne « Vidage du journal de la base incomplet : nouvelle tentative dans l'heure. » est écrite. L'application continue de fonctionner dans les deux cas.
  - ne pas laisser un autre logiciel ouvert sur la base (explorateur de base SQLite, par exemple) pendant l'utilisation : la purge attendrait sa fermeture, les connexions et les signatures seraient ralenties de quelques secondes à chaque nouvelle tentative, et la ligne « Vidage du journal de la base incomplet : nouvelle tentative dans l'heure. » reviendrait toutes les heures ;
  - Si la purge échoue, le tableau de bord affiche : « La suppression automatique des données anciennes n'a pas pu se faire ; elle sera retentée dans l'heure. Si ce message reste affiché plus d'un jour, prévenez la personne qui gère l'hébergement. » Le message disparaît dès que la purge suivante réussit ;
  - La page de chaque formation indique « Suppression automatique prévue le JJ/MM/AAAA. »
- Mention d'information affichée aux candidats (texte exact, sur les listes publique et assistée) :

  > Vos données personnelles : votre formateur, responsable du traitement, enregistre votre nom, votre prénom, votre signature, la date et l'heure de signature, votre présence et le mode d'émargement (QR code ou signature assistée). Ces éléments servent uniquement à justifier votre présence à la formation, y compris, le cas échéant, auprès de son financeur. Ils sont conservés 5 ans après la fin de la formation, puis supprimés. Pour demander à y accéder, à les faire rectifier ou effacer, ou à en limiter l'usage, adressez-vous au formateur. Vous pouvez aussi adresser une réclamation à la CNIL (cnil.fr).

- Registre des traitements : y reporter les données ci-dessus, la durée de 5 ans et sa justification, ainsi que le texte de la mention ci-dessus. Y reporter aussi l'identité affichée aux candidats (nom du formateur et organisme, section 6.8) et le contact pour les données personnelles. Le logo, le cachet, le numéro de déclaration d'activité et le contact sont des données du responsable de traitement : ils ne sont pas purgés avec les formations et peuvent être supprimés depuis les paramètres. **La base légale est à choisir par le formateur** : elle n'est pas nommée dans la mention. Y mentionner aussi les empreintes techniques de connexion (adresse IP et identifiant, sous forme HMAC, conservées 24 h) et le nom du formateur figurant sur les feuilles. Y indiquer aussi la durée des copies : sauvegardes de l'hébergeur, données effacées des sauvegardes au plus tard 30 jours après leur suppression ; copie faite avant une mise à jour, supprimée dès que la nouvelle version fonctionne ; feuilles PDF, supprimées au plus tard à la date de suppression de leur formation.
- Police des feuilles PDF : DejaVu Sans 2.37, fournie dans `app/polices/DejaVuSans.ttf`, avec sa licence dans `app/polices/LICENCE-DejaVu.txt` (licence libre : Bitstream Vera, DejaVu en domaine public). Elle couvre les lettres accentuées et les noms étrangers (par exemple « Łukasz »). Rien à installer.
- Le dossier `data/` contient la base de données : limiter son accès et ne pas le partager.
- Les PDF téléchargés (section 6.9) sont des copies hors de l'application : la purge automatique ne les supprime pas. Les ranger dans un seul dossier, hors des dossiers partagés ou synchronisés avec un espace public, et supprimer les feuilles d'une formation au plus tard à sa date de suppression automatique (affichée sur la page de la formation).
- Copies que la purge n'atteint pas :
  - L'application ne fait elle-même aucune sauvegarde (version 1).
  - Copie de `data/` faite avant une mise à jour : la supprimer dès que la nouvelle version fonctionne (section 11).
  - Pendant les essais sur le Mac : exclure le dossier `data/` de Time Machine (Réglages Système, Général, Time Machine, Options…, bouton « + », choisir le dossier `data/`) et ne pas placer le dossier de l'application dans un dossier synchronisé avec iCloud Drive (dont Bureau et Documents si leur synchronisation est activée) ; les instantanés locaux de Time Machine sont supprimés par macOS après 24 heures.
  - En ligne : sauvegardes et instantanés de l'hébergeur gardés **30 jours au plus**.

---

## 10. Avant toute mise en ligne

- Servir l'application uniquement en HTTPS, avec `url_publique` en `https://`.
- Activer `hsts = true` dans `emargement.toml` seulement une fois HTTPS en place.
- Faire relire la configuration et les routes par une revue de sécurité avant mise en ligne.
- Vérifier que `.env`, `emargement.toml` et `data/` ne sont jamais versionnés.
- Régler les sauvegardes et instantanés de l'hébergeur sur 30 jours au plus, et l'inscrire au registre (section 9).
- Vérifier que l'horloge du serveur est synchronisée automatiquement (NTP) : la purge et la validité des QR codes en dépendent.

---

## 11. Mise à jour de l'application

La version de l'étape 5 modifie la base (schéma n° 2 : champs de l'en-tête des feuilles, contact, images du logo et du cachet). Avant de lancer une nouvelle version qui modifie la base :

1. Arrêter l'application avec `Ctrl+C`.
2. Copier le dossier `data/` dans un autre dossier. Il contient `emargement.sqlite3` et, s'ils existent, les fichiers `emargement.sqlite3-wal` et `emargement.sqlite3-shm` : la base est ouverte en mode WAL, il faut donc copier le dossier entier alors que l'application est arrêtée.
3. Lancer la nouvelle version. La mise à jour de la base est automatique. Si elle échoue, la base reste dans son état précédent.

La copie contient des données personnelles : la supprimer dès que la nouvelle version fonctionne (section 9).

L'application ne fait aucune sauvegarde (version 1). En ligne, les sauvegardes de l'hébergeur sont gardées 30 jours au plus (sections 9 et 10).
