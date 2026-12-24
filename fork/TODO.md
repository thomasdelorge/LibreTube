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

La colonne « Serveur » donne le point lié dans `TODO.md` de `libretube-server`. Chaque changement de l'app : patch dans `fork/`, `REVISION` augmentée (voir [README](README.md)).

## T-01 — Prochaine version de LibreTube

Après la v32.1 : reprendre les patchs qui ne s'appliquent plus, puis compléter la table de compatibilité du serveur.
