# Reencode 0.6.0

[English](../README.md)

## Installation

Installer Reencode depuis le [catalogue NewLouwa](https://newlouwa.github.io/Stash-Plugins/index.yml) dans Paramètres → Plugins ou suivre les instructions manuelles ci-dessous. Réserver aux instances de confiance. Ouvrir la tuile Reencode ou la page `/reencode`. Avec Custom Links, consulter Extensions ou le groupe défini par l’administrateur. Les préférences personnelles restent prioritaires.

En alternative à `/reencode-output`, créer `/localtmp/reencode-output` sur un volume persistant hors des dossiers analysés. Le premier chemin est prioritaire. Pendant l’encodage, Reencode vérifie l’espace libre chaque seconde. À 2 Gio ou moins, il arrête la tentative et écarte la sortie temporaire. Garder le dossier privé et gérer sa rétention. Le remplacement nécessite le service de validation facultatif.

Plugin Stash pour Linux. Sur le serveur, prévoir python3 (3.10+) et ffmpeg 8 avec libx265, mjpeg et ssim dans le PATH. Monter un dossier privé accessible en écriture sous /reencode-output hors des bibliothèques. Monter les médias en lecture seule. Copier reencode.yml, reencode.js et worker.py ensemble dans plugins/reencode et recharger les plugins. Le moteur utilise la session locale de Stash sans clé API à saisir.

Ouvrir Reencode depuis les catégories puis choisir Français. Analyser la bibliothèque, filtrer, sélectionner jusqu’à 20 scènes et comparer un extrait central sans audio avant de demander les copies complètes. Changer de filtre efface la sélection. Le navigateur mémorise la langue et la référence du dernier lot.

Le premier fichier de chaque scène sert au calcul par résolution. La cible est la médiane supérieure des débits HEVC/AV1 dès cinq références, sinon la moitié de la médiane supérieure globale de la catégorie. Les gros consommateurs exigent dix références, au moins 1 Go et un débit supérieur à 2,5 fois la médiane. Le filtre Re-encode porte sur les candidats. Les estimations sont indépendantes du CRF et peuvent différer des vues filtrées d’Insights.

Un CRF plus bas favorise généralement la qualité et augmente la taille. Examiner le SSIM (1 pour des images comparées identiques), les aperçus à mi-parcours et la lecture. Un décalage temporel peut fausser le SSIM. Le MKV complet demande toutes les pistes et réencode la première vidéo. Une piste incompatible peut provoquer un échec. Vérifier durée, synchronisation, HDR, chapitres et sous-titres. L’encodage seul conserve les originaux. Prévoir de la place pour les copies et contrôler les fichiers partiels après échec. Les rapports contiennent des aperçus privés. Masquer un rapport laisse la tâche active. Vérifier la file Stash après interruption.

Tests locaux avec node test.js, node test_ui.js (React 18 et react-test-renderer 18) et python test_worker.py (imageio-ffmpeg et PyYAML). Intégration validée sous Stash 0.32.1 isolé avec FFmpeg 8.0.1. Exécuter test_stash.py uniquement dans un environnement jetable hors réseau avec Playwright, Chromium et une instance vierge sur le port local 9999. Ce test lance des encodages réels. Utiliser exactement deux scènes H.264 synthétiques testsrc2 (320×180 à 24 i/s pendant 12 s en CRF 14 avec deux pistes AAC, puis 256×144 à 25 i/s pendant 3 s en CRF par défaut sans son). Le test vérifie le gain et le surcoût.

## Économie et qualité

Le CRF manuel 23 est le réglage initial. Seule la case « CRF automatique » active la sélection automatique. Le navigateur mémorise cette préférence, le SSIM cible et le seuil de gain. Décocher la case rétablit le mode manuel. Il faut toujours demander une comparaison ou confirmer la création des copies.

Laisser le seuil vide pour le désactiver. Saisir un pourcentage entier de 0 à 99. Zéro refuse les copies plus volumineuses. Une économie égale au seuil est acceptée. Le contrôle utilise la taille réelle en octets après encodage, audio et autres pistes inclus. Prévoir de la place pour le MKV temporaire. Les estimations Insights ne bloquent aucune sélection. Le seuil ne s’applique pas aux extraits.

Le mode automatique teste les dix secondes centrales, ou toute la vidéo si elle est plus courte, aux CRF 30, 28, 26, 24, 22, 20 puis 18. Il retient pour chaque fichier le premier résultat atteignant le SSIM cible (0,990 initialement, entre 0,900 et 1). Une demande de copie intégrale refait les essais et contrôle aussi le SSIM final. Si aucun extrait ne convient ou si un contrôle final échoue, le rapport indique la raison et la copie temporaire est supprimée. Vérifier les aperçus car le SSIM ne garantit pas la qualité perçue.

## Suivi des conteneurs

La page consulte les lots externes toutes les 20 secondes. Un observateur Linux facultatif lit le dernier horodatage Matroska ou estime la progression à partir des octets lus. Le contrôle SSIM a sa propre étape. Les estimations dépendent du débit moyen, de la résolution et du nombre d’images. Elles excluent les futurs contrôles SSIM. Un avertissement apparaît après 90 secondes sans données fraîches.

Sur un hôte Docker de confiance, lancer monitor.py toutes les 20 secondes avec --jobs (parent des dossiers de travail), --output (chemin hôte des sorties du conteneur) et --feed (chemin hôte de containers.json dans le répertoire de sortie du plugin Stash). Ne pas exposer le socket Docker à Stash. L’observateur requiert un accès Docker et la lecture des informations des processus FFmpeg. Garder le fichier privé et lisible par Stash. Les tâches Stash classiques fonctionnent sans cet observateur.

Les lots externes pris en charge sont séquentiels, manuels et intégraux. Le nom du conteneur commence par reencode- puis les huit premiers caractères hexadécimaux du jeton. Monter le travail sous /job et les sorties sous /reencode-output. Le fichier batch.json contient un tableau de deux éléments, les arguments du moteur et les métadonnées par identifiant de scène avec path (chemin dans le conteneur), size, duration, width, height et frame_rate (30 par défaut). Le fichier facultatif frame_rates.json corrige les cadences par identifiant. Les conteneurs FFmpeg génériques ne sont pas détectés.

## Validation et restauration

La rubrique **À valider** nécessite un service Linux privé facultatif. Les copies intégrales terminées y apparaissent automatiquement. Comparer lit côte à côte des extraits muets de huit secondes à 10 %, 50 % ou 90 %. Ces aperçus réduits et compressés ne garantissent pas la qualité. Refuser supprime définitivement la seule copie sélectionnée. Accepter conserve la fiche Stash et remplace le fichier principal par un MKV distinct. Son nom, son identifiant de fichier et les liens externes changent.

La corbeille conserve les originaux sept jours par défaut (1 à 365 jours). Restaurer rétablit le chemin initial et remet la copie à valider. Après expiration, la suppression définitive exige que le fichier actif corresponde encore à la copie attendue. Modifier la durée ne change pas les échéances déjà fixées. Conserver des sauvegardes indépendantes des fichiers et de la base.

Le remplacement automatique est désactivé par défaut et indépendant du CRF automatique. L’activer avec les deux seuils s’applique au serveur entier, uniquement aux prochains lots. Les lots existants et copies restaurées restent manuels. Seules les scènes à fichier unique sont prises en charge. La file Stash occupée peut reporter le remplacement. Si une opération est interrompue, examiner le journal, le registre du service et les fichiers avant récupération manuelle.

**Installation administrateur.** Réserver à une instance privée de confiance. Tout utilisateur ayant accès au plugin peut demander des changements. Le catalogue ne déploie pas le service hôte. Installer Python 3, PyYAML, ffmpeg et ffprobe sous Linux. Superviser un seul processus `python3 review_service.py /private/review.json` avec registre privé persistant et accès en écriture à la bibliothèque, aux sorties et à la corbeille. Garder la configuration et le registre hors des bibliothèques et inaccessibles aux clients. Placer médias et corbeille sur le même système de fichiers. Le service utilise la clé de la configuration Stash locale. Ne jamais la transmettre au navigateur. Mettre à jour le script hôte séparément. Exemple de configuration ci-dessous.

```json
{
  "url": "http://127.0.0.1:9999/graphql",
  "config": "/private/stash/config.yml",
  "media": "/storage/library",
  "stash": "/data",
  "local": "/storage/reencode-output",
  "external": ["/storage/other-outputs"],
  "trash": "/storage/private-trash",
  "state": "/private/review-state"
}
```

## Suivi et historique des remplacements

Mettre à jour le plugin et le service de validation séparé en version 0.6.0. La carte affiche l’étape en cours, le temps écoulé et, pendant une copie, les octets écrits, le débit et le temps de transfert estimé. Un lien physique peut être créé instantanément. La réindexation affiche une barre indéterminée et le numéro de tâche Stash. Rouvrir la page permet de retrouver une opération en cours. Après un remplacement, la notification permet de restaurer immédiatement l’original.

L’historique persiste après redémarrage. Les remplacements antérieurs sans date connue sont signalés. Les gains en attente de purge sont séparés des réductions nettes après purge. La restauration annule le gain de l’entrée. Ces chiffres comparent les tailles des fichiers. Les instantanés ou autres liens physiques peuvent modifier l’espace effectivement libéré.

**Vider la corbeille** supprime définitivement les originaux de la liste confirmée avant leur échéance. Chaque copie HEVC active et son original sont vérifiés. Les entrées non vérifiées restent restaurables tant que les fichiers sont intacts. Seuls les remplacements terminés par une purge ou une restauration apparaissent dans les archives.
