# Application d'émargement de formation

Application web locale qui permet au formateur de gérer les formations, les demi-journées et les candidats, de recueillir les émargements par QR code (signature sur l'appareil du candidat) ou en mode assisté (signature sur l'appareil du formateur), et d'exporter les feuilles d'émargement en PDF.

Interface en français. Les données sont stockées dans un fichier SQLite local.

---

## 1. Prérequis

- Un Mac à puce Apple (M1 ou plus récent), sous macOS 11 ou plus récent, pour l'usage local (sections 2 à 9). Sur un Mac à processeur Intel, l'installation échoue : une dépendance figée (`argon2-cffi-bindings` 26.2.0) n'existe pas en version précompilée pour Intel ; prévenir la personne qui maintient l'application. Pour la mise en ligne, un serveur avec Docker (section 10).
- Python 3.13 : c'est la version avec laquelle l'ensemble des dépendances figées (`contraintes.txt`) a été installé et testé. Pour vérifier la version installée :

  ```
  python3.13 --version
  ```

  Si la commande est introuvable, installer Python 3.13 depuis python.org ou avec Homebrew (`brew install python@3.13`). Une autre version (3.12, 3.14…) ne convient pas : plusieurs dépendances figées sont précompilées pour Python 3.13 seulement.

Aucune autre dépendance système n'est à installer en usage local.

---

## 2. Installation

Ouvrir le Terminal, puis aller dans le dossier du projet :

```
cd chemin/vers/formation
```

Créer et activer un environnement virtuel :

```
python3.13 -m venv .venv
source .venv/bin/activate
```

Installer les dépendances figées, puis l'application elle-même. Les versions et les empreintes de chaque paquet sont dans `contraintes.txt` ; l'installation refuse tout paquet qui ne correspond pas à son empreinte :

```
python3 -m pip install --require-hashes --no-deps --only-binary=:all: -r contraintes.txt
python3 -m pip install --no-deps -e .
python3 -m pip check
```

La commande `pip check` doit afficher « No broken requirements found ». N'utiliser ni `pip install -e .` seul, ni `pip install` sans `-r contraintes.txt` : les versions ne seraient plus celles qui ont été testées.

Les bibliothèques installées (dont ReportLab, qui fabrique les PDF) ne demandent aucune bibliothèque système ni paquet Homebrew à ajouter.

L'environnement virtuel doit être activé (`source .venv/bin/activate`) à chaque nouvelle session de Terminal.

### Recherche des failles connues

`pip-audit` n'est pas une dépendance du projet. Il s'installe à part, dans un environnement distinct, puis examine les deux fichiers de versions (exécution et tests) :

```
python3.13 -m venv ~/audit-emargement
~/audit-emargement/bin/pip install pip-audit
~/audit-emargement/bin/pip-audit --require-hashes --disable-pip -r contraintes.txt -r contraintes-test.txt --ignore-vuln CVE-2026-137940
```

Les deux fichiers doivent être nommés : `pip-audit` ne suit pas la ligne `-r contraintes.txt` contenue dans `contraintes-test.txt`.

La faille `CVE-2026-137940` (bibliothèque Pillow, version 13.0.0, sans correctif à la date de la version) est acceptée pour la v1 : la fonction en cause n'est utilisée ni par l'application, ni par ReportLab, ni par qrcode. Elle est notée dans `contraintes.txt` et ignorée seulement par son identifiant. Toute autre faille signalée bloque la mise en ligne : ne pas l'ignorer sans avis de la personne qui relit la sécurité. Revoir cette exception à chaque mise à jour (section 11).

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

Réglages du fichier (noms exacts de `emargement.exemple.toml`, sections entre crochets) :

| Réglage | Rôle |
|---|---|
| `[application]` `url_publique` | Adresse des QR codes (`{url}/e/{jeton}`) et origine principale acceptée |
| `[application]` `origines_supplementaires` | Autres origines acceptées pour les formulaires (par exemple `http://localhost:8000`) |
| `[application]` `en_ligne` | `false` en usage local ; `true` en mise en ligne (section 10) |
| `[application]` `adresses_proxy` | Adresses ou réseaux des proxys de confiance (section 10) |
| `[application]` `hsts` | En-tête HSTS ; `true` seulement une fois HTTPS en place |
| `[base]` `chemin` | Fichier SQLite (`data/emargement.sqlite3` par défaut) |
| `[emargement]` `tolerance_qr_minutes` | Minutes ajoutées aux 60 minutes de validité du QR code (0 à 30) |
| `[sessions]` `inactivite_minutes` | Expiration par inactivité, en minutes (5 à 120) |
| `[sessions]` `duree_max_heures` | Expiration absolue, en heures (1 à 12) |
| `[sessions]` `kiosque_inactivite_minutes` | Inactivité en mode assisté, en minutes (2 à 30, au plus `inactivite_minutes`) |
| `[purge]` `rappel_jours` | Nombre de jours avant la suppression où le bandeau s'affiche (1 à 180) |

Une clé inconnue ou une valeur hors bornes empêche le démarrage.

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
python -m app --host 127.0.0.1 --port 8000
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

### 6.10 Évaluation de la formation

L'évaluation de la formation (questionnaire de satisfaction) se gère sur la page « Évaluation » de la formation : lien « Évaluation » depuis la page de la formation. Elle affiche l'état, la période d'ouverture, le nombre de réponses et les boutons utiles. Les candidats répondent sur leur téléphone, après avoir scanné le QR code d'évaluation ; un candidat sans téléphone remplit le formulaire papier habituel, que l'application ne saisit pas (le formulaire papier est gardé hors de l'application).

