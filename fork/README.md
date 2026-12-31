# 🩹 Patchs du fork

Ce fork suit [LibreTube](https://github.com/libre-tube/LibreTube) : la dernière version officielle, plus les patchs de ce dossier. Rien d'autre n'est modifié dans l'app.

Pour les utilisateurs : [installer, synchroniser, ce qui change](TUTO.md).

| Patch | Ajout | Serveur requis |
| --- | --- | --- |
| `0001` | Âge maximal des vidéos du flux | non |
| `0002` | Balayer une vidéo pour la marquer comme vue | non |
| `0003` | Historique : lectures datées, temps passé, états Vue, En cours et Masquée | non |
| `0004` | Sauvegarde quotidienne et envoi des lectures | oui |
| `0005` | « Mon avis » : note et commentaires, avec ou sans moment de la vidéo | oui |
| `0006` | Transcript et résumé | oui |
| `0007` | Avis et commentaires gardés hors ligne | oui |
| `0008` | Envoi des lectures pendant la lecture, « vue » et « masquée » choisies sur le site | oui, 1.2 |
| `0009` | Icône d'état de synchronisation en haut à droite | oui |
| `0010` | Transcript et description à la lecture, avis proposé à la fin | oui, 1.2 |
| `0011` | Icônes transcript et résumé dans l'historique, modèle de résumé du serveur, onglet « Mes avis » | oui, 1.2 |
| `0012` | Abonnements synchronisés avec le serveur dans les deux sens, envoi du flux | oui, 1.4 |
| `0013` | Playlists et groupes d'abonnements synchronisés avec le serveur | oui, 1.4 |
| `0014` | Reprendre une vidéo commencée sur le site | oui, 1.8 |
| `0015` | « Mon avis et commentaires » et « Transcript et résumé » ouverts séparément | oui |
| `0016` | Commentaires du serveur en fils, privés ou publics, avec réponses | oui, 1.10 |
| `0017` | Note publique au choix, recommandations reçues et envoyées, vidéos aimées des autres | oui, 1.10.0-rc.7 |
| `0018` | Commentaires de l'instance sous la vidéo, avec mon emoji ; les menus ne gardent que « Transcript et résumé » | oui |
| `0019` | Emoji sous la vidéo (privé ou public), commentaires à la manière de YouTube ; plus de recommandation à un membre | oui, 1.10.0-rc.7 |
| `0020` | Corrections de revue : un emoji privé le reste, un renvoi modifié n'est pas perdu | oui |
| `0021` | Lecture par le serveur quand YouTube refuse le téléphone (informations ou flux) | oui, 1.10.0-rc.9 |
| `0022` | Photo des membres à côté de leurs messages | oui, 1.10.0-rc.13 (avant : l'initiale) |
| `0023` | Un nouveau commentaire ne joint plus le moment de la vidéo ; les moments déjà notés restent affichés | oui |
| `0024` | « Se connecter » au serveur avec un code validé sur le site, sans taper de jeton | oui, 1.10.0-rc.10 |
| `0025` | Les moments écrits dans un commentaire (`3:20`, `1:02:03`) ouvrent la vidéo à cet instant | non |

Le serveur est un projet à part, `thomasdelorge/libretube-server`. Son README contient la table de compatibilité avec les versions de l'app.

## 🚀 Publier

`fork-release.yml` tourne chaque jour. Il prend le dernier tag officiel, applique les patchs et publie `vX.Y-fork.N`, où `N` est le contenu de `REVISION`.

- **Nouvelle version de LibreTube** : rien à faire si les patchs s'appliquent.
- **Patch modifié** : augmenter `REVISION`, puis lancer le workflow ou attendre le lendemain.
- **Route du serveur ajoutée ou changée** : mettre à jour la table de compatibilité et `tests/test_contract.py` dans le dépôt du serveur.

## 🔧 Reprendre un patch en conflit

```sh
git worktree add ../LibreTube-src vX.Y   # le nouveau tag officiel
cd ../LibreTube-src
git am -3 ../LibreTube/fork/*.patch      # corriger, git add, git am --continue
git format-patch --zero-commit -N vX.Y -o /tmp/patches
```

Remplacer ensuite les fichiers de `fork/` en gardant leurs noms, puis vérifier avec `./gradlew assembleDebug`.

## 🧪 Essayer sur le T490

- Compiler avec le JDK de mise, pas celui du système (sans `javac`) : `JAVA_HOME=~/.local/share/mise/installs/java/temurin-21…`, et `sdk.dir=$HOME/android-sdk` dans `local.properties`.
- Le compte n'a pas accès à KVM : lancer l'émulateur dans Docker (image `emu-run` ; absente, en construire une sur `debian:trixie-slim` avec `libnss3 libx11-6 libx11-xcb1 libpulse0 libasound2t64 libgl1 libegl1 libdrm2 libgbm1 libxkbfile1 libxkbcommon0 libxcomposite1 libxcursor1 libxdamage1 libxi6 libxtst6 libxrandr2 libdbus-1-3 libsm6 libice6 libfontconfig1`, SDK monté en lecture seule), avec `--device /dev/kvm --group-add $(getent group kvm | cut -d: -f3) --network host`.
- `adb reverse tcp:8765 tcp:8765` pour joindre un serveur local.
- L'AVD `Pixel_4a` du T490 vise une image système absente (android-34) : en créer un avec `avdmanager` (image android-35) sous `ANDROID_AVD_HOME`. Après un `docker rm -f` de l'émulateur, supprimer les `*.lock` de l'AVD.
