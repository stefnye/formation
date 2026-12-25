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
5. **EV3 ∥ EV5.** → EV5 ne touche ni routes, ni `app/securite/`, ni `tests/conftest.py`, ni `tests/test_main.py` (il emploie les constantes de test posées par EV1).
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
