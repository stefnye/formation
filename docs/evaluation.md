# Conception — Évaluation de la formation (version 2, préparation)

Rédigé par opus-architecte le 2026-12-24, à la demande du formateur : « prépare le prochain sprint dès que le système d'émargement est fait en faisant la partie Évaluation ».
Références : `CLAUDE.md`, `docs/organisation.md`, `docs/conception.md` (§2 modèle de données, §2.4 et §14 purge, §5.2 kiosque, §6.2 PDF, §7 menaces, H8 mention d'information, 15.20.10 plan en cours).

**Statut : conception sur le papier seulement.** Aucun code, aucune migration, aucune modification de `CLAUDE.md` avant :
1. la fin de l'émargement (M11 sans bloquant ouvert, mise en ligne validée par le formateur) ;
2. les réponses du formateur aux questions Q56 à Q73 (§5) ;
3. son accord explicite sur les modifications de `CLAUDE.md` proposées en §3.6 (périmètre, règles RGPD et de sécurité).
→ L'évaluation est hors périmètre v1 (`CLAUDE.md`) et touche les données personnelles : rien ne se code sans ces trois conditions.

Le formulaire papier actuel du formateur sert de modèle de **structure** seulement : aucun logo, nom d'organisme, de formateur ou d'entreprise cliente, numéro de session ni SIREN qu'il porte n'est repris dans le dépôt, les gabarits ou les tests. Les lignes « Utilisateur » et « Mot de passe » du papier sont ignorées.

Dans tout le document, « → » donne la raison de la décision, en une ligne.

---

## 1. Périmètre proposé du sprint

### 1.1 Ce qui entre (recommandations, sous réserve des réponses §5)

1. **Un questionnaire de satisfaction par formation**, figé sur le modèle du formateur (§1.4), versionné (`version_questionnaire = 1`).
   → Le formateur dispose déjà d'un modèle éprouvé ; un éditeur de questionnaire multiplierait le code, les validations et les menaces pour un seul utilisateur (Q60).
2. **Réponse non nominative** : le nom du candidat sert seulement à empêcher une seconde réponse ; il n'est jamais enregistré avec les réponses (§2, §3).
   → Une évaluation honnête suppose que le candidat ne craigne pas d'être reconnu ; le contrôle « une seule réponse » reste possible sans lien entre le nom et le contenu (Q56).
3. **Accès candidat par un QR d'évaluation propre à la formation** (jeton distinct de celui des demi-journées), affiché en salle par le formateur, ouvert de l'heure de début de la dernière demi-journée jusqu'à la fin du dernier jour de la formation, avec clôture anticipée possible par le formateur (§1.2).
   → Même mécanisme que l'émargement, déjà relu et testé ; l'ouverture « à chaud » en fin de formation correspond à l'usage du papier (Q57, Q58).
4. **Côté formateur** : page « Évaluation » de la formation (QR, état ouvert/clos, nombre de réponses), clôture, consultation de la synthèse et des réponses **après clôture**, suppression d'une réponse entière, export PDF (synthèse et fiches) et CSV (§1.3).
5. **Mention d'information propre à l'évaluation** sur la page du questionnaire (§3.5).
6. **Purge** : réponses supprimées avec la formation (cascade), dans la purge existante (§2.3).
7. **Migration n° 4** du schéma (§2.2), atteinte par les deux chemins (base neuve, base n° 3) et vérifiée par le test de schéma existant.

### 1.2 Parcours candidat (recommandé)

1. En fin de formation, le formateur affiche le QR d'évaluation (page formateur, même présentation que le QR d'émargement).
2. Le candidat scanne : `GET /ev/{jeton}` affiche, sur **une seule page**, la mention d'information, la liste « NOM P. » de la formation (boutons radio « Je suis : ») et le questionnaire.
   → Une seule page et un seul POST : l'identifiant du candidat ne figure jamais dans un chemin (donc jamais dans le journal d'accès), et il n'y a pas d'étape intermédiaire qui lierait une URL à un nom.
3. Il répond (toutes les questions facultatives, au moins une réponse exigée, Q63) et envoie : `POST /ev/{jeton}`.
4. Le serveur vérifie le jeton, la fenêtre, le CSRF signé, l'appartenance du candidat à la formation, la validité des réponses, puis, **dans une seule transaction `BEGIN IMMEDIATE`**, enregistre la participation (candidat, formation) et la réponse (sans candidat). Participation déjà présente → 409 « Vous avez déjà répondu », rien n'est écrit.
5. Redirection 303 vers `GET /ev/{jeton}/merci` : « Merci, votre réponse est enregistrée », sans nom ni contenu.
6. Pas de modification ultérieure (Q64), pas de relecture de sa réponse.
   → Une réponse non rattachée au nom ne peut pas être retrouvée pour être modifiée sans recréer le lien que l'on veut éviter.
7. Hors fenêtre ou évaluation close : page « Évaluation fermée », **sans la liste des noms**, 403 (comme 5.1).
8. Candidat sans téléphone : **formulaire papier actuel** (Q59), conservé par le formateur hors application. Pas de kiosque d'évaluation dans ce sprint.
   → Le kiosque est la partie la plus sensible de l'application (M21) ; un nouvel état kiosque élargirait `formateur_requis` pour un cas rare que le papier couvre déjà.

Erreur de saisie (texte trop long, valeur invalide) : formulaire réaffiché avec un message qui dit quoi corriger, **réponses déjà saisies conservées** (textes échappés), statut 400.
→ Règle de `CLAUDE.md` : tout refus qu'un usage normal peut provoquer dit quoi faire et offre un chemin de retour.

### 1.3 Parcours formateur (recommandé)

- Page de la formation (route 10) : lien « Évaluation ».
- Page « Évaluation » (`/formateur/formations/{id}/evaluation`) :
  - **avant ou pendant l'ouverture** : dates d'ouverture et de fermeture, lien vers le QR grand format, bouton « Régénérer le QR », bouton « Clore l'évaluation » (confirmation), **nombre** de réponses reçues, jamais leur contenu ni le nom des répondants ;
  - **après clôture** (clôture manuelle ou fin de fenêtre) : synthèse et réponses, boutons d'export, suppression d'une réponse.
  → Voir le contenu arriver pendant que les candidats répondent un par un dans la salle permettrait de deviner qui a écrit quoi (Q65) ; la clôture est donc **définitive** (pas de réouverture), sinon on pourrait comparer avant et après.
