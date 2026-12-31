# 📱 Utiliser le fork Android de LibreTube

Installer l'app, la connecter à un serveur pour la synchronisation, et voir ce qu'elle ajoute à LibreTube.

**Synchronisation** : Paramètres → Sauvegarde et restauration → Serveur personnel → **Adresse**, puis **Se connecter**.

## 🚀 Installer

> ⚠️ L'app officielle doit être désinstallée avant (la signature diffère), ce qui efface ses données. Dans l'app officielle : Paramètres → Sauvegarde et restauration → **Sauvegarder**.

1. Télécharger `app-release.apk` de la [dernière version](https://github.com/thomasdelorge/LibreTube/releases/latest), sur le téléphone.
2. Ouvrir le fichier et autoriser l'installation.
3. Retrouver ses données : Paramètres → Sauvegarde et restauration → **Restaurer**.

Les mises à jour se font de la même façon : installer le nouvel APK par-dessus.

## 🔗 Se connecter pour la synchronisation

Il faut un [libretube-server](https://github.com/thomasdelorge/libretube-server) et un compte dessus, créé par son propriétaire. Sans serveur, l'app marche quand même.

1. Dans l'app : Paramètres → **Sauvegarde et restauration** → **Serveur personnel**.
2. **Adresse** : celle du site.
3. Toucher **Se connecter** : l'app affiche un code.
4. Toucher **Ouvrir le site** : le code est copié. Se connecter au site, coller le code, **Continuer**, puis **Connecter**.
5. Revenir dans l'app, puis toucher **Sauvegarder maintenant**.

Le code vaut 10 minutes, une seule fois. Le téléphone apparaît sur le site dans **Mon compte** → **Connecter un appareil**, où on peut le retirer.

<details>
<summary>👀 Avec un jeton à saisir (serveur ancien)</summary>

Sur le site : **Mon compte** → **Créer mon jeton**. Il n'est affiché qu'une fois : le saisir dans **Jeton**. **Remplacer mon jeton** coupe l'ancien.

</details>

L'adresse et le jeton ne sont pas dans les sauvegardes : se connecter à nouveau après une réinstallation.

### 🔍 Vérifier

L'icône en haut à droite de l'app donne l'état. La toucher montre le dernier envoi réussi et le bouton **Synchroniser**.

| État | Sens |
| --- | --- |
| À jour | tout est sur le serveur |
| Envoi en cours, En attente d'envoi | rien à faire |
| Synchronisation en échec | vérifier le réseau (ou le VPN), l'adresse et le jeton |

## 📋 Ce que le fork ajoute

### Sans serveur

| Ajout | Où |
| --- | --- |
| Âge maximal des vidéos du flux (30 jours à 1 an) | Paramètres → Général → **Âge maximal du flux** (extraction de flux local seulement) |
| Marquer une vidéo comme vue | balayer la vidéo vers la gauche dans Abonnements |
| Historique daté, avec le temps passé | Historique de lecture |
| Trier par **En cours**, **Vue**, **Masquée** (marquée vue sans lecture) | filtres de l'historique |

### Avec serveur

| Ajout | Détail |
| --- | --- |
| Sauvegarde chaque jour | ou **Sauvegarder maintenant** |
| Synchronisation | abonnements, groupes, playlists, lectures, vues et masquées |
| Reprise | une vidéo commencée sur le site reprend au même endroit |
| Emoji sous la vidéo (😡 à 🤩) | privé. Le cadenas le rend public, et 🙂 ou 🤩 public la recommande aux membres |
| **Commentaires de l'instance** | sous la vidéo, entre membres, privés ou publics, avec réponses |
| **Transcript et résumé** | sous la vidéo ou par appui long sur une vidéo |
| Onglet **Mes avis** | vidéos notées ou commentées, recherche par mot ou `#tag`, et vidéos aimées des autres |
| Modèle de résumé | dans les réglages du serveur personnel |
| **Demander un avis à la fin** | à activer au même endroit |
| Lecture par le serveur | prend le relais quand YouTube refuse le téléphone |

Hors ligne, les emojis et commentaires restent sur le téléphone et partent au retour du serveur.
