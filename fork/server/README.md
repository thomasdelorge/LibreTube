# Serveur personnel du fork

Un petit serveur pour l'app de ce fork : il garde les sauvegardes, l'historique daté, les avis et les commentaires, et résume les vidéos. Un seul utilisateur, à garder sur un réseau privé (LAN ou VPN).

## Installer

Image : `ghcr.io/thomasdelorge/libretube-server` (`linux/amd64`, port 8000, uid 1000). Elle est construite à chaque changement de `fork/server/` sur `custom`.

| Variable | Rôle |
| --- | --- |
| `APP_TOKEN` | Obligatoire, 32 caractères au moins : `openssl rand -hex 32`. Le changer ferme aussi les sessions du navigateur |
| `OPENROUTER_API_KEY` | Pour les résumés. Sans elle, tout le reste marche. Mettre un plafond de dépense sur la clé |
| `TZ` | Fuseau des dates, par exemple `Europe/Paris` |

Tout est dans `/data`, qui doit appartenir à l'uid 1000 : `backend.db` (SQLite) et `backups/`. Le site doit être servi en HTTPS, sinon le navigateur refuse le cookie de connexion.

## Régler l'app

Réglages, « Sauvegarde et restauration », « Serveur personnel » : adresse, jeton, puis « Sauvegarder maintenant ».

- Ensuite, une sauvegarde part chaque jour et les lectures partent dès qu'il y a du réseau.
- Le modèle de résumé est un nom OpenRouter. Le changer vaut pour les prochains résumés ; « Refaire le résumé » remplace l'ancien.
- Bouton « Mon avis » sous le lecteur, ou appui long sur une vidéo : avis, commentaires (avec ou sans moment de la vidéo), résumé.
- Serveur injoignable : avis et commentaires restent sur le téléphone et partent à son retour.
- Historique de l'app :
  - **Vue** : lue jusqu'au bout (75 % au moins, et moins de 60 s restantes) ;
  - **En cours** : lue en partie ;
  - **Masquée** : marquée comme vue sans lecture.

## Le site

- **Journal** : calendrier, temps passé, chaînes les plus regardées.
- **Historique** : miniature grisée avec un œil barré = masquée, barre verte pleine = vue, barre rouge = en cours, au bon pourcentage.
- **Chaînes** : part de vidéos vues, en cours et masquées, temps mesuré par l'app, et contenu lu estimé avec les positions (compte aussi l'ancien historique).
- **Vidéo** : lecteur, avis et commentaires, chapitres, résumé, transcript. Un moment cliqué lance le lecteur à cet endroit.
- **Sauvegardes** : contenu de chaque sauvegarde (abonnements, groupes, playlists, réglages) et téléchargement. Les réglages qui ressemblent à un secret sont masqués.

## Restaurer

1. Sur le site, page « Sauvegardes », télécharger un fichier sur le téléphone.
2. Dans l'app : Réglages, « Sauvegarde et restauration », « Restaurer ».

L'adresse et le jeton du serveur ne sont pas dans la sauvegarde : les saisir à nouveau. Le temps passé n'y est pas non plus : il reste visible sur le site.

## Ce qui sort du réseau

- YouTube reçoit l'identifiant de la vidéo quand on demande un transcript ou un résumé, et à la première ouverture de sa page sur le site (chapitres).
- OpenRouter reçoit le titre, les chapitres et le transcript quand on demande un résumé. Jamais l'historique, les avis ni les commentaires.
- Le navigateur charge les vignettes depuis `i.ytimg.com` et les images des chaînes depuis `yt3.ggpht.com` et `yt3.googleusercontent.com`.
- Le lecteur (`youtube-nocookie.com`) n'est chargé qu'après un clic. YouTube voit alors l'adresse du site (sans la page) : il refuse de lire sans elle.

## Développer

```sh
uv sync
uv run pytest && uv run ruff check . && uv run ruff format --check .
APP_TOKEN=$(openssl rand -hex 32) DATA_DIR=/tmp/data uv run uvicorn app.main:app --reload
```

Les patchs `fork/0003` à `0007` contiennent la partie Android.
