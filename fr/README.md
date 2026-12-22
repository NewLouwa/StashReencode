# Reencode 0.1.1

[English](../README.md)

Version expérimentale locale. Sur une instance Linux isolée, prévoir python3 (3.10+) et ffmpeg 8 avec libx265, mjpeg et ssim dans le PATH. Monter un dossier privé accessible en écriture sous /reencode-output hors des bibliothèques. Monter les médias en lecture seule. Copier reencode.yml, reencode.js et worker.py ensemble dans plugins/reencode et recharger les plugins. Le moteur utilise la session locale de Stash sans clé API à saisir.

Ouvrir Reencode depuis les catégories puis choisir Français. Analyser la bibliothèque, filtrer, sélectionner jusqu’à 20 scènes et comparer un extrait central sans audio avant de demander les copies complètes. Changer de filtre efface la sélection. Le navigateur mémorise la langue et la référence du dernier lot.

Le premier fichier de chaque scène sert au calcul par résolution. La cible est la médiane supérieure des débits HEVC/AV1 dès cinq références, sinon la moitié de la médiane supérieure globale de la catégorie. Les gros consommateurs exigent dix références, au moins 1 Go et un débit supérieur à 2,5 fois la médiane. Le filtre Re-encode porte sur les candidats. Les estimations sont indépendantes du CRF et peuvent différer des vues filtrées d’Insights.

Un CRF plus bas favorise généralement la qualité et augmente la taille. Examiner le SSIM (1 pour des images comparées identiques), les aperçus à mi-parcours et la lecture. Un décalage temporel peut fausser le SSIM. Le MKV complet demande toutes les pistes et réencode la première vidéo. Une piste incompatible peut provoquer un échec. Vérifier durée, synchronisation, HDR, chapitres et sous-titres. Les originaux restent en place. Prévoir de la place pour les copies et contrôler les fichiers partiels après échec. Les rapports contiennent des aperçus privés. Masquer un rapport laisse la tâche active. Vérifier la file Stash après interruption.

Tests locaux avec node test.js, node test_ui.js (React 18 et react-test-renderer 18) et python test_worker.py (imageio-ffmpeg et PyYAML). Intégration validée sous Stash 0.32.1 isolé avec FFmpeg 8.0.1. Exécuter test_stash.py uniquement dans un environnement jetable hors réseau avec Playwright, Chromium et une instance vierge sur le port local 9999. Ce test lance des encodages réels. Utiliser exactement deux scènes H.264 synthétiques testsrc2 (320×180 à 24 i/s pendant 12 s en CRF 14 avec deux pistes AAC, puis 256×144 à 25 i/s pendant 3 s en CRF par défaut sans son). Le test vérifie le gain et le surcoût.
