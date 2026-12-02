# Historique des modifications

## 1.0.1 — Correction du démarrage

- Correction du voile « Traitement en cours » qui restait affiché après le chargement.
- Ajout d’une protection CSS et JavaScript pour garantir sa fermeture.
- Meilleur message d’erreur si le serveur local ne répond pas.

# Refonte réalisée

## Gestion du contenu

- Une seule source de vérité dans `content/`.
- Éditeur graphique local pour les informations générales, l’accueil, les photos, les vidéos et les tarifs.
- Import d’images avec redimensionnement et création automatique de variantes WebP.
- Sauvegardes automatiques des contenus.
- Prévisualisation locale et création d’un ZIP dédié à InfinityFree.
- Validation avant génération pour éviter les images manquantes, identifiants YouTube invalides et contenus essentiels incomplets.

## Structure et fiabilité

- Suppression du système où une page générée servait aussi de modèle.
- Suppression des copies concurrentes `JSON / JS / HTML`.
- Header et footer injectés directement dans chaque page générée : aucun `fetch()` nécessaire pour afficher la navigation.
- Pages statiques idempotentes : chaque génération remplace proprement les fichiers.
- Page 404 et règles `.htaccess` adaptées à l’hébergement statique.

## Référencement

- Titres et descriptions spécifiques à chaque page.
- URL canoniques cohérentes.
- Métadonnées Open Graph et Twitter.
- Données structurées Schema.org pour l’activité et la FAQ tarifs.
- Sitemap XML généré automatiquement avec dates de mise à jour.
- HTML sémantique, un seul H1 par page et contenu intégralement présent dans le HTML.
- Correction de l’ancienne URL incohérente de la page de création de site.

## Performance

- Images redimensionnées pour le web.
- Variantes WebP responsives en 640 px, 1280 px et grand format.
- Chargement différé des images hors écran.
- Dimensions d’images réservées pour limiter les décalages de mise en page.
- Lecteurs YouTube chargés uniquement après un clic.
- CSS et JavaScript regroupés et allégés.
- En-têtes de cache et compression configurés dans `.htaccess`.

## Accessibilité et expérience

- Navigation clavier et lien d’accès direct au contenu.
- Menu mobile accessible.
- Lightbox basée sur une boîte de dialogue accessible.
- Filtres de galeries avec état annoncé.
- Textes alternatifs descriptifs pour les 76 photographies.
- Formulaires simplifiés avec vrais champs natifs, labels, consentement et compteurs.
- Respect du réglage système de réduction des animations.
- Mise en page responsive complète.

## Pages ajoutées

- Politique de confidentialité.
- Mentions légales.
- Page 404.
- Nouvelle page de confirmation.
- Page dédiée à la création de site web, avec redirection depuis l’ancienne adresse.

## 2026-07-09 — Éditeur complet accueil
- Ajout de la gestion graphique complète de la page d’accueil.
- Ajout des sections ordonnables, masquables et extensibles.
- Ajout de blocs libres personnalisés et de l’édition des textes de pages publiques.

## 2026-08-03 — Refonte luxe et portfolios mixtes

- Suppression des entrées publiques « Photos » et « Vidéos » dans la navigation.
- Ajout de boutons directs vers Immobilier, Sport mécanique et Événementiel.
- Fusion des photos et vidéos dans un portfolio éditorial unique par univers.
- Nouveau thème immobilier ivoire, or brossé et pierre claire.
- Nouveau thème sport mécanique noir carbone, métal et rouge profond.
- Nouveau thème événementiel blanc, noir et bleu nuit.
- Refonte typographique et graphique complète pour un positionnement premium.
- Ajout du choix de thème et des textes du portfolio mixte dans l’éditeur.
- Retrait des anciennes galeries du sitemap tout en conservant les URLs pour compatibilité.
- Gestion élégante des images absentes dans la version livrée sans photographies.

## 2026-08-03 — Édition exhaustive et audit SEO

- Ajout de l’onglet **Tous les contenus**, qui expose chaque valeur publique des fichiers de contenu.
- Navigation, pied de page, lightbox, textes d’accessibilité et libellés globaux déplacés dans `content/site.json`.
- Tous les libellés, options, aides et placeholders des formulaires rendus modifiables.
- Pages confidentialité, mentions légales, confirmation, 404 et redirection rendues intégralement modifiables.
- Ajout d’un bloc tarifaire dédié sur chaque page niche.
- Ajout des données structurées `VideoObject` pour les films publiés.
- Textes SEO des trois niches portés à plus de 200 mots chacun.
- Nettoyage public des contenus portrait, outdoor, anniversaire, restaurant et traiteur.
- Ajout du fichier `AUDIT_CAHIER_DES_CHARGES.md` distinguant les corrections techniques des actions SEO externes.

## 2026-08-03 — Hiérarchie visuelle et photos signatures

- Les montants des offres reprennent désormais la couleur des sur-titres de chaque univers.
- Échelle typographique harmonisée sur l’accueil, les pages univers, les sections et le mobile.
- Refonte du haut des pages Immobilier, Sport mécanique et Événementiel.
- Ajout de trois photographies « star » superposées sur chaque page univers.
- Les trois photos, leurs textes alternatifs et leurs étiquettes sont modifiables dans l’éditeur.
- Le texte SEO long est déplacé dans un bloc éditorial dédié, séparé du résumé commercial du hero.
- Réécriture des titres et introductions des portfolios mixtes.
- Normalisation des titres des vidéos publiques.
- Correction des grilles tarifaires et de leur comportement responsive.