- **Synthèse** : pour la question Oui/Non, nombre de oui, de non, sans réponse ; pour la satisfaction générale et chacun des critères A à J, répartition sur les 5 niveaux (et « Sans objet » pour H à J), taux de satisfaction (niveaux 4 et 5 sur les réponses exprimées) et moyenne sur 5 en indication (Q69).
- **Textes libres** (« laquelle », « pourquoi », « remarques ») : listés **triés par ordre alphabétique**, jamais dans l'ordre d'arrivée.
  → L'ordre d'arrivée recoupe l'ordre dans lequel les candidats ont rendu leur téléphone ; le tri alphabétique est déterministe donc testable (un mélange aléatoire ne l'est pas).
- **Avertissement petit effectif** : moins de 3 réponses → bandeau « Peu de réponses : leurs auteurs peuvent être reconnus. Utilisez ces résultats avec discrétion. » Pas de blocage.
  → Le formateur est le responsable de traitement et a besoin de ses résultats ; l'avertissement rappelle le risque de réidentification sans priver de la donnée.
- **Fiches** : une fiche par réponse (toutes les réponses d'un même questionnaire ensemble), ordonnées par identifiant aléatoire, sans date ni heure, avec un bouton « Supprimer cette réponse » (CSRF, confirmation, sans historique, Q67). La participation reste enregistrée : le candidat ne peut pas répondre à nouveau.
- **Exports** (après clôture seulement, Q66) :
  - PDF A4 portrait : en-tête (§1.4), page de synthèse, puis une fiche par réponse ;
  - CSV (`;`, UTF-8 avec BOM pour Excel) : une ligne par réponse, une colonne par question, aucune colonne de date, de nom ni d'identifiant interne.
  - Noms de fichier sans nom de personne ni de formation : `evaluation-formation-{id}.pdf`, `evaluation-formation-{id}.csv`.

### 1.4 Questionnaire (version 1, figé)

En-tête (rempli par l'application, rien à saisir par le candidat) : intitulé de la formation, dates de la formation, « Animé par » (nom du formateur, `parametres`), organisme (`parametres`). Champs du papier **non repris** : session, groupe, participant, centre, entreprise (Q62).
→ « Participant » contredit le choix non nominatif ; « entreprise » serait une donnée nouvelle sur le candidat (interdite par la liste « Aucun autre champ ») ; session, groupe et centre n'existent pas dans l'application.

| Code | Bloc | Question | Réponses admises |
|---|---|---|---|
| `suite` | Nous aimerions savoir | Souhaitez-vous une suite à cette formation ? | Oui / Non / sans réponse |
| `suite_precision` | idem | Si oui, laquelle ? Si non, pourquoi ? (un seul champ, libellé adapté au choix) | texte libre, 500 caractères au plus |
| `satisfaction` | Satisfaction générale | Êtes-vous satisfait de la formation ? | 1 Pas du tout satisfait · 2 Pas satisfait · 3 Moyennement satisfait · 4 Satisfait · 5 Très satisfait · sans réponse |
| `a` à `g` | Module de formation — Pédagogie et transférabilité | A Animation (prestation du formateur) ; B Documentation remise ; C Intérêt du contenu du programme ; D Conformité aux objectifs annoncés ; E Réponses aux attentes personnelles ; F Utilité professionnelle proche ou future ; G Qualité des matériels et outils | 1 Pas du tout satisfaisant … 5 Très satisfaisant · sans réponse |
| `h` à `j` | Module de formation — Accueil et structure | H Structure d'accueil ; I Équipement et confort des locaux ; J Information dans le centre de formation | 1 à 5 · **Sans objet** · sans réponse (Q61) |
| `remarques` | Remarques et suggestions | texte libre | 2 000 caractères au plus |

Décisions :
- Un seul champ `suite_precision` dont le libellé suit le choix Oui/Non (le JavaScript n'est pas nécessaire : deux libellés affichés, « Si oui, laquelle ? Si non, pourquoi ? »).
  → Le papier a deux lignes exclusives ; un champ unique évite une réponse « oui » accompagnée d'un « pourquoi pas ».
- « Sans objet » pour H à J seulement.
  → Un formateur indépendant intervient souvent dans les locaux du client : le candidat doit pouvoir dire que la question ne le concerne pas, sans fausser la moyenne (Q61).
- Libellés et ordre exacts dans une constante unique `services/evaluation.QUESTIONNAIRE_V1`, utilisée par la page, la synthèse, le PDF et le CSV.
  → Une seule source : impossible qu'un libellé du PDF diffère de celui posé au candidat.

### 1.5 Hors périmètre du sprint

Évaluation « à froid » (quelques semaines après, Q72) ; envoi de courriels ou de liens (aucune adresse collectée) ; questionnaire paramétrable (si Q60 = figé) ; kiosque d'évaluation ; saisie par le formateur des réponses papier (Q73) ; synthèse multi-formations ou annuelle ; champ « entreprise » ; signature du questionnaire ; multi-formateurs ; import CSV.

---

## 2. Modèle de données et migration n° 4

### 2.1 Principes

- **Aucune colonne de `reponses_evaluation` ne désigne un candidat**, directement ou non (pas de `candidat_id`, pas de `emargement_id`, pas de jeton individuel).
  → Le non-rattachement est garanti par la structure, pas par une précaution d'affichage.
- **Pas d'horodatage ni d'ordre d'insertion exploitable** dans les réponses : clé primaire aléatoire (`secrets.token_bytes(16)`), table `WITHOUT ROWID` (stockée dans l'ordre de la clé, pas de l'insertion), aucune colonne de date.
  → Une date ou un `rowid` croissant permettrait de recouper une réponse avec la participation enregistrée au même instant, ou avec l'heure à laquelle le formateur a vu un candidat rendre son téléphone.
- **Participation** : table séparée, `WITHOUT ROWID`, clé `(formation_id, candidat_id)`, sans date.
  → La clé primaire composite refuse la seconde réponse par la base, y compris sous requêtes simultanées (même principe que `UNIQUE (candidat_id, demi_journee_id)`, M8).
- Questionnaire figé : réponses en **colonnes** (une ligne par réponse), pas en table question/réponse.
  → Une seule insertion, contraintes `CHECK` par question, schéma lisible ; un questionnaire paramétrable (Q60 = alternative) imposerait au contraire des tables `questions` / `reponses_question` et un modèle à revoir entièrement.

### 2.2 Schéma proposé (migration n° 3 → 4)

```sql
-- Migration 3 → 4 (une transaction BEGIN IMMEDIATE, PRAGMA user_version = 4 dans la même transaction)
CREATE TABLE evaluations (
    formation_id          INTEGER PRIMARY KEY REFERENCES formations(id) ON DELETE CASCADE,
    jeton                 TEXT NOT NULL UNIQUE CHECK (length(jeton) = 43),     -- token_urlsafe(32)
    version_questionnaire INTEGER NOT NULL CHECK (version_questionnaire = 1),
    close_le              INTEGER CHECK (close_le IS NULL OR close_le > 0)    -- clôture anticipée, sinon NULL
) STRICT;

CREATE TABLE participations_evaluation (
    formation_id INTEGER NOT NULL REFERENCES evaluations(formation_id) ON DELETE CASCADE,
    candidat_id  INTEGER NOT NULL,
    PRIMARY KEY (formation_id, candidat_id),                                   -- une seule réponse
    FOREIGN KEY (formation_id, candidat_id)
        REFERENCES candidats(formation_id, id) ON DELETE CASCADE
) STRICT, WITHOUT ROWID;

CREATE TABLE reponses_evaluation (
    id                    BLOB PRIMARY KEY CHECK (typeof(id) = 'blob' AND length(id) = 16),
    formation_id          INTEGER NOT NULL REFERENCES evaluations(formation_id) ON DELETE CASCADE,
    version_questionnaire INTEGER NOT NULL CHECK (version_questionnaire = 1),
    suite                 TEXT CHECK (suite IN ('oui', 'non')),               -- NULL = sans réponse
    suite_precision       TEXT NOT NULL DEFAULT '' CHECK (length(suite_precision) <= 500),
    satisfaction          INTEGER CHECK (satisfaction BETWEEN 1 AND 5),
    note_a INTEGER CHECK (note_a BETWEEN 1 AND 5),
    note_b INTEGER CHECK (note_b BETWEEN 1 AND 5),
    note_c INTEGER CHECK (note_c BETWEEN 1 AND 5),
    note_d INTEGER CHECK (note_d BETWEEN 1 AND 5),
    note_e INTEGER CHECK (note_e BETWEEN 1 AND 5),
    note_f INTEGER CHECK (note_f BETWEEN 1 AND 5),
    note_g INTEGER CHECK (note_g BETWEEN 1 AND 5),
    note_h INTEGER CHECK (note_h BETWEEN 0 AND 5),                             -- 0 = Sans objet
    note_i INTEGER CHECK (note_i BETWEEN 0 AND 5),
    note_j INTEGER CHECK (note_j BETWEEN 0 AND 5),
    remarques             TEXT NOT NULL DEFAULT '' CHECK (length(remarques) <= 2000),
    CHECK (suite_precision = '' OR suite IS NOT NULL),
    CHECK (suite IS NOT NULL OR suite_precision <> '' OR satisfaction IS NOT NULL
           OR coalesce(note_a, note_b, note_c, note_d, note_e, note_f, note_g,
                       note_h, note_i, note_j) IS NOT NULL
           OR remarques <> '')                                                 -- au moins une réponse
) STRICT, WITHOUT ROWID;
CREATE INDEX idx_reponses_evaluation_formation ON reponses_evaluation(formation_id, id);
```

Décisions :
- `evaluations` créée **à la première ouverture de la page Évaluation** par le formateur (POST avec CSRF « Préparer l'évaluation »), pas à la création de la formation.
  → Les formations existantes n'ont rien à migrer ; un GET ne crée rien (règle « modifications en POST »).
- Fenêtre **non stockée** : calculée par une fonction unique `fenetre.evaluation_ouverte(evaluation, formation, derniere_demi_journee, maintenant)` = non close **et** `maintenant ∈ [début de la dernière demi-journée, lendemain de date_fin 00:00 Paris[` (bornes de Q58). Aucune demi-journée → fermée.
  → Même construction que `plage_assistee_ouverte` (5.2), déjà testée aux bornes ; rien à synchroniser si le formateur ajoute une demi-journée.
- `close_le` : seule date stockée ; elle concerne la formation, pas une réponse.
  → Elle sert à figer l'état « clos » et à l'afficher ; elle ne permet aucun recoupement avec une réponse.
- `participations_evaluation` référence `evaluations` **et** `candidats` (clé composite).
  → Un candidat ne peut participer qu'à l'évaluation de sa formation, même en forgeant le formulaire (comme M12 pour l'émargement).
- Suppression d'un candidat (route 24, permise seulement sans émargement) : sa participation part en cascade ; sa réponse éventuelle reste (elle n'est pas rattachée).
  → Conséquence assumée du non-rattachement ; à signaler dans la mention (§3.5).
- `CHECK` « au moins une réponse » et bornes de longueur.
  → Dernier filet si la validation applicative est contournée (comme le `CHECK` des signatures).
- Longueurs en caractères (SQLite `length()` sur `TEXT` = points de code, comme `len()` en Python après normalisation NFC).
  → La validation applicative et la base comptent la même chose.
- `schema.sql` porte directement le schéma n° 4 ; `MIGRATIONS[4]` le script ci-dessus ; le test des deux chemins (complété par M9c pour les déclencheurs) les compare. `VERSION_SCHEMA = 4` a son test de valeur.
  → Règle de `CLAUDE.md` sur les constantes et procédure déjà suivie pour les migrations 2 et 3.
- **Mise à jour d'une base en ligne** : à M11 l'application sera en production ; la migration n° 4 s'applique au démarrage de la nouvelle image. README : copie de la base avant mise à jour, durée bornée de cette copie (règle RGPD existante).

### 2.3 Purge

- **Recommandation (Q68) : même durée que la formation**, 5 ans après la fin, par la cascade `formations → evaluations → participations_evaluation, reponses_evaluation`. Aucune modification du critère, de l'instruction `DELETE` ni de la tâche (§14 de `docs/conception.md`).
  → Une seule règle de conservation, déjà testée et relue ; l'évaluation justifie la qualité de la même action de formation que les feuilles d'émargement.
- Tests à étendre : octets d'un texte libre distinctif (`remarques`) absents du fichier principal et du WAL après purge, avec une connexion voisine ouverte (règle T10) ; garde de purge inchangée (seule suppression de formation) ; `foreign_keys` déjà exigé par les préconditions (G5).
- Alternative : durée propre plus courte (par exemple 3 ans) → second critère dans `conservation`, second `DELETE` dans la même transaction, bandeau de rappel distinct : plus de code et de tests pour un gain faible.

---

## 3. RGPD

### 3.1 Nominatif ou non nominatif

| | Nominatif (nom enregistré avec la réponse) | **Non nominatif avec contrôle de réponse unique (recommandé)** | Anonyme sans contrôle |
|---|---|---|---|
| Réponses multiples | empêchées | empêchées (participation séparée) | possibles sans limite |
| Franchise des réponses | faible (le formateur lit le nom) | meilleure | meilleure |
| Données collectées | nom + avis, donnée personnelle évidente | participation (nom, formation) + avis non rattaché | avis seul |
| Droits (accès, effacement) | exerçables | non exerçables sur le contenu (art. 11 RGPD : le responsable ne peut pas identifier la réponse), exerçables sur la participation | non exerçables |
| Lien avec l'émargement | direct | aucun | aucun |

**Ce n'est pas de l'anonymat au sens du RGPD** et la documentation ne doit pas l'appeler ainsi : dans un groupe de 3 à 12 personnes, le style d'un texte libre, une précision (« en tant que seule comptable du groupe… ») ou une note isolée peuvent désigner leur auteur ; et le formateur, qui contrôle le serveur, pourrait en théorie analyser le fichier. Les réponses restent donc traitées comme **données personnelles** (purge, journaux, échappement, sécurité), et le terme employé partout est « non rattachées à votre nom ».
→ Annoncer un anonymat que l'on ne peut pas garantir serait une information inexacte au sens de l'article 13 ; traiter les réponses comme personnelles ne coûte rien de plus que ce que l'application fait déjà.

### 3.2 Texte libre

- Peut contenir des données personnelles (nom du candidat, d'un collègue, situation de santé, conflit avec l'employeur) : la mention invite à ne pas en écrire ; le formateur peut supprimer une réponse entière (Q67) ; la purge s'applique ; aucun texte ne passe jamais dans un journal.
- Bornes de longueur (500 et 2 000 caractères) : le papier offre quelques lignes ; plus long n'apporte rien et grossit la surface (stockage, PDF).

### 3.3 Base légale et finalité

- Finalité : évaluer la satisfaction des participants pour améliorer la formation et, le cas échéant, en justifier auprès d'un financeur ou d'un certificateur qualité.
- Base légale recommandée : **intérêt légitime** du formateur (art. 6.1.f), réponse **facultative**. Si le formateur est certifié Qualiopi ou si un financeur l'exige (Q71), la collecte des appréciations répond à une exigence de son référentiel, sans changer la base légale (le candidat reste libre de ne pas répondre).
  → Le consentement n'est pas adapté (difficile à retirer sur une réponse non rattachée) ; l'obligation légale ne vise pas le candidat lui-même.
- À inscrire au registre des traitements (rappel au formateur, hors code) : finalité, catégories (participation, avis), absence de rattachement, durée, destinataires (formateur ; financeur ou certificateur sur synthèse).

### 3.4 Durée

5 ans après la fin de la formation, avec elle (Q68, §2.3). Les exports PDF et CSV hors application ont une durée bornée, indiquée au registre (règle existante sur les copies hors application).

### 3.5 Mention d'information de l'évaluation (projet de texte, à finaliser par haiku-assistant puis relu par Opus)

Affichée en tête du questionnaire, au moment de la collecte, suivie de l'identité du responsable et du contact (comme `_mention_information.html`, mêmes variables `responsable` et `contact`, texte brut sans lien) :

> Ce questionnaire est facultatif. Votre formateur, responsable du traitement, l'utilise pour évaluer et améliorer la formation et, le cas échéant, en rendre compte à son financeur ou à son certificateur qualité. Votre nom sert uniquement à vérifier que vous ne répondez qu'une fois : il n'est pas enregistré avec vos réponses, qui ne peuvent donc pas vous être restituées ni être modifiées après envoi. N'indiquez pas dans les zones de texte d'informations personnelles vous concernant ou concernant d'autres personnes. Les réponses sont conservées 5 ans après la fin de la formation, puis supprimées. Pour toute question ou pour exercer vos droits, adressez-vous au formateur. Vous pouvez aussi adresser une réclamation à la CNIL (cnil.fr).

### 3.6 Modifications de `CLAUDE.md` proposées (pour accord du formateur, **non appliquées**)

1. **Contexte** : remplacer « L'évaluation de la formation est prévue pour une version ultérieure » par « L'évaluation de la formation (questionnaire de satisfaction, version 2) est décrite dans `docs/evaluation.md`. »
2. **Périmètre** : ajouter une section « Périmètre version 2 : évaluation » (les points 1 à 7 du §1.1, selon les réponses) ; retirer « évaluation des formations » de « Hors périmètre v1 ».
3. **Règles métier** (ajouts) : « Un candidat ne répond qu'une fois au questionnaire d'évaluation de sa formation ; sa réponse n'est pas modifiable. » ; « L'évaluation est ouverte de l'heure de début de la dernière demi-journée jusqu'à la fin du dernier jour de la formation ; le formateur peut la clore plus tôt, définitivement. » ; « Le formateur ne voit le contenu des réponses qu'après la clôture. »
4. **Sécurité** (ajouts, règles de sécurité : accord exprès requis) : « Les réponses à l'évaluation ne contiennent aucune référence à un candidat, aucune date et aucun ordre d'insertion ; la participation est enregistrée séparément, dans la même transaction. » ; « Jeton d'évaluation : mêmes exigences que le jeton QR, distinct de lui. » ; « Les textes libres sont validés (longueur, caractères de contrôle et de direction refusés), échappés à l'affichage et dans le PDF, et neutralisés dans le CSV (formules). »
5. **RGPD — liste « Aucun autre champ »** : ajouter « Évaluation (version 2) : le fait qu'un candidat a répondu (participation), et ses réponses au questionnaire, non rattachées à son nom. Aucun autre champ. » ; ajouter « Une mention d'information propre à l'évaluation est affichée en tête du questionnaire. »
6. **Hors périmètre** (version 2) : évaluation à froid, envoi de courriels, kiosque d'évaluation, saisie des réponses papier (selon les réponses).

---

## 4. Menaces nouvelles (format du §7 de `docs/conception.md`, numérotation à la suite)

| # | Menace | Impact | Mesure(s) | Test(s) associé(s) |
|---|---|---|---|---|
| M37 | **Réponses multiples** (même personne plusieurs fois, rejeu du formulaire, double clic, requêtes simultanées) | Synthèse faussée | Participation `PRIMARY KEY (formation_id, candidat_id)` insérée **dans la même transaction `BEGIN IMMEDIATE`** que la réponse, participation d'abord ; conflit → `ROLLBACK`, 409 ; CSRF signé lié au jeton d'évaluation, avec expiration | `tests/services/test_evaluation.py` : second envoi → 409 et **une seule** ligne dans `reponses_evaluation` ; 20 envois simultanés du même candidat (fils, base fichier) → exactement 1 réponse, 1 participation ; participation insérée mais réponse en échec (`CHECK` violé) → aucune participation (atomicité) ; insertion SQL directe d'une seconde participation → `IntegrityError` ; témoin : deux candidats différents → 2 réponses |
| M38 | **Usurpation** : une personne disposant du QR répond au nom d'un autre, qui ne peut plus répondre ; à grande échelle, réponses au nom de tous | Avis faux, avis réel perdu | **Risque accepté (même raisonnement que M9, à confirmer avec Q56/Q57)** : QR affiché en salle, fenêtre bornée, régénération du jeton, message « déjà répondu » qui alerte le formateur, papier en recours ; pas de réinitialisation de participation (elle permettrait une seconde réponse) | `tests/routes/test_evaluation_publique.py` : nom déjà utilisé → 409 sans révéler ni contenu ni nombre ; ancien jeton après régénération → 404 |
| M39 | **Rattachement d'une réponse à son auteur par l'application** : colonne de candidat, horodatage, `rowid` croissant, ordre d'affichage ou d'export, identifiant du candidat dans le chemin (journal d'accès), réponses visibles pendant l'ouverture, journal applicatif | Perte de la franchise promise, mention inexacte | Aucune colonne de candidat ni de date dans `reponses_evaluation` ; clé aléatoire `WITHOUT ROWID` ; candidat transmis dans le **corps** du POST, jamais dans le chemin ; contenu visible seulement après clôture définitive ; textes triés par ordre alphabétique, fiches par clé aléatoire ; journal : « Réponse d'évaluation enregistrée » sans identifiant | `tests/test_db.py` : colonnes et clés étrangères de `reponses_evaluation` égales à la liste attendue (aucune vers `candidats`), `WITHOUT ROWID` (aucun `rowid` sélectionnable) ; `tests/services/test_evaluation.py` : 30 réponses insérées dans l'ordre, ordre de la synthèse et des fiches indépendant de l'ordre d'insertion (comparé à l'ordre alphabétique et à l'ordre des clés) ; garde AST `tests/securite/test_evaluation_garde.py` : seul `modeles/evaluations.py` écrit dans `reponses_evaluation` et `participations_evaluation`, et la requête d'insertion de la réponse ne nomme ni `candidat` ni `cree`/`le` ; routes : pendant l'ouverture, la page formateur ne contient aucun texte libre ni note (textes distinctifs absents) ; `hygiene_sortie` avec les textes de test dans `INTERDITS_DANS_LES_JOURNAUX` |
| M40 | **Injection dans le texte libre** : XSS (page formateur, fiches), balisage ReportLab (`<img src>`, `<a href>`), formule CSV (`=HYPERLINK(...)`, `+`, `-`, `@`, tabulation, retour chariot), caractères de contrôle, inversion bidirectionnelle (U+202E) qui maquille un texte | Vol de session formateur, lecture de fichier par le PDF, exécution dans le tableur, texte trompeur | Validation : NFC, `\r\n` → `\n`, caractères de contrôle C0/C1 (sauf `\n`) et de direction (U+202A à U+202E, U+2066 à U+2069) refusés, longueur ; autoescape Jinja2, aucun `|safe` ; PDF par `pdf._paragraphe` seulement ; CSV par le module `csv` (`QUOTE_ALL`), toute cellule texte commençant par `=`, `+`, `-`, `@`, tabulation ou retour chariot préfixée d'une apostrophe | `tests/services/test_evaluation.py` (validation : chaque caractère refusé, 500/501 et 2000/2001 caractères, texte refusé réaffiché échappé) ; `tests/routes/test_evaluation_formateur.py` : `<script>alert(1)</script>` échappé sur la synthèse et les fiches ; `tests/services/test_pdf_evaluation.py` : jeu M26 (`<img src="{PNG existant}"/>`, `<a href>`, `</para>`, `&amp;`) → texte littéral, aucune image ni `/URI`, `open` espionné ; `tests/services/test_csv_evaluation.py` : chaque préfixe dangereux neutralisé, témoin « Très bien » inchangé, guillemets et sauts de ligne relus à l'identique par `csv.reader` ; garde `tests/securite/test_pdf_garde.py` étendue (aucun `Paragraph` hors `_paragraphe`) |
| M41 | **Données personnelles dans le texte libre** (nom, santé, tiers) | Collecte non prévue, conservée 5 ans | Mention (§3.5) ; suppression d'une réponse par le formateur (CSRF, `secure_delete`) ; purge ; journaux sans contenu | `tests/routes/test_evaluation_formateur.py` : suppression → ligne absente, CSRF faux → 403 et ligne présente ; `tests/services/test_purge.py` : octets d'une remarque distinctive absents du fichier et du WAL après purge (connexion voisine ouverte) |
| M42 | **Déni de service** sur la route publique (sans authentification) : flot de POST, corps énormes, formulaires à milliers de champs, export volumineux | Émargement ou application ralentis | Limite de 512 Kio du middleware ; nombre de champs du formulaire borné (champs inconnus → 400) ; aucun calcul coûteux (pas d'argon2, pas d'image) ; au plus une réponse par candidat, donc au plus N réponses par formation ; export : N ≤ nombre de candidats, borne `MAX_REPONSES_EXPORT` contrôlée avant lecture, sémaphore d'export existant | `tests/routes/test_evaluation_publique.py` : 1 Mio → 413 ; 1 000 champs → 400 sans écriture ; `tests/routes/test_evaluation_formateur.py` : borne abaissée → 409 sans appel au constructeur (espion) ; mesure L4 non exigée (pas de borne de concurrence nouvelle) — à réévaluer si une salle d'attente est ajoutée |
| M43 | **Réponse hors fenêtre** : avant la dernière demi-journée (réponse avant d'avoir suivi la formation), après la fin, après clôture, jeton partagé hors de la salle | Avis de personnes absentes, évaluation rouverte après lecture des résultats | `fenetre.evaluation_ouverte` vérifiée au GET **et** au POST avec l'heure serveur ; clôture définitive (aucune route de réouverture) ; page « fermée » sans liste de noms, 403 | `tests/services/test_fenetre.py` : 1 s avant le début de la dernière demi-journée → fermé ; début → ouvert ; `date_fin` 23:59:59 → ouvert ; lendemain 00:00 → fermé ; close → fermé ; aucune demi-journée → fermé ; changement d'heure ; `tests/routes/test_evaluation_publique.py` : POST juste après la fin → 403, rien d'écrit ; page fermée sans nom |
| M44 | **Kiosque et évaluation** : un appareil en kiosque atteint les résultats ; ou un kiosque d'évaluation ajouté plus tard sans revoir M21 | Remise des avis à un candidat | Routes formateur d'évaluation en accès **F** (refusées en kiosque, en « mot de passe à changer », sans session) ; pas de kiosque d'évaluation dans ce sprint ; tout ajout ultérieur repasse par une conception Opus (extension de M21) | Parcours générique `tests/test_main.py` (`outils.routes`, liste non vide) avec les nouvelles routes dans `ROUTES_ATTENDUES` ; `tests/routes/test_kiosque.py` : en kiosque, GET des pages d'évaluation → 303 `/formateur/kiosque`, POST → 403 ; non-blocage : cookie expiré, invalide, démesuré → 303 `/connexion` |
| M45 | **Énumération ou confusion des jetons** : jeton d'émargement utilisé sur `/ev/`, jeton d'évaluation sur `/e/`, jeton deviné | Accès à la liste des noms hors salle | Table et préfixe distincts, `token_urlsafe(32)`, 404 générique, jeton masqué au journal d'accès (`/ev/***`), `Cache-Control: no-store` sur `/ev/` | `tests/routes/test_evaluation_publique.py` : jeton QR d'une demi-journée sur `/ev/` → 404 et réciproque ; jeton inconnu → 404 identique ; `tests/securite/test_journal_acces.py` : `/ev/{jeton}` journalisé `/ev/***`, y compris jeton court mal recopié ; `tests/securite/test_entetes.py` : `no-store` sur `/ev/...`, 403 et 404 compris |
| M46 | **Réidentification par petit effectif ou par recoupement** (2 répondants, note isolée, participation connue) | Auteur d'un avis reconnu | Contenu visible après clôture seulement ; nombre de réponses seul pendant l'ouverture ; le formateur ne voit **jamais** la liste des noms des répondants ; bandeau si moins de 3 réponses. **Risque résiduel accepté** : dans un très petit groupe, la synthèse peut désigner l'auteur (inhérent à toute évaluation) | `tests/routes/test_evaluation_formateur.py` : aucune page formateur ne contient le nom d'un répondant comme tel (seulement la liste des candidats de la formation, déjà affichée ailleurs, sans marque de participation) ; bandeau à 2 réponses, absent à 3 |
| M47 | **Résultats ou exports atteints sans droit, ou fuite par le cache ou le nom de fichier** | Avis remis à un tiers | Routes F, CSRF sur tout POST (préparer, régénérer, clore, supprimer) ; exports `no-store`, `attachment`, nom `evaluation-formation-{id}.{pdf,csv}` ; métadonnées PDF fixes (comme M29) | `tests/routes/test_evaluation_formateur.py` : CSRF (sans jeton, faux, autre session, `Origin` étranger) → 403 sans modification, pour chaque POST ; en-têtes exacts des deux exports ; nom conforme à `^evaluation-formation-[0-9]+\.(pdf\|csv)$` ; export avant clôture → 409 |

Menaces existantes touchées (colonne « Test(s) associé(s) » à compléter à la revue d'étape) : M4 (nouvelles routes POST), M5 (texte libre), M6 (nouvelles requêtes : garde SQL construit), M14 (journaux), M15 (taille), M19 et M33 à M35 (purge étendue), M20 (parcours générique), M26 (PDF), M29 (cache et nom de fichier).

---

## 5. Questions au formateur (avant tout code)

Chaque question porte ma recommandation et l'alternative principale.

- **Q56 — Évaluation nominative ou non ?** **Recommandation : non nominative avec contrôle de réponse unique** : le candidat choisit son nom pour qu'il ne réponde qu'une fois, mais son nom n'est pas enregistré avec ses réponses. Alternative : nominative (vous savez qui a dit quoi ; réponses moins franches ; droits d'accès exerçables) ; ou totalement anonyme sans choix du nom (réponses multiples possibles).
- **Q57 — Comment le candidat accède-t-il au questionnaire ?** **Recommandation : un QR d'évaluation par formation**, distinct des QR d'émargement, que vous affichez en salle en fin de formation. Alternative : QR imprimé sur un document remis en fin de formation (même jeton) ; lien envoyé par courriel (impossible sans collecter d'adresse, hors périmètre).
- **Q58 — Quand le questionnaire est-il ouvert ?** **Recommandation : de l'heure de début de la dernière demi-journée jusqu'à la fin du dernier jour de la formation**, avec un bouton pour le clore plus tôt (définitivement). Alternative : prolongation de quelques jours (à préciser, par exemple 7) pour répondre chez soi ; ou ouverture manuelle par vous seulement.
- **Q59 — Candidat sans téléphone ?** **Recommandation : formulaire papier actuel**, gardé hors de l'application. Alternative : questionnaire sur votre appareil en mode verrouillé (kiosque) — plus de code et de contrôles de sécurité, et le candidat répond sous vos yeux.
- **Q60 — Questionnaire figé ou modifiable par vous ?** **Recommandation : figé sur votre modèle actuel** (codes A à J), modifiable plus tard par une nouvelle version du logiciel. Alternative : éditeur de questions dans l'application (ajout, retrait, échelles) — sprint nettement plus long, synthèses entre formations plus difficiles à comparer.
- **Q61 — Le bloc « Accueil et structure » (H, I, J) vous concerne-t-il ?** Vous intervenez sans doute souvent dans les locaux du client. **Recommandation : le garder, avec une réponse « Sans objet »** pour H, I et J. Alternative : le retirer entièrement ; ou une case par formation pour l'afficher ou non.
- **Q62 — En-tête du questionnaire.** **Recommandation : rempli automatiquement** (intitulé, dates, « Animé par », organisme) ; session, groupe, participant, centre et entreprise non repris. Alternative : ajouter un champ « entreprise cliente » ou « lieu » **au niveau de la formation** (pas du candidat), par une migration.
- **Q63 — Questions obligatoires ou facultatives ?** **Recommandation : toutes facultatives, au moins une réponse pour envoyer.** Alternative : satisfaction générale obligatoire (synthèse plus complète, mais un candidat peut alors répondre au hasard pour en finir).
- **Q64 — Le candidat peut-il modifier sa réponse ?** **Recommandation : non**, réponse définitive. Alternative : modifiable jusqu'à la clôture grâce à un code personnel remis après l'envoi — ce code relierait la réponse à son auteur.
- **Q65 — Quand voyez-vous les réponses ?** **Recommandation : après la clôture seulement** ; pendant l'ouverture, seulement le nombre de réponses ; jamais la liste de qui a répondu. Alternative : en temps réel (vous pourriez deviner qui vient d'écrire quoi en voyant les téléphones rendus).
- **Q66 — Quel export ?** **Recommandation : PDF (synthèse puis une fiche par réponse) et CSV** (une ligne par réponse, pour votre tableur actuel). Alternative : PDF seul ; ou CSV seul.
- **Q67 — Pouvez-vous supprimer une réponse ?** **Recommandation : oui, une réponse entière, sans historique** (réponse visiblement erronée, données d'un tiers dans un texte) ; le candidat ne peut pas répondre à nouveau. Alternative : aucune suppression (preuve intacte), ou effacement du seul texte libre.
- **Q68 — Durée de conservation des réponses ?** **Recommandation : la même que la formation, 5 ans après sa fin**, supprimées avec elle. Alternative : une durée propre plus courte (par exemple 3 ans), avec son propre rappel.
- **Q69 — Indicateurs de la synthèse ?** **Recommandation : répartition par niveau, taux de satisfaction (Satisfait + Très satisfait), et moyenne sur 5 en indication.** Alternative : sans moyenne (l'échelle n'est pas une mesure), ou moyenne seule.
- **Q70 — Acceptez-vous les modifications de `CLAUDE.md` du §3.6** (périmètre v2, règles métier, règles de sécurité, liste « Aucun autre champ ») ? **Recommandation : oui**, après vos réponses à Q56 à Q69 (le texte sera ajusté à vos choix et vous sera relu).
- **Q71 — Êtes-vous certifié Qualiopi, ou un financeur exige-t-il cette évaluation ?** Cela change seulement la formulation de la finalité dans la mention et au registre. **Recommandation :** formulation « le cas échéant, financeur ou certificateur qualité » dans tous les cas. Alternative : formulation précise citant votre certificateur.
- **Q72 — Évaluation « à froid » (quelques semaines après) ?** **Recommandation : hors de ce sprint** (il faudrait un moyen de recontacter les candidats). Alternative : la prévoir dans un sprint ultérieur, avec une conception dédiée.
- **Q73 — Saisir dans l'application les réponses papier ?** **Recommandation : non dans ce sprint** : une réponse saisie par vous serait indiscernable d'une réponse de candidat ; les fiches papier restent avec vos dossiers. Alternative : saisie marquée « papier » (colonne de mode, comme pour l'émargement), affichée et comptée à part.

---

## 6. Plan de tâches

### 6.1 Condition de départ

Aucune tâche de code avant : **M11 terminée sans bloquant ouvert et mise en ligne validée par le formateur** ; réponses Q56 à Q73 ; accord Q70 appliqué par Opus à `CLAUDE.md`. Les tâches ci-dessous valent pour les recommandations ; une réponse différente est intégrée par **EV0** avant tout lancement.
→ L'arbre est aujourd'hui partagé par M9b, G1 puis R7e, M13c, M12, M7, M10, M11 ; les fichiers du sprint (`app/db.py`, `app/schema.sql`, `app/routes/__init__.py`, `tests/test_main.py`, `app/securite/*`) recoupent ceux de cette vague.

### 6.2 Tâches

| Tâche | Agent | Fichiers (et seulement eux) | Critère d'acceptation | Dépend de | Relecture |
|---|---|---|---|---|---|
| **EV0** — Fiche détaillée | opus-architecte | `docs/evaluation.md`, `CLAUDE.md` (après accord Q70), `docs/conception.md` (§16 : renvoi vers ce document et menaces M37 à M47 au §7) | réponses intégrées ; menaces et tests figés ; fichiers par tâche confirmés | M11, Q56 à Q73 | formateur (Q70) |
| **EV1** — Schéma n° 4, modèles, câblage vide des routeurs | sonnet-developpeur | `app/schema.sql`, `app/db.py` (`VERSION_SCHEMA = 4`, `MIGRATIONS[4]`), `app/modeles/evaluations.py` (nouveau), `app/routes/evaluation_publique.py` et `app/routes/evaluation_formateur.py` (nouveaux, routeur vide), `app/routes/__init__.py` (deux `include_router`), `tests/test_db.py`, `tests/modeles/test_evaluations.py` (nouveau), `tests/securite/test_evaluation_garde.py` (nouveau) | deux chemins égaux (tables, index, clés, déclencheurs) ; test de valeur `VERSION_SCHEMA == 4` ; `CHECK` rejoués (17 octets d'id, note 6, note_h 0 admis et note_a 0 refusé, `suite_precision` sans `suite`, ligne vide) ; colonnes de `reponses_evaluation` égales à la liste attendue ; insertion participation + réponse en `BEGIN IMMEDIATE`, conflit → rien d'écrit ; 20 fils → 1 réponse ; garde AST avec un témoin fautif par branche ; `repr` des objets réponse masque les textes (`field(repr=False)`) | EV0 | Opus R8a (sécurité, mutations sur copie hors dépôt) |
| **EV2** — Validation, fenêtre, synthèse | sonnet-developpeur | `app/services/evaluation.py` (nouveau : `QUESTIONNAIRE_V1`, validation, synthèse), `app/services/fenetre.py` (`evaluation_ouverte`), `tests/services/test_evaluation.py` (nouveau), `tests/services/test_fenetre.py` | M40 (validation), M43 (bornes), M39 (ordre de synthèse indépendant de l'insertion) ; refus avec message et valeurs conservées ; aucune exception non gérée sur entrée arbitraire | EV1 | Opus R8a |
| **EV3** — Routes publiques | sonnet-developpeur | `app/routes/evaluation_publique.py`, `app/templates/evaluation/questionnaire.html`, `fermee.html`, `merci.html`, `deja_repondu.html` (nouveaux), `app/securite/csrf.py` (champ signé « évaluation », séparation de domaine avec l'émargement), `app/securite/journal_acces.py` (masquage `/ev/{jeton}`), `app/securite/entetes.py` (`no-store` sur `/ev/`), `tests/routes/test_evaluation_publique.py` (nouveau), `tests/securite/test_csrf.py`, `tests/securite/test_journal_acces.py`, `tests/securite/test_entetes.py`, `tests/test_main.py` (`ROUTES_ATTENDUES`) | M37, M38, M42, M43, M45 ; candidat dans le corps, jamais dans le chemin ; jeton de l'émargement refusé ; `hygiene_sortie` active, textes de test ajoutés aux interdits ; test de cohérence en-tête servi / contrôle serveur ; `python3 -m pytest -m navigateur` | EV2 | Opus R8b (fichiers de sécurité) |
| **EV4** — Routes formateur et synthèse | sonnet-developpeur | `app/routes/evaluation_formateur.py`, `app/templates/formateur/evaluation.html`, `evaluation_qr.html` (nouveaux), `app/templates/formateur/formation.html` (lien), `tests/routes/test_evaluation_formateur.py` (nouveau), `tests/routes/test_kiosque.py` (refus en kiosque), `tests/test_main.py` (`ROUTES_ATTENDUES`) | M39 (rien avant clôture), M44, M46, M47 ; clôture définitive (aucune route de réouverture, test de garde sur les routes) ; suppression d'une réponse ; non-blocage (cookie expiré, invalide, démesuré) | EV3 (même `tests/test_main.py`) | Opus R8b |
| **EV5** — Exports PDF et CSV (services) | sonnet-developpeur | `app/services/pdf_evaluation.py`, `app/services/csv_evaluation.py` (nouveaux), `tests/services/test_pdf_evaluation.py`, `tests/services/test_csv_evaluation.py` (nouveaux), `tests/securite/test_pdf_garde.py` | M40 (jeu M26, neutralisation CSV), M27 (aucune ressource active, police unique), M29 (métadonnées fixes, octets identiques à horloge figée) ; textes par `pdf._paragraphe` seul | EV2 ; parallèle à EV3 et EV4 | Opus R8b |
| **EV6** — Routes d'export | sonnet-developpeur | `app/routes/evaluation_formateur.py` (deux routes GET), `tests/routes/test_evaluation_formateur.py`, `tests/test_main.py` | M42 (borne avant lecture, espion), M47 (en-têtes, nom de fichier, export avant clôture → 409) | EV4, EV5 | Opus R8b |
| **EV7** — Purge étendue | sonnet-developpeur | `tests/services/test_purge.py`, `tests/securite/test_purge_garde.py` | octets d'une remarque distinctive absents du fichier et du WAL après purge, connexion voisine ouverte ; mutation « cascade retirée » rejouée et tuée | EV1 ; parallèle à EV2 à EV6 | Opus R8a |
| **H15** — Textes, mention, CSS | haiku-assistant | `app/templates/_mention_evaluation.html` (nouveau), `app/static/css/style.css`, `tests/test_gabarits_mention.py`, puis `README.md` (section « Évaluation » : usage, papier en recours, registre, mise à jour avec copie de la base) | texte §3.5 ; libellés de `QUESTIONNAIRE_V1` relus ; affichage lisible sur téléphone sans défilement horizontal | EV0 pour la mention et le CSS (parallèle à EV1) ; README après EV6 | Opus, diff (RGPD) |
| **T13** — Régression et navigateur réel | sonnet-testeur | `tests/e2e/test_evaluation_navigateur.py` (nouveau) | parcours téléphone (scan, réponse, merci, « déjà répondu »), page fermée, clôture puis synthèse, exports téléchargés ; rapport avec nombres exécutés et sautés (`-rs`) | EV6, H15 | Opus R8 |
| **LINT-4** | haiku-lint | aucun fichier modifié | rapport classé sur `app/` et `tests/` | T13 | Opus |
| **R8a, R8b, R8** — Relectures | opus-architecte | `docs/conception.md` (états) | mutations sur copie hors dépôt, témoin d'abord, ancien code = dernier commit vérifié ; colonne « Test(s) associé(s) » de M37 à M47 et des menaces touchées retrouvée dans la suite ; revue de sécurité avant mise en ligne de la v2 | selon tâches | formateur (validation du sprint) |

### 6.3 Ordonnancement et parallélisme

1. **EV0** (après M11 et les réponses).
2. **EV1**, en parallèle de **H15** (mention et CSS seulement). → Fichiers disjoints ; la mention ne dépend que du texte validé.
3. **EV2** et **EV7** en parallèle. → `services/` et `tests/services/test_purge.py` ne se recoupent pas.
4. **EV3**, en parallèle de **EV5**. → EV5 ne touche ni routes ni `tests/test_main.py`.
5. **EV4** après EV3. → Les deux modifient `tests/test_main.py` (`ROUTES_ATTENDUES`).
6. **EV6** après EV4 et EV5. → Même fichier de routes que EV4, et besoin des services d'export.
7. **H15** (README), puis **T13**, puis **LINT-4**, puis **R8** et validation par le formateur.

Fichiers de sécurité du sprint (relecture Opus obligatoire avant fusion) : `app/securite/csrf.py`, `app/securite/journal_acces.py`, `app/securite/entetes.py`, `app/db.py` (migration), `app/modeles/evaluations.py`, `app/services/evaluation.py`, `app/services/fenetre.py`, la garde `tests/securite/test_evaluation_garde.py`. Haiku n'y touche pas.

Commits : par chemins explicites (`git add <liste>` puis `git commit -m "…" -- <liste>`), comme pour toutes les tâches.

## 7. Réponses du formateur (2026-12-24)

Réponse du formateur : « Oui aux recommandations ». Q56 à Q73 sont tranchées selon la recommandation du §5 ; Q70 vaut accord sur les modifications de `CLAUDE.md` du §3.6, appliquées par EV0 au départ du sprint (pas avant). Condition de départ inchangée (§6.1) : M11 terminée sans bloquant ouvert et mise en ligne validée par le formateur ; aucun code d'évaluation avant.
