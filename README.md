# Radar

## Mode « pour moi seul » → Notion (ce fork)

`python -m app.solo` (commande par défaut de l'image Docker) : pas de Telegram, un seul profil écrit dans
`config/profil.json` (ignoré par git, à copier depuis `config/profil.exemple.json`). Du lundi au vendredi,
collecte à 7 h 15 puis, à 8 h, chaque offre retenue devient une page de la base Notion de suivi des candidatures :
Poste, Entreprise, Lien de l'offre, Statut « À postuler », et dans la page le récap (lieu, contrat, salaire,
pourquoi ça colle, note, source), la description, puis « Question à poser » / « Question que je peux recevoir ».
Une offre dont le lien est déjà dans la base n'est jamais recréée.

- Profil : `metier` + `autres` intitulés, `ville` (un simple nom, géocodé au démarrage) + `rayon`,
  `teletravail: true` pour ajouter les offres en télétravail complet partout en France (LinkedIn et Welcome to the Jungle,
  marquées « Télétravail complet · … », sans filtre de distance), `contrats`, `niveau` (`junior_confirme` = 0-5 ans),
  `mots`, `exclus`, `salaire`, `anglais`, `langues`, et `resume` : parcours, stack et attentes en quelques phrases,
  donnés à l'IA qui note les offres.
- Notion : crée une intégration interne (notion.so/profile/integrations), copie son jeton dans `NOTION_TOKEN`,
  puis partage la base avec elle (••• de la base → Connexions). Id de la base : `config/config.local.json` → `notion.base`.
  Au démarrage, le bot vérifie les propriétés et l'option de statut, et s'arrête avec un message clair s'il manque quelque chose.
- Essai tout de suite : `NOTION_TOKEN=… .venv/bin/python -m app.solo --maintenant` (une tournée, puis s'arrête).
- Note par l'IA : `MISTRAL_API_KEY` ou `ANTHROPIC_API_KEY` (facultatifs ; sans clé, tri par mots-clés).
- Sans ordinateur allumé : `.github/workflows/radar.yml` lance la tournée du lundi au vendredi à 6 h 15 UTC
  (GitHub Actions, branche par défaut seulement). Secrets du dépôt : `NOTION_TOKEN`, `NOTION_DATABASE_ID`,
  `PROFIL_JSON` (contenu de `config/profil.json`), et `ANTHROPIC_API_KEY` / `MISTRAL_API_KEY` si tu en as.
  La base SQLite passe d'une tournée à l'autre par le cache d'Actions. Lancement à la main : onglet Actions → Run workflow,
  ou `gh workflow run radar.yml`. Après un changement de profil : `gh secret set PROFIL_JSON < config/profil.json`.

## Bot Telegram d'origine


Bot Telegram dédié qui envoie aux amis de Gustave, du lundi au vendredi vers 8 h (et dès le lendemain de l'inscription, même le week-end), les 3 à 5 nouvelles
offres d'emploi qui collent le mieux à leur profil, chacune avec une ligne « pourquoi ».
Inspiration : github.com/MadsLorentzen/ai-job-search (fit scoring). Notes de test des sources : docs/.

- Inscription réservée : `/start` puis le code d'invitation (ou lien `https://t.me/NOM_DU_BOT?start=CODE`).
- Profil guidé dans Telegram : métier + 5 autres intitulés, ville + rayon, jusqu'à 4 autres villes, soit 5 villes pour 5 jours (chacune avec son
  rayon et son jour de la semaine : chaque ville n'est cherchée et envoyée que son jour, ex. Paris le lundi,
  Lyon le mercredi ; le rythme suit alors ces jours, dès le premier envoi), contrats, niveau d'expérience, salaire minimum, mots-clés, mots à éviter, niveau d'anglais, autres langues parlées (espagnol, allemand… avec le niveau).
- `/profil` modifier, `/stop` pause, `/reprendre`, `/supprimer` tout effacer, `/aide`.
- 7 h 15 : collecte LinkedIn sans compte (requêtes espacées de 15 s)
  + Indeed (API de l'appli mobile) + Welcome to the Jungle (index Algolia public) + HelloWork (page de recherche)
  + Profilculture (métiers de la culture, liste filtrée par région) + Emploi Culture Grand Est (flux RSS, seulement pour une ville du Grand Est)
  + Choisir le service public (offres de la fonction publique, par département) + Station F (start-up du campus),
  chaque site activable dans `config/config.json` (`actif`), une panne d'un site n'arrête pas les autres,
  dédoublonnage, filtre dur (contrat, mots à éviter, salaire, distance : lieu géocodé via geo.api.gouv.fr, écarté au-delà du rayon + 5 km), note 0-100 par l'IA : modèle local de la tour (Ollama) d'abord, puis Mistral jusqu'au 20/12/2026 puis Claude
  (date dans `config/config.json` → `ia.mistral_jusqu_au`), l'un relaie l'autre en cas d'échec, repli mots-clés sans clé.
- 8 h : envoi des offres retenues ; une offre déjà envoyée ne revient jamais ; si rien ne colle, un court « Rien pour toi ce matin ».

## Secrets (panneau Secrets du dashboard)

| Nom | Obligatoire | Où l'obtenir |
|---|---|---|
| `TELEGRAM_BOT_TOKEN` | oui | @BotFather → /newbot |
| `CODE_INVITATION` | oui | au choix |
| `FRANCE_TRAVAIL_CLIENT_ID` / `_SECRET` | non | francetravail.io, appli abonnée à « Offres d'emploi v2 » |
| `MISTRAL_API_KEY` | non | console.mistral.ai → API Keys (utilisée jusqu'au 20/12/2026) |
| `ANTHROPIC_API_KEY` | non | console.anthropic.com → API Keys (prend le relais ensuite, ou si Mistral échoue) |

## Réglages

`config/config.json` : heures de collecte et d'envoi, jours, seuils, nombre d'offres, délais LinkedIn, modèle Mistral.
`config/config.local.json` (ignoré par git, lu en plus de `config.json` et fusionné par-dessus) : ce qui est propre à une installation, à copier depuis `config/config.local.exemple.json` : `seuils_amis` (note minimale propre à un ami, par id Telegram) et `ia.local.url` (adresse de l'Ollama de la tour). Sans lui, le bot marche avec le seuil commun et sans IA locale (Mistral/Claude, sinon mots-clés).

## Développement

```
uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python -m unittest tests.test_logique
.venv/bin/python outils/essai.py "développeur web" Lyon "React,Node"   # tournée à blanc, sans Telegram
```

Données : volume Docker `donnees` (`/data/offres.sqlite`).

## Rythme et abonnés

Chaque ami choisit 1, 2, 3 ou 5 envois par semaine (dernière question, modifiable dans /profil) ; un envoi espacé regroupe les offres des jours sautés.

API locale pour le dashboard (seulement sur le Mac, `127.0.0.1:8796`) :
- `GET /abonnes` → `{actifs, abonnes:[{id, prenom, parSemaine, jours, etat, inscritLe, dernierEnvoi, offresRecues}]}` ; `etat` = actif | pause (par l'ami) | arrete (par Gustave) | inscription.
- `POST /abonnes/<id>/stop` (en-tête `X-R2D2: 1`) → met l'ami en pause et le prévient ; il peut relancer avec /reprendre.
