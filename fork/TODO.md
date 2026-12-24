# TODO — app Android (fork)

Ce qui reste à faire dans l'app. Le serveur et le site ont leur liste : [libretube-server/TODO.md](https://github.com/thomasdelorge/libretube-server/blob/main/TODO.md).

## 📏 Règles

- Chaque point a un identifiant `T-NN`, propre à ce dépôt. Pour le cibler : « fais T-03 ».
- **Ajouter** (humain ou agent) : prendre le « prochain numéro », l'augmenter, ajouter une ligne au tableau et une section. Un agent y note ce qu'il remarque sans le faire.
- Un point se suffit à lui-même : besoin, ce qui existe déjà, critère de fin. Pas de secret ni d'adresse réelle.
- **Prendre** un point : passer son état à 🟡 En cours.
- **Finir** : supprimer la ligne et la section dans le commit qui règle le point, et citer `T-NN` dans son message. Un numéro ne resert jamais.
- Un point ajouté n'est pas une autorisation de le faire : un agent ne traite que les points qu'on lui désigne.

Prochain numéro : **T-11**

## 🗂️ Récap

| # | État | Titre | Serveur |
| --- | --- | --- | --- |
| T-01 | 🔵 À faire | Reprendre les patchs à la prochaine version de LibreTube | T-03 |
| T-02 | 🔵 À faire | Synchronisation pendant la lecture | T-05 |
| T-03 | 🔵 À faire | Icône d'état de synchronisation en haut à droite | T-06 |
| T-04 | 🔵 À faire | Demander avis et commentaire à la fin d'une vidéo | |
| T-05 | 🔵 À faire | Faire récupérer le transcript à la lecture | T-07 |
| T-06 | 🔵 À faire | Envoyer la description à l'ouverture d'une vidéo | T-08 |
| T-07 | 🔵 À faire | Onglet « Mes avis » avec recherche | T-09 |
| T-08 | 🔵 À faire | Appliquer les changements faits sur le site | T-12 |
| T-09 | 🔵 À faire | Repérer les vidéos avec transcript ou résumé | T-13 |
| T-10 | 🔵 À faire | Prendre les réglages du serveur | T-15 |

La colonne « Serveur » donne le point lié dans `TODO.md` de `libretube-server`. Chaque changement de l'app : patch dans `fork/`, `REVISION` augmentée (voir [README](README.md)).

## T-01 — Prochaine version de LibreTube

Après la v32.1 : reprendre les patchs qui ne s'appliquent plus, puis compléter la table de compatibilité du serveur.

## T-02 — Synchronisation pendant la lecture

Besoin : la lecture arrive sur le serveur toute seule, sans passer par les réglages.

- Aujourd'hui : la session est enregistrée sur le téléphone toutes les 10 s (`WatchSessionTracker`), mais `BackendSyncWorker.scheduleSessions()` n'est appelé qu'au changement de vidéo et à la fermeture du lecteur (patch `0004`). La sauvegarde complète est quotidienne.
- À faire : envoyer périodiquement pendant la lecture (ex. toutes les 30 à 60 s) et à la pause. `scheduleSessions` utilise `REPLACE` avec 30 s de délai : l'appeler plus souvent que cela repousserait l'envoi sans fin.
- Vérifier aussi ce qui ne part aujourd'hui qu'avec la sauvegarde complète (ex. « marquer comme vue »).
- Fini quand : une vidéo en cours apparaît sur le site en moins d'une minute, et hors ligne tout part au retour du réseau.

## T-03 — Icône d'état de synchronisation

En haut à droite, comme dans Immich : à jour, envoi en cours, en attente (hors ligne), erreur. Rien si aucun serveur n'est réglé.

- Sources : sessions non envoyées (`watchSessionDao().unsynced`), file des avis hors ligne (`Outbox`), date de la dernière sauvegarde (`Backend.LAST_BACKUP`).
- Un appui montre le détail (dernier envoi réussi, éléments en attente, message d'erreur) et permet de synchroniser.
- Fini quand : l'état change en coupant puis rétablissant le réseau.

## T-04 — Avis à la fin d'une vidéo

Quand une vidéo se termine, proposer la note et un commentaire (la feuille « Mon avis », `NotesSheet`).

- Ne pas bloquer : se ferme d'un geste.
- À régler avec Thomas : que faire avec la lecture automatique de la suivante, en plein écran, écran éteint ou en arrière-plan ; redemander ou non si la vidéo a déjà une note ; réglage pour désactiver.

## T-05 — Transcript à la lecture

La lecture d'une vidéo fait récupérer son transcript par le serveur, sans rien afficher ni ralentir la lecture.

- Existe : `GET /api/videos/{id}/transcript` (utilisé à la demande, patch `0006`).
- Une fois par vidéo. Le serveur injoignable ou sans transcript ne produit aucun message.

## T-06 — Description à l'ouverture

À l'ouverture d'une vidéo, envoyer au serveur sa description, que l'app a déjà chargée. Demande d'abord la route côté serveur (T-08 là-bas). Hors ligne : envoi au retour du réseau.

## T-07 — Onglet « Mes avis »

Un onglet qui liste les vidéos notées ou commentées, avec miniature, note et commentaires, comme la page Commentaires du site.

- Recherche par mot et `#tag`, facile à atteindre. Un appui ouvre la vidéo, au moment du commentaire s'il en a un.
- Demande d'abord la route côté serveur (T-09 là-bas). À prévoir : quoi montrer hors ligne.

## T-08 — Changements faits sur le site

Une vidéo marquée comme vue, masquée ou rétablie sur le site doit l'être aussi dans l'app.

- Aujourd'hui l'app ne fait qu'envoyer son historique : elle devra aussi lire les changements du serveur, à l'ouverture puis avec la synchronisation périodique (T-02). Route à faire d'abord côté serveur (T-12 là-bas).
- L'app déduit l'état des lectures mesurées et de la position (`WatchState`, patch `0003`) : le choix fait à la main doit l'emporter.
- Le changement le plus récent gagne, et une action faite hors ligne sur le téléphone n'est pas perdue.
- Fini quand : masquer sur le site masque dans l'app sans passer par les réglages.

## T-09 — Transcript et résumé visibles dans l'historique

Dans l'historique de l'app, une icône montre qu'une vidéo a un transcript, une autre qu'elle a un résumé.

- L'app ne le sait pas pour toute la liste : demande d'abord la route côté serveur (T-13 là-bas), lue avec la synchronisation (T-02).
- Garder la dernière réponse sur le téléphone pour l'afficher hors ligne. Sans serveur réglé : aucune icône.

## T-10 — Réglages du serveur

Le modèle de résumé se règle à un seul endroit, sur le serveur.

- Aujourd'hui l'app a son propre réglage (patch `0006`) et l'envoie avec chaque demande de résumé.
- À faire : retirer ce réglage, ou l'afficher et le modifier depuis le serveur. Route à faire d'abord côté serveur (T-15 là-bas).
