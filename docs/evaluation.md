# Conception — Évaluation de la formation (version 2, préparation)

Rédigé par opus-architecte le 2026-12-24, à la demande du formateur : « prépare le prochain sprint dès que le système d'émargement est fait en faisant la partie Évaluation ».
Références : `CLAUDE.md`, `docs/organisation.md`, `docs/conception.md` (§2 modèle de données, §2.4 et §14 purge, §5.2 kiosque, §6.2 PDF, §7 menaces, H8 mention d'information, 15.20.10 plan en cours).

**Statut (EV0, 2026-12-25) : fiche détaillée, sprint ouvert en local.** Conditions d'origine :
1. la fin de l'émargement (M11 sans bloquant ouvert, mise en ligne validée par le formateur) — **levée par le formateur le 2026-12-25 pour le développement et les essais locaux seulement** (§6.1, §8) ; entière pour toute mise en ligne ;
2. les réponses du formateur aux questions Q56 à Q73 (§5) — **remplie** le 2026-12-24 (§7) ;
3. son accord explicite sur les modifications de `CLAUDE.md` proposées en §3.6 — **remplie** (Q70, 2026-12-24), **appliquée** par EV0 le 2026-12-25 (§8.2).
→ L'évaluation touche les données personnelles : rien ne va en ligne sans M11, R8 et la validation du formateur.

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
  - **après clôture** : synthèse et réponses, boutons d'export, suppression d'une réponse. Fenêtre terminée sans clôture : bouton « Clore et voir les résultats » ; le contenu n'est visible qu'une fois `close_le` posé (EV0, §8.1 D3, Q74).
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
- *(Révisé par EV0b, §11 : ouverture par le formateur, indicateur `ouverte`, migration n° 5.)* Fenêtre **non stockée** : calculée par une fonction unique `fenetre.evaluation_ouverte(evaluation, formation, derniere_demi_journee, maintenant)` = non close **et** `maintenant ∈ [début de la dernière demi-journée, lendemain de date_fin 00:00 Paris[` (bornes de Q58). Aucune demi-journée → fermée.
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
- **Mise à jour d'une base existante** : M11 est en pause (2026-12-25) ; la base réelle est aujourd'hui celle du Mac du formateur, en version n° 3. La migration n° 4 s'applique au premier lancement d'un commit qui contient EV1, et la v1 refuse ensuite cette base (« plus récente que l'application ») : copie de la base avant ce lancement, durée bornée de cette copie (règle RGPD existante) ; voir §8.1 D6. En ligne plus tard : même procédure au démarrage de la nouvelle image (README, H15b).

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

## 4. Menaces nouvelles (figées par EV0 le 2026-12-25)

**Texte de référence : lignes M37 à M47 du §7 de `docs/conception.md`** (seule source, pour qu'aucune copie ne reste en retard ; leçon R7i, ligne M15). Changements d'EV0 par rapport à la proposition du 2026-12-24 :
- M37, M43 : l'insertion (participation puis réponse) et la relecture de `close_le` sont dans le modèle (`app/modeles/evaluations.py`, EV1) ; leurs tests passent de `tests/services/test_evaluation.py` à `tests/modeles/test_evaluations.py`.
- M38 : risque accepté, confirmé par Q56 et Q57.
- M39 : participation aussi en `WITHOUT ROWID` et sans date (test) ; garde « aucune requête ne nomme les deux tables à la fois » ; risque résiduel écrit (ordre physique des pages et du WAL, lisible par qui détient le fichier, §3.1).
- M40 : `\r\n` → `\n` avant de compter (le navigateur envoie `\r\n`) ; test de 2 000 caractères avec sauts de ligne.
- M42 : « 1 000 champs » devient « 1 001 champs » (`max_fields` de Starlette vaut 1 000 : 1 000 champs passeraient l'analyse) ; champ répété refusé ; `/ev/` couvert par le délai de lecture de M17 (test 408) ; sémaphore d'export commun avec M28.
- M43 : clôture concurrente (relue dans la transaction) ; réouverture par report de `date_fin` ou ajout d'une demi-journée (les deux restent modifiables) impossible une fois les résultats visibles (D3).
- M45 : branche de masquage propre à `/ev/` (`"/ev/".startswith("/e/")` est faux) ; séparation de domaine des jetons signés.
- M47 : régénération après clôture → 409 ; octets identiques à horloge figée.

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

### 6.1 Condition de départ (révisée par EV0, 2026-12-25)

- **Développement et essais locaux : autorisés depuis le 2026-12-25.** M11 est en pause (`docs/conception.md` §15.32) ; à la question « Commencer le sprint Évaluation en local, sans attendre la mise en ligne ? », le formateur a répondu « Commencer l'évaluation ». Q56 à Q73 sont répondues (§7) et l'accord Q70 est appliqué à `CLAUDE.md` (§8.2).
- **Mise en ligne : condition entière.** Ni la v1 ni la v2 ne vont sur Internet avant **M11 terminée sans bloquant ouvert, puis R8 (revue de sécurité de la v2), puis validation par le formateur**. → La v2 ajoute une route publique et des données personnelles ; la revue finale avant mise en ligne (`docs/organisation.md` §5) vaut pour elle.
- La raison d'origine (arbre partagé avec la vague M) ne tient plus : EV0 est le seul agent actif. Si le formateur reprend M11 pendant le sprint, M7c (`README.md`) passe avant ou après H15b, jamais en même temps (même fichier) ; voir aussi Q75 (§8.7).

### 6.2 Tâches (révisées par EV0 sur le code de 445b53b)

Repères du code relevés par EV0 : `VERSION_SCHEMA = 3`, `MIGRATIONS` = {2, 3} (n° 3 : `appareils_reconnus` et déclencheur `oubli_appareils_apres_reinitialisation`) ; `schema.sql` en `IF NOT EXISTS`, les migrations sans ; `tests/test_db.py` compare base neuve et base v1 migrée (`_structure`, `_insertions_invalides`, `_insertions_valides`), sans base de référence v3 ; `app/routes/__init__.py` inclut 10 routeurs ; `ROUTES_ATTENDUES` : 45 entrées, et le bloc des routes publiques filtre `startswith("/e/")` avec `len == 4` (`/ev/` n'y entre pas) ; `TABLES_SURVEILLEES` : 7 tables ; `app/securite/entetes.py` : 512 Kio, `DELAI_LECTURE_CORPS_S = 12.0`, `_sans_cache` sur `/connexion`, `/formateur`, `/formateur/`, `/e/` ; `app/securite/attente.py` : salle d'attente sur les 3 routes argon2 seulement ; `app/securite/hotes.py` : `/sante` seul exempté ; `app/securite/journal_acces.py` : masquage du segment 2 si le segment 1 vaut `e`, sinon segments de 20 caractères ou plus ; `app/securite/csrf.py` : `emargement|{jeton}|{candidat}|{expiration}` ; `app/routes/exports.py` : `_SEMAPHORE` privé ; `tests/securite/test_pdf_garde.py` : `Paragraph(` seulement dans `pdf._paragraphe` ; gardes de gabarits (`test_gabarits_formulaires.py`, `test_gabarits_scripts.py`, `test_gabarits_referrer.py`) par `rglob` : les nouveaux gabarits y entrent seuls ; `tests/test_gabarits_mention.py` : liste `LISTES` explicite.

| Tâche | Agent | Fichiers (et seulement eux) | Critère d'acceptation (résumé ; détail §8) | Mutations attendues (§8.5) | Dépend de | Relecture |
|---|---|---|---|---|---|---|
| **EV0** — Fiche détaillée | opus-architecte | `CLAUDE.md`, `docs/evaluation.md`, `docs/conception.md` | fait le 2026-12-25 | — | Q56 à Q73 | formateur (E1 à E3, Q74, Q75) |
| **EV1** — Schéma n° 4, modèle, routeurs vides | sonnet-developpeur | `app/schema.sql`, `app/db.py`, `app/modeles/evaluations.py` (nouveau), `app/routes/evaluation_publique.py` et `app/routes/evaluation_formateur.py` (nouveaux, routeur vide), `app/routes/__init__.py`, `tests/test_db.py`, `tests/donnees/schema_v3.sql` (nouveau), `tests/modeles/test_evaluations.py` (nouveau), `tests/securite/test_evaluation_garde.py` (nouveau), `tests/conftest.py`, `tests/test_main.py` (`TABLES_SURVEILLEES` seulement) | consigne §8.6 | m1 à m10 | EV0 | **R8a** (Opus, mutations sur copie) avant EV2 |
| **H15** — Mention de l'évaluation, CSS | haiku-assistant | `app/templates/_mention_evaluation.html` (nouveau), `app/static/css/style.css`, `tests/test_gabarits_mention.py` | consigne §8.6 | h1 à h3 | EV0 | Opus, diff (RGPD) |
| **EV2** — Questionnaire, validation, fenêtre, synthèse | sonnet-developpeur | `app/services/evaluation.py` (nouveau), `app/services/fenetre.py`, `tests/services/test_evaluation.py` (nouveau), `tests/services/test_fenetre.py` | `QUESTIONNAIRE_V1` (§1.4) seule source des libellés ; `valider` : champs connus seulement, un seul par nom, NFC, `\r\n` → `\n` avant de compter, caractères refusés (M40), bornes, au moins une réponse, précision sans Oui/Non refusée avec message ; erreurs par champ (message qui dit quoi corriger), valeurs conservées ; `synthese` : répartitions, taux (4 et 5 sur les réponses exprimées, « Sans objet » exclu), moyenne en indication, textes triés (`casefold` puis texte) ; `evaluation_ouverte(evaluation, formation, derniere_demi_journee, maintenant)` (M43, bornes Paris) ; aucune exception non gérée sur entrée arbitraire (jeu de chaînes hostiles) | e1 à e8 | R8a | R8b |
| **EV7** — Purge étendue | sonnet-developpeur | `tests/services/test_purge.py` | évaluation, participation et réponse à remarque distinctive : lignes absentes des 3 tables et octets absents du fichier et du WAL après purge, **connexion voisine ouverte** ; témoin : formation non échue conserve ses octets ; si la garde de purge doit changer, arrêt et signalement | p1, p2 | R8a ; parallèle à EV2 | R8b |
| **EV3** — Routes publiques 46 à 48 | sonnet-developpeur | `app/routes/evaluation_publique.py`, `app/templates/evaluation/questionnaire.html`, `fermee.html`, `merci.html`, `deja_repondu.html` (nouveaux), `app/securite/csrf.py`, `app/securite/journal_acces.py`, `app/securite/entetes.py`, `tests/routes/test_evaluation_publique.py` (nouveau), `tests/routes/conftest.py` (fixtures d'évaluation seulement), `tests/securite/test_csrf.py`, `tests/securite/test_journal_acces.py`, `tests/securite/test_entetes.py`, `tests/securite/test_identite_mention.py`, `tests/test_main.py`, `tests/conftest.py` | M37, M38, M42, M43, M45 ; parcours §1.2 ; candidat dans le corps ; champ signé `evaluation\|{jeton}\|{expiration}` (2 h, constante testée en valeur et sans remplacement), page expirée → formulaire réaffiché, réponses conservées ; candidat étranger ou inconnu → même 400 ; `/ev/` : `no-store`, masquage propre, contrôle d'`Origin` et d'hôte non exemptés ; `ROUTES_ATTENDUES` 48 avec un bloc `/ev/` (`len == 3`) ; identité du responsable sous la mention ; `hygiene_sortie` ; `python3 -m pytest -m navigateur` ; test de cohérence en-tête servi / contrôle serveur | r1 à r9 | EV2 | **R8b** (fichiers de sécurité) |
| **EV5** — Exports PDF et CSV (services) | sonnet-developpeur | `app/services/pdf_evaluation.py`, `app/services/csv_evaluation.py` (nouveaux), `tests/services/test_pdf_evaluation.py`, `tests/services/test_csv_evaluation.py` (nouveaux), `tests/securite/test_pdf_garde.py` | M40 (jeu M26, neutralisation CSV), M27 (aucune ressource active, police embarquée), M29 et M47 (métadonnées fixes, octets identiques à horloge figée) ; textes par `pdf._paragraphe` seul, `app/services/pdf.py` **inchangé** (s'il faut le modifier : arrêt et signalement) ; `MAX_REPONSES_EXPORT` avec test de valeur ; CSV `;`, UTF-8 avec BOM, `QUOTE_ALL`, aucune colonne de date, de nom ni d'identifiant ; garde PDF étendue (le nouveau module n'appelle ni `Paragraph` ni `Image`) | x1 à x5 | EV2 ; parallèle à EV3 et EV4 | R8b |
| **EV4** — Routes formateur 49 à 54 | sonnet-developpeur | `app/routes/evaluation_formateur.py`, `app/templates/formateur/evaluation.html`, `app/templates/formateur/evaluation_qr.html` (nouveaux), `app/templates/formateur/formation.html` (lien), `tests/routes/test_evaluation_formateur.py` (nouveau), `tests/routes/test_kiosque.py`, `tests/routes/conftest.py`, `tests/test_main.py` | M39 (aucun contenu avant `close_le`), M43 (D3, report de `date_fin` après clôture), M44, M46, M47 ; états de la page (§8.1 D3) ; régénérer après clôture → 409 ; aucune route de réouverture (test sur la liste des routes) ; suppression d'une réponse (`reponse_id` 32 hexadécimaux, filtrée par formation, après clôture) ; `ROUTES_ATTENDUES` 54, `IDS_QUELCONQUES` et champs POST complétés ; non-blocage (cookie expiré, invalide, démesuré) | f1 à f7 | EV3, **Q74** | R8c |
| **EV6** — Routes d'export 55 et 56 | sonnet-developpeur | `app/routes/evaluation_formateur.py` (deux GET), `app/routes/exports.py` (renommage `_SEMAPHORE` → `SEMAPHORE_EXPORT`, rien d'autre), `tests/routes/test_evaluation_formateur.py`, `tests/test_main.py` | M42 (borne avant lecture, espion ; sémaphore commun avec l'émargement), M47 (en-têtes exacts, nom, export avant clôture → 409) ; `ROUTES_ATTENDUES` 56 ; `tests/routes/test_exports.py` vert sans modification | g1 à g4 | EV4, EV5 | R8c |
| **H15b** — README « Évaluation » | haiku-assistant | `README.md` | usage, papier en recours, registre (finalité, catégories, non-rattachement, durée, destinataires), copie de la base avant mise à jour (D6, durée bornée), tableau des messages (400, 403, 409, 408, 413 de `/ev/`) avec condition et composant relevés dans le code, chaque ligne rejouée | — | EV6 | Opus, diff |
| **T13** — Régression et navigateur réel | sonnet-testeur | `tests/e2e/test_evaluation_navigateur.py` (nouveau) | parcours téléphone (scan, réponse, merci, « déjà répondu »), page fermée, page expirée, clôture puis synthèse, exports téléchargés ; lisible à 320 px sans défilement horizontal ; nombres exécutés et sautés (`-rs`) | — | EV6, H15 ; parallèle à H15b | R8 |
| **LINT-4** | haiku-lint | aucun fichier modifié | rapport classé sur `app/` et `tests/` | — | T13 | Opus |
| **R8a, R8b, R8c, R8** — Relectures | opus-architecte | `docs/conception.md` (états), `docs/evaluation.md` | mutations sur copie hors dépôt vérifiée (`python -m pytest`, `app.__file__` dans la copie), témoin d'abord, ancien code = dernier commit vérifié cité ; colonne « Test(s) associé(s) » de M37 à M47 et des menaces touchées retrouvée dans la suite ; **R8** = revue de sécurité de la v2 avant toute mise en ligne, après M11 | — | R8a : EV1 ; R8b : EV2, EV7, EV3, EV5 ; R8c : EV4, EV6 ; R8 : T13, LINT-4, H15b, M11 | formateur (validation du sprint) |

### 6.3 Ordonnancement et parallélisme (fichiers deux à deux disjoints, vérifiés par EV0)

1. **EV0** (fait).
2. **EV1 ∥ H15.** → Aucun fichier commun (EV1 : `app/schema.sql`, `app/db.py`, modèles, routeurs, `tests/test_db.py`, `tests/donnees/`, `tests/modeles/`, `tests/securite/test_evaluation_garde.py`, `tests/conftest.py`, `tests/test_main.py` ; H15 : un gabarit nouveau, `style.css`, `tests/test_gabarits_mention.py`).
3. **R8a** (schéma et modèle avant que les services s'y appuient). → Une erreur de schéma découverte après EV3 coûterait une migration de plus.
4. **EV2 ∥ EV7.** → `app/services/`, `tests/services/test_evaluation.py`, `test_fenetre.py` contre `tests/services/test_purge.py` seul.
5. **EV3 ∥ EV5.** → EV5 ne touche ni routes, ni `app/securite/`, ni `tests/conftest.py`, ni `tests/test_main.py` (il emploie les constantes de test posées par EV1). **Révisée par R8a2 : EV3 ∥ EV5 ∥ EV2b** (§10.6) ; EV5 ajoute deux constantes à `app/services/evaluation.py`, qu'EV3 lit sans le modifier ; EV2b ne touche que `tests/services/test_fenetre.py` et `tests/test_db.py`.
6. **R8b**, puis **EV4** (après EV3 et la réponse à Q74 ; parallèle à EV5 si EV5 n'est pas fini). → EV3 et EV4 modifient tous deux `tests/test_main.py` et `tests/routes/conftest.py`.
7. **EV6** après EV4 et EV5. → Même fichier de routes que EV4 ; besoin des services d'export.
8. **R8c**, puis **H15b ∥ T13** (`README.md` contre `tests/e2e/`), puis **LINT-4**, puis **R8** (après M11) et validation par le formateur.

Fichiers de sécurité du sprint (relecture Opus obligatoire avant fusion ; Haiku n'y touche pas) : `app/db.py`, `app/schema.sql`, `app/modeles/evaluations.py`, `app/services/evaluation.py`, `app/services/fenetre.py`, `app/securite/csrf.py`, `app/securite/journal_acces.py`, `app/securite/entetes.py`, `app/routes/evaluation_publique.py`, `app/routes/exports.py`, les gardes `tests/securite/test_evaluation_garde.py`, `tests/securite/test_pdf_garde.py` et `TABLES_SURVEILLEES` de `tests/test_main.py`.

Commits : par chemins explicites (`git add <liste>` puis `git commit -m "…" -- <liste>`), comme pour toutes les tâches.

## 7. Réponses du formateur (2026-12-24)

Réponse du formateur : « Oui aux recommandations ». Q56 à Q73 sont tranchées selon la recommandation du §5 ; Q70 vaut accord sur les modifications de `CLAUDE.md` du §3.6, appliquées par EV0 au départ du sprint (pas avant). Condition de départ inchangée (§6.1) : M11 terminée sans bloquant ouvert et mise en ligne validée par le formateur ; aucun code d'évaluation avant.

Ajout du 2026-12-25 (EV0) : après la mise en pause de M11 (« met en pause la partie serveur distant parce que je le mets pas encore en production », `docs/conception.md` §15.32), question « Commencer le sprint Évaluation en local, sans attendre la mise en ligne ? », réponse du formateur : « Commencer l'évaluation ». La condition de départ du §6.1 est levée **pour le développement et les essais locaux** ; elle reste entière pour toute mise en ligne (M11 terminée sans bloquant, puis R8, puis validation par le formateur ; ni la v1 ni la v2 en ligne avant). Q70 appliquée à `CLAUDE.md` par EV0 (§8.2).

---

## 8. Fiche détaillée EV0 (opus-architecte, 2026-12-25, code de 445b53b)

### 8.1 Décisions

- **D1 — Départ en local, mise en ligne conditionnée** (§6.1). → Décision du formateur ; la revue finale avant mise en ligne reste un garde-fou (`docs/organisation.md` §5).
- **D2 — Menaces : référence unique au §7 de `docs/conception.md`** (§4 ici ne garde que les changements). → Deux copies d'un même tableau divergent (R7i, ligne M15) ; CLAUDE.md fait relire cette colonne-là à chaque revue d'étape.
- **D3 — Le contenu des réponses n'est visible qu'une fois `close_le` posé** (Q74, pour information). Fenêtre terminée sans clôture : la page affiche « Fenêtre terminée » et un bouton « Clore et voir les résultats » (POST, CSRF). → `date_fin` et les demi-journées restent modifiables ; une fenêtre seulement calculée pourrait se rouvrir après que le formateur a lu les résultats (report de `date_fin`, ajout d'une demi-journée), ce que la clôture définitive (Q65, §1.3) devait empêcher. Un GET n'écrit rien : la clôture reste un acte du formateur.
- **D4 — L'enregistrement d'une réponse est entièrement dans le modèle, par jeton** : dans une seule `transaction()` (`BEGIN IMMEDIATE`), relecture de l'évaluation par son jeton, `close_le IS NULL`, appartenance du candidat à la formation, participation puis réponse. La route vérifie la fenêtre horaire avant (heure serveur). → Règle de `CLAUDE.md` « Tout « vérifier puis écrire » de sécurité … est atomique » : une clôture ou une régénération concurrente ne laisse passer aucune réponse.
- **D5 — Base de référence n° 3** : `tests/donnees/schema_v3.sql`, copie exacte de `git show 445b53b:app/schema.sql`, et test de migration 3 → 4 en plus du chemin 1 → 4. → La base réelle du formateur (Mac) est en n° 3 : c'est le chemin qui servira ; le chemin 1 → 4 seul passe par un état intermédiaire que personne n'a.
- **D6 — Copie de la base avant le premier lancement local d'un commit qui contient EV1.** La migration n° 4 s'applique au démarrage, et la v1 (445b53b) refuse ensuite la base (« plus récente que l'application »). Retour arrière : remettre la copie. La copie contient des données personnelles si la base en a : supprimée à la fin du sprint (durée bornée, règle RGPD des copies hors application). → À dire au formateur à la livraison d'EV1, sans attendre H15b.
- **D7 — Routeurs vides dès EV1.** → `app/routes/__init__.py` n'est modifié qu'une fois ; EV3 et EV4 n'y touchent pas.
- **D8 — Sémaphore d'export commun** à l'émargement et à l'évaluation (EV6 renomme `_SEMAPHORE` en `SEMAPHORE_EXPORT` dans `app/routes/exports.py`, rien d'autre). → M28 : un seul export à la fois pour tout le serveur ; deux sémaphores doubleraient la charge admise.
- **D9 — Jeton signé d'évaluation** : `evaluation|{jeton}|{expiration}`, émis au GET de la route 46, valable 2 h (`DUREE_CHAMP_EVALUATION`, test de valeur et test sans remplacement). Expiré : formulaire réaffiché (400) avec les réponses saisies et un champ neuf, message « La page a expiré : vos réponses sont conservées, renvoyez le formulaire. » → Le candidat n'est pas connu au GET (choix dans le même formulaire) ; le préfixe sépare les domaines (un champ d'émargement n'est jamais un champ d'évaluation) ; le refus dit quoi faire.
- **D10 — PDF d'évaluation dans un module séparé** (`app/services/pdf_evaluation.py`) qui passe par `pdf._paragraphe` et la police embarquée ; `app/services/pdf.py` inchangé. → Ne pas rouvrir un fichier relu (R5, M26 à M29) ; la garde PDF reste valable telle quelle et est étendue.
- **D11 — `TABLES_SURVEILLEES` couvre toutes les tables du schéma**, sauf une liste `TABLES_NON_SURVEILLEES` avec la raison de chacune (sessions, tentatives, formateur, appareils reconnus si le parcours les modifie légitimement) ; un test le vérifie, avec un témoin fautif. → Règle de `CLAUDE.md` « Une assertion « rien n'est écrit » … porte sur tout l'état concerné » : les trois tables nouvelles entreraient sinon sans surveillance.
- **D12 — README en fin de sprint (H15b)**, distinct de H15. → Le README décrit des routes et des messages qui n'existent qu'après EV6 (règle des tableaux de messages relevés dans le code).
- **D13 — Constantes de test** (`REMARQUE_TEST`, `PRECISION_TEST`, textes distinctifs) posées par EV1 dans `tests/conftest.py` et ajoutées à `INTERDITS_DANS_LES_JOURNAUX` ; seuls EV1 et EV3 modifient ce fichier. → Les tâches parallèles (EV5) les importent sans le toucher.

### 8.2 `CLAUDE.md` : modifications du §3.6 appliquées, écarts soumis

Appliquées telles quelles (forme seulement adaptée, aucune règle retirée) :
1. Contexte : la phrase « prévue pour une version ultérieure » remplacée par le renvoi à ce document.
2. Nouvelle section « Périmètre version 2 : évaluation » (points 1 à 7 du §1.1) et ligne « Hors périmètre v2 » (évaluation à froid, courriels, kiosque d'évaluation, saisie papier, questionnaire paramétrable : §1.5 et Q60, Q72, Q73) ; « évaluation des formations » retirée de « Hors périmètre v1 ».
3. Règles métier : les trois ajouts du §3.6.
4. Sécurité : les trois ajouts du §3.6, datés (Q70).
5. RGPD : ligne « Évaluation (version 2) … Aucun autre champ » et ligne « mention propre à l'évaluation ».
6. Conventions : « Pas de fonctionnalité hors périmètre v1 » devient « hors périmètre (v1 et v2) » (cohérence de forme avec le point 2).

Écarts de fond, **non appliqués**, soumis au formateur :
- **E1 — Règle de purge (RGPD)** : elle énumère ce qui part avec la formation (« demi-journées, QR, candidats, émargements et signatures ») ; ajout proposé : « … et son évaluation (participations et réponses) ». → Conforme à Q68, mais le §3.6 ne le proposait pas ; sans cet ajout, la règle reste exacte pour la v1 et muette pour la v2.
- **E2 — Règle « Contrôle serveur » (sécurité)** : ajout proposé : « De même, une réponse d'évaluation n'est acceptée que si l'évaluation est ouverte et non close, et une seule fois par candidat. » → Les règles métier le disent ; la règle de sécurité correspondante de l'émargement existe, celle de l'évaluation non.
- **E3 — Règle métier « contenu après clôture »** : ajout proposé : « … ni la liste de ceux qui ont répondu, à aucun moment. » → Réponse Q65 acceptée (« jamais la liste de qui a répondu »), absente du texte du §3.6.

### 8.3 Migration n° 4 au regard de la n° 3 réelle

- `MIGRATIONS[4]` = script du §2.2, sans `IF NOT EXISTS` (comme les n° 2 et 3 : une table préexistante fait échouer et annuler la migration) ; `schema.sql` reçoit les mêmes tables **avec** `IF NOT EXISTS`, en fin de fichier, et son en-tête passe à « version 4 » (« Base en version 1, 2 ou 3 : scripts `MIGRATIONS` »).
- La n° 3 n'a touché ni `formations` ni `candidats` : les cibles des clés étrangères (`formations(id)`, `candidats(formation_id, id)` par `UNIQUE (formation_id, id)`) existent dans les deux chemins. Rien ne référence `appareils_reconnus` ; le déclencheur `oubli_appareils_apres_reinitialisation` n'est pas concerné et doit rester actif après migration (test).
- `STRICT, WITHOUT ROWID` : admis depuis SQLite 3.37 (`SQLITE_MINIMALE` inchangée).
- `_structure` compare déjà colonnes, index, clés et déclencheurs : les deux chemins (1 → 4, 3 → 4) sont comparés à la base neuve. `_insertions_invalides` et `_insertions_valides` reçoivent les cas de l'évaluation (avec une formation, un candidat et une évaluation préparés dans chaque base).
- `initialiser_schema` n'a pas à changer (boucle `range(version + 1, VERSION_SCHEMA + 1)`).

### 8.4 Interface du modèle `app/modeles/evaluations.py` (contrat d'EV1, employé par EV2 à EV6)

```python
@dataclass(frozen=True)
class Evaluation:
    formation_id: int
    jeton: str = field(repr=False)
    version_questionnaire: int
    close_le: int | None

@dataclass(frozen=True)
class ReponseEvaluation:          # valeurs validées (EV2), un champ par colonne, mêmes noms
    suite: str | None             # 'oui', 'non' ou None
    suite_precision: str = field(repr=False)
    satisfaction: int | None
    note_a: int | None ... note_j: int | None   # note_h à note_j : 0 = Sans objet
    remarques: str = field(repr=False)

@dataclass(frozen=True)
class ReponseEnregistree(ReponseEvaluation):
    id: bytes = field(repr=False)  # 16 octets aléatoires

class Resultat(Enum): ENREGISTREE, DEJA_REPONDU, FERMEE, JETON_INCONNU, CANDIDAT_INCONNU

def preparer(base, formation_id) -> Evaluation                      # sans effet si elle existe
def lire_par_formation(base, formation_id) -> Evaluation | None
def lire_par_jeton(base, jeton) -> Evaluation | None
def regenerer_jeton(base, formation_id) -> Evaluation | None        # None si absente ou close
def clore(base, formation_id, instant: int) -> Evaluation | None    # sans effet si déjà close
def enregistrer_reponse(base, jeton, candidat_id, reponse) -> Resultat   # D4, une transaction
def nombre_reponses(base, formation_id) -> int
def lister_reponses(base, formation_id) -> list[ReponseEnregistree]     # ORDER BY id
def supprimer_reponse(base, formation_id, reponse_id: bytes) -> bool
```
Jeton : `secrets.token_urlsafe(32)` (43 caractères) ; identifiant de réponse : `secrets.token_bytes(16)`. Écritures en `db.transaction()`. Aucune autre fonction n'écrit dans les trois tables (garde).

### 8.5 Mutations attendues (rejouées à la relecture sur copie hors dépôt ; chacune doit faire échouer au moins un test nommé)

- **EV1** : m1 participation insérée après la réponse, ou dans une transaction séparée ; m2 clé primaire de la participation retirée ; m3 colonne `candidat_id` ajoutée à `reponses_evaluation` (les deux chemins) ; m4 `WITHOUT ROWID` retiré ; m5 `CHECK` de `note_h` différent entre `schema.sql` et `MIGRATIONS[4]` ; m6 `close_le` non relu dans la transaction ; m7 `repr` non masqué (un texte) ; m8 chaque branche de la garde AST retirée seule ; m9 une table nouvelle retirée de `TABLES_SURVEILLEES` ; m10 appartenance du candidat non vérifiée (clé composite remplacée par `REFERENCES candidats(id)`).
- **H15** : h1 un mot du texte §3.5 changé ; h2 lien ajouté dans la mention ; h3 ligne d'identité retirée.
- **EV2** : e1 fin de fenêtre `<` devenu `<=` ; e2 début de fenêtre décalé d'une seconde ; e3 U+202E accepté ; e4 longueur comptée avant normalisation ; e5 « Sans objet » compté dans la moyenne ; e6 niveau 3 compté dans le taux ; e7 textes dans l'ordre reçu ; e8 `close_le` ignoré par `evaluation_ouverte`.
- **EV7** : p1 cascade `evaluations → reponses_evaluation` retirée (dans la copie) ; p2 point de contrôle de la purge retiré.
- **EV3** : r1 `/ev/` non masqué au journal ; r2 `no-store` absent de `/ev/` ; r3 préfixe `evaluation|` remplacé par `emargement|` ; r4 fenêtre vérifiée au GET seulement ; r5 liste des noms sur la page fermée ; r6 jeton QR d'émargement accepté sur `/ev/` ; r7 champ inconnu accepté ; r8 expiration du champ signé non vérifiée ; r9 candidat transmis dans le chemin (rejoué par la garde de `ROUTES_ATTENDUES`).
- **EV5** : x1 préfixe `-` non neutralisé ; x2 `escape` retiré de `_paragraphe` (garde) ; x3 date de création réelle dans les métadonnées ; x4 colonne d'identifiant ajoutée au CSV ; x5 `MAX_REPONSES_EXPORT` changé.
- **EV4** : f1 contenu affiché avant `close_le` ; f2 régénération acceptée après clôture ; f3 `verifier_csrf` retiré d'un POST ; f4 suppression sans filtre de formation ; f5 seuil du bandeau à 3 inclus ; f6 contenu affiché à fin de fenêtre sans clôture (D3) ; f7 `formateur_requis` remplacé par `session_quelconque`.
- **EV6** : g1 borne contrôlée après la lecture ; g2 export avant clôture accepté ; g3 `Content-Disposition: inline` ; g4 sémaphore propre à l'évaluation.

### 8.6 Consignes prêtes à lancer (EV1 et H15, en parallèle)

**Consigne EV1 (sonnet-developpeur)**

> Tâche EV1 du sprint Évaluation (projet `/home/user/formation`, branche `claude/eloquent-hypatia-dcynbl`). Lis `CLAUDE.md`, `docs/organisation.md`, puis `docs/evaluation.md` §2 (schéma), §6.2, §8.1, §8.3, §8.4 et §8.5 (m1 à m10), et le §7 de `docs/conception.md` (M37, M39, M43). H15 (haiku-assistant) travaille en même temps sur d'autres fichiers ; ne touche pas aux siens.
>
> **Fichiers (et seulement eux)** : `app/schema.sql`, `app/db.py`, `app/modeles/evaluations.py` (nouveau), `app/routes/evaluation_publique.py` et `app/routes/evaluation_formateur.py` (nouveaux, `routeur = APIRouter()` sans route), `app/routes/__init__.py` (deux `include_router`), `tests/test_db.py`, `tests/donnees/schema_v3.sql` (nouveau : copie exacte de `git show 445b53b:app/schema.sql`), `tests/modeles/test_evaluations.py` (nouveau), `tests/securite/test_evaluation_garde.py` (nouveau), `tests/conftest.py` (constantes de test et `INTERDITS_DANS_LES_JOURNAUX`), `tests/test_main.py` (`TABLES_SURVEILLEES` et sa garde seulement ; `ROUTES_ATTENDUES` reste à 45). Tout autre fichier : arrêt et signalement dans `docs/blocages.md` avant.
>
> **À faire** :
> 1. Schéma n° 4 : `VERSION_SCHEMA = 4` ; `MIGRATIONS[4]` = script du §2.2 (sans `IF NOT EXISTS`) ; mêmes tables en fin de `schema.sql` avec `IF NOT EXISTS`, en-tête « version 4 ».
> 2. `tests/test_db.py` : test de valeur `VERSION_SCHEMA == 4` et migrations 2 à 4 ; base neuve = base v1 migrée = base v3 migrée (`_structure`) ; migration v3 → 4 qui conserve une formation, un candidat, un émargement, un appareil reconnu, le déclencheur toujours actif ; `_insertions_invalides` et `_insertions_valides` complétés (id de 15 et 17 octets, id `TEXT`, `note_a` 0 et 6, `note_h` 0 admis et 6 refusé, `suite` hors liste, précision sans `suite`, ligne sans aucune réponse, 501 et 2 001 caractères, `version_questionnaire` 2, jeton de 42 caractères, participation à un candidat d'une autre formation), rejoués sur les trois bases ; colonnes exactes des deux tables, aucune clé étrangère de `reponses_evaluation` vers `candidats`, `SELECT rowid` refusé sur les deux tables ; cascade formation → évaluation → participations et réponses ; suppression d'un candidat → participation partie, réponse restée.
> 3. `app/modeles/evaluations.py` selon l'interface du §8.4 (D4 : une seule `db.transaction()`, relecture par jeton, `close_le IS NULL`, candidat de la formation, participation puis réponse ; `IntegrityError` de la participation → `DEJA_REPONDU`, rien d'écrit). SQL paramétré seulement. `repr` sans jeton ni texte libre ni identifiant de réponse.
> 4. `tests/modeles/test_evaluations.py` : M37 (second envoi, 20 fils sur base fichier → 1 réponse et 1 participation, atomicité quand la réponse viole un `CHECK`, insertion SQL directe d'une seconde participation → `IntegrityError`, témoin deux candidats → 2) ; M43 (clôture entre le contrôle de la route et l'insertion, par espion ou fil → `FERMEE`, rien d'écrit ; régénération → ancien jeton `JETON_INCONNU`) ; M39 (30 réponses : `lister_reponses` dans l'ordre des clés, différent de l'ordre d'insertion sur ce jeu) ; `repr` ; `preparer` et `clore` sans effet la seconde fois ; `supprimer_reponse` filtrée par formation. Assertions « rien n'est écrit » sur les tables entières.
> 5. `tests/securite/test_evaluation_garde.py` (garde AST sur `app/`, sur le modèle de `tests/securite/test_ecriture_emargements.py`) : seule `app/modeles/evaluations.py` contient `INSERT`, `UPDATE`, `DELETE` visant les trois tables ; l'insertion dans `reponses_evaluation` ne nomme ni `candidat` ni une colonne de date (`_le`, `date`, `instant`) ; aucune chaîne SQL ne nomme à la fois `participations_evaluation` et `reponses_evaluation`. Un témoin fautif par branche, qui ne passe que par elle, et un témoin sain ; parcours non vide.
> 6. `tests/test_main.py` : les trois tables dans `TABLES_SURVEILLEES` ; test que toute table de `sqlite_master` est dans `TABLES_SURVEILLEES` ou dans `TABLES_NON_SURVEILLEES` (raison écrite pour chacune), avec un témoin fautif (fonction pure sur une liste de tables).
> 7. `tests/conftest.py` : `REMARQUE_TEST`, `PRECISION_TEST` (textes distinctifs, accents compris), ajoutés à `INTERDITS_DANS_LES_JOURNAUX`.
>
> **Contrôles avant de rendre** : `.venv/bin/python -m pytest -rs` sur toute la suite (citer exécutés, réussis, sautés ; un sauté n'est pas vert) ; pour chaque test de sécurité, la mutation correspondante de m1 à m10 jouée sur une copie hors dépôt (`cp -a` dans le scratchpad, `python -m pytest -rfEs`, `app.__file__` vérifié dans la copie avant la première modification, témoin non muté d'abord) : citer les mutations tuées et les survivantes. Aucune route nouvelle (liste des routes protégées inchangée, 45). Commit par chemins explicites : `git add <liste>` puis `git commit -m "EV1 : schéma n° 4, modèle de l'évaluation, routeurs vides" -- <liste>`. Rapport : fichiers, nombres, mutations, et rappel **D6 pour le formateur** (copier la base du Mac avant de lancer ce commit ; la v1 refusera ensuite la base n° 4).

**Consigne H15 (haiku-assistant)**

> Tâche H15 du sprint Évaluation (projet `/home/user/formation`, branche `claude/eloquent-hypatia-dcynbl`). Lis `CLAUDE.md`, `docs/organisation.md`, puis `docs/evaluation.md` §1.2, §1.4, §3.5, §8.1 et §8.5 (h1 à h3). EV1 (sonnet-developpeur) travaille en même temps sur d'autres fichiers ; ne touche pas aux siens. Ce sont des fichiers RGPD : Opus relit le diff.
>
> **Fichiers (et seulement eux)** : `app/templates/_mention_evaluation.html` (nouveau), `app/static/css/style.css`, `tests/test_gabarits_mention.py`.
>
> **À faire** :
> 1. `_mention_evaluation.html` : un paragraphe `<p class="information">` portant **exactement** le texte du §3.5 (entre guillemets, sans les chevrons de citation), puis les deux lignes d'identité **identiques** à celles de `app/templates/_mention_information.html` (`responsable`, `contact`). Ni lien, ni script, ni image, ni formulaire. Si un mot du texte te semble à corriger, ne le change pas : propose-le dans ton rapport.
> 2. `tests/test_gabarits_mention.py` : ajouter, sans modifier les tests existants de la mention d'émargement, les tests du nouveau partiel : texte exact (constante `TEXTE_EVALUATION_ATTENDU` recopiée du §3.5), une seule occurrence, balises Jinja attendues dans l'ordre, liste `INTERDITS`, rendu avec `responsable` contenant `<script>` échappé, identité absente ou vide → paragraphe seul ; et une garde qui repère chacun des témoins fautifs h1 à h3 (un mot changé, un lien ajouté, une ligne d'identité retirée). Le partiel n'est inclus dans aucune page pour l'instant (EV3 l'inclura) : rendre le partiel seul.
> 3. `style.css` : classes pour EV3 et EV4, sobres, dans le style existant : `.questionnaire` (formulaire en colonne), `.question` (bloc d'une question, libellé au-dessus), `.echelle` (boutons radio 1 à 5 et « Sans objet » sur une ligne, qui passent à la ligne sous 360 px, cibles tactiles d'au moins 44 px), `.bandeau-avertissement` (bandeau « Peu de réponses »), `.synthese` (tableau de répartition), `.fiche-reponse` (fiche d'une réponse). Aucune couleur seule pour porter un sens ; lisible à 320 px de large sans défilement horizontal.
>
> **Contrôles avant de rendre** : `.venv/bin/python -m pytest -rs tests/test_gabarits_mention.py tests/securite/test_gabarits_formulaires.py tests/securite/test_gabarits_scripts.py tests/securite/test_gabarits_referrer.py` puis la suite complète `-rs` (citer exécutés, réussis, sautés). Commit par chemins explicites : `git add app/templates/_mention_evaluation.html app/static/css/style.css tests/test_gabarits_mention.py` puis `git commit -m "H15 : mention de l'évaluation, styles du questionnaire" -- app/templates/_mention_evaluation.html app/static/css/style.css tests/test_gabarits_mention.py`. Rapport : fichiers, nombres, propositions de texte éventuelles.

### 8.7 Questions au formateur

- **Q74 — Résultats et fin de la fenêtre (D3).** Quand la fenêtre se termine sans que vous ayez clos l'évaluation, je propose que la page affiche « Fenêtre terminée » avec un bouton « Clore et voir les résultats », au lieu de montrer les résultats d'office. Sinon, en reportant la date de fin de la formation ou en ajoutant une demi-journée, l'évaluation pourrait se rouvrir après que vous avez lu les réponses. **Recommandation : oui.** Alternative : résultats affichés d'office à la fin de la fenêtre, et dates de la formation bloquées dès qu'une réponse existe (plus de code sur les formations). À trancher avant EV4.
- **Q75 — Reprise de M11 : sur quel code ?** Les commits du sprint s'ajoutent sur la même branche que la v1. **Recommandation :** reprendre M11 sur le dernier commit v1 vérifié (445b53b, plus M7c et M9e), étiqueté avant le premier commit d'EV1, et ne mettre la v2 en ligne qu'après R8. Alternative : attendre la fin du sprint et faire M11 directement avec la v2 (une seule mise en ligne, mais plus tard). À trancher à la reprise de M11.
- **E1 à E3 (§8.2)** : accord sur les trois ajouts aux règles de `CLAUDE.md` (purge, contrôle serveur, liste des répondants) ?

### 8.8 Réponses du formateur à EV0 (2026-12-25)

Réponse du formateur : « Oui ». E1, E2 et E3 (§8.2) appliqués à `CLAUDE.md` par la session principale, datés du 2026-12-25. Bouton « Clore et voir les résultats » en fin de fenêtre sans clôture (D3) : accepté. Reprise de M11 sur la v1 : étiquette Git `v1` posée sur 445b53b dans le dépôt local de la session ; l'envoi de l'étiquette sur GitHub est refusé (HTTP 403 : seule la branche de travail est accessible en écriture). La référence de la v1 est donc le commit 445b53b, cité ici ; le formateur peut poser l'étiquette lui-même (`git tag -a v1 445b53b` puis `git push origin v1`). Lancement d'EV1 et H15 en parallèle (consignes du §8.6). Rappel D6 au formateur à la livraison d'EV1 (copie de la base du Mac avant le premier lancement, supprimée à la fin du sprint).

---

## 9. Relecture R8a (opus-architecte, 2026-12-25 ; EV1 = f3a7c70, H15 = 86b3ad1, HEAD 9a9b335, arbre propre)

### 9.1 Méthode

- Copie `cp -a` du dépôt dans le scratchpad (`r8a/copie`), vérifiée **par la commande qui joue les tests** : un fichier témoin `verif_copie_test.py` (hors `tests/`, dans la copie seulement) est passé en tête de chaque `python -m pytest -rfEs` et affirme que `app.__file__` est dans la copie ; le script s'arrête s'il échoue ou n'a pas écrit son marqueur. Remise à zéro par `git checkout -- .` **dans la copie** avant chaque mutation ; chaque chaîne remplacée est comptée (le script s'arrête si elle n'apparaît pas exactement le nombre de fois prévu). → Règles « Les mutations de contrôle se rejouent uniquement sur une copie hors dépôt » et « Tout commit se fait par chemins explicites » (partie copie de mutation).
- Témoin non muté joué d'abord à chaque lot : 110 passés (lots EV1), 193 passés (lot H15), et, avec `test_limitation.py`, 1 échec attendu (le blocage, §9.5). Dernier commit vérifié : **9a9b335**.
- Suite complète sur l'arbre (`.venv/bin/python -m pytest -rs`) : **3089 passés, 13 sautés, 1 échec** (`tests/securite/test_limitation.py:760`, `assert 4 == 3`), identique au rapport d'EV1. Sautés : 12 tests navigateur WebKit et Firefox (« NON VÉRIFIÉ : … indisponible », les tests Chromium ont tourné), 1 `tests/test_docker.py:764` (ni Caddy ni son image) ; aucun n'est compté comme vert.

### 9.2 EV1 au regard de la fiche (§8.3 à §8.6)

| Point | Constat | Verdict |
|---|---|---|
| Schéma n° 4 (§2.2, §8.3) | `MIGRATIONS[4]` sans `IF NOT EXISTS`, mêmes tables en fin de `schema.sql` avec `IF NOT EXISTS`, en-tête « version 4 », textes identiques au §2.2 (commentaires mis à part) ; `VERSION_SCHEMA = 4` et son test de valeur | conforme |
| Trois chemins | base neuve, 1 → 4, 3 → 4 par `tests/donnees/schema_v3.sql` ; `_structure` **et** texte SQL complet des tables d'évaluation (les `CHECK`, que les `PRAGMA` ne montrent pas) comparés ; insertions invalides et valides rejouées sur les trois bases, témoins d'abord ; migration 3 → 4 qui conserve formation, candidat, émargement, appareil reconnu, déclencheur actif ; échec de la migration n° 4 → tout annulé, version restée 3 | conforme ; `schema_v3.sql` identique à `git show 445b53b:app/schema.sql` (`diff` rejoué par R8a ; contenu contrôlé par `test_le_fichier_de_reference_v3_est_bien_la_version_3`) |
| Modèle (§8.4, D4) | une seule `db.transaction()` (`BEGIN IMMEDIATE`) : relecture par jeton, `close_le IS NULL`, appartenance du candidat, participation puis réponse ; `IntegrityError` de la participation → `DEJA_REPONDU`, instruction annulée par SQLite, transaction vide validée (rien d'écrit, tables entières comparées) ; `CHECK` violé par la réponse → exception, tout annulé ; SQL paramétré seulement | conforme. M37 dit « conflit → `ROLLBACK` » : l'effet (rien d'écrit) est le même, la forme n'a pas à changer |
| Non-rattachement (M39) | aucune colonne de candidat ni de date, aucune clé vers `candidats`, `WITHOUT ROWID` sur les deux tables, clé de 16 octets aléatoires, `lister_reponses` en `ORDER BY id` (espion), garde AST | conforme |
| `repr` | jeton, `suite_precision`, `remarques`, `id` masqués (`field(repr=False)`) | conforme (règle « Tout objet portant un secret, une empreinte ou une donnée personnelle masque ces champs ») |
| `TABLES_SURVEILLEES` (D11) | trois tables ajoutées ; `TABLES_NON_SURVEILLEES` avec une raison par table ; test « toute table déclarée, aucune déclaration périmée » et témoin fautif en fonction pure | conforme |
| Routeurs vides (D7) | deux `APIRouter()` sans route, inclus une fois ; `ROUTES_ATTENDUES` reste à 45 | conforme |
| Constantes de test (D13) | `REMARQUE_TEST`, `PRECISION_TEST` (accents compris) dans `INTERDITS_DANS_LES_JOURNAUX` | conforme |

Écarts signalés par l'agent :
- **Tailles de jeton en dur (`token_urlsafe(32)`, `token_bytes(16)`)** : **acceptées**. → La garde `tests/securite/test_aleatoire.py` n'admet qu'un littéral (un nom de constante serait refusé comme taille inconnue) ; c'est la forme de `app/services/qr.py` et `app/securite/sessions.py`, et le `CHECK (length(jeton) = 43)` et `length(id) = 16` de la base tuent toute autre taille.
- **Docstring du modèle sans les noms des deux tables** : **acceptée, limite écrite ici**. → La garde « aucune requête ne nomme les deux tables » lit toute chaîne du source, docstrings comprises ; une phrase qui les nomme ensemble serait refusée. Cette fausse alarme est sans risque (la documentation vit dans `docs/`) ; la garde n'a pas à apprendre à distinguer une docstring d'une requête.

### 9.3 Mutations (copie `r8a/copie`, `python -m pytest -rfEs`, cibles : `tests/test_db.py`, `tests/modeles/test_evaluations.py`, `tests/securite/test_evaluation_garde.py`, les deux tests de `TABLES_SURVEILLEES` de `tests/test_main.py`)

| Mutation | Résultat | Tuée par (exemples) |
|---|---|---|
| m1a participation insérée après la réponse | tuée (2) | `test_second_envoi_refuse_table_entiere_inchangee_et_temoin_second_candidat`, `test_vingt_envois_simultanes_du_meme_candidat` |
| m1b participation validée dans une transaction séparée | tuée (3) | `test_reponse_refusee_par_la_base_aucune_participation[*]` |
| m2 clé primaire de la participation retirée (deux chemins) | tuée (8) | `test_aucun_rowid[*-participations]`, `test_vingt_envois…`, `test_les_deux_chemins…` |
| m3 `candidat_id` ajoutée aux réponses (deux chemins) | tuée (3) | `test_colonnes_des_reponses_et_des_participations_sans_candidat_ni_date[*]` |
| m4 `WITHOUT ROWID` retiré des réponses ; m4b des participations | tuées (3 et 3) | `test_aucun_rowid[*]` |
| m5 `CHECK` de `note_h` changé dans `schema.sql` seul ; m5b dans `MIGRATIONS[4]` seul | tuées (13 et 1) | `test_les_deux_chemins_aboutissent_au_meme_schema_et_aux_memes_contraintes` |
| m6 `close_le` lu avant la transaction ; m6b non contrôlé | tuées (2 et 2) | `test_cloture_entre_le_controle_de_la_route_et_l_insertion`, `test_regeneration_entre_le_controle_et_l_insertion`, `test_jeton_inconnu_et_evaluation_close` |
| m7a à m7d `repr` non masqué (remarques, jeton, id, précision) | tuées (1 chacune) | `test_repr_sans_jeton_ni_texte_libre_ni_identifiant` |
| m9 une table retirée de `TABLES_SURVEILLEES` | tuée | `test_toute_table_est_surveillee_ou_exemptee_avec_une_raison` |
| m10 clé composite remplacée par `REFERENCES candidats(id)` ; m10b appartenance non vérifiée par le modèle | tuées (1 et 2) | `test_les_deux_chemins…` (participation `(101, 202)`) ; `test_candidat_etranger_a_la_formation[*]` |
| o1 `ORDER BY id` retiré | tuée | `test_les_reponses_sortent_dans_l_ordre_des_cles_pas_d_insertion` (espion) |
| o2 suppression sans filtre de formation ; o3 régénération après clôture ; o4 clôture qui remplace la date ; o5 `preparer` qui remplace le jeton | tuées | `test_nombre_liste_et_suppression_filtres_par_formation`, `test_regenerer_refuse_une_evaluation_absente_ou_close`, `test_clore_garde_la_premiere_date`, `test_preparer_cree_un_jeton…` |
| o6 cascade évaluation → réponses retirée ; o7 cascade candidat → participation retirée | tuées (3 et 3) | `test_cascade_formation_vers_evaluation_participations_et_reponses[*]`, `test_suppression_d_un_candidat_retire_la_participation_pas_la_reponse[*]` |
| o8 index absent de la seule migration ; o9 `CHECK` « au moins une réponse » retiré ; o10 `note_j` oubliée du `coalesce` ; o12 `MIGRATIONS[4]` vide (tables en n° 5) | tuées | `test_les_deux_chemins…`, `test_valeur_de_la_version_du_schema_et_migrations_continues` |
| **o11** `except sqlite3.IntegrityError` élargi à `sqlite3.Error` | **survivante, acceptée** | → Sous `BEGIN IMMEDIATE`, le verrou est déjà pris : l'`INSERT` de la participation ne peut plus échouer pour verrou ; seules restent des erreurs d'entrée-sortie (disque plein), qui afficheraient « déjà répondu » au lieu d'une erreur 500, sans rien écrire. Aucun effet de sécurité ; non gardée |
| a1 un autre module de `app/` écrit dans `reponses_evaluation` ; a3 le même par f-chaîne d'une constante | tuées | `test_seul_le_modele_ecrit_dans_les_trois_tables` |
| a2 requête du modèle qui joint participations et réponses | tuée | `test_aucune_requete_ne_nomme_participations_et_reponses` |
| a4 insertion de réponse dont le texte nomme une date (`recu_le`) | tuée | `test_l_insertion_d_une_reponse_ne_designe_ni_candidat_ni_date` |
| m8 garde AST, une branche à la fois (g1 à g18 : `REPLACE`, `UPDATE OR`, `INSERT OR`, préfixe `main.`, crochet, branches `Name`, `BinOp`, `JoinedStr`, `format`, arguments nommés, `candidat`, `_le`, `date`, `instant`, `REPLACE` de l'insertion, `IGNORECASE`, découpage sur `;`, protection circulaire) | **18 tuées sur 18**, chacune par le test de témoins de sa branche | `test_chaque_verbe…`, `test_chaque_construction_fixe…`, `test_l_insertion_rattachable…`, `test_la_requete_croisee…` |
| g20 repère `?` d'une f-chaîne remplacé par une chaîne vide (survivante signalée par l'agent) | **survivante, équivalente en pratique** | → Les deux formes ne diffèrent que pour un nom de table collé à une valeur inconnue (`f"DELETE FROM evaluations{x}_y"`), c'est-à-dire du SQL construit, que la garde M6 (`tests/securite/test_sql_parametre.py`) refuse déjà |
| g19 assertion du parcours restreinte au modèle | survivante, **non pertinente** | → Mutation de l'assertion elle-même ; le parcours est gardé par `len(fichiers) >= 20` et par a1, a3 (un vrai module fautif est vu) |

### 9.4 Menaces (`docs/conception.md` §7, colonne « Test(s) associé(s) »)

Parties d'EV1 retrouvées dans la suite : **M37** (`tests/modeles/test_evaluations.py` : second envoi, 20 fils, atomicité `CHECK`, insertion directe, témoin deux candidats) ; **M39** (`tests/test_db.py` : colonnes, aucune clé vers `candidats`, `SELECT rowid` refusé ; `tests/modeles/test_evaluations.py` : ordre des clés ; `tests/securite/test_evaluation_garde.py`) ; **M43** (`tests/modeles/test_evaluations.py` : clôture entre le contrôle et l'insertion). Les autres tests de M37 à M47 appartiennent à EV2 à EV6 et T13 (fichiers pas encore créés : attendus, non manquants). Menace M6 : aucune requête nouvelle construite (le modèle n'a que des littéraux), garde M6 verte. **Aucune menace ne change : §7 non modifié.**

### 9.5 Blocage d'EV1 (`tests/securite/test_limitation.py:759-763`) : tâche EV1b

Décision : **la proposition de l'agent est retenue**, étendue à la ligne de même nature de `tests/test_db.py`. → Le test vise « la migration n° 3 d'une base existante (v2) » : c'est le `_forme` (table, clés, déclencheur) comparé à la base neuve et l'appareil reconnu qui le gardent, pas le numéro de la version courante, déjà fixé par `test_valeur_de_la_version_du_schema_et_migrations_continues`. Vérifié sur copie : correction seule → vert (b0) ; correction + déclencheur retiré de `MIGRATIONS[3]` → `test_migration_3_d_une_base_existante` échoue encore (b1), comme sans la correction (b2).

**Tâche EV1b — sonnet-developpeur** (fichiers de tests de sécurité : pas Haiku) ; **fichiers** : `tests/securite/test_limitation.py`, `tests/test_db.py`, et seulement eux.
1. `tests/securite/test_limitation.py`, `test_migration_3_d_une_base_existante` : supprimer `assert db.VERSION_SCHEMA == 3` (ligne 760) ; ligne 763 : `== db.VERSION_SCHEMA`. Rien d'autre (la ligne 779, `== 2` après une migration annulée, reste : elle ne dépend pas de la version courante).
2. `tests/test_db.py`, `test_migration_v3_vers_4_conserve_les_donnees_et_le_declencheur` : `assert … user_version … == 4` → `== db.VERSION_SCHEMA` (même raison : la migration n° 5 le casserait) ; `test_echec_de_la_migration_4_annule_tout` garde son `== 3` (la base reste en n° 3).
3. Critère : suite complète `-rs` **sans échec** (citer exécutés, sautés) ; dans `tests/`, `grep -rnE "VERSION_SCHEMA == [0-9]|user_version\"\)\.fetchone\(\)\[0\] == [0-9]"` ne renvoie que le test de valeur et des versions de bases restées en arrière (lister chaque ligne et sa raison dans le rapport) ; mutation sur copie (`-rfEs`, témoin d'abord) : déclencheur retiré de `MIGRATIONS[3]` → `test_migration_3_d_une_base_existante` échoue.
4. Commit : `git add tests/securite/test_limitation.py tests/test_db.py` puis `git commit -m "EV1b : version courante du schéma suivie par les tests de migration" -- tests/securite/test_limitation.py tests/test_db.py`.

### 9.6 H15 (86b3ad1)

- Texte du premier paragraphe **identique au §3.5** (comparé par programme) ; deux lignes d'identité **identiques** à celles de `_mention_information.html` (mêmes variables, mêmes libellés, autoescape) ; ni lien, ni script, ni image, ni formulaire. Conforme aux règles RGPD « Une mention d'information propre à l'évaluation est affichée en tête du questionnaire » et « Le nom du formateur, l'organisme et le contact … sont aussi affichés aux candidats sous la mention ». Le partiel n'est inclus nulle part (EV3 l'inclura).
- Tests : texte exact, une occurrence, balises Jinja dans l'ordre, interdits, rendu échappé, identité absente ; garde à témoins h1 à h3. Mutations rejouées sur le gabarit (copie, `-rfEs`, témoin : 193 passés) : h1 (« 5 ans » → « 3 ans »), h1b (virgule retirée), h2 (lien), h2b (script), h3 et h3b (chaque ligne d'identité), h4 (`|safe`), h5 (libellé d'identité changé) : **toutes tuées**.
- CSS : classes sobres, cibles de 44 px, `flex-wrap`, `overflow-wrap: anywhere`, sens porté par le texte du bandeau. **Rendu à 320 px renvoyé à T13** → ces classes ne sont employées par aucune page avant EV3 et EV4 ; une page fabriquée pour l'essai ne prouverait rien sur les vraies. Précision du critère de T13 : sur le questionnaire, la synthèse et une fiche, à 320 px, `document.documentElement.scrollWidth <= 320` et chaque libellé de `.echelle` d'au moins 44 × 44 px. **H15 acceptée.**

### 9.7 Feu vert

- **EV1 acceptée** (sous réserve d'EV1b, qui ne touche que des tests). **H15 acceptée.**
- Ordonnancement (§6.3, étape 4 révisée) : **EV1b d'abord, puis EV2 ∥ EV7**. → EV1b est courte ; partir d'une suite verte évite qu'un échec nouveau d'EV2 ou d'EV7 se cache derrière l'échec connu. EV1b ne partage aucun fichier avec EV2 ni EV7 ; EV2 et EV7 restent disjoints entre eux (`app/services/evaluation.py`, `app/services/fenetre.py`, `tests/services/test_evaluation.py`, `tests/services/test_fenetre.py` contre `tests/services/test_purge.py`).
- Rappel **D6** au formateur (inchangé) : copie de la base du Mac avant le premier lancement d'un commit qui contient EV1, supprimée à la fin du sprint.

**Consigne EV2 (sonnet-developpeur), à lancer après EV1b**

> Tâche EV2 du sprint Évaluation (projet `/home/user/formation`, branche `claude/eloquent-hypatia-dcynbl`). Lis `CLAUDE.md`, `docs/organisation.md`, puis `docs/evaluation.md` §1.2 à §1.4, §6.2 (ligne EV2), §8.4, §8.5 (e1 à e8) et §9, et le §7 de `docs/conception.md` (M40, M43). EV7 travaille en même temps sur `tests/services/test_purge.py` ; ne touche pas à ce fichier.
>
> **Fichiers (et seulement eux)** : `app/services/evaluation.py` (nouveau), `app/services/fenetre.py`, `tests/services/test_evaluation.py` (nouveau), `tests/services/test_fenetre.py`. Tout autre fichier : arrêt et signalement dans `docs/blocages.md` avant.
>
> **À faire** :
> 1. `QUESTIONNAIRE_V1` : seule source des codes, libellés et ordres du §1.4 (blocs, questions, échelles, « Sans objet » pour H à J seulement), employée ensuite par la page, la synthèse, le PDF et le CSV.
> 2. `valider(champs: list[tuple[str, str]]) -> Validation` (paires de `form.multi_items()` ; la route retirera ses propres champs, candidat et jeton de formulaire, avant l'appel). `Validation` (dataclass figée) : `reponse: ReponseEvaluation | None`, `erreurs: dict[str, str]` (message par champ, qui dit quoi corriger), `valeurs: dict[str, str]` (saisie conservée, `field(repr=False)`). Champ inconnu ou répété → erreur générale, `reponse` à `None`. Valeurs : absent ou vide = sans réponse ; `suite` ∈ {`oui`, `non`} ; `satisfaction`, `note_a` à `note_g` ∈ « 1 » à « 5 » ; `note_h` à `note_j` ∈ « 0 » (Sans objet) à « 5 » ; toute autre valeur → erreur du champ. Textes : NFC, puis `\r\n` → `\n`, puis longueur (500, 2 000), puis refus des caractères C0 et C1 sauf `\n` et des caractères de direction U+202A à U+202E et U+2066 à U+2069 ; précision sans `suite` → erreur (« Choisissez Oui ou Non avant de préciser ») ; aucune réponse → erreur générale. Aucune exception sur une entrée arbitraire (jeu de chaînes hostiles : octets nuls, substituts isolés, 1 Mio, U+202E, `\r` seul).
> 3. `synthese(reponses: list[ReponseEnregistree]) -> Synthese` : répartition par valeur de chaque question, nombre de réponses exprimées, taux de satisfaction = réponses 4 et 5 sur les réponses exprimées (« Sans objet » et sans réponse exclus), moyenne en indication (mêmes exclusions), textes de `suite_precision` et `remarques` triés par `(casefold(), texte)`, indépendants de l'ordre reçu.
> 4. `app/services/fenetre.py` : `evaluation_ouverte(evaluation, formation, derniere_demi_journee, maintenant) -> bool` : `False` si `evaluation` est `None` ou close, ou s'il n'y a aucune demi-journée ; sinon `debut <= maintenant < fin` avec `debut` = `_debut_utc` de la dernière demi-journée et `fin` = lendemain de `formation.date_fin` à 00:00 (Paris), comme `plage_assistee` ; `maintenant` sans fuseau → `ValueError`. Ajoute `derniere_demi_journee(demi_journees)` (début le plus tardif, `_debut_utc`) si la route en a besoin. Ne modifie aucune fonction existante.
> 5. Tests : bornes de M43 (1 s avant le début → fermé ; début → ouvert ; `date_fin` 23:59:59 Paris → ouvert ; lendemain 00:00 → fermé ; close → fermé ; aucune demi-journée → fermé ; changement d'heure de mars et d'octobre) ; M40 (chaque caractère refusé seul, 500/501 et 2 000/2 001, 2 000 caractères avec des `\r\n` acceptés, valeurs conservées et non normalisées dans `valeurs`) ; synthèse (taux sans « Sans objet » ni niveau 3, moyenne, tri, ordre d'entrée inversé → même synthèse).
>
> **Contrôles avant de rendre** : suite complète `.venv/bin/python -m pytest -rs` (citer exécutés, réussis, sautés) ; mutations e1 à e8 sur copie hors dépôt (`cp -a` dans le scratchpad, vérification de `app.__file__` par la commande même qui joue les tests, témoin non muté d'abord, `python -m pytest -rfEs`) : citer tuées et survivantes. Commit : `git add <tes 4 fichiers>` puis `git commit -m "EV2 : questionnaire, validation, fenêtre et synthèse de l'évaluation" -- <tes 4 fichiers>`.

**Consigne EV7 (sonnet-developpeur), à lancer après EV1b, en parallèle d'EV2**

> Tâche EV7 du sprint Évaluation (projet `/home/user/formation`, branche `claude/eloquent-hypatia-dcynbl`). Lis `CLAUDE.md`, `docs/organisation.md`, puis `docs/evaluation.md` §2.3, §6.2 (ligne EV7), §8.5 (p1, p2) et §9, le §7 de `docs/conception.md` (M19, M33 à M35, M41) et `tests/services/test_purge.py` en entier. EV2 travaille en même temps sur `app/services/` et deux autres fichiers de `tests/services/` ; ne touche pas aux siens.
>
> **Fichier (et seulement lui)** : `tests/services/test_purge.py`. Si `app/services/purge.py`, la garde de purge (`tests/securite/test_purge_garde.py`) ou une fixture partagée doit changer : arrêt et signalement dans `docs/blocages.md` avant.
>
> **À faire** : pour une formation échue avec évaluation préparée, une participation et une réponse dont `remarques` et `suite_precision` portent des marqueurs distinctifs (écrits par `app.modeles.evaluations`, pas par SQL direct) : (1) après `purger`, lignes absentes des trois tables (tables entières) ; (2) marqueurs absents du fichier principal **et** du WAL, avec une **connexion voisine ouverte** pendant la purge (règle « Un test qui vise un effet différé … se place dans la condition où rien d'autre ne le produit ») ; (3) témoin : une formation non échue garde son évaluation, sa participation, sa réponse et leurs octets ; (4) une réponse restée après la suppression de son candidat part aussi avec la formation.
>
> **Contrôles avant de rendre** : suite complète `-rs` (citer exécutés, réussis, sautés) ; sur copie hors dépôt (vérifiée comme ci-dessus, témoin d'abord, `-rfEs`) : p1 (`ON DELETE CASCADE` retiré de `reponses_evaluation` dans les deux chemins) et p2 (point de contrôle de la purge retiré) doivent faire échouer au moins un test nommé ; citer aussi l'essai sans connexion voisine (attendu : p2 survit, ce qui justifie la voisine). Commit : `git add tests/services/test_purge.py` puis `git commit -m "EV7 : purge de l'évaluation avec la formation" -- tests/services/test_purge.py`.

### 9.8 Règle proposée (pour accord du formateur, **non ajoutée** à `CLAUDE.md`)

**L18** (`docs/retours.md`, R8a) : « Une fiche qui change une valeur figée par des tests (version du schéma, nombre de routes, constante de sécurité) liste tous les fichiers de tests qui la nomment, relevés par recherche dans `tests/` (pour une migration : `VERSION_SCHEMA` et `user_version`) ; hors du test de valeur, un test suit la constante au lieu de recopier sa valeur. → M9 puis EV1 : version du schéma figée hors de la liste de la tâche, suite rouge à la livraison. »

### 9.9 Accord du formateur sur R8a (2026-12-25)

Réponse du formateur : « Oui ». Règle L18 ajoutée à `CLAUDE.md`. EV1b lancée (consigne du §9.5), puis EV2 et EV7 en parallèle (§9.7) sur suite verte.

---

## 10. Relecture R8a2 (opus-architecte, 2026-12-25 ; EV2 = 5f5e7f6, EV7 = 1e5e4d7, HEAD 1e5e4d7, arbre propre)

### 10.1 Méthode et nombres

- Suite complète sur 1e5e4d7 (session principale, `-rs`) : **3355 passés, 13 sautés, 0 échec**. Sautés : 12 tests navigateur WebKit et Firefox, 1 `tests/test_docker.py:764` ; aucun n'est compté comme vert.
- Copie `cp -a` du dépôt (hors `.venv`) dans le scratchpad (`r8a2/copie`), vérifiée **par la commande qui joue les tests** : `verif_copie_test.py` (racine de la copie, hors `tests/`) passé en tête de chaque `python -m pytest -rfEs`, affirme que `app.__file__` est dans la copie et écrit un marqueur ; le script s'arrête sans marqueur. `git checkout -- .` dans la copie avant chaque mutation ; chaque chaîne remplacée est comptée. → Règles « Les mutations de contrôle se rejouent uniquement sur une copie hors dépôt » et « Sur chaque copie de mutation, la version non mutée (témoin) est lancée d'abord ».
- Témoins non mutés, lus d'abord : lot E (`tests/services/test_evaluation.py`, `tests/services/test_fenetre.py`) **290 passés** ; lot P (`tests/services/test_purge.py`, `tests/test_db.py`, `tests/modeles/test_evaluations.py`, `tests/securite/test_purge_garde.py`) **200 passés**. Dernier commit vérifié : **1e5e4d7**.

### 10.2 EV2 au regard de la consigne (§9.7), du §1.4 et de M39, M40, M43

| Point | Constat | Verdict |
|---|---|---|
| `QUESTIONNAIRE_V1` (§1.4) | seule source des codes, libellés, blocs, échelles ; « Sans objet » (valeur `0`) pour H à J seulement ; codes = champs de `ReponseEvaluation` (test) | conforme ; libellés 2 à 4 des critères : question Q76 (§10.5) |
| `valider` | champs connus seulement, un seul par nom (erreur générale) ; NFC, puis `\r\n` → `\n`, puis longueur, puis caractères ; bornes 500 et 2 000 ; au moins une réponse ; précision sans Oui/Non refusée avec message ; messages constants, qui ne reprennent ni la saisie ni le nom reçu ; fichier à la place d'un champ refusé ; aucune exception sur le jeu hostile | conforme (M40, règle « Les textes libres sont validés (longueur, caractères de contrôle et de direction refusés) … ») |
| `Validation`, `Synthese` | `valeurs` et `textes` en `field(repr=False)` | conforme (règle « Tout objet portant un secret, une empreinte ou une donnée personnelle masque ces champs dans son `repr` ») |
| `synthese` (M39) | répartitions zéros compris ; taux = 4 et 5 sur les exprimées, « Sans objet » et sans réponse exclus ; moyenne mêmes exclusions ; textes non vides triés par `(casefold(), texte)`, indépendants de l'ordre reçu | conforme |
| `evaluation_ouverte` (M43) | instant sans fuseau → `ValueError` ; absente, close ou sans demi-journée → fermée ; sinon `plage_assistee` de la dernière demi-journée (même `_debut_utc`, lendemain de `date_fin` 00:00 Paris) ; aucune fonction existante modifiée | conforme ; `derniere_demi_journee` : un test à compléter (e9b, §10.3) |

Choix de l'agent :
- **Libellés 2 à 4 des critères A à J** (« Pas satisfaisant », « Moyennement satisfaisant », « Satisfaisant ») : **acceptés provisoirement, soumis au formateur (Q76)**. → Le §1.4 ne donne que 1 et 5 ; l'analogie avec l'échelle de satisfaction générale (2 à 4 écrits en toutes lettres) est la lecture la plus sûre, mais seul le papier du formateur fait foi. Non bloquant pour EV3 et EV5 : les libellés ne vivent que dans `QUESTIONNAIRE_V1`, et leurs tests le lisent au lieu de recopier un libellé.
- **Libellé « Remarques et suggestions »** (identique au titre du bloc) : **accepté**. → C'est le texte du papier ; EV3 ne l'affiche qu'une fois (consigne §10.6).
- **Texte fait de blancs compté sans réponse** (enregistré `''`) : **accepté**. → Un blanc ne porte aucun avis ; sans cela, une réponse « vide » passerait le `CHECK` « au moins une réponse ». Un caractère invisible non blanc (U+200B) compte comme réponse : sans effet de sécurité, accepté.
- **DEL, substituts isolés et tabulation refusés** : **acceptés**. → DEL, C0 (tabulation comprise) et C1 forment la catégorie `Cc` que vise la règle « caractères de contrôle » ; la tabulation ne se tape pas sur un téléphone et le message dit de la retirer ; un substitut isolé ne s'encode pas en UTF-8 (ni base ni page). Les marques de direction implicites (U+061C, U+200E, U+200F) restent admises : elles ne forcent ni n'imbriquent aucun sens d'écriture (pas d'inversion de texte latin) et servent au texte arabe ou hébreu ; **M40 inchangée**.
- **Substituts remplacés par U+FFFD dans `valeurs`** : **accepté**. → La page réaffichée ne pourrait pas encoder la saisie (erreur 500) ; seule cette transformation est faite, le reste est conservé tel quel (tué : e14, e20).
- **Pas de borne avant NFC** : **acceptée**. → Mesuré par R8a2 sous Python 3.13.18 : linéaire, y compris dans le pire ordre (marques de classes décroissantes, 160 000 marques : 10 ms ; 260 000 en alternance : 15 ms) ; le corps est borné à 512 Kio par `EntetesSecuriteMiddleware` avant la route (test 413 d'EV3). Non mesuré sous 3.14. **Remarque au formateur** : la trace de lancement du Mac (2026-12-25) montre un `.venv` en Python 3.14.4, alors que le README impose 3.13 (dépendances figées pour 3.13) ; à recréer en 3.13 avant M11.
- **Report à EV3 du test M40 « texte refusé réaffiché échappé »** : **accepté** (il faut le gabarit) ; colonne M40 du §7 de `docs/conception.md` mise à jour. Le point n'était pas écrit dans `docs/blocages.md` (règle « Un point hors liste qui ne bloque pas le reste de la tâche est signalé dans `docs/blocages.md` avant toute modification ») : entrée ajoutée par R8a2, résolue.
- **La route retire le champ du candidat et le jeton de formulaire avant `valider`** : repris dans la consigne EV3 (§10.6), chacun présent exactement une fois.

### 10.3 Mutations (copie `r8a2/copie`, `python -m pytest -rfEs`)

| Mutation | Résultat | Tuée par (exemples) |
|---|---|---|
| e1b fin de fenêtre `<` → `<=` (évaluation seule) | tuée (5) | `test_evaluation_ouverte_du_debut_de_la_derniere_demi_journee_a_la_fin_de_date_fin`, `test_evaluation_ouverte_aux_changements_d_heure` |
| e2 début + 1 s ; e2b début − 1 s | tuées (4 et 4) | les mêmes |
| e3 U+202E admis ; e3b U+2069 ; e3c U+202A | tuées | `test_chaque_caractere_refuse_seul` |
| e3d tous les `Cc` admis ; e3e tabulation admise ; e3f DEL et C1 admis ; e3g substituts admis | tuées (128, 2, 66, 6) | `test_chaque_caractere_refuse_seul`, `test_aucune_exception_sur_une_entree_arbitraire` |
| e4a longueur avant NFC ; e4b avant `\r\n` → `\n` ; e4c sans remplacement des `\r\n` ; e4d `>` → `>=` | tuées | `test_longueur_comptee_apres_normalisation`, `test_nfc_qui_allonge_un_texte_compte_apres`, `test_2000_caracteres_avec_des_fins_de_ligne_windows`, `test_longueur_maximale_et_un_de_plus` |
| e5 « Sans objet » dans le dénominateur de la moyenne ; e5b dans les exprimées | tuées | `test_synthese_repartitions_taux_et_moyenne` |
| e6 niveau 3 dans le taux | tuée | idem |
| e7 textes dans l'ordre reçu ; e7b tri sans `casefold` ; e7c sans départage | tuées | `test_synthese_independante_de_l_ordre_recu`, `test_synthese_textes_tries_sans_vides_ni_dedoublonnage` |
| e8 `close_le` ignoré | tuée | `test_evaluation_close_fermee_meme_dans_la_fenetre` |
| e9 première demi-journée au lieu de la dernière | tuée | `test_derniere_demi_journee_par_le_debut_le_plus_tardif_quel_que_soit_l_ordre` |
| **e9b** dernière demi-journée choisie par la **date seule** | **survivante → EV2b** | → Le test ne joue le cas « même jour » que dans l'ordre `[après-midi, matin]` ; `max` rend alors le premier ex aequo, qui est le bon. Dans l'ordre inverse, l'évaluation ouvrirait au début du matin du dernier jour, contre la règle métier « L'évaluation est ouverte de l'heure de début de la dernière demi-journée … » |
| e10 blanc seul enregistré ; e11 précision sans Oui/Non admise ; e12 champ répété ; e13 champ inconnu ; e16 aucune réponse admise | tuées | `test_texte_blanc_seul_enregistre_vide`, `test_precision_sans_oui_ni_non`, `test_champ_inconnu_ou_repete_refuse`, `test_aucune_reponse` |
| e14 substitut conservé dans `valeurs` ; e20 `valeurs` normalisées | tuées | `test_aucune_exception_sur_une_entree_arbitraire`, `test_longueur_comptee_apres_normalisation` |
| e15 `repr` de `valeurs` ; e15b de `textes` | tuées | `test_le_repr_ne_montre_pas_la_saisie` |
| e17 contrôle du fuseau retiré ; e18 fichier pris pour un texte ; e19 saisie reprise dans le message | tuées | `test_evaluation_ouverte_exige_un_instant_avec_fuseau`, `test_aucune_exception_sur_une_entree_arbitraire`, `test_les_messages_ne_reprennent_ni_la_saisie_ni_le_nom_recu` |
| p1 cascade `evaluations → reponses_evaluation` retirée (deux chemins) | tuée (6) | `TestEvaluation::test_evaluation_purgee_lignes_et_octets_voisine_conservee`, `TestEvaluation::test_reponse_d_un_candidat_supprime_part_avec_la_formation`, `test_cascade_formation_vers_evaluation_participations_et_reponses` |
| p2 point de contrôle de la purge retiré | tuée (9) | `TestEvaluation::*`, `TestDelaiPointDeControle::*` |
| **p3** cascade `evaluations → participations_evaluation` retirée (deux chemins) | **survivante → EV2b** (§10.4) | — |
| p4 `secure_delete` coupé dans `purger` | tuée (11) | `test_le_code_de_app_respecte_la_garde` (garde de purge), `TestEvaluation::*` |

Bilan : **36 tuées sur 38** (EV2 : 33 sur 34 ; EV7 : 3 sur 4) ; les deux survivantes donnent la tâche EV2b.

### 10.4 EV7 (1e5e4d7)

- Conforme à la consigne §9.7 : lignes absentes des trois tables (tables entières), marqueurs absents du fichier principal **et** du WAL (deux variantes), **connexion voisine ouverte** pendant la purge, témoin non échu qui garde lignes et octets, réponse d'un candidat supprimé emportée avec la formation ; textes écrits par le modèle, pas par SQL direct ; constantes `REMARQUE_TEST`, `PRECISION_TEST` (interdites dans les journaux).
- **`tests/securite/test_purge_garde.py` : confirmé hors de la liste, à raison.** → La garde ne connaît aucune table : elle exige une seule suppression `DELETE FROM formations` dans `app/services/purge.py`, le contrôle de `secure_delete` et l'horloge par la tâche ; les tables nouvelles partent par cascade, sans rien à y ajouter. Elle a été jouée dans le lot P et tue p4.
- **p3 : défense en profondeur, règle « Quand deux protections se recouvrent (défense en profondeur), chacune a un test qui échoue quand on la retire seule … »**. À la purge, la participation part par deux chemins : `evaluations → participations_evaluation` et `candidats → participations_evaluation`. Aucun scénario réel ne les sépare (aucune route ne supprime une évaluation seule ; supprimer la formation supprime toujours ses candidats). D'où un **test structurel** : suppression SQL directe de l'évaluation. → Sans lui, la cascade pourrait disparaître d'une migration future sans qu'aucun test échoue ; avec la mutation p3, la suppression directe échoue (`FOREIGN KEY constraint failed`), ce qui tue le test. Tâche **EV2b** (§10.6). Mutations équivalentes citées : p3 l'est pour la purge actuelle, pas pour le schéma.
- Menaces (`docs/conception.md` §7) : colonnes de **M40** (test reporté à EV3), **M41** (tests d'EV7 nommés, test structurel d'EV2b) et **M43** (cas « même jour » d'EV2b) mises à jour. Tests de M39, M40, M43 attribués à EV2 retrouvés dans `tests/services/test_evaluation.py` et `tests/services/test_fenetre.py` ; M41 dans `tests/services/test_purge.py` (`TestEvaluation`). Les tests de M37 à M47 qui relèvent d'EV3 à EV6 et T13 sont attendus, non manquants.

### 10.5 Question au formateur

- **Q76 — Libellés des niveaux 2 à 4 des critères A à J.** Sur votre formulaire papier, les niveaux 2, 3 et 4 des critères A à J s'intitulent-ils « Pas satisfaisant », « Moyennement satisfaisant » et « Satisfaisant » ? **Recommandation : oui** (même forme que l'échelle « Êtes-vous satisfait ? », dont les cinq libellés sont écrits) ; sinon, donnez-moi les libellés exacts. À trancher avant T13 ; ne bloque ni EV3 ni EV5.

### 10.6 Feu vert et consignes (étape 5 du §6.3, révisée : **EV3 ∥ EV5 ∥ EV2b**)

- **EV2 et EV7 acceptées**, sous réserve d'EV2b (tests seulement).
- Fichiers deux à deux disjoints, vérifiés sur le code de 1e5e4d7 : EV3 (routes publiques, gabarits `evaluation/`, `app/securite/csrf.py`, `journal_acces.py`, `entetes.py`, `tests/routes/`, `tests/securite/test_csrf.py`, `test_journal_acces.py`, `test_entetes.py`, `test_identite_mention.py`, `tests/test_main.py`, `tests/conftest.py`) ; EV5 (`app/services/pdf_evaluation.py`, `csv_evaluation.py`, `app/services/evaluation.py` pour deux constantes, leurs tests, `tests/securite/test_pdf_garde.py`) ; EV2b (`tests/services/test_fenetre.py`, `tests/test_db.py`). → EV3 lit `app/services/evaluation.py` sans le modifier ; EV5 n'y ajoute que deux constantes, sans rien changer à `valider` ni à `synthese` ; EV2b ne modifie aucun code de `app/`.

**Consigne EV2b (sonnet-developpeur ; fichiers de tests de sécurité : pas Haiku)**

> Tâche EV2b du sprint Évaluation (projet `/home/user/formation`, branche `claude/eloquent-hypatia-dcynbl`). Lis `CLAUDE.md`, `docs/organisation.md`, puis `docs/evaluation.md` §10.3 et §10.4. EV3 et EV5 travaillent en même temps sur d'autres fichiers ; ne touche pas aux leurs.
>
> **Fichiers (et seulement eux)** : `tests/services/test_fenetre.py`, `tests/test_db.py`. Aucun fichier de `app/`. Tout autre fichier : arrêt et signalement dans `docs/blocages.md` avant.
>
> **À faire** :
> 1. `tests/services/test_fenetre.py`, `test_derniere_demi_journee_par_le_debut_le_plus_tardif_quel_que_soit_l_ordre` : jouer le cas « matin et après-midi du même dernier jour » dans **les deux ordres** (`[apres_midi_j2, matin_j2]` et `[matin_j2, apres_midi_j2]`, puis avec une demi-journée d'un jour antérieur intercalée) → l'après-midi ; et un test `evaluation_ouverte` qui passe la liste au travers de `derniere_demi_journee` : à l'heure de début du matin du dernier jour → fermé, à celle de l'après-midi → ouvert.
> 2. `tests/test_db.py` : sur les trois bases de `base_evaluation` (neuve, 1 → 4, 3 → 4), une participation et une réponse pour la formation 101, puis `DELETE FROM evaluations WHERE formation_id = 101` (SQL direct) → plus aucune ligne de la formation 101 dans `participations_evaluation` ni dans `reponses_evaluation` (tables entières), le candidat 201 et la formation 101 toujours présents ; témoin : une seconde formation avec évaluation, participation et réponse garde ses trois lignes.
>
> **Contrôles avant de rendre** : suite complète `.venv/bin/python -m pytest -rs` (citer exécutés, réussis, sautés) ; sur copie hors dépôt (`cp -a` dans le scratchpad, `app.__file__` vérifié par la commande même qui joue les tests, témoin non muté d'abord, `python -m pytest -rfEs`) : **e9b** (`key=lambda d: str(d.date)` dans `derniere_demi_journee`) et **p3** (`ON DELETE CASCADE` retiré de `participations_evaluation.formation_id` dans `app/schema.sql` **et** `MIGRATIONS[4]`) doivent chacune faire échouer un test nommé ; **p1** (même retrait sur `reponses_evaluation`) aussi. Commit : `git add tests/services/test_fenetre.py tests/test_db.py` puis `git commit -m "EV2b : dernière demi-journée du même jour, cascade de l'évaluation vers les participations" -- tests/services/test_fenetre.py tests/test_db.py`.

**Consigne EV3 (sonnet-developpeur)**

> Tâche EV3 du sprint Évaluation (projet `/home/user/formation`, branche `claude/eloquent-hypatia-dcynbl`). Lis `CLAUDE.md`, `docs/organisation.md`, puis `docs/evaluation.md` §1.2, §1.4, §3.5, §6.2 (ligne EV3), §8.1 (D4, D9), §8.4, §8.5 (r1 à r9), §9 et §10, et le §7 de `docs/conception.md` (M37 à M40, M42, M43, M45). Lis `app/routes/public.py` (modèle à suivre : `jeton_valide`, pages 404 et 403, affichage des noms) sans le modifier. EV5 et EV2b travaillent en même temps sur d'autres fichiers ; ne touche pas aux leurs (en particulier `app/services/evaluation.py`, que tu lis seulement).
>
> **Fichiers (et seulement eux)** : `app/routes/evaluation_publique.py`, `app/templates/evaluation/questionnaire.html`, `fermee.html`, `merci.html`, `deja_repondu.html` (nouveaux), `app/securite/csrf.py`, `app/securite/journal_acces.py`, `app/securite/entetes.py`, `tests/routes/test_evaluation_publique.py` (nouveau), `tests/routes/conftest.py` (fixtures d'évaluation seulement), `tests/securite/test_csrf.py`, `tests/securite/test_journal_acces.py`, `tests/securite/test_entetes.py`, `tests/securite/test_identite_mention.py`, `tests/test_main.py`, `tests/conftest.py`. Recherche faite (règle « Une fiche qui change une valeur figée par des tests … liste tous les fichiers de tests qui la nomment ») : le nombre de routes est figé dans `tests/test_main.py` (`ROUTES_ATTENDUES`, bloc `/e/` de longueur 4) ; refais `grep -rn "ROUTES_ATTENDUES\|== 45\|startswith(\"/e/\")" tests/` avant de commencer et arrête-toi si un autre fichier apparaît. Tout autre fichier : arrêt et signalement dans `docs/blocages.md` avant.
>
> **Routes (46 à 48, fonctions synchrones)** : `GET /ev/{jeton}`, `POST /ev/{jeton}`, `GET /ev/{jeton}/merci`.
> 1. Jeton mal formé ou inconnu → 404 générique identique (même corps que le 404 de `/e/`). Hors fenêtre (`fenetre.evaluation_ouverte` avec l'heure serveur, **au GET et au POST**) ou close → `fermee.html`, 403, **sans la liste des noms** ni nombre de réponses.
> 2. GET ouvert : une seule page, mention de l'évaluation (`{% include "_mention_evaluation.html" %}`, en tête) et identité du responsable dessous, en-tête (intitulé, dates, « Animé par », organisme), liste « Je suis : » (boutons radio `candidat`, noms affichés comme sur la liste publique : `NOM P.`), questionnaire construit **depuis `QUESTIONNAIRE_V1`** (aucun libellé recopié dans le gabarit ; le bloc « Remarques et suggestions » n'affiche son texte qu'une fois), champ signé `csrf`. Les classes CSS de H15 (`.questionnaire`, `.question`, `.echelle`) ; aucun script.
> 3. Lecture du corps : une dépendance `async def` qui fait **seulement** `await request.form(max_files=0, max_fields=1000)` et rend `multi_items()` (la garde « aucune route asynchrone » vise le point d'entrée ; rien d'autre n'est appelé dans la dépendance). Champ `candidat` et champ `csrf` présents **exactement une fois** chacun, retirés de la liste avant `evaluation.valider(...)` ; sinon 400.
> 4. Ordre du POST : jeton (404) → fenêtre (403) → champ signé (`INVALIDE` → 403 générique ; `EXPIRE` → formulaire réaffiché, 400, réponses conservées, champ neuf, message « La page a expiré : vos réponses sont conservées, renvoyez le formulaire. ») → candidat (entier, de la formation ; inconnu ou d'une autre formation → **même** 400 « Choisissez votre nom dans la liste ») → `valider` (erreurs → 400, formulaire réaffiché avec `valeurs` et un message par champ) → `evaluations.enregistrer_reponse` : `ENREGISTREE` → 303 vers `/ev/{jeton}/merci` ; `DEJA_REPONDU` → 409 `deja_repondu.html` (ni contenu, ni nombre) ; `FERMEE` → 403 ; `JETON_INCONNU` → 404 ; `CANDIDAT_INCONNU` → 400. Journal applicatif : « Réponse d'évaluation enregistrée » sans aucun identifiant (M39).
> 5. `app/securite/csrf.py` : `DUREE_CHAMP_EVALUATION = timedelta(hours=2)`, `champ_evaluation(cle, jeton, expiration)` (message `evaluation|{jeton}|{expiration}`) et `verifier_evaluation(cle, jeton, champ, maintenant)` sur le modèle de `verifier_emargement` (format strict, HMAC en temps constant, expiration jugée sur un champ authentique, expiration au-delà de `maintenant + DUREE_CHAMP_EVALUATION` → `INVALIDE`, instant sans fuseau → `ValueError`) ; test de valeur de la constante et test sans remplacement ; champ d'émargement refusé comme champ d'évaluation et réciproquement.
> 6. `app/securite/journal_acces.py` : branche propre `segments[1] == "ev"` qui masque le segment 2 quelle que soit sa longueur (`/ev/***`, `/ev/***/merci`), jeton de 3 caractères compris. `app/securite/entetes.py` : `/ev/` dans `_sans_cache` (`no-store`, 403 et 404 compris) ; `/ev/` reste soumis au contrôle d'`Origin`, d'hôte, aux 512 Kio et au délai de lecture.
> 7. `tests/test_main.py` : `ROUTES_ATTENDUES` à 48, bloc `/ev/` de longueur 3, routes publiques (pas `formateur_requis`), `TABLES_SURVEILLEES` inchangée. `tests/conftest.py` : toute nouvelle donnée de test dans `INTERDITS_DANS_LES_JOURNAUX`.
> 8. `tests/routes/test_evaluation_publique.py` (`hygiene_sortie`) : parcours §1.2 ; M37 (second POST → 409, tables entières inchangées) ; M38 (nom déjà utilisé → 409 sans contenu ni nombre ; ancien jeton après `evaluations.regenerer_jeton` → 404) ; M40 (**texte refusé réaffiché échappé** : `<script>alert(1)</script>` suivi de U+202E → 400, `&lt;script&gt;` présent, `<script>alert` absent, autres réponses conservées ; reporté d'EV2) ; M42 (1 Mio → 413 ; 1 001 champs → 400 ; champ inconnu, champ répété, `candidat` ou `csrf` répété → 400 ; fichier envoyé (multipart) → 400 ; goutte à goutte au-delà du délai → 408 ; chacun sans écriture, tables entières) ; M43 (POST une seconde après la fin → 403, rien d'écrit ; POST après `clore` → 403 ; GET fermé sans aucun nom) ; M45 (jeton QR d'une demi-journée sur `/ev/` → 404 et jeton d'évaluation sur `/e/` → 404, corps identiques au jeton inconnu) ; page expirée → 400, réponses conservées, nouveau champ valable ; candidat étranger et inconnu → corps identiques ; aucune page ne contient le contenu d'une autre réponse. Test de cohérence en-tête servi / contrôle serveur (`Origin` envoyé par le navigateur sous la `Referrer-Policy` servie sur `/ev/`), puis `python3 -m pytest -m navigateur` (règle « Un test ne fabrique pas un en-tête que le navigateur calcule lui-même … »).
>
> **Contrôles avant de rendre** : suite complète `.venv/bin/python -m pytest -rs` (citer exécutés, réussis, sautés ; un sauté n'est pas vert) ; liste des routes protégées vérifiée (48) ; mutations r1 à r9 du §8.5 et, en plus, r10 (`candidat` laissé dans la liste passée à `valider`), r11 (nombre de réponses affiché sur `deja_repondu.html`), r12 (fenêtre vérifiée au POST seulement), r13 (`DUREE_CHAMP_EVALUATION` portée à 3 h), sur copie hors dépôt vérifiée par `python -m pytest`, témoin d'abord, `-rfEs` : citer tuées et survivantes. Commit : `git add <tes fichiers>` puis `git commit -m "EV3 : routes publiques de l'évaluation" -- <tes fichiers>`. Relecture : R8b (fichiers de sécurité).

**Consigne EV5 (sonnet-developpeur)**

> Tâche EV5 du sprint Évaluation (projet `/home/user/formation`, branche `claude/eloquent-hypatia-dcynbl`). Lis `CLAUDE.md`, `docs/organisation.md`, puis `docs/evaluation.md` §1.3 (exports, synthèse, bandeau), §1.4, §6.2 (ligne EV5), §8.1 (D8, D10, D13), §8.5 (x1 à x5) et §10, le §7 de `docs/conception.md` (M26, M27, M29, M40, M42, M47), et `app/services/pdf.py` (à lire, **inchangé**). EV3 et EV2b travaillent en même temps sur d'autres fichiers ; ne touche pas aux leurs (ni `tests/conftest.py`, ni `tests/test_main.py`, ni `app/securite/`, ni `app/routes/`).
>
> **Fichiers (et seulement eux)** : `app/services/pdf_evaluation.py`, `app/services/csv_evaluation.py`, `tests/services/test_pdf_evaluation.py`, `tests/services/test_csv_evaluation.py` (nouveaux), `tests/securite/test_pdf_garde.py`, et, pour deux constantes seulement, `app/services/evaluation.py` et `tests/services/test_evaluation.py`. Si `app/services/pdf.py` doit changer : arrêt et signalement dans `docs/blocages.md` avant.
>
> **À faire** :
> 1. `app/services/evaluation.py` : ajouter `SEUIL_PETIT_EFFECTIF = 3` et `MESSAGE_PETIT_EFFECTIF = "Peu de réponses : leurs auteurs peuvent être reconnus. Utilisez ces résultats avec discrétion."` (bandeau si `nombre_reponses < SEUIL_PETIT_EFFECTIF`), rien d'autre dans ce fichier ; test de valeur des deux dans `tests/services/test_evaluation.py`. → Une seule source pour le PDF (EV5) et la page formateur (EV4).
> 2. `pdf_evaluation.construire(entete, synthese, reponses, maintenant) -> bytes` : A4 portrait ; en-tête du §1.4 (intitulé, dates, « Animé par », organisme ; ni logo ni cachet) ; page de synthèse (pour chaque question, dans l'ordre de `QUESTIONNAIRE_V1` : répartition, sans réponse, taux et moyenne en indication, textes triés tels que rendus par `synthese`) avec le bandeau si moins de 3 réponses ; puis une fiche par réponse dans l'ordre reçu (`lister_reponses`, ordre des clés), sans date, heure ni identifiant. Tous les textes par `pdf._paragraphe` ; police embarquée de `pdf.py` ; métadonnées fixes comme M29 ; octets identiques à horloge figée. `MAX_REPONSES_EXPORT = 200` (test de valeur et test sans remplacement) ; mesurer et citer la durée de construction à la borne, textes à longueur maximale ; au-delà de 10 s, arrêt et signalement.
> 3. `csv_evaluation.construire(reponses) -> bytes` : UTF-8 avec BOM, `;`, `QUOTE_ALL`, fins de ligne `\r\n` ; une ligne par réponse, une colonne par question dans l'ordre de `QUESTIONNAIRE_V1` (en-tête : lettre éventuelle et libellé) ; notes en chiffres, « Sans objet » en toutes lettres, sans réponse vide, Oui/Non en toutes lettres ; aucune colonne de date, de nom ni d'identifiant ; toute cellule texte commençant par `=`, `+`, `-`, `@`, tabulation ou retour chariot préfixée d'une apostrophe.
> 4. Tests (`hygiene_sortie` activée dans les deux fichiers ; données de test prises dans les constantes de `tests/conftest.py`, `REMARQUE_TEST` et `PRECISION_TEST`, sans en créer de nouvelles qui échapperaient à `INTERDITS_DANS_LES_JOURNAUX`) : jeu M26 (`<img src="{PNG existant}"/>`, `<a href>`, `</para>`, `&amp;`) → texte littéral, aucune image ni `/URI`, `open` espionné ; aucune ressource active (M27) ; octets identiques à horloge figée, aucune date réelle dans les métadonnées ; bandeau à 2 réponses, absent à 3 ; CSV : chaque préfixe neutralisé, témoin « Très bien » inchangé, guillemets et sauts de ligne relus à l'identique par `csv.reader`, en-tête exact, aucun identifiant (les 16 octets de `id`, en hexadécimal ou non, absents de la sortie). Libellés lus dans `QUESTIONNAIRE_V1`, jamais recopiés (Q76 peut les changer).
> 5. `tests/securite/test_pdf_garde.py` : le nouveau module n'appelle ni `Paragraph` ni `Image` (témoin fautif et témoin sain).
>
> **Contrôles avant de rendre** : suite complète `.venv/bin/python -m pytest -rs` (citer exécutés, réussis, sautés) ; mutations x1 à x5 du §8.5 et x6 (bandeau à `<=`), x7 (`id` ajouté aux fiches du PDF), sur copie hors dépôt vérifiée par `python -m pytest`, témoin d'abord, `-rfEs` : citer tuées et survivantes. Commit : `git add <tes fichiers>` puis `git commit -m "EV5 : exports PDF et CSV de l'évaluation (services)" -- <tes fichiers>`. Relecture : R8b.

Suite de l'ordonnancement inchangée : **R8b** (EV2b, EV3, EV5), puis EV4 (Q74 réglée), EV6, R8c, H15b ∥ T13, LINT-4, R8 après M11.

### 10.7 Accord du formateur sur R8a2 (2026-12-26)

Réponse du formateur : « Oui pour tout ». Q76 : les libellés des niveaux 2 à 4 des critères A à J sont « Pas satisfaisant », « Moyennement satisfaisant » et « Satisfaisant » (choix d'EV2 confirmé, `QUESTIONNAIRE_V1` inchangé). EV2b accordée. Lancement d'EV3, EV5 et EV2b en parallèle (consignes du §10.6).

---

## 11. Révision EV0b : ouverture par le formateur (opus-architecte, 2026-12-26, code de 45a9637)

**Ce paragraphe remplace, pour l'ouverture et la fermeture, le §1.1 point 3, le §1.2 point 1, Q58 (§5), la décision « Fenêtre non stockée » du §2.2 et le §8.4 (`preparer`, `clore`).** Le reste du document est inchangé.

### 11.1 Décisions du formateur (2026-12-26)

- À la question « l'évaluation s'ouvre à l'heure de début de la dernière demi-journée… Deux autres choix : ouverture par toi, à la main (bouton « Ouvrir l'évaluation »…), ou ouverture plus tardive », réponse : « ouverture par moi », après « l'évaluation s'effectue qu'à la fin de la formation et non par demi/journée ».
- Quand le bouton est proposé : « à tout moment de la formation ».
- Une évaluation close peut-elle être rouverte : « oui » (**non appliqué**, voir §11.4 et Q77).
- Candidat qui scanne avant l'ouverture : « que l'évaluation est fermée ».
- Date de fin reportée alors que l'évaluation est ouverte : « ça reste ouvert ».

### 11.2 Règle révisée (appliquée à `CLAUDE.md`, règles métier et périmètre v2 point 4, datée 2026-12-26)

« L'évaluation est fermée tant que le formateur ne l'a pas ouverte ; il l'ouvre lui-même, à tout moment de la formation ; un candidat qui scanne le QR avant l'ouverture voit que l'évaluation est fermée ; elle se ferme à la fin du dernier jour de la formation (date de fin reportée : elle reste ouverte jusqu'à la fin du nouveau dernier jour) ; le formateur peut la clore plus tôt, définitivement. »
→ « définitivement » est maintenu tant que Q77 n'est pas tranchée : la retirer changerait une garantie donnée aux candidats par la mention (§3.5) et les règles « contenu après clôture » et « liste de ceux qui ont répondu ». Aucune règle de sécurité de `CLAUDE.md` n'est modifiée (« une réponse d'évaluation n'est acceptée que si l'évaluation est ouverte et non close » reste exacte).

### 11.3 Points précisés (décision d'Opus, une ligne de raison chacun)

| Point | Décision | Pourquoi |
|---|---|---|
| Période du bouton « à tout moment de la formation » | Ouverture admise si `date_debut ≤ jour de Paris ≤ date_fin` ; avant le premier jour ou après le dernier → 409 avec message (« L'évaluation s'ouvre pendant la formation, du JJ/MM au JJ/MM. ») | Lecture littérale de « de la formation » ; une ouverture la veille servirait à des personnes absentes (M43). Question Q78 pour confirmation. |
| Ouverture après la fin du dernier jour | Refusée (409) | La règle ferme l'évaluation à cette heure ; une ouverture serait aussitôt fermée. |
| Contrôle de la période | Dans la transaction `BEGIN IMMEDIATE` du modèle (`ouvrir`), dates relues dans la transaction | Règle « Tout « vérifier puis écrire » de sécurité … est atomique » ; une seule définition (pas de copie en Python pour l'affichage : la page propose toujours le bouton tant que non close et affiche le refus). |
| Candidat avant l'ouverture | Même page « Évaluation fermée » (403, sans noms ni nombre) que hors fenêtre ou close | Décision du formateur ; aucune nouvelle page, rien ne distingue « pas encore » de « plus » (pas d'information utile à un tiers). |
| Fin de l'évaluation | Calculée, non stockée : lendemain de la `date_fin` **courante** 00:00 Paris (même borne que `plage_assistee`) | « ça reste ouvert » : un report prolonge jusqu'à la fin du nouveau dernier jour ; une date avancée (permise par D6 si les demi-journées restent dans les bornes) ferme à la fin du nouveau dernier jour. |
| Report de `date_fin` sur une évaluation close | Reste close (`close_le` stocké) | Inchangé (D3, M43). |
| Report après une fin atteinte sans clôture | L'évaluation redevient ouverte jusqu'à la nouvelle fin | Sans danger : le contenu n'est visible qu'après `close_le` (D3), donc rien n'a été lu. |
| « Préparer » et « Ouvrir » | Fusionnés : la route 50 devient `POST …/evaluation/ouvrir` (crée l'évaluation et son jeton si besoin, puis l'ouvre) ; le QR est affiché dès que l'évaluation existe | Un bouton de moins, même nombre de routes ; un GET ne crée toujours rien. |
| Ouvrir deux fois | Sans effet (`DEJA_OUVERTE`), aucune écriture | Double clic. |
| Bouton « Clore et voir les résultats » (D3) | Maintenu : seul moyen de voir le contenu, proposé pendant l'ouverture et après la fin sans clôture ; clore une évaluation jamais ouverte est admis (aucune réponse) | La clôture reste l'acte qui rend le contenu visible ; elle est la protection de l'anonymat (§11.4). |
| `derniere_demi_journee` (`app/services/fenetre.py`) | Retirée avec ses tests (EV1c), plus aucun appelant | Code mort une fois la fenêtre indépendante des demi-journées. |

Vérification « aucun test ni menace ne suppose l'inverse du point 4 » (lecture de 45a9637 et des fichiers en cours d'EV3) : la fin de la fenêtre est déjà calculée sur la `date_fin` courante (`plage_assistee`) ; M43 ne prévoit que « `date_fin` reportée après clôture → toujours close », compatible ; `tests/services/test_fenetre.py::test_evaluation_ouverte_jusqu_a_date_fin_meme_apres_la_derniere_demi_journee` va dans le même sens. **Supposent l'ancienne règle** (ouverture par l'heure de la dernière demi-journée), donc à reprendre par EV1c : `test_evaluation_ouverte_du_debut_de_la_derniere_demi_journee_a_la_fin_de_date_fin`, `test_evaluation_ouverte_aux_changements_d_heure` (borne de début), les tests `derniere_demi_journee` (EV2b) et la ligne M43 du §7 (« avant la dernière demi-journée » : corrigée par EV0b).

### 11.4 Réouverture après clôture (point 2) : analyse

- **Risque.** La clôture est ce qui rend le contenu visible (règle « Le formateur ne voit le contenu des réponses qu'après la clôture »). Si l'on peut rouvrir après avoir lu, la suite « ouvrir → laisser répondre une personne → clore → lire » isole sa réponse : le nombre passe de n à n + 1 et la seule fiche nouvelle est la sienne. La mention promet que les réponses ne sont pas rattachées au nom ; ce serait faux en pratique, même sans intention, par exemple pour un retardataire qui répond seul.
- **Formes examinées.**
  1. Réouverture libre : risque entier, mention à réécrire. **Écartée** sauf acceptation explicite.
  2. Réouverture tant que les résultats n'ont jamais été consultés : il faudrait enregistrer la consultation, donc qu'un GET écrive (règle « un GET n'écrit rien »), ou ne compter que les exports (la page suffit à lire). Fragile. **Écartée.**
  3. Résultats visibles seulement si au moins 3 réponses nouvelles depuis la dernière lecture : il faut garder ce qui a été vu (instantané), et 3 réponses d'un groupe connu restent souvent reconnaissables (M46). **Écartée.**
  4. **« Suspendre » et « Reprendre » pendant l'évaluation, puis une seule clôture définitive « Clore et voir les résultats »** : la pause ne montre rien (comme l'ouverture), le formateur peut couper l'accès (pause, faux départ, retardataires plus tard dans la journée) et le rouvrir autant de fois qu'il veut, jusqu'à la clôture ; après lecture, plus de réouverture. **Recommandée.** → Elle couvre les besoins probables derrière « oui » (clôture par erreur, laisser répondre un retardataire) sans jamais montrer de résultat partiel.
- **Schéma compatible avec 4 et avec la règle actuelle** : un indicateur `ouverte` (0 ou 1), sans date, et `close_le` inchangé ; seule la forme 1 imposerait un `close_le` réversible et une nouvelle mention (pas avant la réponse à Q77).

### 11.5 Questions au formateur

- **Q77 — Rouvrir après avoir vu les résultats ?** Si vous rouvrez après avoir lu les résultats, puis refermez, la ou les réponses nouvelles sont les seules à apparaître : vous sauriez ce qu'a écrit la personne qui vient de répondre, alors que la mention lui promet le contraire. **Recommandation : un bouton « Suspendre » / « Reprendre » utilisable autant de fois que vous voulez pendant la formation, sans voir les résultats, puis un seul bouton « Clore et voir les résultats », définitif.** Alternative : réouverture libre après lecture, en sachant que l'anonymat n'est plus garanti (la mention d'information devra le dire).
- **Q78 — Ouvrir avant le premier jour de la formation ?** **Recommandation : non**, ouverture possible du premier au dernier jour (dates de la formation) ; avant, le bouton répond « L'évaluation s'ouvre pendant la formation ». Alternative : à tout moment dès la création de la formation.

### 11.6 Incidences sur ce qui est livré

- **Schéma : migration n° 5, pas de modification de la n° 4 en place.** → L'état de la base du Mac ne peut pas être vérifié d'ici : EV1 (f3a7c70) est sur la branche depuis le 2026-12-25 et le formateur lance l'application depuis cette branche ; tout lancement réussi depuis a déjà appliqué la n° 4, et une n° 4 modifiée laisserait cette base en version 4 sans la colonne (`VERSION_SCHEMA` égal, aucune migration jouée, erreur à la première page d'évaluation). La n° 5 coûte une instruction et vaut pour tous les cas.
  - `MIGRATIONS[5]` : `ALTER TABLE evaluations ADD COLUMN ouverte INTEGER NOT NULL DEFAULT 0 CHECK (ouverte IN (0, 1)) CHECK (close_le IS NULL OR ouverte = 0)` (essayé sous SQLite 3.53 : admis sur une table `STRICT`, contraintes contrôlées sur les lignes existantes, comme le garantit `SQLITE_MINIMALE` 3.37) ; `schema.sql` : même colonne, **en dernière position** de `evaluations` (l'ordre des colonnes de `_structure` doit être égal sur les trois chemins), en-tête « version 5 ».
  - Pas de date d'ouverture : un indicateur suffit et n'ajoute aucune date (principe du §2.1 : seule `close_le` est datée).
  - Une évaluation préparée en n° 4 passe fermée (`ouverte = 0`) : sans effet réel, aucune route n'en crée avant EV4.
  - Base de référence n° 4 : `tests/donnees/schema_v4.sql`, copie exacte de `git show 45a9637:app/schema.sql` ; chemins comparés à la base neuve : 1 → 5, 3 → 5, 4 → 5.
  - D6 (copie de la base avant le premier lancement) vaut aussi pour la n° 5.
- **`app/modeles/evaluations.py`** : `Evaluation.ouverte: bool` (dernier champ) ; `ouvrir(base, formation_id, instant) -> ResultatOuverture` (`OUVERTE`, `DEJA_OUVERTE`, `CLOSE`, `HORS_PERIODE`, `ABSENTE`) dans une seule `db.transaction()` : formation relue, jour de Paris calculé depuis `instant` (`app.horloge.FUSEAU`) et comparé à `date_debut` et `date_fin` relues, insertion du jeton si absente, `UPDATE … SET ouverte = 1 WHERE formation_id = ? AND close_le IS NULL AND ouverte = 0` ; `clore` pose aussi `ouverte = 0` ; `enregistrer_reponse` refuse (`FERMEE`) si `ouverte = 0` **relu dans la transaction**, comme `close_le` ; `preparer` retiré (remplacé par `ouvrir`) ; `suspendre` et `reprendre` seulement si Q77 = recommandation (`reprendre` = `ouvrir`, même contrôle de période).
- **`app/services/fenetre.py`** : `evaluation_ouverte(evaluation, formation, maintenant)` = évaluation présente, `ouverte`, `close_le` nul et `maintenant <` lendemain de `date_fin` 00:00 Paris ; `derniere_demi_journee` retirée. La route publique (`_ouverte` d'EV3) n'a plus à lire les demi-journées.
- **Tests à reprendre** (relevé par recherche dans `tests/` sur 45a9637 et l'arbre d'EV3 et EV5, à refaire au lancement, règle « Une fiche qui change une valeur figée par des tests … ») : `tests/test_db.py` (valeur `VERSION_SCHEMA == 5`, chemins, insertions valides et invalides : `ouverte` 2, `ouverte = 1` avec `close_le`), `tests/modeles/test_evaluations.py` (EV1), `tests/services/test_fenetre.py` (EV2, EV2b), `tests/services/test_purge.py` (EV7, `preparer`), `tests/securite/test_limitation.py` (suit `VERSION_SCHEMA`, à relire), `tests/routes/conftest.py`, `tests/routes/test_evaluation_publique.py`, `tests/securite/test_entetes.py`, `tests/securite/test_journal_acces.py`, `tests/securite/test_identite_mention.py` (EV3, emploient `preparer` ou `Evaluation(`), `tests/services/test_evaluation.py` (EV5). Garde `tests/securite/test_evaluation_garde.py` : inchangée (les écritures restent dans le modèle).
- **Routes** : route 50 renommée `ouvrir` (EV4) ; avec Q77 recommandée, une route de plus `POST …/evaluation/suspendre` (« Reprendre » = route 50) : `ROUTES_ATTENDUES` 55 après EV4, 57 après EV6 ; sans elle, 54 et 56 inchangés. Aucune route de réouverture après clôture (test de la liste, f-mutation existante).
- **Menaces** (`docs/conception.md` §7, mises à jour par EV0b) : M43 (avant l'ouverture, ouverture concurrente d'une clôture, suspension), M47 (POST `ouvrir`, `suspendre`). M38, M39, M46 inchangées tant que Q77 suit la recommandation ; la forme 1 rouvrirait M39 et M46.

### 11.7 Plan

| Tâche | Agent | Fichiers (et seulement eux ; liste à confirmer par recherche au lancement) | Critère d'acceptation | Mutations | Dépend de |
|---|---|---|---|---|---|
| **EV1c** — Ouverture par le formateur : schéma n° 5, modèle, fenêtre, tests | sonnet-developpeur | `app/schema.sql`, `app/db.py`, `app/modeles/evaluations.py`, `app/services/fenetre.py`, `app/routes/evaluation_publique.py` (fonction `_ouverte` seulement), `tests/donnees/schema_v4.sql` (nouveau), `tests/test_db.py`, `tests/modeles/test_evaluations.py`, `tests/services/test_fenetre.py`, `tests/services/test_purge.py`, `tests/routes/conftest.py`, `tests/routes/test_evaluation_publique.py`, `tests/securite/test_entetes.py`, `tests/securite/test_journal_acces.py`, `tests/securite/test_identite_mention.py`, `tests/services/test_evaluation.py` | §11.6 ; tests : préparée ou jamais ouverte → GET et POST 403 page fermée sans noms ; `ouvrir` aux bornes (veille de `date_debut` 23:59:59 Paris → `HORS_PERIODE`, `date_debut` 00:00 → `OUVERTE`, `date_fin` 23:59:59 → `OUVERTE`, lendemain 00:00 → `HORS_PERIODE`, changement d'heure) ; ouvrir après `clore` → `CLOSE`, rien d'écrit (table entière) ; clôture ou suspension concurrente entre le contrôle de la route et l'insertion → `FERMEE`, rien d'écrit ; `date_fin` reportée pendant l'ouverture → toujours ouverte jusqu'au nouveau lendemain 00:00, reportée après clôture → close ; `CHECK` `ouverte` 2 et `ouverte = 1` avec `close_le` refusés sur les quatre bases ; migration 4 → 5 qui conserve évaluation, participation et réponse (`ouverte = 0`) ; `hygiene_sortie` ; suite complète `-rs` | o1 `ouverte` non relu dans `enregistrer_reponse` ; o2 `close_le IS NULL` retiré de l'`UPDATE` d'`ouvrir` ; o3 période contrôlée hors transaction (espion) ; o4 `<=` sur `date_fin` remplacé par `<` ; o5 `ouverte` ignoré par `evaluation_ouverte` ; o6 colonne non en dernière position dans `schema.sql` ; o7 `CHECK (close_le IS NULL OR ouverte = 0)` retiré d'un seul chemin ; o8 `clore` sans `ouverte = 0` | commits d'EV3 **et** d'EV5 (leurs tests emploient `preparer` et `Evaluation(`) ; **Q77, Q78** |
| **R8b** — Relecture | opus-architecte | docs | EV2b, EV3, EV5, **EV1c**, mutations sur copie | — | EV1c |
| **EV4** — Routes formateur | sonnet-developpeur | §6.2, plus : route 50 `ouvrir` (POST, CSRF, 409 avec message hors période ou close), `suspendre` si Q77 recommandée ; page : bouton « Ouvrir l'évaluation » tant que non close et non ouverte, « Suspendre » pendant l'ouverture, « Clore et voir les résultats » ; aucune route de réouverture après clôture | f1 à f7, plus f8 « ouvrir » sans CSRF, f9 « ouvrir » après clôture accepté | R8b |

Ordonnancement : **EV3 ∥ EV5 (en cours, inchangés : ils gardent `fenetre.evaluation_ouverte` à quatre arguments)** → **EV1c seul** (il modifie des fichiers des deux) → **R8b** → EV4 → EV6 → R8c → H15b ∥ T13 → LINT-4 → R8. → Lancer EV1c pendant EV3 ou EV5 ferait écrire deux agents dans les mêmes fichiers de tests ; changer la signature d'`evaluation_ouverte` avant la fin d'EV3 casserait ses tests en cours.

### 11.8 Réponses du formateur à EV0b (2026-12-26)

- **Q78** : « Non, du 1er au dernier jour » (recommandation suivie).
- **L19** : acceptée, ajoutée à `CLAUDE.md`.
- **Q77** : pas de choix entre les deux options ; réponse du formateur : « vu que l'évaluation se faisait sur papier, il n'y avait pas d'anonymat. les personnes mettaient leur nom et prénom sur la feuille ». Cette réponse remet en cause Q57 (réponse non nominative, acceptée le 2026-12-24) et les règles qui en découlent (périmètre v2 point 2, sécurité « aucune référence à un candidat », RGPD, mention). Rien n'est changé avant sa réponse à la question posée selon L19 (évaluation nominative ou non, avec exemple et conséquences). EV1c attend.
- **Q77 (suite, 2026-12-26)** : question reposée à part selon L19 (nominative ou anonyme, exemple et conséquences). Réponse du formateur : « Rester anonyme ». Q57 et toutes les règles d'anonymat restent en vigueur. Forme retenue, celle de la recommandation présentée avec ce choix : « Suspendre » / « Reprendre » autant de fois que voulu pendant la formation, sans voir les résultats, puis un seul « Clore et voir les résultats », définitif ; pas de réouverture après clôture. `CLAUDE.md` mis à jour (règle métier). EV1c inclut `suspendre` et `reprendre` (§11.7, variante « Q77 acceptée » : `ROUTES_ATTENDUES` 55 après EV4, 57 après EV6). EV1c est lancée après le commit d'EV3.

## 12. Arbitrage du blocage EV3 : garde CSRF de `POST /ev/{jeton}` (opus-architecte, 2026-12-26, code de 3f7ea56)

### 12.1 Décision

L'exemption de `verifier_csrf` pour `/ev/` est **légitime**, sous la même forme que `/e/` (arbitrage E3) : pas une liste d'exemption, un contrôle positif. Pourquoi : la page est publique, sans session ni cookie (§1.2) ; le jeton synchroniseur de `verifier_csrf` n'a rien à quoi se lier, et le champ signé `csrf.champ_evaluation` (HMAC de « evaluation | jeton | expiration », 2 h, préfixe distinct de celui de l'émargement) est la protection équivalente.

Relu dans `app/routes/evaluation_publique.py` (`envoyer_reponse`) et `app/securite/csrf.py` (`verifier_evaluation`) : un seul champ `csrf` exigé (sinon 400), vérifié avec la clé de l'application et le jeton du chemin avant toute lecture du candidat et des réponses ; `INVALIDE` → 403 ; `EXPIRE` → page réaffichée sans écriture ; format strict et comparaison en temps constant avant l'expiration. Conforme.

### 12.2 Garde (`tests/securite/test_dependances.py`)

- `fautes_csrf` : nouvelle branche, préfixe strict `/ev/` (`/evaluation/…` reste fautive), un seul paramètre de chemin, `jeton`.
- `_post_evaluation_sans_csrf_refuse` : `fenetre.evaluation_ouverte` forcée vraie (seul le champ peut refuser) ; espion sur `csrf.verifier_evaluation`, qui doit recevoir la clé de l'application, le jeton du chemin et le champ vide ; réponse 403 ; rien d'écrit (participations **et** réponses, tables entières) ; **contrôle positif** : le même POST avec un champ signé valide ne répond pas 403 (un refus qui ne dépend pas du champ ne suffit pas).
- `contexte_csrf` : l'évaluation est écrite directement (colonnes communes aux schémas n° 4 et 5), pour que la garde ne dépende ni de `evaluations.preparer` (retirée par EV1c) ni de la signature de `evaluation_ouverte`.
- `test_toute_route_post_verifie_le_csrf` affirme aussi que `/ev/{jeton}` est dans la branche publique.
- `test_garde_csrf_evaluation_fautes_et_temoins` (nouveau) : un témoin fautif par clause, qui ne passe que par elle (refus sans vérification, clé vide, autre jeton, champ remplacé, résultat ignoré, écriture avant le refus, toujours 403, paramètre inconnu, préfixe `/evaluation/`, champ d'évaluation sous `/e/`), plus un POST `/ev/` nu ; témoin correct admis.
- Règle « Un chemin exempté d'une protection … » : sans objet, `/ev/` n'est exempté d'aucune protection ; elle en porte une équivalente, prouvée par l'espion et le contrôle positif.

Mutations sur copie hors dépôt (3f7ea56 + ce fichier, `app.__file__` vérifié dans la copie, témoin d'abord : 16 passés) : 13 mutations, toutes tuées ; m02 à m10 (une clause chacune) tuées chacune par le témoin attendu (message d'assertion lu) ; route réelle sans refus `INVALIDE` (m11) ou sans appel (m12), et ouverture non forcée (m13) → les trois gardes CSRF échouent. `tests/securite/` sur la copie : 980 passés, 0 sauté.

Limite relevée, non corrigée ici : le témoin « `/e/` paramètre inconnu » de `test_garde_csrf_fautes_et_temoins` emploie une route sans vérification ; il ne passe donc pas par la seule clause des paramètres (règle « Chaque branche d'un détecteur … »). À reprendre en R8b (une route `/e/{jeton}/essai/{autre}` qui vérifie correctement).

### 12.3 Points relevés par EV3, pour R8b (non tranchés)

1. **Page « merci » accessible évaluation fermée** : `GET /ev/{jeton}/merci` répond pour tout jeton existant, que l'évaluation soit ouverte, suspendue ou close (choix d'EV3, « comme la confirmation » de l'émargement). Elle ne montre ni nom, ni nombre, ni contenu ; à trancher : conservée telle quelle, ou page fermée quand l'évaluation ne l'est plus.
2. **Bouton radio non décochable** : une question facultative cochée par erreur ne peut plus revenir à « sans réponse » dans le navigateur (comportement natif des boutons radio). À trancher : option explicite « Sans réponse », bouton « Effacer » (JavaScript), ou limite acceptée et dite sur la page.

## 13. Relecture R8b (opus-architecte, 2026-12-26 ; EV2b = 45a9637, EV5 = 6ba0db5, EV3 = 3f7ea56, garde CSRF = 0b1571a, EV1c = 7a7d235 ; HEAD fe82c8a, arbre propre)

### 13.1 Méthode et nombres

- Suite complète sur l'arbre (7a7d235 + fe82c8a, documentation seule) : `.venv/bin/python -m pytest -rs` → **3 598 exécutés, 3 585 réussis, 13 sautés** (Firefox et WebKit indisponibles : 12 ; Caddy et son image indisponibles : 1), 0 échec. Les 13 sautés ne sont pas comptés comme verts : aucun ne vise l'évaluation (Chromium a joué les tests navigateur).
- Mutations : copie `r8b/temoin` = `git archive 7a7d235` (dernier commit vérifié, aucun autre agent dans l'arbre), une copie fraîche par mutation (`cp -a` du témoin), remplacement unique vérifié (le script s'arrête si le texte visé n'apparaît pas exactement une fois), `python -m pytest -rfEs -x` sur les fichiers ciblés, `app.__file__` écrit en fin de session par un greffon chargé par la commande même (`-p verif_app`) et contrôlé dans la copie pour chaque mutation. **Témoin d'abord** : 350 réussis sur les 8 fichiers ciblés (`tests/modeles/test_evaluations.py`, `tests/services/test_fenetre.py`, `tests/test_db.py`, `tests/routes/test_evaluation_publique.py`, `tests/securite/test_dependances.py`, `tests/services/test_pdf_evaluation.py`, `tests/services/test_csv_evaluation.py`, `tests/securite/test_pdf_garde.py`) ; `tests/services/test_purge.py` ajouté pour les mutations de schéma.

### 13.2 Mutations (40 jouées, 38 tuées, 2 survivantes)

| Mutation | Résultat | Tuée par (premier échec) |
|---|---|---|
| o1 `ouverte` non relu dans `enregistrer_reponse` | tuée | `test_suspendre_et_reprendre_autant_de_fois_que_voulu` |
| o2 `close_le IS NULL` retiré de l'`UPDATE` d'`ouvrir` | tuée | `test_ouvrir_ou_reprendre_apres_la_cloture_close_et_rien_d_ecrit[pendant]` |
| o3 formation relue avant la transaction d'`ouvrir` | tuée | `test_ouvrir_lit_la_formation_sous_le_verrou_d_ecriture` |
| o4 `<=` sur `date_fin` devenu `<` ; o4b `<=` sur `date_debut` devenu `<` | tuées | `test_ouvrir_aux_bornes_de_la_periode[dernier-jour-fin]` ; `test_ouvrir_cree_un_jeton…` |
| o5 `ouverte` ignoré par `evaluation_ouverte` | tuée | `test_evaluation_fermee_selon_son_etat[non-ouverte]` |
| o6 colonne `ouverte` avant `close_le` dans `schema.sql` | tuée | `test_les_deux_chemins_aboutissent_au_meme_schema_et_aux_memes_contraintes` |
| o7a / o7b `CHECK (close_le IS NULL OR ouverte = 0)` retiré de `MIGRATIONS[5]` seul / de `schema.sql` seul | tuées | idem |
| o8 `clore` sans `ouverte = 0` | tuée | `test_ouvrir_ou_reprendre_apres_la_cloture…[pendant]` |
| o9 `reprendre` sans contrôle de période | tuée | idem |
| o10 `close_le IS NULL` retiré de l'`UPDATE` de `suspendre` | tuée | `test_les_ecritures_d_etat_filtrent_les_evaluations_closes[suspendre]` |
| o11 fin `<` devenue `<=` ; o12 fin décalée d'une heure | tuées | `test_evaluation_ouverte_jusqu_a_la_fin_de_date_fin` |
| o13 jour calculé en UTC au lieu de Paris | tuée | `test_ouvrir_aux_bornes_de_la_periode[premier-jour-minuit]` |
| o14 évaluation créée avant le refus hors période | tuée | `test_ouvrir_aux_bornes_de_la_periode[veille]` |
| o15 contrôle du fuseau d'`instant` retiré | tuée | `test_ouvrir_exige_un_instant_avec_fuseau` |
| o16 fenêtre non vérifiée au POST ; o17 au GET | tuées | `test_fermee_au_post_avec_un_champ_valable_rien_d_ecrit` ; `test_fermee_au_get_sans_noms_ni_identite` |
| p3 cascade `evaluations → participations` retirée de `schema.sql` ; p3c des deux chemins (participations seules) ; p3b les deux cascades | tuées | `test_les_deux_chemins…` ; `test_suppression_directe_d_une_evaluation_emporte_participations_et_reponses[neuve, depuis_v1, depuis_v3]` (EV2b) ; idem et `TestEvaluation` de la purge |
| c2 garde `/ev/` : plusieurs paramètres admis ; c3 contrôle positif retiré ; c4 « rien d'écrit » retiré ; c5 jeton non contrôlé dans l'espion ; c6 préfixe `/ev` non strict | tuées | `test_garde_csrf_evaluation_fautes_et_temoins` (témoin attendu) |
| c7 route réelle `/ev/` sans refus `INVALIDE` | tuée | `test_toute_route_post_verifie_le_csrf` |
| c1 garde `/e/` : clause « paramètre inconnu » retirée | tuée **par accident** | `KeyError: 'autre'` (`valeurs[nom]`), pas par une assertion |
| **c1c** même clause retirée, remplacement tolérant (`valeurs.get(nom, "1")`) | **survit** | — le témoin « `/e/` paramètre inconnu » n'appelle aucune vérification : il est fautif par la clause de l'espion, pas par celle des paramètres |
| **c1b** clause « `jeton` absent du chemin » retirée | **survit** | — aucun témoin sans `{jeton}` |
| x1 préfixe `-` non neutralisé ; x4 colonne d'identifiant au CSV ; x9 `QUOTE_MINIMAL` ; x10 sans BOM | tuées | `test_formule_neutralisee[suite_precision--]` ; `test_bom_point_virgule_guillemets_et_fins_de_ligne` (x4, x9, x10) |
| x5 `MAX_REPONSES_EXPORT` changé ; x5b borne non contrôlée | tuées | `test_valeurs_des_bornes` ; `test_borne_des_reponses_sans_remplacement` |
| x6 bandeau à `<=` ; x7 identifiant sur les fiches | tuées | `test_bandeau_petit_effectif[3-False]` ; `test_ni_date_ni_heure_ni_identifiant_sur_les_fiches` |
| x8 `MAX_LIGNES_TEXTE` non appliqué | tuée | `test_nombre_de_paragraphes_borne_par_texte_sans_remplacement` |

e9b (R8a2) n'a plus d'objet : `derniere_demi_journee` est retirée par EV1c, comme prévu au §11.3.

### 13.3 Verdicts

- **EV2b (45a9637) : acceptée.** Tests seulement ; la cascade des participations est gardée sur les trois bases construites par les scripts (p3c) ; le test « deux ordres » a disparu avec `derniere_demi_journee` (EV1c), sans perte.
- **EV5 (6ba0db5) : acceptée**, avec les décisions du §13.4 point 1.
- **EV3 (3f7ea56) : acceptée.** Relu : ordre jeton (404) → fenêtre (403) → champ signé → candidat → réponses → écriture ; champ signé unique exigé (400), `INVALIDE` → 403 avant toute lecture du candidat ; journal sans identifiant ; `no-store` et masquage `/ev/***` vérifiés par les tests de M45. Décisions du §13.4 point 2.
- **Garde CSRF `/ev/` (0b1571a, mon propre travail) : acceptée pour `/ev/`** (c2 à c7 tuées par le témoin attendu) ; **défaut confirmé dans la partie `/e/` antérieure** (c1b, c1c survivantes) : tâche **G2** (§13.5).
- **EV1c (7a7d235) : acceptée**, sous réserve de la réponse à Q79 (§13.6). Les 8 mutations o1 à o8 de la fiche et 11 de plus (o4b, o9 à o17) sont tuées.
- Menaces touchées (`docs/conception.md` §7, colonne « Test(s) associé(s) »), relues test par test : M38, M40, M43, M45 et la partie publique de M42 : **tous retrouvés** (`tests/routes/test_evaluation_publique.py`, `tests/modeles/test_evaluations.py`, `tests/services/test_fenetre.py`, `tests/test_db.py`, `tests/services/test_pdf_evaluation.py`, `tests/services/test_csv_evaluation.py`, `tests/securite/test_pdf_garde.py`, `tests/securite/test_journal_acces.py`, `tests/securite/test_entetes.py` pour le 408 de `/ev/` sur un vrai serveur, `tests/securite/test_csrf.py`) ; M41 : purge et cascade retrouvées. **Manquants, attendus** : tout ce qui est cité dans `tests/routes/test_evaluation_formateur.py` (M39, M41, M42, M43, M46, M47 ; EV4 et EV6) et `tests/routes/test_kiosque.py` pour les pages d'évaluation (M44, EV4). Colonne M43 mise à jour (cas d'EV2 et EV2b retirés par EV1c), M42 complétée (`MAX_LIGNES_TEXTE`, borne du CSV).

### 13.4 Décisions (une ligne de raison chacune)

1. **EV5.**
   - `MAX_LIGNES_TEXTE = 30`, ajouté hors consigne : **accepté.** → Défaut réel mesuré (82,8 s au pire cas, 3,81 s après), aucun texte perdu (lignes au-delà de la 29ᵉ réunies en un paragraphe), test de valeur et test sans remplacement (x8 tuée) ; l'agent devait l'écrire dans `docs/blocages.md` avant, il l'a signalé à la livraison (rappel, pas de règle nouvelle).
   - Borne du CSV : **EV6 contrôle `evaluations.nombre_reponses` contre `MAX_REPONSES_EXPORT` avant toute lecture des réponses, pour le PDF et pour le CSV (même 409), et `csv_evaluation.construire` refuse lui aussi au-delà (`ValueError`, comme le PDF), avec tests de valeur et sans remplacement.** → Le nombre de candidats par formation n'est pas borné ; une seule borne et un seul message pour les deux exports.
   - Emploi de `pdf._paragraphe`, `pdf._style`, `pdf._Marqueur`, `pdf._fabrique_canvas`, `pdf._enregistrer_police` : **accepté, sans renommage.** → Un seul chemin d'échappement (M40), gardé par `tests/securite/test_pdf_garde.py` ; renommer toucherait `app/services/pdf.py` (feuilles d'émargement) sans gain de sécurité ; toute modification future de `pdf.py` joue `tests/services/test_pdf_evaluation.py` (déjà dans la suite).
2. **EV3.**
   - Page « merci » pour tout jeton existant : **conservée.** → Elle ne montre ni nom, ni nombre, ni contenu, et n'apprend rien que `GET /ev/{jeton}` n'apprenne déjà (403 pour un jeton existant, 404 sinon) ; un candidat qui recharge la page après la clôture voit toujours son remerciement.
   - Bouton radio non décochable : comportement visible des candidats, **question Q80** (§13.6).
3. **Garde CSRF.** c1b et c1c survivent : les clauses « `jeton` absent » et « paramètre inconnu » de `_un_post_public_refuse` n'ont pas de témoin qui ne passe que par elles (règle « Chaque branche d'un détecteur … a un témoin fautif qui ne passe que par elle »). Tâche **G2** (§13.5), qui règle aussi SIM114 (`tests/securite/test_dependances.py:189`, deux branches qui ajoutent le même chemin). Constat écrit dans `docs/retours.md` : c1 n'était tuée que par une `KeyError`.
4. **EV1c.**
   - Formation entière reportée pendant l'ouverture : l'évaluation reste ouverte, y compris avant la nouvelle date de début (la date de début n'est contrôlée qu'à `ouvrir` et `reprendre`). Comportement dans le temps, visible des candidats : **question Q79** (§13.6) ; tâche **EV1d** si la recommandation est suivie. Possible en pratique : `formations.modifier` admet de nouvelles dates dès que les demi-journées (non émargées, donc déplaçables) restent dans les bornes.
   - `ResultatSuspension` (`SUSPENDUE`, `DEJA_SUSPENDUE`, `CLOSE`, `ABSENTE`) : **accepté.** → EV4 a besoin de distinguer « close » (409, message propre) de « déjà suspendue » (sans effet) ; « jamais ouverte » rangé avec « déjà suspendue » : même réponse à l'écran, aucune donnée en jeu.
   - `_sql_normalise` (espaces retirés autour de `(`, `)` et `,`) : **accepté, limite écrite.** → `ALTER TABLE … ADD COLUMN` recolle la colonne autrement ; la normalisation retirerait aussi un espace à l'intérieur d'une chaîne SQL (`'a, b'`), mais aucune chaîne du schéma n'en contient (relu : `'matin'`, `'apres_midi'`, `'qr'`, `'assiste'`, motifs `LIKE` et `GLOB`), et les contraintes sont surtout gardées par les insertions valides et invalides rejouées sur les quatre bases (o7a, o7b tuées). À revoir si une contrainte à chaîne avec virgule ou parenthèse est ajoutée.
   - `instant` avec fuseau obligatoire dans `ouvrir` : **accepté** (même règle qu'`evaluation_ouverte`, o15 tuée). `clore` garde un entier (secondes) : écart de forme sans effet, non corrigé.
   - Relevé pour EV4 : `ouvrir` sur une évaluation **déjà ouverte** hors période répond `HORS_PERIODE`, pas `DEJA_OUVERTE`. Sans effet (rien n'est écrit) ; la page d'EV4 relit l'état après tout refus et ne propose « Ouvrir » ou « Reprendre » que si l'évaluation n'est pas ouverte.
5. **Copies de mutation (EV2b).** `git archive <commit vérifié>` puis les fichiers de la tâche est la bonne méthode quand d'autres agents écrivent dans l'arbre : un `cp -a` aurait embarqué leur travail en cours. Précision proposée, **non ajoutée** à `CLAUDE.md` (accord du formateur requis), à la fin de la règle « Tout commit se fait par chemins explicites … » : « La copie de mutation part de `git archive <dernier commit vérifié>` (hash cité), à laquelle on ajoute seulement les fichiers de la tâche ; un `cp -a` de l'arbre n'est admis que si aucun autre agent n'y travaille, et le rapport le dit. → EV2b : copie faite par `git archive` pendant qu'EV3 et EV5 écrivaient dans l'arbre. »
6. **Règle des gardes qui parcourent les routes** (acceptée par le formateur, ajoutée à `CLAUDE.md` par la session principale, fe82c8a). Formulation juste ; une retouche proposée, **non appliquée** : « … relevées par recherche dans `tests/` (`grep -rn "outils.routes" tests/`), **en disant pour chacune si la tâche la modifie ou doit la laisser passer sans modification** ». → Une garde citée sans ce statut invite à l'adapter au code au lieu de corriger le code (la garde CSRF est faite pour échouer) ; la liste d'EV4 ci-dessous suit déjà cette forme.

### 13.5 Tâches correctives proposées (à présenter au formateur avant lancement)

| Tâche | Agent | Fichiers (et seulement eux) | Critère d'acceptation | Mutations (rejouées sur copie hors dépôt, témoin d'abord, `-rfEs`) | Ordre |
|---|---|---|---|---|---|
| **G2** — Témoins de la garde CSRF `/e/` | sonnet-developpeur (test de sécurité : pas Haiku) | `tests/securite/test_dependances.py` | Dans `test_garde_csrf_fautes_et_temoins` : le témoin « `/e/` paramètre inconnu » devient une route `/e/{jeton}/essai/{candidat_id}/{autre}` qui **vérifie correctement** (même vue que `route_verifiant`, paramètre `autre: str` ignoré) ; nouveau témoin « `/e/` sans `{jeton}` » : route `/e/essai/{candidat_id}` qui vérifie correctement avec `contexte_csrf.jeton` fixé dans la vue ; chacun attendu dans `fautes`, message d'assertion nommé. SIM114 réglé sans `noqa` : les deux branches publiques passent par une fonction `_publique_verifiee(application, route, contexte, monkeypatch) -> bool` (préfixe `/e/` puis `/ev/`, aucune autre). `ruff check --select SIM114` propre ; suite complète `-rs` | c1b (clause `jeton` retirée) → tuée par « sans `{jeton}` » seul ; c1c (clause « paramètre inconnu » retirée, `valeurs.get(nom, "1")`) → tuée par « paramètre inconnu » seul ; c2 à c7 du §13.2 rejouées, toujours tuées | parallèle à EV1d, EV3b et EV4 (fichier lu, non modifié par eux) |
| **EV1d** — Fermée avant le premier jour (si Q79 = recommandation) | sonnet-developpeur | `app/services/fenetre.py`, `tests/services/test_fenetre.py`, `tests/routes/test_evaluation_publique.py` | `evaluation_ouverte` : en plus, `maintenant ≥ date_debut 00:00 Paris` (UTC par `_debut_du_jour`, symétrique de `_fin_du_jour`) ; tests : `date_debut` 00:00 → ouvert, veille 23:59:59 → fermé, changement d'heure à la borne de début ; route : évaluation ouverte puis formation entière reportée (dates écrites en base) → GET et POST 403 page fermée sans noms ni écriture (tables entières), puis ouvert le nouveau premier jour à 00:00 sans action ; `enregistrer_reponse` inchangé (l'appelant vérifie la fenêtre, comme la fin) ; colonne M43 du §7 citée dans le rapport | d1 borne de début retirée ; d2 `≥` devenu `>` ; d3 borne calculée en UTC | avant EV4 (EV4 lit `evaluation_ouverte` pour l'état « accessible aux candidats ») |
| **EV3b** — Effacer une réponse cochée (si Q80 = recommandation) | sonnet-developpeur | `app/templates/evaluation/questionnaire.html`, `app/static/evaluation.js` (nouveau), `tests/routes/test_evaluation_publique.py` ; **avant de commencer**, relever par recherche dans `tests/` les gardes qui listent les fichiers statiques ou les `<script>` (`grep -rn "static\|<script" tests/`) et les ajouter à la liste ou s'arrêter | Sous chaque question à choix facultative, un bouton « Effacer » (`type="button"`, masqué sans JavaScript) qui décoche le groupe ; script servi par `'self'` (CSP inchangée), sans `eval`, sans `innerHTML`, sans réseau ; sans JavaScript, la page reste utilisable ; test : un `<script src="/static/evaluation.js">` unique, aucun gestionnaire en ligne (`onclick`) ; parcours navigateur ajouté à T13 | b1 script en ligne (CSP) ; b2 bouton de type `submit` | après EV1d (même fichier de tests) ; parallèle à EV4 |

### 13.6 Questions au formateur (posées à part, une par une, selon la règle « Une question au formateur qui fixe un comportement dans le temps … »)

- **Q79 — Formation reportée alors que l'évaluation est ouverte.** Exemple : formation prévue du 10 au 12 mars ; le 10 au matin, vous ouvrez l'évaluation ; un imprévu fait reporter toute la formation du 7 au 9 avril, et vous changez ses dates. Aujourd'hui (ce qui est livré), le QR reste valable sans interruption du 10 mars au 9 avril au soir : quelqu'un peut répondre le 20 mars, avant d'avoir suivi la formation. **Recommandation : l'évaluation est vue « fermée » par les candidats tant que le nouveau premier jour n'est pas arrivé, puis redevient accessible d'elle-même le 7 avril à 0 h, sans que vous ayez à cliquer ; votre page « Évaluation » l'indique (« Ouverte, accessible aux candidats à partir du 07/04 »).** Alternative : comme livré, l'évaluation reste accessible pendant tout le report, et c'est à vous de la suspendre.
- **Q80 — Une case cochée par erreur.** Exemple : à la question « H », facultative, un candidat touche « 2 » par erreur alors qu'il voulait ne pas répondre ; il peut choisir une autre note, mais ne peut plus revenir à « pas de réponse » (c'est le fonctionnement normal de ces boutons) : une note qu'il n'a pas voulu donner part dans les résultats. **Recommandation : un petit bouton « Effacer » sous chaque question, qui retire la case cochée ; le questionnaire reste celui de votre modèle, rien d'autre ne change.** Alternative : laisser tel quel ; le candidat choisit alors la note la plus proche de son avis.

### 13.7 Consignes EV4 (prêtes ; à lancer après la réponse à Q79 et, si elle suit la recommandation, après EV1d)

> Tâche EV4 du sprint Évaluation (projet `/home/user/formation`, branche `claude/eloquent-hypatia-dcynbl`). Lis `CLAUDE.md`, `docs/organisation.md`, puis `docs/evaluation.md` §1.3, §8.1 (D3), §11 et §13, et `docs/conception.md` §4 (routes 49 à 54) et §7 (M39, M41, M43, M44, M46, M47). Si G2 ou EV3b travaillent en même temps, ne touche pas à leurs fichiers.
>
> **Fichiers (et seulement eux ; liste relevée par recherche sur fe82c8a)** :
> - à écrire : `app/routes/evaluation_formateur.py` (déjà inclus par `app/routes/__init__.py`, ne pas toucher à ce dernier), `app/templates/formateur/evaluation.html` et `app/templates/formateur/evaluation_qr.html` (nouveaux), `app/templates/formateur/formation.html` (lien « Évaluation » seulement), `app/services/qr.py` (une fonction `url_evaluation(url_publique, jeton) -> str` = `f"{url_publique}/ev/{jeton}"`, rien d'autre) et `tests/services/test_qr.py`, `tests/routes/test_evaluation_formateur.py` (nouveau), `tests/routes/test_kiosque.py`, `tests/routes/conftest.py`, `tests/test_main.py` (`ROUTES_ATTENDUES`, `DONNEES_POST`, `IDS_QUELCONQUES` et les parcours de ce fichier), `tests/conftest.py` (seulement `INTERDITS_DANS_LES_JOURNAUX`, pour les textes distinctifs de tes tests) ;
> - **gardes qui parcourent les routes** (`grep -rn "outils.routes" tests/`), à **laisser passer sans les modifier** : `tests/securite/test_dependances.py` (CSRF de tout POST, accès F et K, méthodes GET et POST seules), `tests/securite/test_attente.py` (aucune route nouvelle n'appelle argon2), `tests/routes/test_auth.py` (aucune route asynchrone), `tests/routes/test_demi_journees.py` ; et `tests/securite/test_evaluation_garde.py` (seul le modèle écrit dans les tables de l'évaluation). Gardes que tu **modifies** : `tests/test_main.py` (ci-dessus). Si l'une des gardes à laisser échoue, c'est ton code qu'il faut corriger ; si tu penses que c'est la garde : arrêt et signalement dans `docs/blocages.md` avant toute modification.
> - Aucun fichier de `app/modeles/`, `app/services/` (hors `qr.py`), `app/securite/`, `app/schema.sql`, `app/db.py`. Tout autre fichier : arrêt et signalement dans `docs/blocages.md` avant.
>
> **Routes (toutes `def`, `dependencies=[Depends(formateur_requis)]`, et `Depends(verifier_csrf)` sur chaque POST ; `{formation_id}` = `Path(ge=1, le=2**63 - 1)` ; formation absente → 404)** :
> 1. 49 `GET /formateur/formations/{formation_id}/evaluation` : page « Évaluation ». États, calculés par `evaluations.lire_par_formation` et `fenetre.evaluation_ouverte` (aucune autre définition de la fenêtre) :
>    - **non ouverte** (aucune évaluation, ou `ouverte = 0` et jamais close) : bouton « Ouvrir l'évaluation » (ou « Reprendre » si l'évaluation existe : même route 50), période « du JJ/MM au JJ/MM » ; QR affiché seulement si l'évaluation existe ;
>    - **ouverte** : « Ouverte » (si EV1d : « Ouverte, accessible aux candidats à partir du JJ/MM » avant le premier jour), lien vers le QR, **nombre** de réponses seul (`nombre_reponses`), boutons « Suspendre », « Régénérer le QR », « Clore et voir les résultats » ;
>    - **suspendue** : « Suspendue », boutons « Reprendre », « Clore et voir les résultats » ;
>    - **terminée sans clôture** (`ouverte = 1` mais fin du dernier jour passée) : « Terminée », nombre seul, bouton « Clore et voir les résultats » seulement ;
>    - **close** : synthèse (`evaluation.synthese`), bandeau `MESSAGE_PETIT_EFFECTIF` si `nombre_reponses < SEUIL_PETIT_EFFECTIF`, puis une fiche par réponse dans l'ordre de `lister_reponses` (ordre des clés), sans date ni identifiant visible, chacune avec un formulaire « Supprimer cette réponse » ; ni « Ouvrir », ni « Reprendre », ni « Régénérer ».
>    Jamais, dans aucun état : un texte libre ou une note avant `close_le`, ni un nom de candidat lié à la participation (M39, M46).
> 2. 50 `POST …/evaluation/ouvrir` : `evaluations.ouvrir(base, id, horloge.maintenant())` ; `OUVERTE`, `DEJA_OUVERTE` → 303 vers la page ; `HORS_PERIODE` → 409, page réaffichée avec « L'évaluation s'ouvre pendant la formation, du JJ/MM au JJ/MM. » ; `CLOSE` → 409 « L'évaluation est close : elle ne peut plus être rouverte. » ; `ABSENTE` → 404. « Reprendre » emploie cette route (`reprendre` = `ouvrir`).
> 3. Nouvelle `POST …/evaluation/suspendre` : `evaluations.suspendre` ; `SUSPENDUE`, `DEJA_SUSPENDUE` → 303 ; `CLOSE` → 409 (même message que ci-dessus) ; `ABSENTE` → 404.
> 4. 51 `GET …/evaluation/qr` : page grand format, QR en `<img src="data:image/svg+xml;base64,…">` construit par `qr.svg(qr.url_evaluation(url_publique, jeton))` (CSP `img-src 'self' data:` inchangée ; **pas de route `.svg`** : le nombre de routes est fixé) et l'adresse en clair ; 404 si l'évaluation n'existe pas.
> 5. 52 `POST …/evaluation/qr/regenerer` : `regenerer_jeton` ; close → 409 ; absente → 404 ; sinon 303.
> 6. 53 `POST …/evaluation/clore` : case `confirmation=oui` exigée (même forme que `candidat_formulaire.html`) ; absente → 400, page réaffichée « Cochez la case pour confirmer la clôture. » sans rien écrire ; sinon `clore(base, id, int(horloge.maintenant().timestamp()))`, 303 ; déjà close → 303 sans effet (première date conservée) ; évaluation existante jamais ouverte → close (admis, §11.3) ; aucune évaluation → 409 « Aucune évaluation à clore. », rien de créé.
> 7. 54 `POST …/evaluation/reponses/{reponse_id}/supprimer` : `reponse_id` = `Path(pattern="^[0-9a-f]{32}$")` (un format invalide répond 422, comme les identifiants entiers des parcours de `tests/test_main.py`) ; case `confirmation=oui` exigée (400 sinon) ; seulement si close (sinon 409, rien d'écrit) ; `supprimer_reponse(base, id, bytes.fromhex(reponse_id))` filtrée par formation ; réponse d'une autre formation ou inconnue → 404, rien d'écrit ; la participation reste (le candidat ne répond pas à nouveau).
> Aucune route de réouverture après clôture. `ROUTES_ATTENDUES` passe de 48 à **55** (49 à 54 et `suspendre`), chaque entrée commentée comme les autres.
>
> **Tests (`tests/routes/test_evaluation_formateur.py`, `hygiene_sortie` active, textes distinctifs ajoutés à `INTERDITS_DANS_LES_JOURNAUX`)** : chaque état et ses boutons exacts ; avant `close_le`, aucune page formateur (49, 51, et les réponses 409 et 400) ne contient un texte libre ni une note distinctifs déjà enregistrés (M39) ; fin du dernier jour passée sans clôture → aucun contenu, bouton « Clore » seul (D3) ; `date_fin` reportée après clôture → toujours close, contenu visible, aucun bouton d'ouverture (M43) ; ouvrir après clôture → 409, table `evaluations` entière inchangée ; hors période → 409 avec le message, rien d'écrit ; suspendre puis reprendre → l'état suit et `/ev/{jeton}` répond 403 puis 200 ; régénérer après clôture → 409, jeton inchangé ; clore sans case → 400, rien d'écrit ; suppression : ligne absente, participation conservée, `reponse_id` d'une autre formation → 404 et table entière inchangée, avant clôture → 409 ; bandeau à 2 réponses, absent à 3 (M46) ; aucune page ne marque un candidat comme répondant (M46 : la liste des candidats de la page 10 et la page 49 sont identiques avant et après une réponse, hors nombre) ; pour **chaque** POST : sans jeton, jeton faux, jeton d'une autre session, `Origin` étranger → 403 sans modification (tables entières) (M47) ; `<script>alert(1)</script>` en remarque → échappé sur la synthèse et la fiche (M40). `tests/routes/test_kiosque.py` : en kiosque, GET 49 et 51 → 303 `/formateur/kiosque`, chaque POST → 403 ; non-blocage : cookie expiré, invalide, démesuré → 303 `/connexion` (M44). Route touchant un formulaire : lancer aussi `python3 -m pytest -m navigateur` (règle « Un test ne fabrique pas un en-tête que le navigateur calcule lui-même … ») et citer exécutés et sautés.
>
> **Mutations** (copie `git archive <ton commit>` hors dépôt, `python -m pytest -rfEs`, `app.__file__` relevé par la commande de test, témoin d'abord ; citer tuées et survivantes, et pour chaque tuée le test attendu) : f1 contenu affiché avant `close_le` ; f2 régénération acceptée après clôture ; f3 `verifier_csrf` retiré d'un POST (chacun des 6 tour à tour) ; f4 suppression sans filtre de formation ; f5 bandeau à `<=` ; f6 contenu affiché à fin de fenêtre sans clôture ; f7 `formateur_requis` remplacé par `session_quelconque` ; f8 « ouvrir » sans CSRF ; f9 « ouvrir » après clôture accepté (appel direct d'un `UPDATE` dans la route : doit aussi faire échouer `tests/securite/test_evaluation_garde.py`) ; f10 case de confirmation de la clôture non contrôlée ; f11 suppression admise avant clôture ; f12 bouton « Reprendre » proposé une fois close.
>
> **Contrôles avant de rendre** : suite complète `.venv/bin/python -m pytest -rs` (exécutés, réussis, sautés ; un sauté n'est pas vert) ; liste des routes protégées vérifiée (55) ; tout point hors liste écrit dans `docs/blocages.md` **avant** toute modification (règle « Un point hors liste qui ne bloque pas le reste de la tâche … ») ; commit `git add <tes fichiers>` puis `git commit -m "EV4 : page Évaluation du formateur" -- <tes fichiers>`. Relecture : R8c (fichiers de sécurité, mutations rejouées).

Ordonnancement révisé : **Q79, Q80** → **EV1d** (si Q79 suit la recommandation) → **EV4 ∥ G2 ∥ EV3b** (fichiers deux à deux disjoints : EV4 ne modifie ni `tests/securite/test_dependances.py` ni `tests/routes/test_evaluation_publique.py`) → **EV6** (avec la borne du CSV du §13.4 point 1, et `ROUTES_ATTENDUES` 57) → R8c.

### 13.8 Réponses du formateur à R8b (2026-12-26)

- **Q79** (posée à part) : « Fermée jusqu'au 7 avril » — recommandation suivie : formation entière reportée, évaluation vue fermée jusqu'au nouveau premier jour 0 h (Paris), puis de nouveau accessible d'elle-même. Règle métier de `CLAUDE.md` mise à jour. EV1d lancée.
- **Q80** : « Ajouter « Effacer » » — EV3b lancée après EV1d (fichier commun `test_evaluation_publique.py`).
- **G2** : accordée, lancée en parallèle d'EV1d (fichier disjoint).
- **Précisions de règles** (copies de mutation par `git archive` ; statut de chaque garde de routes) : acceptées, ajoutées à `CLAUDE.md`.
- Ordre : EV1d ∥ G2, puis EV4 ∥ EV3b (fichiers à vérifier disjoints au lancement), puis EV6, puis R8c.

## 14. Arbitrage du blocage EV3b : garde des scripts (opus-architecte, 2026-12-26, code de 2af3122)

### 14.1 Décision

- **Chemin : `app/static/js/evaluation.js`** (et non `app/static/evaluation.js` de la fiche 13.5). Pourquoi : `tests/securite/test_gabarits_formulaires.py` (`BLOC_SCRIPTS_AUTORISE`) n'admet que `/static/js/<nom>.js` ; c'est ma fiche qui était fausse.
- **Brouillons de l'agent relus et acceptés tels quels** (`questionnaire.html`, `evaluation.js` de la proposition hors dépôt). Pourquoi : le script n'emploie que `querySelectorAll`, `closest`, `hidden`, `addEventListener`, `checked` ; ni `eval`, ni `innerHTML`, ni réseau, ni stockage ; aucun gestionnaire en ligne ; le bouton est `type="button"`, `hidden` (la feuille de style force `[hidden] { display: none !important }`), sans `name` (jamais envoyé), absent du groupe « Je suis : » ; sans JavaScript la page est celle d'avant.
- **Garde appliquée par Opus** dans `tests/securite/test_gabarits_scripts.py` (test de sécurité), forme renforcée par rapport à la proposition. Pourquoi : la proposition ajoutait un test qui échoue tant que le script n'existe pas (la garde doit passer sur le dépôt actuel comme après EV3b) et ne contrôlait que ce seul nouveau script.

### 14.2 Garde (`tests/securite/test_gabarits_scripts.py`)

1. `SOURCES_PAR_GABARIT = {"evaluation/questionnaire.html": SOURCE_EVALUATION}` : une seule source admise par gabarit, `signature.js` partout ailleurs ; `fautes_gabarit(contenu, autorisee)` ; `source_autorisee(gabarit)` par chemin relatif (pas par nom de fichier). `test_gabarits_trouves` affirme que chaque clé existe (correspondance périmée refusée).
2. `scripts_statiques(dossier)` : tout fichier `.js` ou `.mjs` sous `app/static/`, sous-dossiers compris, extension sans égard à la casse ; `test_scripts_sans_api_dangereuse_ni_reseau` applique les interdits JavaScript existants à **chacun** (le nouveau script est contrôlé sans être nommé ; un script posé hors de `js/` aussi).
3. `sources_non_controlees(contenu, scripts)` et `test_toute_source_chargee_est_un_script_controle` : toute source chargée par un gabarit est un fichier de `scripts_statiques` (préfixe `/static/` exigé : une source relative à la page est refusée même si le nom coïncide).
4. Témoins dans `test_detecteurs`, un par branche : `evaluation.js` admis sur le questionnaire, refusé ailleurs ; `signature.js` et une autre source refusés sur le questionnaire ; script en ligne et `onclick` refusés sur le questionnaire ; source absente, externe, relative refusées, chemin `..` résolu admis ; parcours d'un dossier temporaire (sous-dossier, `.JS`, `.mjs`, `.css`, `.js.txt`, dossier nommé `i.js`).

### 14.3 Mutations (copie `git archive 2af3122` + garde, avec et sans les brouillons, hors dépôt ; `python -m pytest -rfEs` ; `app.__file__` contrôlé par un test passé à la même commande ; témoin d'abord)

Témoins : sans brouillons 162 passés (garde + `test_gabarits_formulaires.py`) ; avec brouillons 164 passés, 0 sauté ; `tests/securite/` complet avec brouillons : 1010 passés. **17 mutations, 17 tuées, toutes par une assertion** (message lu) :

| Mutation | Tuée par |
|---|---|
| g1 `autorisee` ignoré | `test_detecteurs`, `…gabarits[evaluation/questionnaire.html]` |
| g2 toutes les sources admises partout | `test_detecteurs` (« evaluation.js admis hors du questionnaire ») |
| g3 test des gabarits sans correspondance | `…gabarits[evaluation/questionnaire.html]` |
| g4 clé par nom de fichier seul | `test_gabarits_trouves` |
| g5 scripts contrôlés = `signature.js` seul | `test_toute_source_chargee…[evaluation/questionnaire.html]` |
| g6a/b/c parcours limité à `js/`, extension sensible à la casse, `rglob("*.js")` | `test_detecteurs` |
| g7 existence non contrôlée ; g8 préfixe non contrôlé | `test_detecteurs` |
| a1 `innerHTML`, a2 `fetch` dans `evaluation.js` | `test_scripts_sans_api…[js/evaluation.js]` |
| a3 `onclick` sur le bouton ; a4 questionnaire chargeant `signature.js` ; a5 script en ligne | `…gabarits[evaluation/questionnaire.html]` (a5 aussi `test_gabarits_formulaires.py`) |
| a6 `public/signer.html` chargeant `evaluation.js` | trois tests de `signer.html` |
| a7 `app/static/evaluation_bis.js` avec `eval` | `test_scripts_sans_api…[evaluation_bis.js]` |

Limite connue : g3 et g5 ne sont tuées qu'une fois le questionnaire chargeant `evaluation.js` (après EV3b) ; sur le dépôt actuel, aucun gabarit n'emploie encore la correspondance.

### 14.4 Fiche révisée d'EV3b (sonnet-developpeur ; reprend là où elle s'est arrêtée)

- **Fichiers (et seulement eux)** : `app/templates/evaluation/questionnaire.html` et `app/static/js/evaluation.js` (nouveau) : reprendre les brouillons de la proposition tels quels ; `tests/routes/test_evaluation_publique.py`. **Garde déjà faite : ne pas modifier `tests/securite/test_gabarits_scripts.py`** ; `tests/securite/test_gabarits_formulaires.py` à laisser passer sans modification (son échec actuel sur la route 51 vient d'EV4, entrée de `docs/blocages.md` d'EV4, pas d'EV3b).
- **Tests** (`test_evaluation_publique.py`) : remplacer les deux `"<script" not in …` (parcours, ligne ~103 ; M40, ligne ~475) : la page, en GET comme en 400, contient exactement une balise `<script`, et c'est `<script src="/static/js/evaluation.js" defer></script>` ; pour M40, le texte piège brut est absent et sa forme échappée présente. Nombre de boutons `data-effacer` = nombre de questions à choix du modèle (`evaluation.QUESTIONS` dont `choix` est non vide, compté par le code, pas recopié), chacun `type="button"` et `hidden`, sans `name` ; aucun dans le groupe « Je suis : ». `GET /static/js/evaluation.js` : 200 (ou 304), type `javascript`, corps identique au fichier ; CSP `script-src 'self'`, sans `unsafe-inline` ni `unsafe-eval`. Sans JavaScript (test hors navigateur) : un POST sans aucun champ d'une question à choix est accepté comme avant.
- **Mutations** (copie `git archive <ton commit>` hors dépôt, `python -m pytest -rfEs`, `app.__file__` relevé par la commande de test, témoin d'abord) : b1 script en ligne ; b2 bouton `type="submit"` ; b3 `hidden` retiré ; b4 bouton ajouté au groupe « Je suis : » ; b5 bouton avec `name` ; b6 questionnaire chargeant `signature.js` ; b7 `innerHTML` dans `evaluation.js` (doit être tuée par la garde) ; pour chaque tuée, le test et le message.
- **Navigateur** : formulaire touché, lancer `python3 -m pytest -m navigateur` et citer exécutés et sautés ; le parcours « cocher, Effacer, envoyer » en navigateur réel est ajouté par T13 (`tests/e2e/test_evaluation_navigateur.py`), pas par EV3b.
- **Contrôles avant de rendre** : suite complète `-rs` (exécutés, réussis, sautés) ; tout point hors liste dans `docs/blocages.md` avant modification ; commit `git add <tes fichiers>` puis `git commit -m "EV3b : bouton Effacer du questionnaire" -- <tes fichiers>`. Parallèle à EV4 (fichiers disjoints). Relecture : R8c.

## 15. Arbitrage du blocage EV4 : garde des actions de formulaire (opus-architecte, 2026-12-26, code de ad249a6 et travail en cours d'EV4)

### 15.1 Décision

- **Le 404 de la route 51 sans évaluation est voulu** (§13.7, point 4 : « 404 si l'évaluation n'existe pas ») : la garde doit créer l'évaluation, pas la route changer. Pourquoi : un QR pour une évaluation absente n'a pas de sens, et la route ne doit pas en créer une en GET.
- **Proposition d'EV4 acceptée sur le fond, appliquée sous une autre forme par Opus** dans `tests/securite/test_gabarits_formulaires.py` : appel direct de `evaluations.ouvrir` (modèle déjà commité), **pas** de `from tests.test_main import _evaluation_ouverte`. Pourquoi : `_evaluation_ouverte` n'existe que dans l'arbre d'EV4, non commité ; la garde aurait dépendu d'un commit à venir, et un test de sécurité ne doit pas dépendre d'une aide d'un autre fichier pour son état.
- **Horloge figée au premier jour de la formation** (`2027-01-11 13:00 UTC`). Pourquoi : l'état de la page 49 dépend de `maintenant` ; sans horloge figée, la garde rendrait la page « Terminée » (bouton « Clore » seul) dès le 13/01/2027 et cesserait de contrôler deux formulaires (mutation m5).
- **Contrôle positif ajouté** : si la route 49 existe dans l'application, les actions `…/evaluation/suspendre`, `…/qr/regenerer` et `…/clore` doivent figurer parmi les actions rendues. Pourquoi : sans lui, une évaluation créée mais suspendue, ou une horloge hors période, laisserait la garde passer en contrôlant moins de formulaires. La condition porte sur la route réelle ; sa disparition est détectée par `ROUTES_ATTENDUES` (`tests/test_main.py`). Elle passe sur le dépôt sans EV4 (route absente) ; à R8c, elle pourra devenir inconditionnelle.

### 15.2 Mutations (copie A = `git archive ad249a6` + garde ; copie B = A + fichiers en cours d'EV4, empreintes relevées ; `python -m pytest -rfEs` ; `app.__file__` contrôlé par un test passé à la même commande ; témoins d'abord)

Témoins : A 100 passés, B 106 passés, 0 sauté. Ancienne garde (ad249a6) sur B : échec 404 sur la route 51 (le blocage, reproduit). **6 mutations, 6 tuées par une assertion** : m1 action fautive du formulaire « Régénérer » de la page 49, m2 du formulaire « Suspendre » (`route_post_de … is not None`) ; m3 ouverture retirée (404 sur la route 51) ; m4 évaluation ouverte puis suspendue, m5 horloge après la fin de la formation (« page 49 ouverte non contrôlée ») ; m6 contrôle positif retiré + m1 (toujours tuée par `route_post_de`). Avant cet arbitrage, m1 et m2 étaient masquées par le 404.

EV4 a commité pendant l'arbitrage (e373a63, fichiers identiques à la copie B par empreintes SHA-256) ; `git archive e373a63` + garde : `tests/securite/` 1021 passés, 0 échec, 0 sauté (plus le test de vérification de la copie).

### 15.3 Pour EV4

`tests/securite/test_gabarits_formulaires.py` est fait : ne pas le modifier. `_evaluation_ouverte` reste dans `tests/test_main.py` pour ses propres tests ; la garde n'en dépend pas.

### 15.9 Report d'EV3b vers T13 (session principale, 2026-12-26, EV3b = 85fae9b)

La mutation « Effacer décoche tout le formulaire » n'est détectée que par l'essai jetable en navigateur. Le parcours permanent de T13 « cocher, Effacer, envoyer » vérifie que seules les cases du groupe du bouton sont décochées et que les autres réponses (dont « Je suis : ») restent cochées ; la mutation est rejouée sur ce parcours.

## 16. Relecture R8c (opus-architecte, 2026-12-26 ; G2 = a1c0e40, EV1d = 21495c1, garde des scripts = ad249a6, EV4 = e373a63, garde des actions = fcf06af, EV3b = 85fae9b, EV6 = b3e78eb ; dernier commit vérifié b3e78eb, aucun autre agent dans l'arbre)

### 16.1 Méthode et nombres

- Copie `r8c/temoin` = `git archive b3e78eb` + les deux fichiers de tests modifiés par R8c (`tests/securite/test_gabarits_formulaires.py`, `tests/routes/test_exports.py`, empreintes SHA-256 vérifiées identiques à l'arbre) ; une copie fraîche par mutation, remplacement unique vérifié (arrêt si le texte visé n'apparaît pas exactement une fois) ; `python -m pytest -rfEs -x` ; `app.__file__` écrit en fin de session par un greffon chargé par la commande même (`-p verif_app`) et contrôlé dans la copie pour chaque mutation (arrêt sinon).
- **Témoin d'abord** : 546 réussis, 0 sauté, 0 échec sur les 9 fichiers ciblés (`tests/routes/test_evaluation_formateur.py`, `tests/securite/test_gabarits_formulaires.py`, `tests/securite/test_dependances.py`, `tests/routes/test_evaluation_publique.py`, `tests/services/test_fenetre.py`, `tests/securite/test_gabarits_scripts.py`, `tests/services/test_csv_evaluation.py`, `tests/routes/test_exports.py`, `tests/routes/test_kiosque.py`).
- Suite complète sur l'état final : voir §16.9.

### 16.2 Arbitrages des deux blocages d'EV6

1. **Garde des actions de formulaire** (`tests/securite/test_gabarits_formulaires.py`, appliqué par Opus). Le 409 des exports avant clôture est voulu. Forme retenue : **deux passages** dans `test_les_actions_rendues_correspondent_a_des_routes_post_declarees`, par une aide `_parcourir_les_pages_f` :
   - passage « ouverte » (comme §15) : toute route F à 200, sauf les deux exports (`EXPORTS_EVALUATION`, chemins exacts) à **409, page HTML** (page 49 réaffichée, ses formulaires contrôlés) ; contrôle positif de la page 49 ouverte (« Suspendre », « Régénérer », « Clore ») **devenu inconditionnel** (la route 49 existe, §15.1) ;
   - passage « close », une réponse enregistrée : toute route F à 200 ; chaque export est un fichier du type exact, `attachment`, **non lu comme du HTML** (un texte libre peut y figurer brut) ; contrôle positif : exactement un formulaire « Supprimer cette réponse » (`…/reponses/[0-9a-f]{32}/supprimer`), « Suspendre » absent ; nombre d'exports rencontrés = 2 dans chaque passage (chemins périmés détectés) ;
   - seules les réponses `text/html` sont analysées (QR SVG, logo, feuilles PDF d'émargement : aucun formulaire).
   Défaut de la garde révélé par le second passage : `reponse_id` était typé par la règle `*_id` (entier) ; `VALEURS_DE_CHEMIN["reponse_id"] = "[0-9a-f]{32}"`, lue **avant** la règle `*_id`, avec témoins (clé admise ; entier, majuscules, 31 et 33 caractères refusés) et confrontation au motif de la route 54 (`IdReponse`, lu pour comparer seulement). Pourquoi : la proposition d'EV6 seule n'aurait jamais contrôlé la page close ni ses formulaires ; clore seulement aurait perdu l'état ouvert.
2. **Alias `_SEMAPHORE`** : **retiré.** Les 4 occurrences de `tests/routes/test_exports.py` passent à `exports.SEMAPHORE_EXPORT` (Opus) ; la ligne d'alias de `app/routes/exports.py` est retirée par **EV4b** (§16.5, sonnet-developpeur). Pas de test d'identité : un seul nom reste. Pourquoi : deux noms pour le sémaphore de M28 invitent à les désaligner (s2 ci-dessous) ; après le changement du test, l'alias est du code mort (s1 survit).

### 16.3 Mutations (52 jouées : 8 de la garde, 44 de relecture ; 49 tuées par une assertion, 3 survivantes expliquées)

| Mutation | Résultat | Tuée par (premier échec, message lu) |
|---|---|---|
| n1 action « Supprimer cette réponse » fautive (`…/supprime`) | tuée | garde, second passage (`route_post_de … is not None`) ; aussi `test_les_fiches_suivent_l_ordre_des_cles` (hors garde, n1b) |
| n2 export accepté avant clôture | tuée | garde, premier passage (`409 == 200`) |
| n3 `Content-Disposition: inline` ; n7 CSV servi `text/plain` | tuées | garde, second passage (`attachment`, type exact) |
| n4 `reponse_id` retiré de `VALEURS_DE_CHEMIN` ; n5 règle `*_id` remise avant la table | tuées | `test_route_post_de_temoins` |
| n6 pas de clôture avant le second passage | tuée | garde (`200` attendu, `409` reçu) |
| n8 action « Régénérer » fautive (m1 du §15, rejouée) | tuée | garde, premier passage |
| (n9 attribut ajouté après l'action) | sans objet | l'action reste exacte : pas une faute, écartée |
| g1 borne contrôlée par `len(lister_reponses(...))` (lecture avant refus) | tuée | `test_export_au_dela_de_la_borne_409_sans_lecture_ni_construction[pdf]` |
| g2 export avant clôture accepté | tuée | `test_export_avant_la_cloture_409_sans_lecture[ouverte-pdf]` |
| g3 `inline` ; g9 nom de fichier changé | tuées | `test_export_en_tetes_exacts_et_nom_sans_donnee[pdf]` |
| g4 sémaphore propre à l'évaluation | tuée | `test_semaphore_tenu_503_sans_lecture_puis_repasse[pdf]` |
| g5 borne du CSV retirée de `construire` | tuée | `test_borne_sans_remplacement` |
| g6 `>` devenu `>=` | tuée | `test_export_a_la_borne_exacte_accepte[pdf]` |
| g7 refus pour volume avec lecture des réponses (`avec_resultats` oublié) | tuée | `test_export_au_dela_de_la_borne_409_sans_lecture_ni_construction[pdf]` |
| g8 export CSV sous `contexte_session` au lieu de `formateur_requis` | tuée | `test_exports_fermes_hors_mode_normal[aucune-/connexion]` |
| f1 contenu lu et affiché avant `close_le` | tuée | `test_ouverte_nombre_seul_et_boutons` |
| f2 régénération admise après clôture (modèle) | tuée | `test_regenerer_apres_la_cloture_409_jeton_inchange` |
| f3 `verifier_csrf` retiré, **chacun des 5 POST** tour à tour (ouvrir, suspendre, régénérer, clore, supprimer) | 5 tuées | `test_post_sans_jeton_faux_d_une_autre_session_ou_origine_etrangere_403[<action>]` |
| f4 suppression sans filtre de formation (modèle) | tuée | `test_supprimer_une_reponse_d_une_autre_formation_ou_inconnue_404[autre_formation]` |
| f5 bandeau à `<=` | tuée | `test_bandeau_peu_de_reponses[3-False]` |
| f6 « terminée » traitée comme « close » | tuée | `test_terminee_sans_cloture_a_la_fin_du_dernier_jour[lendemain-0h]` |
| f7 page 49 sous `contexte_session` | tuée | `test_evaluation_fermee_en_kiosque_rien_d_ecrit` |
| f10 case de clôture ignorée ; f11 suppression avant clôture | tuées | `test_aucun_contenu_avant_la_cloture_sur_aucune_reponse_du_formateur` (premier échec ; les tests propres échouent aussi) |
| f12 « Reprendre » proposé une fois close | tuée | `test_close_synthese_et_fiches_sans_bouton_d_ouverture` |
| d1 borne de début retirée ; d2 `<=` devenu `<` ; d3 borne en UTC | tuées | `test_evaluation_fermee_avant_le_premier_jour_de_la_formation` |
| b2 `type="submit"` ; b3 `hidden` retiré ; b5 `name` ajouté | tuées | `test_un_bouton_effacer_masque_par_question_a_choix` |
| b7 `innerHTML` dans `evaluation.js` | tuée | `test_scripts_sans_api_dangereuse_ni_reseau[js/evaluation.js]` |
| **b8** « Effacer » décoche tout le formulaire | **survit** (attendu) | reportée à T13 (§15.9) : seul un navigateur exécute le script |
| c1b clause « `jeton` absent » retirée ; c1c clause « paramètre inconnu » retirée (G2) | tuées | `test_garde_csrf_fautes_et_temoins` (par assertion, plus par `KeyError`) |
| s2 émargement sur un `_SEMAPHORE` distinct | tuée | `tests/routes/test_exports.py::test_semaphore_tenu_503_sans_lecture_ni_construction` |
| **s1** alias distinct, inemployé | **survit** (attendu) | code mort : retrait par EV4b |

### 16.4 Verdicts (œil neuf)

- **G2 (a1c0e40) : acceptée.** c1b et c1c tuées par assertion ; SIM114 réglé par `_publique_verifiee`, préfixes `/e/` puis `/ev/` seuls.
- **EV1d (21495c1) : acceptée.** Borne de début symétrique de la fin (`_debut_du_jour`), seule définition de la fenêtre ; d1 à d3 tuées ; `enregistrer_reponse` inchangé, conforme.
- **Garde des scripts (ad249a6, mon travail) : acceptée.** g3 et g5 du §14.3 sont désormais exercées (le questionnaire charge `evaluation.js`) ; b7 tuée par elle.
- **EV4 (e373a63) : acceptée**, avec le point (a) ci-dessous (Q81, EV4b). 5 POST et non 6 : la fiche du §13.7 se trompait (point b).
- **Garde des actions (fcf06af, mon travail) : acceptée, étendue** (§16.2) : son contrôle positif conditionnel est levé, et elle ne voyait pas la page close.
- **EV3b (85fae9b) : acceptée**, b8 reportée à T13 (point c).
- **EV6 (b3e78eb) : acceptée** sous réserve d'EV4b (alias). Relu : ordre accès → formation → clôture → nombre (avant toute lecture) → sémaphore commun → lecture → construction ; le refus pour volume ne lit pas les réponses (`avec_resultats=False`, g7 tuée) ; après clôture le nombre ne peut que baisser, d'où l'absence de course entre le compte et la lecture ; GET sans corps, la borne du sémaphore ne peut être tenue par un corps lent (règle des bornes de concurrence) ; nom de fichier sans intitulé ; `no-store` par le middleware.
- **Menaces touchées** (`docs/conception.md` §7, colonne « Test(s) associé(s) »), relues test par test : M39, M41, M42, M43, M44, M46, M47 : **tous retrouvés** (noms de tests ajoutés à la colonne) ; « manquant » retiré de M42 ; M43 : borne de début ajoutée aux mesures, « si recommandation suivie » retiré ; M47 : « 5 POST », garde à deux passages. **Attendus, non manquants** : téléchargement et parcours en navigateur réel (T13).

### 16.5 Décisions (une ligne de raison chacune) et tâche corrective

- **(a)** Évaluation suspendue après la fin du dernier jour : « Reprendre » répond toujours 409 → bouton à retirer, **sous réserve de Q81** (comportement visible, posé à part). Pourquoi : un bouton qui ne peut jamais réussir trompe ; la règle (fermeture à la fin du dernier jour) ne change pas.
- **(b)** « chacun des 6 POST » : erreur de ma fiche ; il y en a 5, tous gardés (f3 ×5 tuées). Pas de correction de code.
- **(c)** b8 n'a qu'un essai jetable : report à T13 **accepté** ; T13 rejoue b8 sur son parcours permanent (§16.8). Pourquoi : le comportement n'existe que dans un navigateur.
- **(d)** Téléchargement en navigateur réel : **T13** (§16.8). Pourquoi : l'en-tête `Content-Disposition` est interprété par le navigateur (règle « Un test ne fabrique pas un en-tête que le navigateur calcule lui-même … »).
- **Précision de règle proposée** (retour d'EV6, `docs/retours.md`), **non ajoutée** à `CLAUDE.md` (accord du formateur requis), à la fin de la règle « Une fiche qui ajoute ou modifie une route liste aussi les gardes qui parcourent les routes … » : « … et, pour une route GET qui ne répond pas 200 dans tout état (409 avant clôture, 404 sans donnée), dit dans quel état chaque parcours doit la trouver ; un renommage relève l'ancien nom dans `tests/` avant d'être demandé. » → EV6 : exports à 409 dans la garde des actions ; `_SEMAPHORE` encore employé par `test_exports.py`.

**Tâche corrective EV4b** (à présenter au formateur ; partie « boutons » seulement si Q81 suit la recommandation, partie « alias » dans tous les cas) :

| Agent | Fichiers (et seulement eux) | Critère d'acceptation | Mutations (copie `git archive <ton commit>` hors dépôt, `python -m pytest -rfEs`, `app.__file__` relevé par la commande de test, témoin d'abord) |
|---|---|---|---|
| sonnet-developpeur | `app/routes/evaluation_formateur.py` (`_etat` seulement), `app/templates/formateur/evaluation.html`, `app/routes/exports.py` (ligne `_SEMAPHORE = SEMAPHORE_EXPORT` retirée, rien d'autre), `tests/routes/test_evaluation_formateur.py`. Gardes à **laisser passer sans modification** : `tests/securite/test_gabarits_formulaires.py` (horloge figée au premier jour : non concernée), `tests/test_main.py` (parcours), `tests/securite/test_dependances.py`, `tests/routes/test_kiosque.py`, `tests/routes/test_exports.py` (emploie déjà `SEMAPHORE_EXPORT`). Avant de commencer : `grep -rn "_SEMAPHORE\b\|routes_f\|ids_existants\|outils.routes" tests/ app/` ; tout autre fichier : arrêt et signalement dans `docs/blocages.md` avant | (1) Évaluation **suspendue** (`ouverte = 0`, non close) à partir du lendemain de `date_fin` 00:00 Paris : état « Terminée », nombre seul, seul formulaire « Clore et voir les résultats », aucun formulaire `…/ouvrir` ; la veille à 23:59:59 : « Suspendue », « Reprendre » et « Clore » ; `date_fin` reportée ensuite → « Suspendue » et « Reprendre » reviennent. (2) **Aucune évaluation** à partir du même instant : « Non ouverte », phrase « La période d'ouverture est passée : l'évaluation ne peut plus être ouverte. », aucun formulaire. (3) Côté « avant le premier jour » : inchangé (« Ouvrir » et « Reprendre » restent, leur 409 explique la période). (4) La date du jour à Paris reste calculée comme pour `a_venir` (aucune autre définition de la fenêtre que `fenetre.evaluation_ouverte` pour l'état « ouverte »). (5) Alias retiré, `grep -rn "exports._SEMAPHORE\|^_SEMAPHORE = SEMAPHORE_EXPORT" app/ tests/` vide. Suite complète `-rs` (exécutés, réussis, sautés) ; formulaire touché : `python3 -m pytest -m navigateur` cité | e1 suspendue après la fin rend « Reprendre » (comportement actuel) ; e2 jour calculé en UTC (tuée à minuit Paris en hiver) ; e3 comparaison `>=` au lieu de `>` sur `date_fin` (le dernier jour devient « Terminée ») ; e4 sans évaluation après la fin, « Ouvrir » rendu ; e5 `date_fin` reportée non relue (état figé) |

### 16.6 Question au formateur (posée à part, selon la règle « Une question au formateur qui fixe un comportement dans le temps … »)

- **Q81 — Après le dernier jour, une évaluation suspendue (ou jamais ouverte).** Exemple : formation du 11 au 12 janvier ; le 12 à 16 h vous cliquez « Suspendre » et oubliez de reprendre. Le 13, votre page « Évaluation » affiche « Suspendue » et un bouton « Reprendre » ; si vous cliquez, un message répond « L'évaluation s'ouvre pendant la formation, du 11/01 au 12/01. » et rien ne change (les candidats, eux, voient déjà l'évaluation fermée depuis le 13 à 0 h). **Recommandation : dès le lendemain du dernier jour, la page affiche « Terminée » et seulement « Clore et voir les résultats », comme pour une évaluation restée ouverte ; si vous reportez la date de fin, « Reprendre » revient. De même, une évaluation jamais ouverte n'affiche plus « Ouvrir » après le dernier jour, mais « La période d'ouverture est passée ».** Rien d'autre ne change : ni les réponses, ni la clôture, ni ce que voient les candidats. Alternative : laisser tel quel (le bouton reste, le message explique).

### 16.7 Consigne H15b (haiku-assistant ; parallèle à T13 et à EV4b : fichiers disjoints)

> Tâche H15b du sprint Évaluation (projet `/home/user/formation`, branche `claude/eloquent-hypatia-dcynbl`). Lis `CLAUDE.md` (en particulier les règles « Un tableau de messages du README (code, texte, que faire) nomme pour chaque texte la condition qui le produit et le composant qui répond … » et « Une commande du README qui applique un réglage est rejouée … »), `docs/organisation.md`, puis `docs/evaluation.md` §1.2, §1.3, §3, §8.1 (D6, D12), §11, §13.8 et §16. T13 (sonnet-testeur) et EV4b (sonnet-developpeur) travaillent en même temps sur d'autres fichiers ; ne touche pas aux leurs.
>
> **Fichier (et seulement lui)** : `README.md`. Fichiers RGPD : Opus relit le diff. Tout autre fichier (y compris un test ou un gabarit dont un texte te paraît faux) : arrêt et signalement dans `docs/blocages.md` avant toute modification.
>
> **À écrire** :
> 1. Nouvelle section **6.10 « Évaluation de la formation »** : où se trouve la page « Évaluation » (lien depuis la formation) ; ouvrir (seulement du premier au dernier jour), afficher le QR en salle, suspendre et reprendre autant de fois que voulu, régénérer le QR s'il a circulé hors de la salle ; ce que voit le candidat (choix de son nom, questionnaire, bouton « Effacer » sous chaque question à choix, une seule réponse, non modifiable ; page « fermée » avant l'ouverture, pendant une suspension et après le dernier jour ; formation reportée en entier : fermée jusqu'au nouveau premier jour) ; fermeture d'elle-même à la fin du dernier jour, date de fin reportée : ouverte jusqu'au nouveau dernier jour ; « Clore et voir les résultats », **définitif** ; pendant l'ouverture, le nombre de réponses seul, jamais les réponses ni qui a répondu ; après clôture : synthèse, bandeau si moins de 3 réponses, fiches, « Supprimer cette réponse » (la personne ne peut pas répondre à nouveau), téléchargements PDF et CSV (au plus 200 réponses) ; **papier en recours** (candidat sans téléphone : le formulaire papier habituel, que l'application ne saisit pas). Pour l'état après le dernier jour d'une évaluation suspendue, écris ce que dit la réponse du formateur à Q81 (§16.6) ; si elle n'est pas encore connue, arrête-toi à ce point et signale-le.
> 2. Section **9 (RGPD)** : rubrique « Évaluation » pour le registre des traitements : finalité (amélioration de la formation, Qualiopi), catégories (participation, réponses non rattachées au nom ; textes libres qui peuvent contenir des données que la mention invite à ne pas écrire), non-rattachement (le nom ne sert qu'à empêcher une seconde réponse), durée (5 ans après la fin de la formation, purge automatique), destinataires (le formateur seul ; PDF et CSV exportés : copies hors application, durée bornée à indiquer au registre). Reprends les textes de la mention (`app/templates/_mention_evaluation.html`) sans les reformuler.
> 3. Section **11.1 et 11.2** : rappel **copie de la base avant le premier lancement d'une version qui passe la base au schéma n° 5** (évaluation) : la base du Mac est en n° 3 ; après le lancement, la v1 (445b53b) refuse la base (« plus récente que l'application ») ; retour arrière = remettre la copie ; la copie contient des données personnelles, supprimée dès que la nouvelle version fonctionne (durée bornée, section 9). Ne modifie pas la procédure existante, ajoute ce rappel.
> 4. **Tableau des messages de l'évaluation** (dans 6.10, même forme que 10.9 : code, texte exact, **condition**, **composant qui répond**, que faire), relevé dans le code et non dans les documents : `app/routes/evaluation_publique.py` (404, 403 page fermée, 403 champ signé, 400 et ses messages, page expirée, 409 « déjà répondu »), `app/routes/evaluation_formateur.py` (`MESSAGE_*` : 409 hors période, close, régénération, export avant clôture, export trop volumineux, aucune à clore, pas encore close ; 400 des deux confirmations ; 503 de l'export), les gabarits `app/templates/evaluation/*.html` et `app/templates/formateur/evaluation.html`, et, pour 408 et 413 de `/ev/` et les pages d'erreur génériques, les middlewares dans l'ordre où `app/main.py` les ajoute (le dernier ajouté s'exécute à l'extérieur : `app/securite/journal_acces.py`, `entetes.py`, `hotes.py`, `attente.py`) et `Caddyfile.exemple` pour le frontal. **Chaque ligne est rejouée** par un essai jetable hors du dépôt (scratchpad, `TestClient` ou serveur lancé par les fixtures existantes, aucun fichier sous `tests/`) ; ton rapport cite pour chaque ligne la requête rejouée et le statut obtenu.
>
> **Contrôles avant de rendre** : suite complète `.venv/bin/python -m pytest -rs` (exécutés, réussis, sautés ; un sauté n'est pas vert) ; commit `git add README.md` puis `git commit -m "H15b : README, évaluation de la formation" -- README.md`. Rapport : sections écrites, tableau rejoué ligne par ligne, nombres, textes du code qui te paraissent à revoir (signalés, non modifiés). Relecture : Opus (diff).

### 16.8 Consigne T13 (sonnet-testeur ; parallèle à H15b et à EV4b)

> Tâche T13 du sprint Évaluation (projet `/home/user/formation`, branche `claude/eloquent-hypatia-dcynbl`). Lis `CLAUDE.md` (règles des tests en navigateur, des défauts constatés en navigateur, des mutations, `hygiene_e2e`, ressources statiques 200 ou 304), `docs/organisation.md`, puis `docs/evaluation.md` §1.2, §1.3, §9.6 (critère des 320 px), §13.7, §15.9 et §16, et `tests/e2e/conftest.py` (fixtures `site`, `page`, `chromium`, `connecter_en_mode_normal`, `hygiene_e2e`). Tu ne modifies pas le code applicatif. H15b et EV4b travaillent en même temps sur d'autres fichiers ; ne touche pas aux leurs. **Ne teste pas** l'état « après le dernier jour » d'une évaluation suspendue (modifié par EV4b selon Q81).
>
> **Fichier (et seulement lui)** : `tests/e2e/test_evaluation_navigateur.py` (nouveau, marqueur `navigateur` comme les autres fichiers de `tests/e2e/`). Une donnée, une fixture ou une constante à ajouter ailleurs (`tests/e2e/conftest.py`, `tests/conftest.py`) : arrêt et signalement dans `docs/blocages.md` avant. Les données de la formation sont créées par l'interface ou par le modèle sur la base de `site`, **aux dates du jour réel** (le serveur emploie l'heure réelle) ; les noms de candidats sont pris dans les constantes e2e existantes, pour que `hygiene_e2e` les contrôle.
>
> **Parcours (un test par point, navigateur réel, Chromium au moins)** :
> 1. **Téléphone 320 px** (contexte 320 × 640, `has_touch`, `is_mobile`) : le formateur ouvre l'évaluation par le bouton ; l'adresse est lue sur la page du QR (adresse en clair), jamais construite par le test ; sur le questionnaire : mention d'information en tête, `document.documentElement.scrollWidth <= 320`, chaque libellé de `.echelle` d'au moins 44 × 44 px ; choix du nom, réponses, envoi → page « merci » ; nouvelle visite et nouvel envoi avec le même nom → page « déjà répondu » ; aucun message de console « Content Security Policy ». Même contrôle des 320 px sur la synthèse et une fiche (page 49 close).
> 2. **Page fermée** : avant l'ouverture, pendant une suspension → page fermée **sans** liste de noms ; après « Reprendre » → questionnaire.
> 3. **Page expirée** : `csrf.DUREE_CHAMP_EVALUATION` abaissée à 2 s par `monkeypatch` avant le chargement (le serveur tourne dans le même processus), attente de 3 s, envoi → message « La page a expiré : vos réponses sont conservées, renvoyez le formulaire. », réponses toujours cochées et texte conservé ; second envoi accepté.
> 4. **Effacer** (§15.9) : cocher une note à une question facultative, une autre question, et « Je suis : » ; cliquer « Effacer » sous la première → seules ses cases sont décochées, les autres (dont le nom) restent cochées ; envoyer ; après clôture, la synthèse compte un « Sans réponse » de plus pour cette question. Sans JavaScript (contexte `java_script_enabled=False`) : aucun bouton « Effacer » visible, l'envoi fonctionne.
> 5. **Parcours formateur** : ouvrir → « Ouverte » ; suspendre → « Suspendue » ; reprendre → « Ouverte » ; « Clore » sans cocher la case → message « Cochez la case pour confirmer la clôture. », rien ne change ; avec la case → synthèse et fiches ; « Supprimer cette réponse » sans case puis avec case → la fiche disparaît ; aucun bouton « Reprendre » ni « Ouvrir » une fois close.
> 6. **Téléchargements** : avant clôture, aucun lien de téléchargement ; après clôture, `page.expect_download()` sur « Télécharger les résultats (PDF) » puis « (CSV) » : `suggested_filename` égal à `evaluation-formation-<id>.pdf` / `.csv`, contenu commençant par `%PDF-` / BOM UTF-8, URL de la page inchangée (le navigateur télécharge, il n'affiche pas).
> 7. **Kiosque** : en mode kiosque (comme `test_kiosque_navigateur.py`), l'adresse de la page « Évaluation » et celle d'un export mènent à la liste du kiosque, sans contenu de l'évaluation.
>
> **Mutations** (copie `git archive <ton commit>` hors dépôt, `python -m pytest -rfEs -m navigateur tests/e2e/test_evaluation_navigateur.py`, `app.__file__` relevé par la commande de test, **témoin d'abord**, résultat lu avant toute interprétation) : t1 = b8 (`groupe.querySelectorAll` → `document.querySelectorAll` dans `app/static/js/evaluation.js`) → parcours 4 ; t2 `bouton.hidden = false;` retiré → parcours 4 ; t3 `attachment` → `inline` → parcours 6 ; t4 `flex-wrap` retiré de `.echelle` dans `app/static/css/style.css` → parcours 1 ; t5 page fermée rendant la liste des noms (`fermee.html` reçoit le gabarit du questionnaire) → parcours 2. Pour chaque tuée, le test et le message.
>
> **Rapport** : exécutés, réussis, sautés (`-rs` ; Firefox et WebKit sautés ne sont pas verts) ; tout défaut constaté rapporté avec l'URL, l'ordre exact des actions, l'état de l'onglet et les événements reçus, rejoué sur un parcours neuf avant d'être signalé ; suite complète `-rs` à la fin ; commit `git add tests/e2e/test_evaluation_navigateur.py` puis `git commit -m "T13 : évaluation en navigateur réel" -- tests/e2e/test_evaluation_navigateur.py`. Relecture : R8.

Ordonnancement : **Q81** (réponse du formateur) → **EV4b ∥ H15b ∥ T13** (fichiers deux à deux disjoints : `app/` et `tests/routes/test_evaluation_formateur.py` / `README.md` / `tests/e2e/test_evaluation_navigateur.py` ; H15b s'arrête au point Q81 s'il n'est pas tranché) → LINT-4 → R8 (après M11) et validation du sprint.

### 16.9 Nombres (état final : b3e78eb + R8c)

Suite complète `.venv/bin/python -m pytest -rs` sur l'arbre : **3 761 exécutés, 3 748 réussis, 13 sautés, 0 échec** (sautés : Firefox et WebKit indisponibles, 12 ; Caddy et son image indisponibles, 1 ; aucun ne vise l'évaluation, Chromium a joué les tests navigateur). Les 13 sautés ne sont pas comptés comme verts. La garde des actions, rouge sur b3e78eb (blocage d'EV6), est verte.

### 16.10 Réponses du formateur à R8c (2026-12-26)

- **Q81** (posée à part) : « « Terminée » + Clore » — recommandation suivie : après le dernier jour, une évaluation suspendue affiche « Terminée » avec seulement « Clore et voir les résultats » (« Reprendre » revient si la date de fin est reportée) ; jamais ouverte : « La période d'ouverture est passée », sans bouton. EV4b complète (boutons et retrait de l'alias).
- **EV4b, H15b, T13** : lancement accordé, en parallèle.
- **Deux précisions de règles** (routes GET à état ; pages à états) : acceptées, ajoutées à `CLAUDE.md`.

### 16.11 Tâches correctives de fin de sprint (accord du formateur, 2026-12-26)

- **C1** (haiku-assistant) : D-T13-1, `overflow-wrap: anywhere` sur les textes libres de la synthèse (`app/static/css/style.css`), retrait du `xfail(strict=True)` de `test_synthese_320px_avec_une_adresse_web_en_remarque` (`tests/e2e/test_evaluation_navigateur.py`).
- **H15c** (haiku-assistant) : README, tableau 6.10 rejoué pour les états d'après le dernier jour (EV4b, 2154800), et lignes manquantes (403 du jeton de formulaire formateur, 409 export CSV avant clôture), chacune rejouée.
- **G3** (opus-architecte) : garde des actions de formulaire rendue aussi dans les états « suspendue » et « non ouverte » (entrée EV4b de `docs/blocages.md`), contrôle positif par état.
- Puis LINT-4 (haiku-lint), puis relecture R8d (opus-architecte : EV4b, H15b, T13, C1, H15c, G3).

## 17. G3 : garde des formulaires dans chaque état de la page « Évaluation » (opus-architecte, 2026-12-26, sur c069fbe ; accord du formateur §16.11)

### 17.1 États relevés (`app/routes/evaluation_formateur.py`, `_etat` ; gabarit `formateur/evaluation.html`)

| État (`_etat`) | Libellé « État : » | Actions de la page 49 (suffixes de `…/evaluation`, plus `/deconnexion`) |
|---|---|---|
| `periode_passee` (jamais ouverte, après le dernier jour) | Non ouverte | aucune |
| `non_ouverte` (jamais ouverte, avant ou pendant) | Non ouverte | `/ouvrir` (« Ouvrir l'évaluation ») |
| `ouverte` | Ouverte | `/suspendre`, `/qr/regenerer`, `/clore` |
| `a_venir` (ouverte, avant le premier jour) | Ouverte, accessible aux candidats à partir du jj/mm | mêmes qu'`ouverte` |
| `suspendue` | Suspendue | `/ouvrir` (« Reprendre »), `/clore` |
| `terminee` (non close, après le dernier jour) | Terminée | `/clore` |
| `close` | Close | `/reponses/{clé}/supprimer`, une par réponse |

`a_venir` a les formulaires d'`ouverte` mais il est rendu aussi : une condition du gabarit peut l'en séparer et son libellé diffère (une ligne de raison : la garde suit `_etat`, pas une lecture du gabarit qui pourrait changer). Les exports (55, 56) réaffichent la page 49 dans l'état présent (409) tant qu'elle n'est pas close : contrôlés de même.

### 17.2 Garde (`tests/securite/test_gabarits_formulaires.py`)

- `test_les_actions_rendues_correspondent_a_des_routes_post_declarees` : les deux parcours complets des pages F (ouverte, close) sont conservés ; en plus, la page 49 est rendue dans les sept états, dans l'ordre période passée, non ouverte, ouverte, à venir, suspendue, (reprise et une réponse), terminée, close. Horloge figée à chaque étape, client connecté à cet instant (une session ne survit pas à un saut de jours). Dans chaque état : chaque action est une route POST déclarée, ensemble **exact** (`ecarts_page_49` : manquantes, en trop, doublons), libellé exact de l'état rendu et libellé du bouton d'ouverture (`ecarts_etat_rendu`) ; à la fin, tous les états de `ACTIONS_PAGE_49` ont été visités.
- `test_ecarts_page_49_temoins`, `test_ecarts_etat_rendu_temoins` : témoin sain par état, puis un témoin fautif par branche (action retirée, action en trop même valide, doublon, clé de réponse étrangère, autre formation, état inconnu ; libellé absent, libellé d'un état voisin, libellé non rendu, bouton inversé ou absent).
- `test_etats_de_la_page_49_alignes_sur_l_application` : les états déclarés sont exactement les chaînes que `_etat` renvoie (AST, lecture de `app/` pour comparer seulement) ; un état ajouté à l'application échoue ici.
- Décision : contrôle **exact** et non « attendues présentes » (`<=`) comme en R8c ; pourquoi : m4, m5 et m7 (action valide en trop, ou en double) passaient le contrôle par inclusion.

### 17.3 Mutations (copie `git archive c069fbe` + le fichier de G3, hors dépôt, `…/scratchpad/g3/` ; `python -m pytest -rfEs` ; `app.__file__` vérifié dans la copie par un test de la même commande, arrêt sinon ; témoins d'abord)

Témoins : G3 non muté 109 passés (108 du fichier + le test d'origine), 0 sauté ; ancien fichier de c069fbe non muté 106 passés. 23 copies : 17 mutations jouées sur G3, toutes tuées ; 4 rejouées sur la garde de c069fbe (m1, m2, m4, m5), toutes survivantes ; 2 témoins.

| Mutation | G3 | Garde de c069fbe |
|---|---|---|
| m1 action fautive dans « Ouvrir l'évaluation » seul | tuée (non_ouverte, route non déclarée) | survit |
| m2 action fautive dans « Reprendre » seul | tuée (suspendue) | survit |
| m3 état « suspendue » retiré du parcours | tuée (état non visité) | — |
| m3b état « période passée » retiré du parcours | tuée (état non visité) | — |
| m4 « Suspendre » rendu aussi en `terminee` (action valide) | tuée (en trop) | survit |
| m5 « Ouvrir » rendu aussi en `periode_passee` (action valide) | tuée (en trop) | survit |
| m6 `_etat` renvoie un état nouveau | tuée (alignement) | — |
| m7 « Clore » rendu deux fois en `suspendue` | tuée (doublon) | — |
| m8 `veille` placée le premier jour (à venir rendu « Ouverte ») | tuée (libellé) ; avec d4, seul le témoin d4 échoue | — |
| m9 libellés « Reprendre » / « Ouvrir » inversés | tuée (bouton) ; avec d5, seul le témoin d5 échoue | — |
| d1 doublons ignorés ; d2 actions en trop ignorées ; d3 clés de réponse ignorées | tuées (témoins ; d3 aussi par le parcours close) | — |
| d4 libellé non comparé ; d5 bouton non comparé | tuées (témoins) | — |

m8 + d4 et m9 + d5 montrent que chaque branche nouvelle du contrôle d'état est la seule à tuer son cas (règle « Chaque branche d'un détecteur … »). Survivante : aucune.

### 17.4 Nombres

`tests/securite/test_gabarits_formulaires.py` : 108 passés (105 en c069fbe, +3 tests). `tests/securite/` en `-rs` : 1025 passés, 0 sauté (la suite complète est laissée à R8d). ruff : aucun défaut sur le fichier ; les trois écarts de format signalés par `ruff format --diff` sont antérieurs à G3. Aucun fichier de `app/` modifié.

## 18. Relecture R8d, fin du sprint (opus-architecte, 2026-12-26 ; EV4b = 2154800, H15b = bf4c59e, T13 = 2aa2e95, H15c = fc43ce1, C1 = 722b982, G3 = bb2dae6, LINT-4 = aaf0a49 ; dernier commit vérifié aaf0a49, aucun autre agent dans l'arbre)

### 18.1 Méthode et nombres

- Copies `…/scratchpad/r8d/copies/<id>` = `git archive aaf0a49` seul (tout le travail relu est commité) ; une copie fraîche par mutation, remplacement unique vérifié (arrêt sinon) ; `python -m pytest -rfEs` ; `app.__file__` contrôlé par un test ajouté à la commande même (`tests/test_zz_origine.py` de la copie), arrêt sinon. **Témoins d'abord** : `tests/routes/test_evaluation_formateur.py`, `tests/securite/test_gabarits_formulaires.py`, `tests/routes/test_kiosque.py`, `tests/test_main.py` : 360 réussis, 0 sauté ; `tests/e2e/test_evaluation_navigateur.py` : 10 réussis, 2 sautés (WebKit, Firefox : non verts).
- Suite complète sur aaf0a49 (arbre propre, avant mes écritures dans `docs/`) : `.venv/bin/python -m pytest -rs` : **3 784 exécutés, 3 769 réussis, 15 sautés, 0 échec** (14 : WebKit et Firefox indisponibles, dont 2 de T13 ; 1 : Caddy et son image indisponibles). `-m navigateur -rs` : **87 exécutés, 73 réussis, 14 sautés, 0 échec** (Chromium seul a joué). Les sautés ne sont pas comptés comme verts.

### 18.2 Mutations (16 jouées, 16 tuées par une assertion, aucune erreur de collecte)

| Mutation | Tuée par |
|---|---|
| e1 `periode_passee` testé après « suspendue » (« Reprendre » après la fin) | `test_suspendue_devient_terminee_apres_le_dernier_jour[lendemain-0h]`, `test_date_fin_reportee_fait_revenir_reprendre` |
| e2 jour calculé en UTC | 6 tests au lendemain 00:00 Paris (`test_terminee_sans_cloture…`, `test_jamais_ouverte_sans_bouton…`, `test_ouvrir_hors_periode_409…[lendemain]`, …) |
| e3 `>=` au lieu de `>` sur `date_fin` | 5 tests au dernier jour 23:59:59 |
| e4 jamais ouverte : toujours `non_ouverte` | 3 tests de route, `test_etats_de_la_page_49_alignes_sur_l_application`, la garde des actions |
| e5 `date_fin` figée (report non relu) | `test_date_fin_reportee_fait_revenir_reprendre`, `test_jamais_ouverte_date_fin_reportee_fait_revenir_ouvrir` |
| e6 phrase « La période d'ouverture est passée » retirée | `test_jamais_ouverte_sans_bouton_apres_le_dernier_jour[lendemain-0h]` |
| e7 « Reprendre » rendu en `terminee` | 2 tests de route, garde des actions (G3) |
| e8 « Clore » retiré en `terminee` | 2 tests de route, garde des actions (G3) |
| e9 `terminee` renvoyé comme `close` (contenu après la fin, sans clôture) | 8 tests dont `test_aucun_contenu_avant_la_cloture_sur_aucune_reponse_du_formateur`, `test_export_avant_la_cloture_409_sans_lecture[terminee-*]` |
| g3m1 action fautive dans « Ouvrir l'évaluation » seul ; g3m5 « Ouvrir » rendu en `periode_passee` ; g3n1 « Suspendre » et « Régénérer » absents en `a_venir` ; g3n2 « Clore » absent de la page réaffichée par un export refusé (409) | garde des actions (G3), chacune |
| c1 règle `overflow-wrap` de C1 retirée | `test_synthese_320px_avec_une_adresse_web_en_remarque` (`scrollWidth = 356`, Chromium) |
| t3 `attachment` → `inline` (export d'évaluation) | `test_telechargements_pdf_et_csv_apres_cloture_seulement` (en-tête reçu par Chromium) |

Œil neuf sur G3 : g3n1 et g3n2 sont nouvelles (l'état `a_venir` et la page 409 ne sont distingués que par G3). La garde ne visite « terminée » qu'à partir d'une évaluation ouverte : e1 lui échappe, mais la route la couvre (le calcul de l'état n'est pas l'objet de la garde, qui contrôle les formulaires de chaque état). Accepté.

### 18.3 Verdicts

- **EV4b (2154800) : acceptée.** `_etat` conforme à Q81 ; « ouverte » n'a qu'une définition (`fenetre.evaluation_ouverte`) ; rien n'est enregistré, un report de `date_fin` fait revenir les états d'avant ; ouverture refusée côté serveur après la fin (409, rien d'écrit). Alias `_SEMAPHORE` retiré, `grep` vide.
- **H15b (bf4c59e) : acceptée.** Tableau relevé dans le code, conditions et composants nommés ; rubrique du registre fidèle à la mention ; rappel de copie avant le schéma n° 5. Durée des exports d'évaluation : point 2 ci-dessous.
- **T13 (2aa2e95) : acceptée.** Adresses lues sur la page du QR, jamais construites ; téléchargements contrôlés par l'en-tête reçu par le navigateur ; kiosque sans contenu ni téléchargement ; t3 tuée ici. Écart (essai jetable sous `tests/e2e/` un instant) : point 4.
- **H15c (fc43ce1) : acceptée.** Les deux lignes d'après le dernier jour correspondent au gabarit et à `_etat` ; 403 du jeton de formulaire et 409 du CSV ajoutés.
- **C1 (722b982) : acceptée, avec une réserve** (point 1). c1 tuée.
- **G3 (bb2dae6, mon travail) : acceptée** (œil neuf ci-dessus).
- **LINT-4 (aaf0a49) : acceptée.** `ruff check` sans défaut ; points de forme : point 3.
- **Menaces touchées** (`docs/conception.md` §7, colonne « Test(s) associé(s) »), relues test par test : M37 à M47, **tous les tests cités retrouvés** dans la suite (recherche de chaque nom et de chaque fichier). Ajoutés : M43 (tests d'EV4b, garde G3, parcours T13 de la page fermée), M44 (parcours T13 du kiosque), M47 (G3, téléchargement T13 ; « T13 (attendu) » retiré). Aucun manquant.

### 18.4 Décisions (une ligne de raison chacune)

1. **C1, sélecteur `main > ul > li`** : trop large, **à remplacer par une classe** (fiche C1b, §18.6). Pourquoi : il touche aussi `.liste-noms` (liste publique et liste du kiosque, `ul` directement sous `main`) sans que personne l'ait choisi, et son commentaire « sans classe » est faux pour elles ; l'effet y est aujourd'hui bénin (un nom très long passe à la ligne), d'où l'acceptation de C1 en l'état. La cause est ma fiche (§16.11), qui limitait C1 à `style.css` : l'agent ne pouvait pas poser de classe.
2. **H15b, durée des exports d'évaluation « au plus tard à la date de suppression de la formation »** : **acceptée**. Pourquoi : c'est la borne déjà retenue pour les feuilles PDF (accord du formateur, 2026-12-17), les exports ne contiennent que des données purgées à cette date, et le formateur reste libre d'indiquer une durée plus courte au registre ; la règle (durée bornée, indiquée au registre) est respectée. Rien de visible ne change : pas de question.
3. **LINT-4** : (a) les deux `noqa: F401  (…)` de `tests/e2e/test_cloture_etape4_navigateur.py:20` et `:25` datent de 588a383 (2026-12-22), **antérieurs** à la règle des `noqa` (2026-12-23) et au sprint ; correction de forme dans C1b (deux lignes, commentaire seul). Pourquoi : la règle vaut pour tout `noqa` de `tests/`. (b) `ruff format --check` (97 fichiers) : **rien**, ni dans le sprint ni en tâche séparée pour l'instant. Pourquoi : aucune règle du projet n'exige ce format, le reformatage changerait 97 fichiers sans effet sur le comportement et entrerait en conflit avec toute tâche parallèle ; à reconsidérer seulement si le formateur le demande, dans une tâche seule, arbre sans autre agent.
4. **T13, essai jetable un instant sous `tests/e2e/`** : **pas de règle nouvelle**. Pourquoi : la règle « Un essai jetable … jamais sous `tests/` » couvre déjà ce cas, l'écart est sans conséquence (rien de joué ni de commité depuis `tests/`) ; la méthode à rappeler dans les consignes de sonnet-testeur : un essai qui a besoin des fixtures e2e se joue dans une copie `git archive`, où `tests/` n'appartient qu'à la copie.
5. **Lien « Afficher le QR code » dans l'état « Terminée »** (constaté à la relecture) : le lien reste proposé après le dernier jour alors que le QR ne mène qu'à la page fermée. Comportement visible : **Q82**, posée à part (§18.5). Pourquoi : même raisonnement que Q81 (un geste qui ne peut plus servir trompe), mais c'est au formateur de le dire.
6. **Précision de règle de G3** (`docs/retours.md`, contrôle exact par état) : **reste à présenter** au formateur (§18.7).

### 18.5 Question au formateur (posée à part, selon la règle « Une question au formateur qui fixe un comportement dans le temps … »)

- **Q82 — Le lien du QR code après le dernier jour.** Exemple : formation du 11 au 12 janvier, évaluation restée ouverte ou suspendue. Le 13, votre page « Évaluation » affiche « Terminée », le bouton « Clore et voir les résultats » et encore le lien « Afficher le QR code » ; si vous projetez ce QR, les candidats qui le scannent voient « L'évaluation est fermée. Adressez-vous au formateur. ». **Recommandation : ne plus afficher le lien dans l'état « Terminée »** (il revient si vous reportez la date de fin). Rien d'autre ne change : ni les réponses, ni la clôture, ni ce que voient les candidats. Alternative : laisser le lien.

### 18.6 Tâche corrective C1b (à présenter au formateur ; partie Q82 seulement si la recommandation est suivie)

| Agent | Fichiers (et seulement eux) | Critère d'acceptation | Mutations (copie `git archive <ton commit>` hors dépôt, `python -m pytest -rfEs`, `app.__file__` relevé par la commande de test, témoin d'abord) |
|---|---|---|---|
| sonnet-developpeur | `app/static/css/style.css` (règle de C1 seulement), `app/templates/formateur/evaluation.html` (classe `textes-libres` sur le `ul` des textes libres ; si Q82 : condition du lien du QR), `tests/routes/test_evaluation_formateur.py` (si Q82), `tests/e2e/test_cloture_etape4_navigateur.py` (lignes 20 et 25 : `# noqa: F401 - fixtures importées : telephone` et `# noqa: F401 - fixtures : formateur, suivi`, rien d'autre). Gardes à **laisser passer sans modification** : `tests/securite/test_gabarits_formulaires.py` (aucun formulaire ni libellé d'état ne change), `tests/test_main.py`, `tests/e2e/test_evaluation_navigateur.py` (`test_synthese_320px_avec_une_adresse_web_en_remarque` doit rester vert). Avant de commencer : `grep -rn "main > ul\|textes-libres\|Afficher le QR code" app/ tests/` ; tout autre fichier : arrêt et signalement dans `docs/blocages.md` avant | (1) `main > ul > li` n'existe plus ; `.textes-libres li { overflow-wrap: anywhere; }` ; aucune autre liste ne reçoit la règle. (2) Si Q82 : état « Terminée » sans lien `…/evaluation/qr` ; « Suspendue » la veille à 23:59:59 avec le lien ; `date_fin` reportée → lien revenu ; la route du QR elle-même inchangée. (3) Les deux `noqa` au format `# noqa: CODE - raison` ; `ruff check` sans défaut. Suite complète `-rs` et `-m navigateur -rs` (exécutés, réussis, sautés) | k1 classe retirée du gabarit → test 320 px ; k2 ancien sélecteur rétabli et classe retirée → un test (gabarit ou CSS) qui dit que la règle ne vise que `.textes-libres` ; si Q82 : k3 lien rendu en « Terminée » ; k4 lien retiré aussi en « Suspendue » |

### 18.7 Textes proposés pour `CLAUDE.md` (non ajoutés : accord du formateur requis)

- **Périmètre v2, point 7** (correction de fait) : remplacer « 7. Migration n° 4 du schéma, atteinte par les deux chemins (base neuve, base n° 3). » par « 7. Migrations n° 4 (tables de l'évaluation) et n° 5 (une évaluation close n'est jamais ouverte) du schéma, atteintes par tous les chemins (base neuve, bases n° 1, 3 et 4). » Pourquoi : la base est en n° 5 depuis EV1c, et `tests/test_db.py` (`base_evaluation`) éprouve les quatre chemins.
- **Précision de G3**, dans la règle « Une garde qui rend des pages à états … » : remplacer « avec un contrôle positif par état (les actions attendues sont présentes) » par « avec un contrôle par état des actions exactes (présentes, seules, une fois chacune), l'état rendu vérifié par son libellé, et les états visités confrontés à ceux que l'application définit ». Pourquoi : m4, m5 et m7 (§17.3) passaient le contrôle par inclusion.

### 18.8 Bilan du sprint Évaluation

**Périmètre v2** (`CLAUDE.md`), point par point :

1. Questionnaire figé, version 1 : `app/services/evaluation.py`, `CHECK (version_questionnaire = 1)`. **Couvert.**
2. Réponse non nominative : M39 (aucune colonne de candidat ni de date, `WITHOUT ROWID`, clé aléatoire, garde d'écriture). **Couvert.**
3. QR d'évaluation propre à la formation : M45 (table et préfixe distincts, jeton de 256 bits, journal masqué). **Couvert.**
4. Page « Évaluation », ouverture par le formateur, suspension, clôture, synthèse et fiches après clôture, suppression, exports PDF et CSV : EV4, EV4b, EV6, T13 (navigateur réel). **Couvert.**
5. Mention propre à l'évaluation, en tête du questionnaire : `_mention_evaluation.html`, contrôlée par T13 à 320 px. **Couvert.**
6. Purge : `tests/services/test_purge.py::TestEvaluation` (lignes et octets, fichier et WAL). **Couvert.**
7. Migration : n° 4 **et n° 5**, quatre chemins ; texte de `CLAUDE.md` à corriger (§18.7).

**Règles métier** : une réponse par candidat, non modifiable (M37) ; fermée tant que non ouverte, ouverture du premier au dernier jour, formation reportée fermée jusqu'au nouveau premier jour (Q79), suspension et reprise, fermeture à la fin du dernier jour, date de fin reportée, clôture définitive (M43, EV4b) ; contenu après clôture seulement, jamais la liste des répondants (M39, M46). **Conformes.**

**Sécurité et RGPD de l'évaluation** : réponse acceptée seulement ouverte et non close, une fois (contrôles relus dans la transaction d'insertion) ; jeton distinct ; textes libres validés, échappés, neutralisés dans le PDF et le CSV (M40) ; CSRF des 5 POST (M47) ; kiosque (M44) ; données collectées limitées à la participation et aux réponses ; rubrique du registre (H15b). **Conformes**, M37 à M47 avec leurs tests retrouvés.

**Reste avant la mise en ligne** (hors sprint) :
- R8 (revue de sécurité de mise en ligne) après la reprise de M11, en pause à la demande du formateur.
- Base légale du traitement à choisir et à inscrire au registre par le formateur (README section 9), pour l'émargement comme pour l'évaluation.
- Essais en navigateur réel sous Safari (WebKit) et Firefox : non faits ici (14 sautés) ; à jouer sur le Mac ou sur un téléphone avant la mise en ligne, en particulier le questionnaire à 320 px et les téléchargements.
- Q82 et C1b, si le formateur les accepte ; précisions de `CLAUDE.md` du §18.7.

### 18.9 Réponses du formateur à R8d (2026-12-26)

- **Q82** (posée à part) : « Cacher le lien » — recommandation suivie : le lien « Afficher le QR code » n'est plus proposé dans l'état « Terminée » ; il revient si la date de fin est reportée.
- **C1b** : lancement accordé (fiche §18.6, partie Q82 comprise).
- **CLAUDE.md, périmètre v2 point 7** : texte corrigé (migrations n° 4 et n° 5, tous les chemins).

## 19. Vérification R8e : C1b et état final du sprint Évaluation (opus-architecte, 2026-12-26 ; C1b = 09abeb1 ; dernier commit vérifié 09abeb1, aucun autre agent dans l'arbre)

### 19.1 C1b contre la fiche §18.6 et Q82 (§18.9)

- **Classe** : `main > ul > li` n'existe plus (`grep` vide dans `app/` et `tests/`) ; `.textes-libres li { overflow-wrap: anywhere; }` ; la classe n'est posée que sur le `ul` des textes libres de la synthèse (`evaluation.html:83`). Les listes de noms publique et du kiosque ne sont plus touchées. Nouveau test `test_retour_a_la_ligne_reserve_a_la_liste_des_textes_libres` (gabarit et feuille de style). **Conforme.**
- **Q82** : condition `existe and etat not in ("terminee", "close")` ; « Terminée » sans lien ni adresse `…/evaluation/qr`, « Suspendue » la veille et le dernier jour à 23:59:59 avec le lien, lien revenu après report de `date_fin` ; route du QR inchangée ; `periode_passee` sans lien (aucune évaluation enregistrée, `existe` faux). **Conforme.**
- **noqa** : les deux lignes de `tests/e2e/test_cloture_etape4_navigateur.py` au format `# noqa: F401 - raison` ; `ruff check --no-cache app tests` avec le ruff 0.17.8 de LINT-4 et `ruff.toml` du dépôt : « All checks passed! ». (Le ruff 0.16.9 de `/root/.local/bin`, plus ancien, signale 10 DTZ/I001 dans des fichiers que C1b ne touche pas : écart de version, pas de défaut nouveau.) **Conforme.**
- Gardes laissées passer sans modification : `tests/securite/test_gabarits_formulaires.py`, `tests/test_main.py`, `tests/e2e/test_evaluation_navigateur.py` (inchangés dans 09abeb1, verts). Seuls les 4 fichiers de la fiche sont modifiés.

### 19.2 Mutations (copies `…/scratchpad/r8e/copies/<id>` = `git archive 09abeb1`, remplacement unique vérifié, `python -m pytest -rfEs`, `app.__file__` contrôlé par `tests/test_zz_origine.py` de la copie)

Témoin d'abord (origine, `test_evaluation_formateur.py`, `test_gabarits_formulaires.py`, `test_evaluation_navigateur.py`) : **231 réussis, 2 sautés** (WebKit, Firefox : non verts), 0 échec.

| Mutation | Tuée par |
|---|---|
| k1 classe retirée du `ul` | `test_retour_a_la_ligne_reserve_a_la_liste_des_textes_libres`, `test_synthese_320px_avec_une_adresse_web_en_remarque` (Chromium) |
| k3 lien rendu en « Terminée » (ancienne condition `etat != "close"`) | `test_terminee_sans_cloture…[lendemain-0h]`, `test_suspendue_devient_terminee…[lendemain-0h]`, `test_date_fin_reportee_fait_revenir_reprendre` |
| k4 lien retiré aussi en « Suspendue » | `test_suspendue_reprendre_et_clore_seulement`, `test_suspendue_devient_terminee…[veille-du-premier-jour]` et `[dernier-jour-23h59m59]`, `test_date_fin_reportee_fait_revenir_reprendre` |

### 19.3 Suite complète sur 09abeb1

`.venv/bin/python -m pytest -rs` (arbre propre) : **3 785 exécutés, 3 770 réussis, 15 sautés, 0 échec** (14 : WebKit et Firefox indisponibles ; 1 : Caddy et son image indisponibles). Un test de plus qu'en R8d (le test de C1b). Les sautés ne sont pas comptés comme verts.

### 19.4 Verdict

**C1b (09abeb1) : acceptée. Sprint Évaluation (version 2) : accepté**, dernier commit vérifié **09abeb1**, à présenter à la validation du formateur. Pourquoi : les 7 points du périmètre v2, les règles métier de l'évaluation et les menaces M37 à M47 sont couverts (§18.8), la réserve de C1 et Q82 sont levées, et toutes les mutations jouées (16 en R8d, 3 ici) sont tuées.

### 19.5 Reste hors sprint, avant la mise en ligne

1. **M11 puis R8** (revue de sécurité de mise en ligne) : après « Reprendre M11 », en pause à la demande du formateur.
2. **Base légale** du traitement à choisir et à inscrire au registre par le formateur (README section 9), émargement et évaluation.
3. **Essais Safari (WebKit) et Firefox** en navigateur réel : non faits ici (14 sautés) ; sur le Mac ou un téléphone, en particulier le questionnaire à 320 px et les téléchargements.
4. **Copie de la base du Mac** avant le premier lancement en schéma n° 5 (la migration n° 4 puis n° 5 s'applique au démarrage) ; copie à durée bornée, indiquée au registre.
5. **Python 3.13 sur le Mac** : la suite n'a été jouée qu'ici (Linux, Python 3.13) ; installer et vérifier cette version sur le Mac avant le premier lancement.
