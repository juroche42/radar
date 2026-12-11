---
name: candidater
description: Prépare les candidatures des offres Notion en statut « À postuler » — un CV adapté à l'offre (template de base conservé, passe les filtres ATS) et une lettre de motivation courte, en PDF, déposés en haut de la page Notion de l'offre, puis un récap. À lancer avec /candidater.
disable-model-invocation: true
---

# /candidater

Pour chaque offre « À postuler » pas encore préparée : un CV et une lettre de motivation en PDF, déposés dans la
page Notion de l'offre, puis un récap. Tout se fait ici, avec le connecteur Notion ; aucune API payante.

## Fichiers (dossier `candidature/` à la racine du dépôt, ignoré par git : le dépôt est public)

| Fichier | Rôle |
|---|---|
| `cv-base.html` | CV de base. Le template à garder : ne jamais toucher au `<style>`, seulement au texte. |
| `lm-base.html` | Modèle de lettre (même en-tête que le CV), champs `{{…}}` à remplir. |
| `faits.md` | Faits vérifiés en plus du CV. |
| `polices/` | Source Sans 3 en TrueType (nécessaire pour l'ATS). |

Script : `.claude/skills/candidater/rendre.py` (`pdf`, `couverture`, `envoyer`, voir son en-tête).
Si `candidature/` ou un de ces fichiers manque, s'arrêter et le dire : rien n'est inventé à la place.

**Seules sources de vérité : `cv-base.html` et `faits.md`.** Aucune compétence, techno, chiffre, méthode ou
expérience qui n'y figure pas n'entre dans un CV ou une lettre, même si l'offre la demande. Une techno en
« Notions » ne passe jamais en « Maîtrisés ».

## 1. Trouver les offres

1. Lire l'id de la base dans `config/config.local.json` → `notion.base`, puis `notion-fetch` dessus pour obtenir
   l'URL `collection://…` de sa source de données.
2. Si la propriété case à cocher **« Dossier prêt »** n'existe pas, l'ajouter
   (`notion-update-data-source`, `ADD COLUMN "Dossier prêt" CHECKBOX`).
3. Requête SQL : `Statut = 'À postuler'` et `"Dossier prêt"` différent de `'__YES__'`, triée par `createdTime`.
   Aucune offre : le dire en une ligne et s'arrêter.
4. `notion-fetch` chaque page : intitulé, entreprise, lien, récap, description. Si la page contient déjà une
   section `## Candidature`, c'est une reprise après échec : compléter ce qui manque, ne rien mettre en double.
   Description absente ou coupée : lire l'offre via son « Lien de l'offre » (agent `web-fetch`) ; si elle reste
   introuvable, traiter avec ce qu'il y a et le signaler.

Avant de rédiger, noter pour le récap, pour chaque offre :
- **Doublon** : même intitulé (ou presque) et même description qu'une autre offre de la liste. Les deux sont traitées.
- **Écarts** : années d'expérience demandées au-dessus de ~4 ans, stack principale hors des technos maîtrisées
  (Java, .NET…), langue, diplôme, mots-clés demandés absents des sources de vérité.
- **Langue** de l'offre : français ou anglais.

Toutes les offres sont traitées, même avec des écarts.

## 2. Dossier de travail

```bash
T=$(mktemp -d) && ln -s "$PWD/candidature/polices" "$T/polices"
```
Une paire par offre : `$T/<n>-cv.html`, `$T/<n>-lm.html`, rendus en `$T/<n>/CV Jules Roche.pdf` et
`$T/<n>/LM Jules Roche.pdf`. Tout est supprimé à la fin : seule la copie dans Notion reste.

## 3. Le CV (copie de `cv-base.html`)

But : que l'ATS et le recruteur retrouvent les mots de l'offre, sans rien inventer.

- **Titre** (`.titre`) : l'intitulé de l'offre, nettoyé (sans H/F, CDI, lieu, entreprise), limité aux technos
  maîtrisées. Ex. « Développeur Full Stack Java / React » → « Développeur Full Stack React ».
- **Profil personnel** : 2 à 3 lignes réécrites pour ce poste : intitulé visé, ~4 ans d'expérience, la stack de
  l'offre que Jules maîtrise, un lien avec le domaine si c'est vrai (SaaS, données, IA…). Formation : reprendre
  exactement celle de la section Formation.
- **Compétences** : mettre en tête de chaque ligne les technos que l'offre cite ; écrire comme l'offre écrit
  (« NestJS » et non « Nest.js », « React » et non « React.js ») ; ajouter à une ligne une techno attestée ailleurs
  dans les sources (ex. Express, pgvector, OpenTelemetry) si l'offre la cite. Garder les 6 lignes.
- **Expériences** : garder les deux postes, leurs dates et lieux. Mettre en premier les puces qui répondent aux
  missions de l'offre. Reformuler une puce avec le vocabulaire de l'offre seulement si le sens reste vrai (garder
  les chiffres). Raccourcir ou retirer une puce peu utile si la page déborde. Pilules « Stack » : réordonner,
  mêmes orthographes que l'offre, rien d'ajouté qui ne soit pas dans les sources pour ce poste.
- **Projets** : les deux, le plus pertinent pour l'offre en premier.
- **Formation, intérêts, en-tête** : inchangés.
- **Offre en anglais** : tout le CV en anglais (Profile, Skills : Proficient / Familiar / Frameworks & libraries /
  Tools / Soft skills / Languages, Professional experience, Personal projects, Education, Interests ;
  « Driving licence B » ; `<html lang="en">`).
- Garder la structure HTML (mêmes classes, mêmes éléments) : seul le texte et l'ordre des `li`/`tr` changent.

## 4. La lettre (copie de `lm-base.html`)

- Remplir tous les `{{…}}`. Titre de l'en-tête = titre du CV. Date du jour (« le 11 décembre 2026 »).
- **~250 mots** pour les 3 paragraphes (200 à 300), ton direct et professionnel :
  1. Pourquoi eux : un élément précis de l'offre (produit, domaine, mission, enjeu technique), pas de compliment vague.
  2. Ce que Jules apporte : 2 ou 3 faits concrets du CV, chiffrés si possible, reliés aux missions de l'offre.
  3. Disponibilité et proposition d'un échange.
- Pas de formules creuses (« dynamique et motivé », « passionné depuis toujours »), pas de redite du CV ligne à ligne.
- Expérience demandée supérieure : ne jamais prétendre l'avoir ; mettre en avant l'autonomie réelle (seul
  développeur d'un SaaS en production).
- « Madame, Monsieur, » sauf si l'offre nomme le recruteur. Offre en anglais : lettre en anglais
  (« Dear Hiring Manager, », « Kind regards, »).

## 5. Rendu et contrôles

```bash
python3 .claude/skills/candidater/rendre.py pdf "$T/1-cv.html" "$T/1/CV Jules Roche.pdf"
python3 .claude/skills/candidater/rendre.py pdf "$T/1-lm.html" "$T/1/LM Jules Roche.pdf"
python3 .claude/skills/candidater/rendre.py couverture "$T/1/CV Jules Roche.pdf" "<mots-clés de l'offre, séparés par des virgules>"
```
- `pdf` doit finir sans « PROBLÈME » (une page, pas de champ oublié, police TrueType, texte extractible).
  Sinon corriger le HTML et recommencer.
- `couverture` : les mots-clés techniques et métier de l'offre (8 à 15). Un mot absent mais vrai d'après les
  sources doit être ajouté au CV ; un mot absent des sources reste absent et va dans le récap.
- Relire le texte extrait (`pdftotext`) du CV et de la lettre : aucune affirmation hors des sources.

## 6. Dépôt dans Notion (pour chaque offre)

1. Pour chaque PDF : `notion-create-file-upload` (`filename` : `CV Jules Roche.pdf` ou `LM Jules Roche.pdf`),
   puis `python3 .claude/skills/candidater/rendre.py envoyer "<upload_url>" "<pdf>" '<upload_headers en JSON>'`
   (doit répondre `"status":"uploaded"`). Garder `markdown_source` (`file-upload://…`). Notion renomme le fichier
   en `CV_Jules_Roche.pdf` : c'est normal. L'URL d'upload expire au bout de ~15 min : envoyer aussitôt.
2. `notion-update-page`, `insert_content`, `allow_async: false`, position `before_content` avec l'ancre
   `## Récap de l'offre` (si l'ancre manque : position `start`), contenu — balise `<file>` (bloc compact),
   pas le `<pdf>` de `suggested_markdown` (grand aperçu qui repousse le récap) :
   ```
   ## Candidature
   <file source="file-upload://<id du CV>" />
   <file source="file-upload://<id de la lettre>" />
   ```
3. `notion-update-page`, `update_properties` : `{"Dossier prêt": "__YES__"}`. Statut inchangé (« À postuler »).

Une offre qui échoue (rendu, envoi) n'est pas cochée ; passer à la suivante et le dire dans le récap.

## 7. Fin

`rm -rf "$T"`, puis le récap en un tableau (une ligne par offre) :
Offre (lien vers la page Notion) · Langue · Couverture mots-clés (ex. 11/13) · Absents non attestés · Alertes.
Sous le tableau :
- les doublons et les écarts importants (expérience, stack) en une ligne chacun ;
- les mots-clés absents qui reviennent dans plusieurs offres : à ajouter à `candidature/faits.md` s'ils sont vrais ;
- les offres en échec et pourquoi.