**Ouvrir.** Cliquer sur « Ouvrir l'évaluation ». L'ouverture se fait à la main, du premier au dernier jour de la formation (dates de la formation, heure de Paris) : en dehors de cette période, l'application refuse et affiche « L'évaluation s'ouvre pendant la formation, du JJ/MM au JJ/MM. ». Le QR code d'évaluation s'affiche ensuite avec « Afficher le QR code ». Le projeter ou l'imprimer en salle ; les candidats le scannent.

**Pendant l'ouverture.** La page affiche seulement le nombre de réponses. Elle n'affiche jamais le contenu des réponses ni qui a répondu.

**Suspendre et reprendre.** « Suspendre » ferme l'accès au questionnaire sans rien montrer ; « Reprendre » le rouvre. Ces deux gestes peuvent se répéter autant de fois que voulu, tant que l'évaluation n'est pas close.

**Régénérer le QR code.** Si l'adresse ou l'image du QR code a circulé hors de la salle, cliquer sur « Régénérer le QR ». L'ancien QR code ne fonctionne plus dès la régénération ; les réponses déjà reçues ne sont pas touchées.

**Fermeture automatique.** L'évaluation se ferme d'elle-même à la fin du dernier jour de la formation (à minuit, heure de Paris). Si la date de fin est reportée pendant qu'elle est ouverte, elle reste ouverte jusqu'à la fin du nouveau dernier jour. Si la formation entière est reportée, les candidats la voient fermée jusqu'au nouveau premier jour, à 0 h (heure de Paris).

**Clore et voir les résultats.** La clôture est **définitive** : plus aucune réponse n'est acceptée, l'évaluation ne peut plus être rouverte, et les résultats ne deviennent visibles qu'à ce moment. Cocher la case de confirmation, puis cliquer sur « Clore et voir les résultats ». Ce bouton est proposé pendant l'ouverture, pendant une suspension et après le dernier jour.

**Après le dernier jour.** Une évaluation suspendue au-delà du dernier jour affiche l'état « Terminée », avec seulement le bouton « Clore et voir les résultats » (« Reprendre » n'est plus proposé). Une évaluation qui n'a jamais été ouverte affiche « La période d'ouverture est passée », sans bouton.

**Après la clôture.** La page affiche :

- la synthèse des réponses (répartition par question à choix, taux de satisfaction et moyenne indicative, textes libres triés par ordre alphabétique) ;
- un bandeau « Peu de réponses : leurs auteurs peuvent être reconnus. Utilisez ces résultats avec discrétion. » quand il y a moins de 3 réponses ;
- une fiche par réponse, sans date ni heure, avec le bouton « Supprimer cette réponse » (case de confirmation). Supprimer une réponse ne permet pas au candidat de répondre à nouveau ;
- les boutons « Télécharger les résultats (PDF) » et « Télécharger les résultats (CSV) ». Au-delà de 200 réponses, les fichiers ne sont pas produits : la page affiche « Export impossible au-delà de 200 réponses : consultez les résultats sur la page « Évaluation ». ».

**Côté candidat.** Le candidat scanne le QR code, choisit son nom dans la liste « Je suis : », répond aux questions (toutes sont facultatives ; au moins une réponse est demandée), puis envoie. Le bouton « Effacer », sous chaque question à choix, retire la réponse choisie. La page « Merci, votre réponse est enregistrée. » confirme l'envoi. Une seule réponse est acceptée par candidat, et elle ne peut pas être modifiée. Le candidat qui scanne pendant une suspension, après le dernier jour ou après la clôture voit « L'évaluation est fermée. Adressez-vous au formateur. ». Le QR code ne s'affiche qu'après la première ouverture de l'évaluation.

**Tableau des messages de l'évaluation.** Chaque message est relevé dans le code. La colonne « Composant » indique ce qui répond : le middleware (dans l'ordre où l'application les ajoute, du plus extérieur au plus intérieur : journal d'accès, en-têtes de sécurité, limites de taille et de délai, contrôle d'hôte), la route de l'application, ou le gabarit. Le frontal Caddy ne répond pas aux pages de l'évaluation, sauf ses propres pages de repli (section 10.9).

