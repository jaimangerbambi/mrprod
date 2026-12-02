# MR Prod — site premium statique et éditeur local

Le site public reste entièrement statique : HTML, CSS et JavaScript, sans PHP ni base de données. L’éditeur fonctionne uniquement sur l’ordinateur du propriétaire, régénère les pages, puis crée une archive prête pour InfinityFree.

## Nouvelle architecture haut de gamme

La navigation publique ne sépare plus les photos et les vidéos. Elle présente désormais trois univers commerciaux :

- **Immobilier** : thème ivoire, or brossé et pierre claire ;
- **Sport mécanique** : thème noir carbone, métal et rouge profond ;
- **Événementiel** : thème blanc, noir et bleu nuit.

Chaque page mélange automatiquement les photographies et les films appartenant à sa catégorie. L’ordre éditorial alterne les deux formats pour éviter l’effet « galerie photo » puis « galerie vidéo ».

Les anciennes pages `galerie.html` et `galerie-video.html` restent présentes uniquement pour ne pas casser d’anciens liens. Elles ne figurent plus dans la navigation ni dans le sitemap principal.


## Édition exhaustive de tous les textes

L’onglet **Tous les contenus** présente automatiquement chaque texte et réglage public enregistré dans les fichiers JSON. Il couvre notamment :

- la navigation et le bouton principal ;
- le pied de page et ses liens ;
- tous les contenus de l’accueil ;
- les trois pages univers et leurs blocs tarifs ;
- les formulaires, options, placeholders et consentements ;
- les pages confidentialité, mentions légales, confirmation et erreur 404 ;
- les textes alternatifs des images, titres des vidéos et libellés d’accessibilité.

La barre de recherche de cette rubrique permet de retrouver un texte par son contenu ou par son chemin technique. Les rubriques spécialisées restent plus pratiques pour ajouter, supprimer ou réordonner des blocs, photos, vidéos et packs.

## Archive livrée sans photographies

Les photographies lourdes ont été retirées de ce dossier. Le logo est conservé.

Deux méthodes permettent de remettre les images :

1. replacer les fichiers d’origine dans `htdocs/images/` en conservant exactement leurs noms ;
2. utiliser **Médias · Photos** dans l’éditeur pour importer de nouvelles images et choisir leur univers.

Tant qu’une image référencée est absente, le site affiche un cadre graphique de remplacement. La génération reste possible afin que l’éditeur ne soit pas bloqué.

## Utilisation quotidienne

### Windows

Double-cliquer sur `LANCER_EDITEUR_WINDOWS.bat`.

### macOS

Double-cliquer sur `LANCER_EDITEUR_MAC.command`. Au premier lancement, macOS peut demander d’autoriser l’ouverture du fichier.

Puis :

1. modifier les textes, médias, thèmes ou tarifs ;
2. cliquer sur **Enregistrer** ;
3. cliquer sur **Générer le site** ;
4. vérifier la prévisualisation ;
5. télécharger le ZIP de publication ;
6. envoyer le contenu de `mrprod-infinityfree.zip` dans le dossier `htdocs` d’InfinityFree.

Ne jamais envoyer sur InfinityFree les dossiers `admin`, `content`, `backups`, `dist`, ni les fichiers Python.

## Gestion des univers dans l’éditeur

Dans **Pages publiques**, chaque univers permet de modifier :

- le thème graphique ;
- le titre et la description SEO ;
- le texte éditorial principal ;
- la signature de couleurs et de matières ;
- le titre et l’introduction du portfolio mixte ;
- les valeurs mises en avant ;
- l’appel à l’action final ;
- le bloc tarifaire propre à la niche.

Dans **Médias · Photos** et **Médias · Vidéos**, attribuer chaque contenu à l’une des trois catégories : `immobilier`, `sportmecanique` ou `event`. Il apparaîtra automatiquement sur la bonne page.

## Installation

Python 3.10 ou plus récent est requis. Pour l’import et l’optimisation des photos :

```bash
python -m pip install -r requirements.txt
```

Sous Windows :

```bat
py -m pip install -r requirements.txt
```

## Organisation du projet

- `content/` : contenus JSON modifiables ;
- `htdocs/` : site public généré ;
- `admin/` : interface graphique locale ;
- `build_site.py` : générateur statique ;
- `admin_server.py` : serveur local de l’éditeur ;
- `backups/` : sauvegardes automatiques ;
- `dist/` : archive de publication InfinityFree.

## Génération en ligne de commande

```bash
python build_site.py
```

La commande régénère le site et `dist/mrprod-infinityfree.zip`.

### Photos « star » des pages univers

Dans l’éditeur, ouvrez **Pages**, puis l’univers concerné. Les champs « Photo star 1 », « Photo star 2 » et « Photo star 3 » permettent de choisir le fichier, le texte alternatif et l’étiquette affichée. Les fichiers doivent être placés dans `htdocs/images/`. En l’absence de fichier, un emplacement graphique est affiché sans casser la mise en page.