| Code | Texte exact | Condition | Composant qui répond | Que faire |
|---|---|---|---|---|
| 404 | Page introuvable. | Jeton absent : ancien QR code (régénéré) ou adresse mal recopiée. | Route publique (jeton non reconnu) | Scanner le QR code affiché à l'écran, ou demander au formateur l'adresse du moment. |
| 403 | L'évaluation est fermée. Adressez-vous au formateur. | Évaluation suspendue, dépassée (après le dernier jour) ou close. | Route publique, gabarit `evaluation/fermee.html` | Adressez-vous au formateur, qui peut reprendre l'évaluation. |
| 403 | Accès refusé. | Champ de sécurité du formulaire falsifié ou venant d'une autre page. | Route publique | Scanner à nouveau le QR code, puis renvoyer le formulaire. |
| 403 | Accès refusé. Si le problème persiste, prévenez le formateur. | Envoi (POST) depuis une autre adresse que celle de l'application. | Middleware en-têtes (avant l'application) | Ouvrir l'adresse de `url_publique` (section 10.9). |
| 400 | Adresse non reconnue : « Cette adresse ne correspond pas à celle de l'application d'émargement. » | Adresse de la page qui n'est ni celle de `url_publique`, ni une origine supplémentaire. | Middleware contrôle d'hôte (après l'en-tête Origin) | Section 10.9, « Adresse non reconnue ». |
| 413 | Requête trop volumineuse. | Corps de plus de 512 Kio (un formulaire normal n'approche pas cette taille). | Middleware en-têtes (avant l'application) | Revenir à la page précédente et réessayer ; si cela revient, prévenir le formateur. |
| 408 | Délai dépassé. « La demande n'est pas arrivée en entier à temps : rien n'a été enregistré. Revenez à la page précédente et réessayez, de préférence avec une meilleure connexion. » | Corps non reçu en 12 secondes. | Middleware en-têtes (avant l'application) | Réessayer, de préférence sur une meilleure connexion. |
| 400 | Requête invalide. | Envoi sans champ de sécurité, avec deux noms choisis, ou de plus de 1 000 champs. | Route publique | Scanner à nouveau le QR code, puis renvoyer le formulaire. |
| 400 | La page a expiré : vos réponses sont conservées, renvoyez le formulaire. | Page restée ouverte plus de 2 heures. | Route publique, gabarit du questionnaire (réponses conservées) | Renvoyer le formulaire tel quel. |
| 400 | Choisissez votre nom dans la liste | Aucun nom choisi, ou nom qui n'appartient pas à cette formation. | Route publique, gabarit du questionnaire (réponses conservées) | Choisir son nom sous « Je suis : », puis renvoyer. |
| 400 | Répondez à au moins une question avant d'envoyer. | Aucune réponse. | Validation (`evaluation.py`), affichée par la route publique | Répondre à au moins une question. |
| 400 | Corrigez les réponses signalées ci-dessous puis renvoyez le formulaire. Sous la question : « Choisissez l'une des réponses proposées. », ou « Raccourcissez ce texte : 500 ou 2 000 caractères au plus. ». | Réponse hors des choix proposés, ou texte trop long. | Validation (`evaluation.py`), affichée par la route publique | Corriger la question signalée ; les réponses déjà saisies sont conservées. |
| 409 | Vous avez déjà répondu à cette évaluation : rien de plus n'a été enregistré. Si ce n'est pas vous, prévenez le formateur. | Ce candidat a déjà répondu. | Route publique, gabarit `evaluation/deja_repondu.html` | Rien à faire : la réponse précédente est conservée et ne se modifie pas. |
| 409 | L'évaluation s'ouvre pendant la formation, du JJ/MM au JJ/MM. | « Ouvrir » ou « Reprendre » avant le premier jour ou après le dernier. | Route formateur (ouverture) | Ouvrir pendant les dates de la formation ; vérifier ces dates si elles sont fausses. |
| 409 | L'évaluation est close : elle ne peut plus être rouverte. | « Ouvrir », « Reprendre » ou « Suspendre » après la clôture. | Route formateur (ouverture, suspension) | Rien à faire : la clôture est définitive. |
| 409 | L'évaluation est close : le QR code ne se régénère plus. | « Régénérer le QR » après la clôture. | Route formateur (QR code) | Rien à faire : l'ancien QR code ne reçoit plus de réponse. |
| 409 | Aucune évaluation à clore. | « Clore » pour une formation sans évaluation. | Route formateur (clôture) | Ouvrir d'abord l'évaluation si elle doit servir. |
| 400 | Cochez la case pour confirmer la clôture. | Clôture sans case cochée. | Route formateur (clôture) | Cocher la case, puis « Clore et voir les résultats ». |
| 400 | Cochez la case pour confirmer la suppression. | « Supprimer cette réponse » sans case cochée. | Route formateur (suppression) | Cocher la case, puis « Supprimer cette réponse ». |
| 409 | Les réponses ne se suppriment qu'après la clôture. | Suppression d'une réponse avant la clôture. | Route formateur (suppression) | Clore d'abord : les réponses ne sont visibles qu'après la clôture. |
| 409 | Les résultats ne s'exportent qu'après la clôture de l'évaluation. | Export PDF avant la clôture. | Route formateur (exports), gabarit `formateur/evaluation.html` | Clore d'abord, puis exporter. |
| 409 | Les résultats ne s'exportent qu'après la clôture de l'évaluation. | Export CSV avant la clôture (même texte que le PDF, contrôle distinct). | Route formateur (exports), gabarit `formateur/evaluation.html` | Clore d'abord, puis exporter le CSV. |
| 409 | Export impossible au-delà de 200 réponses : consultez les résultats sur la page « Évaluation ». | Plus de 200 réponses (PDF et CSV). | Route formateur (exports) | Consulter les résultats sur la page « Évaluation ». |
| 503 | Service momentanément occupé : réessayez dans un instant. | Un autre export (émargement ou évaluation) n'a pas fini dans les 30 secondes. | Route formateur (exports, sémaphore commun) | Réessayer dans un instant. |
| 404 | Page introuvable. | QR code demandé avant la première ouverture de l'évaluation. | Route formateur (QR code) | Ouvrir l'évaluation (« Ouvrir l'évaluation »), puis afficher le QR code. |
| 403 | Accès refusé. | Jeton de sécurité d'un formulaire formateur absent ou falsifié (ouverture, suspension, clôture, suppression, régénération du QR code : tous les envois de la page). | Route formateur, contrôle `verifier_csrf` (`app/securite/dependances.py`), page générique (`app/main.py`) | Suivre « Retour au tableau de bord », rouvrir la page de l'évaluation et refaire l'action. Si la page de connexion s'affiche, se reconnecter. |
| 200 | La période d'ouverture est passée : l'évaluation ne peut plus être ouverte. | Évaluation jamais ouverte, après le dernier jour de la formation (état « Non ouverte »). Aucun bouton d'ouverture ni de QR code. | Route formateur (page « Évaluation »), gabarit `formateur/evaluation.html` | Rien à faire. Si la date de fin a été reportée, le bouton « Ouvrir l'évaluation » revient. |
| 200 | État : Terminée | Évaluation suspendue ou ouverte, mais non close, après le dernier jour. Seul bouton : « Clore et voir les résultats ». « Reprendre » et « Suspendre » ne sont pas proposés. | Route formateur (page « Évaluation »), gabarit `formateur/evaluation.html` | Cliquer « Clore et voir les résultats » pour voir les résultats. Si la date de fin est reportée, « Reprendre » revient. |

Ordre des contrôles pour un envoi (POST) : le contrôle de l'en-tête Origin (403) passe avant la taille (413) et le délai (408), puis viennent le contrôle d'hôte (400) et l'application. Un envoi qui cumule une adresse et une origine étrangères reçoit donc le 403.

---

## 7. Lancer l'application

Depuis le dossier du projet, environnement virtuel activé et variables chargées (section 3.2) :

```
python -m app --host 127.0.0.1 --port 8000
```

Seul ce lanceur est admis, en local comme en ligne. Ne pas lancer `uvicorn` directement : c'est `python -m app` qui fixe les réglages de sécurité (journal d'accès d'uvicorn désactivé, adresse du client non remplacée par un en-tête, un seul processus). Options acceptées (toute autre option est refusée avec « Lancement refusé ») :

- `--host <adresse>` : adresse d'écoute, `127.0.0.1` par défaut. `127.0.0.1` suffit pour un essai sur le Mac seul. `--host 0.0.0.0` écoute sur le réseau local, pour que les candidats puissent scanner le QR code et signer depuis leur appareil. Tout appareil connecté au même Wi-Fi peut alors atteindre l'application, y compris la page de connexion : n'utiliser `0.0.0.0` que sur un réseau privé (voir « Phase de test ») et arrêter l'application en dehors des séances.
- `--port <1 à 65535>` : `8000` par défaut. Garder identiques le port de cette option, celui de `url_publique` et celui de `origines_supplementaires`.
- `--exiger-en-ligne` (sans valeur) : réservé à l'image Docker (section 10). Il fait refuser le démarrage si `en_ligne` est `false`. Ne pas l'utiliser en phase de test.

Le nombre de processus est fixé à un : il n'existe pas d'option pour le changer.

Arrêter l'application avec `Ctrl+C`.

Accès :

- **Formateur** : `http://localhost:8000` sur le Mac qui exécute l'application, écrit exactement ainsi. L'adresse `http://127.0.0.1:8000` affiche la page « Adresse non reconnue » (section 10.9) ; l'adresse IP du Mac ne permet pas de rester connecté en HTTP. Le mode assisté (kiosque) s'utilise aussi sur ce Mac, à cette adresse.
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
5. **Option `--host 0.0.0.0`.** Avec `--host 127.0.0.1` (valeur par défaut), l'application n'écoute que sur le Mac lui-même et le téléphone ne la trouve pas. Pour les essais avec des téléphones, lancer `python -m app --host 0.0.0.0 --port 8000`.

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

Il n'y a rien à ajouter à la commande de lancement pour ce journal : `python -m app` désactive le journal d'accès d'uvicorn, qui écrirait le chemin complet avec le jeton.

---

## 8. Tests

Installer les dépendances de test figées (`contraintes-test.txt`, qui inclut `contraintes.txt`), puis lancer la suite dans l'environnement virtuel du projet, sans `-q` ajouté (le résumé final doit afficher les tests passés et sautés) :

```
.venv/bin/python -m pip install --require-hashes --no-deps --only-binary=:all: -r contraintes-test.txt
.venv/bin/python -m pip install --no-deps -e .
.venv/bin/python -m pip check
.venv/bin/python -m pytest -rs
```

Ne pas lancer les tests avec le `python3` du système : la collecte échoue. Un test sauté n'est pas un test réussi : le compte à rendre est « N passés, M sautés ».

### Tests en navigateur (facultatif)

Ces tests lancent le vrai serveur et pilotent Chromium (connexion, en-tête `Origin`, politique de référent). Ils sont ignorés si Playwright ou Chromium est absent.

```
.venv/bin/python -m playwright install chromium
.venv/bin/python -m pytest -m navigateur -rs
```

Les secrets utilisés sont factices, aléatoires et jamais écrits dans le dépôt. Le module `pypdf` (fixé dans `contraintes-test.txt`) relit les PDF produits par l'application dans les tests.

---

## 9. Données personnelles (RGPD)

- Données collectées : nom, prénom, signature, date et heure de signature, présence, mode d'émargement (QR code ou assisté). Aucun autre champ.
- Durée de conservation : 5 ans après la fin de la formation. La purge est faite par l'application elle-même, sans action du formateur :
  - elle a lieu au démarrage de l'application, puis chaque jour : l'application vérifie chaque heure, et la purge se fait au premier contrôle après minuit (heure de Paris) ;
  - une formation est supprimée le premier jour où sa date de fin a plus de 5 ans. Exemple : une formation finie le 28 février 2023 est supprimée le 1er mars 2028 ;
  - avec elle sont supprimées ses demi-journées, ses QR codes, ses candidats, ses émargements et leurs signatures, ainsi que les sessions de signature assistée rattachées à ses demi-journées, et son évaluation (participations et réponses) ; les sessions expirées et les tentatives de connexion de plus de 24 h sont aussi supprimées ;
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
- Évaluation de la formation (rubrique « Évaluation » du registre des traitements) :
  - finalité : évaluer la satisfaction des participants pour améliorer la formation et, le cas échéant, en justifier auprès d'un financeur ou d'un certificateur qualité ;
  - catégories : la participation (le fait qu'un candidat a répondu) et les réponses au questionnaire, dont les textes libres ; la mention demande de ne pas y écrire de données personnelles, mais un texte libre peut en contenir malgré tout (nom d'un tiers, situation personnelle) ;
  - non-rattachement : les réponses ne sont pas rattachées au nom du candidat ; le nom ne sert qu'à empêcher une seconde réponse, et la participation est enregistrée à part. Ce n'est pas un anonymat au sens du RGPD : dans un petit groupe, un texte ou une précision peut désigner son auteur ;
  - durée : 5 ans après la fin de la formation, puis suppression automatique avec la formation (participations et réponses) ;
  - destinataires : le formateur seul. Les PDF et CSV exportés sont des copies hors de l'application (voir « Rappel du registre ») ;
  - base légale : à choisir par le formateur (voir `docs/evaluation.md`, §3.3).
  - texte de la mention affichée en tête du questionnaire :

  > Ce questionnaire est facultatif. Votre formateur, responsable du traitement, l'utilise pour évaluer et améliorer la formation et, le cas échéant, en rendre compte à son financeur ou à son certificateur qualité. Votre nom sert uniquement à vérifier que vous ne répondez qu'une fois : il n'est pas enregistré avec vos réponses, qui ne peuvent donc pas vous être restituées ni être modifiées après envoi. N'indiquez pas dans les zones de texte d'informations personnelles vous concernant ou concernant d'autres personnes. Les réponses sont conservées 5 ans après la fin de la formation, puis supprimées. Pour toute question ou pour exercer vos droits, adressez-vous au formateur. Vous pouvez aussi adresser une réclamation à la CNIL (cnil.fr).

- Police des feuilles PDF : DejaVu Sans 2.37, fournie dans `app/polices/DejaVuSans.ttf`, avec sa licence dans `app/polices/LICENCE-DejaVu.txt` (licence libre : Bitstream Vera, DejaVu en domaine public). Elle couvre les lettres accentuées et les noms étrangers (par exemple « Łukasz »). Rien à installer.
- Le dossier `data/` contient la base de données : limiter son accès et ne pas le partager. L'application le crée en droits 700 et ramène le fichier de base en 600.
- Rappel du registre, pour chaque copie ou trace (hors code) :
  - journal de l'application : affiché dans le Terminal seulement, ni fichier ni base ;
  - journaux Docker (en ligne) : rotation à 3 × 10 Mio par service ; le frontal Caddy n'écrit aucun journal d'accès ;
  - journaux et sauvegardes de l'hébergeur : durée à reporter d'après le contrat ; sauvegardes gardées 30 jours au plus ;
  - cookie d'appareil `__Host-appareil` : seul le SHA-256 du jeton est gardé en base, pendant 90 jours ;
  - copies hors application : feuilles PDF (supprimées au plus tard à la date de suppression de la formation), copies de `data/` ou du volume (30 jours au plus, section 10.11), copie avant mise à jour (supprimée dès que la nouvelle version fonctionne, section 11).
  - résultats d'évaluation exportés (PDF et CSV, section 6.10) : copies hors application, supprimées au plus tard à la date de suppression automatique de la formation ; la purge de l'application ne les supprime pas.
- Les PDF téléchargés (section 6.9) sont des copies hors de l'application : la purge automatique ne les supprime pas. Les ranger dans un seul dossier, hors des dossiers partagés ou synchronisés avec un espace public, et supprimer les feuilles d'une formation au plus tard à sa date de suppression automatique (affichée sur la page de la formation).
- Copies que la purge n'atteint pas :
  - L'application ne fait elle-même aucune sauvegarde (version 1).
  - Copie de `data/` faite avant une mise à jour : la supprimer dès que la nouvelle version fonctionne (section 11).
  - Pendant les essais sur le Mac : exclure le dossier `data/` de Time Machine (Réglages Système, Général, Time Machine, Options…, bouton « + », choisir le dossier `data/`) et ne pas placer le dossier de l'application dans un dossier synchronisé avec iCloud Drive (dont Bureau et Documents si leur synchronisation est activée) ; les instantanés locaux de Time Machine sont supprimés par macOS après 24 heures.
  - En ligne : sauvegardes et instantanés de l'hébergeur gardés **30 jours au plus**.

---

## 10. Mise en ligne sur Internet (Docker, Caddy, HTTPS)

L'application n'est mise en ligne qu'avec Docker Compose, derrière Caddy, qui fournit le HTTPS. Ne jamais l'exposer sur Internet autrement, ni lancer `uvicorn` ou `python -m app` directement sur un port public.

### 10.1 Avant de commencer

- Un serveur avec Docker. Docker avec les privilèges habituels (pas le mode « rootless » sans vérification) : sans cela, l'adresse réelle des visiteurs est perdue et tous les visiteurs partagent un seul compteur.
- Compose 2.30 au moins (`format: raw` est utilisé pour `.env`). Vérifier : `docker compose version`.
- Un nom de domaine dont l'enregistrement DNS est de type « A » seulement, vers l'adresse IPv4 du serveur. Ne pas créer d'enregistrement « AAAA » : en IPv6, Docker présente tous les visiteurs sous une même adresse.
- Ports 80 et 443 ouverts vers Internet (Caddy obtient et renouvelle le certificat automatiquement).
- Horloge du serveur synchronisée automatiquement (NTP) : la purge et la validité des QR codes en dépendent.
- Une revue de sécurité de la configuration et des routes avant la première mise en ligne.
- `.env`, `emargement.toml`, `Caddyfile` et `data/` ne sont jamais versionnés (ils sont dans `.gitignore`).
- Sauvegardes et instantanés de l'hébergeur gardés 30 jours au plus, à inscrire au registre (section 9).

### 10.2 Préparer les fichiers

Dans le dossier du projet, sur le serveur. Ces trois fichiers restent hors dépôt :

```
cp .env.exemple .env
chmod 600 .env
cp emargement.exemple.toml emargement.toml
chmod 644 emargement.toml
cp Caddyfile.exemple Caddyfile
```

Dans `.env` : renseigner `EMARGEMENT_CLE_SECRETE`, `FORMATEUR_IDENTIFIANT` et `FORMATEUR_MOT_DE_PASSE_INITIAL` (section 3.2). Écrire les valeurs sans guillemets, et éviter le caractère `$` dans les mots de passe : Compose en cite des morceaux dans ses avertissements. `EMARGEMENT_CONFIG` n'est pas à renseigner (le fichier est déjà fixé par `compose.yaml`). `FORMATEUR_REINITIALISER=0` ou ligne supprimée : une valeur vide empêche le démarrage (section 3.2).

Dans `emargement.toml`, quatre réglages à changer (noms de `emargement.exemple.toml`) :

```
[application]
url_publique = "https://emargement.exemple.fr"
origines_supplementaires = []
en_ligne = true
adresses_proxy = ["172.30.0.2/32"]
hsts = true
```

- `url_publique` : l'adresse exacte du site, en `https://`, sans barre oblique finale.
- `en_ligne = true` : l'application refuse de démarrer si `url_publique` ou une origine supplémentaire n'est pas en `https` (ni `localhost` ni adresse privée), si `hsts` est faux ou si `adresses_proxy` est vide.
- `adresses_proxy = ["172.30.0.2/32"]` : adresse fixe de Caddy dans `compose.yaml`. L'exemple `["172.30.0.0/24"]` de `emargement.exemple.toml` est aussi accepté, mais la valeur `/32` est recommandée.
- `hsts = true` : seulement une fois HTTPS en place (ce qui est le cas avec Caddy).

Dans `Caddyfile` : remplacer `emargement.exemple.fr` (deux occurrences : le commentaire et le bloc du site) par le nom de domaine réel.

### 10.3 Lancer

```
docker compose up -d --build
docker compose ps
```

`docker compose ps` doit afficher les deux services, `application` et `caddy`. `application` passe à « healthy » en quelques secondes (6 s sur le serveur d'essai) ; si ce n'est pas le cas au bout de deux minutes, lire `docker compose logs application`. Les services ont les noms de `compose.yaml` : `application` (l'application, sans port publié) et `caddy` (ports 80 et 443). Le réseau interne n'a pas d'accès à Internet. `docker compose ps` n'affiche pas un service arrêté : `docker compose ps -a` l'affiche (« Exited »). Une ligne `application` absente de `docker compose ps` signale une application arrêtée.

Pour arrêter sans effacer les données : `docker compose down` (sans `-v`). Pour appliquer une modification de `.env` ou de `emargement.toml` : section 10.12.

**Ne jamais lancer `docker compose down -v` sauf intention de tout effacer** : l'option `-v` supprime le volume `emargement_donnees`, donc toute la base et ses signatures.

### 10.4 Le lancement de l'image refuse une configuration de test

L'image lance l'application avec `--exiger-en-ligne` (`CMD` du `Dockerfile`). Si `application.en_ligne` vaut `false` dans `emargement.toml`, l'application refuse de démarrer. Le conteneur redémarre alors en boucle (« Restarting » dans `docker compose ps`). Le message est la dernière ligne de `docker compose logs application`, après une trace Python :

> Démarrage refusé : ce lancement (« --exiger-en-ligne », celui de l'image) exige « application.en_ligne = true » dans le fichier de configuration (voir emargement.exemple.toml).

Corriger `emargement.toml`, puis `docker compose restart application`. Aucune base n'est créée avant ce refus.

### 10.5 Premier lancement en ligne

1. Ouvrir `https://emargement.exemple.fr/connexion` (avec le nom de domaine réel).
2. Se connecter avec `FORMATEUR_IDENTIFIANT` et `FORMATEUR_MOT_DE_PASSE_INITIAL`, puis choisir un nouveau mot de passe, long et aléatoire.
3. Supprimer la ligne `FORMATEUR_MOT_DE_PASSE_INITIAL` de `.env`, puis `docker compose up -d`. Le mot de passe initial n'est plus lu après la création du compte.

La réinitialisation (section 5) se fait de la même façon, dans `.env` sur le serveur, suivie de `docker compose up -d`. Supprimer ensuite `FORMATEUR_REINITIALISER` et `FORMATEUR_MOT_DE_PASSE_INITIAL`, puis `docker compose up -d`.

Ne pas publier l'identifiant. Le compte de l'hébergeur doit avoir une authentification forte (section 5).

### 10.6 Réseau et adresses

- Le QR code pointe vers `url_publique`. Les candidats scannent avec leur téléphone en HTTPS : aucune adresse en `http` ni en IP.
- Les écrans du formateur et la signature assistée se font à l'adresse `https://emargement.exemple.fr` (ou `http://localhost:8000` en local, section 7).
- Aucun port n'est publié pour l'application elle-même : seul Caddy écoute sur 80 et 443.

### 10.7 Surveillance

- `docker compose ps` : `application` doit être « healthy ». `application` et `caddy` sont relancés automatiquement après un redémarrage du serveur (`restart: unless-stopped`). « unhealthy » (l'application ne répond plus) : `docker compose restart application` ; Docker ne la relance pas seul dans ce cas.
- `https://emargement.exemple.fr/sante` doit répondre `ok`. C'est aussi le contrôle de santé du conteneur.
- Les réponses 503 du frontal (application arrêtée ou injoignable : page « Application momentanément indisponible », section 10.9) n'apparaissent pas dans les journaux de Caddy : Caddy n'écrit pas les journaux qui portent l'adresse du visiteur et le jeton du QR code. En cas de doute, lire l'état (`docker compose ps -a`) et le journal de l'application (`docker compose logs application`).
- Les journaux Docker sont bornés à 3 fichiers de 10 Mio par service.

### 10.8 Limitation de débit

Caddy ne limite pas le nombre de requêtes. C'est l'application qui limite elle-même les tentatives de connexion (5 échecs par compte, 20 par adresse, dans une fenêtre de 15 minutes), la salle d'attente des vérifications de mot de passe (places de calcul bornées).

### 10.9 Messages et que faire

| Code | Page affichée (texte exact) | Que faire |
|---|---|---|
| 400 | Titre « Adresse non reconnue » : « Cette adresse ne correspond pas à celle de l'application d'émargement. » | Candidat : prévenir le formateur. Formateur : voir la rubrique « Adresse non reconnue » ci-dessous. |
| 503 | Titre « Service occupé » : « Service momentanément occupé : rien n'a été vérifié et cette tentative n'est pas comptée. Réessayez dans quelques secondes. » ; sur les autres pages : « Service momentanément occupé : réessayez dans un instant. » | Attendre et réessayer. |
| 408 | Titre « Délai dépassé ». Connexion, changement du mot de passe, sortie du mode assisté : « La demande n'est pas arrivée en entier à temps : rien n'a été vérifié et cette tentative n'est pas comptée. Réessayez. » et un lien de retour au formulaire ; sur les autres pages : « La demande n'est pas arrivée en entier à temps : rien n'a été enregistré. Revenez à la page précédente et réessayez, de préférence avec une meilleure connexion. » ; logo ou cachet : même texte, et le lien « Retour aux paramètres » | Réessayer, de préférence sur une meilleure connexion. |
| 413 | Connexion, changement du mot de passe, sortie du mode assisté, envoi de 64 à 512 Kio (titre « Demande trop volumineuse ») : « Demande trop volumineuse pour ce formulaire : rien n'a été vérifié et cette tentative n'est pas comptée. » ; logo ou cachet : « Requête trop volumineuse. » « L'image dépasse 400 Kio. » et le lien « Retour aux paramètres » ; autres pages, et ces trois formulaires au-delà de 512 Kio (aucun usage normal n'atteint cette taille) : « Requête trop volumineuse. » ; envoi de plus de 64 Mio (frontal) : « Envoi trop volumineux : rien n'a été enregistré. Pour une image d'en-tête, la réduire à moins de 400 Kio, puis revenir à la page précédente et réessayer. » | Pour une image, la réduire (section 6.8). Sinon, revenir à la page précédente et réessayer. |
| 503 (frontal) | « Application momentanément indisponible : réessayez dans quelques minutes. Si le problème persiste, prévenez le formateur. » | Application arrêtée ou en cours de redémarrage : `docker compose ps -a`, puis section 10.7. |
| 429 | « Trop de tentatives. Veuillez réessayer plus tard. » | Se connecter depuis un autre appareil, ou attendre que les échecs sortent de la fenêtre de 15 minutes. |
| 403 | Adresse ou port différents de `url_publique` : « Accès refusé. Si le problème persiste, prévenez le formateur. » ; formulaire refusé (page restée ouverte pendant une reconnexion, ou session changée) : « Accès refusé. », avec le lien « Retour au tableau de bord » dans l'espace formateur (« Retour à la liste » en mode assisté) | Adresse : section 7, « Si la page ne s'affiche pas ». Formulaire refusé : suivre le lien, rouvrir la page et recommencer ; se reconnecter si la page de connexion s'affiche. |

Dans le journal de l'application, le statut `499` signifie que le client a fermé la connexion avant la réponse. Ce n'est pas une panne.

#### Adresse non reconnue

La page « Adresse non reconnue » (erreur 400) s'affiche quand l'adresse ouverte dans le navigateur n'a ni le nom de domaine (ou l'adresse IP) de `url_publique`, ni celui d'une des `origines_supplementaires` (fichier `emargement.toml`).

- En ligne : ouvrir exactement l'adresse de `url_publique` (par exemple `https://emargement.exemple.fr`). Le nom de domaine du bloc de site du `Caddyfile` doit être celui de `url_publique`. Après une correction de `emargement.toml` : `docker compose restart application` ; après une correction du `Caddyfile` : `docker compose restart caddy`.
- Sur le Mac (phase de test) : le formateur ouvre `http://localhost:8000`, jamais `http://127.0.0.1:8000` ; les candidats ouvrent l'adresse du QR code, construite à partir de `url_publique`. Si l'adresse IP du Mac a changé, voir section 7, « Si la page ne s'affiche pas sur le téléphone », point 3.
- Le port compte aussi : avec un autre port que celui de `url_publique` ou de l'origine supplémentaire, les pages s'affichent mais l'envoi des formulaires est refusé (« Erreur 403 »).

### 10.10 Appareil reconnu et blocage

- Après une connexion réussie, l'application pose le cookie `__Host-appareil`, valable 90 jours. Il ne sert qu'à la sécurité de la connexion : il reconnaît un appareil déjà utilisé pour ne pas le bloquer à tort. Sa base légale et son exemption de consentement sont à confirmer par le formateur et à inscrire au registre (section 9).
- Un appareil est bloqué après 5 échecs de connexion (par exemple au mode assisté). Le blocage cesse seul quand les échecs sortent de la fenêtre de 15 minutes : se connecter depuis un autre appareil, ou attendre.
- Révoquer tous les appareils reconnus : changer le mot de passe (section 5). À faire aussi si un ordinateur qui a servi de kiosque est resté sans surveillance.

### 10.11 Sauvegarde du volume

Le volume `emargement_donnees` contient la base et les signatures : c'est le seul endroit où les données vivent en ligne. L'application ne fait pas de sauvegarde elle-même (version 1). Une copie se fait application arrêtée, pour éviter une base copiée en cours d'écriture :

```
docker compose stop application
mkdir -p "$HOME/sauvegardes-emargement" && chmod 700 "$HOME/sauvegardes-emargement"
docker run --rm --user 0:0 --entrypoint tar -v emargement_donnees:/source:ro -v "$HOME/sauvegardes-emargement:/sauvegarde" emargement:local -czf /sauvegarde/donnees-AAAA-MM-JJ.tar.gz -C /source .
docker compose start application
```

L'archive contient des données personnelles : la chiffrer (par exemple `gpg --symmetric --cipher-algo AES256`, puis supprimer le `.tar.gz` en clair), la garder hors du serveur, et la supprimer au plus tard 30 jours après sa création. Tester la procédure une fois, avant la première mise à jour, en vérifiant que l'archive se relit : `gpg --output essai.tar.gz --decrypt donnees-AAAA-MM-JJ.tar.gz.gpg`, puis `tar -tzf essai.tar.gz` doit lister `./emargement.sqlite3` ; supprimer ensuite `essai.tar.gz`. Si la commande `gpg` manque sur le serveur, installer le paquet `gnupg`. Inscrire la copie au registre (section 9).

### 10.12 Changer un réglage

- `.env` modifié : `docker compose up -d` (le service `application` est recréé).
- `emargement.toml` modifié : `docker compose restart application`. `docker compose up -d` ne suffit pas : il ne voit pas la modification de ce fichier, et l'ancienne configuration resterait active sans aucun message. Vérifier ensuite que `docker compose ps` affiche `application` lancée depuis quelques secondes, puis « healthy ». Si `.env` a aussi changé : `docker compose up -d`, puis `docker compose restart application`.
- `Caddyfile` modifié : `docker compose restart caddy`.
- Ces fichiers restent sur le serveur, hors de l'image.

---

## 11. Mise à jour de l'application

Une nouvelle version peut modifier la base : la mise à jour de la base est alors automatique au démarrage. Deux procédures : sur le Mac (11.1), et en ligne (11.2).

### 11.1 Sur le Mac

Avant de lancer une nouvelle version qui modifie la base :

1. Arrêter l'application avec `Ctrl+C`.
2. Copier le dossier `data/` dans un autre dossier. Il contient `emargement.sqlite3` et, s'ils existent, les fichiers `emargement.sqlite3-wal` et `emargement.sqlite3-shm` : la base est ouverte en mode WAL, il faut donc copier le dossier entier alors que l'application est arrêtée.
3. Lancer la nouvelle version. La mise à jour de la base est automatique. Si elle échoue, la base reste dans son état précédent.

Une version qui passe la base au schéma n° 5 (évaluation de la formation) demande cette copie avant son premier lancement, que la base soit en schéma n° 3 ou n° 4. Une version antérieure refuse ensuite la base, avec le message « La base est en version 5, plus récente que l'application (4). » : pour revenir en arrière, arrêter l'application, remettre la copie à la place de `data/`, puis relancer la version antérieure.

La copie contient des données personnelles : la supprimer dès que la nouvelle version fonctionne (section 9).

L'application ne fait aucune sauvegarde (version 1). En ligne, les sauvegardes de l'hébergeur sont gardées 30 jours au plus (sections 9 et 10).

### 11.2 En ligne (Docker)

1. Sauvegarder le volume (section 10.11). La commande arrête puis relance l'application.
2. Mettre à jour les fichiers du projet : copie des nouveaux fichiers, ou `git pull` si le dossier est un clone. `.env`, `emargement.toml` et `Caddyfile` ne sont pas dans git : ils restent en place.
3. Lancer : `docker compose up -d --build`.
4. Vérifier : `docker compose ps -a` affiche `application` « healthy ».
5. Supprimer la copie du volume dès que la nouvelle version fonctionne, et au plus tard 30 jours après sa création (section 9).

Pour une version qui passe la base au schéma n° 5, la sauvegarde de l'étape 1 sert de copie avant lancement : la garder jusqu'à ce que la nouvelle version fonctionne, comme il est dit à la section 11.1.

Ne pas utiliser `docker compose down -v` pendant une mise à jour (section 10.3).

### 11.3 Après une mise à jour, l'application ne démarre plus

- `docker compose ps -a` affiche « Restarting » ou « Exited » : lire la dernière ligne de `docker compose logs application`. Si c'est le message « Démarrage refusé » (section 10.4), corriger `emargement.toml` puis `docker compose restart application`.
- Pour toute autre erreur, ne pas relancer en boucle : noter la dernière ligne du journal et prévenir la personne qui maintient l'application.
- Si la base est en cause, la restauration de la copie faite avant la mise à jour est à préparer avec le formateur avant la première mise à jour : elle n'est pas décrite ici.

### 11.4 Revue trimestrielle

Au moins une fois par trimestre : relancer `pip-audit` (section 2), mettre à jour `contraintes.txt` et `contraintes-test.txt` (versions et empreintes), puis les empreintes des images de base (`Dockerfile`) et de Caddy (`compose.yaml`), et relancer les tests (section 8). Une faille nouvelle n'est jamais ignorée sans décision écrite du formateur.
