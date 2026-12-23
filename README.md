# Le monde aujourd'hui

Page d'actualité mondiale sur une carte, dans le style d'[Our Météo](https://skycrow2-cloud.github.io/our-meteo/).

![Aperçu de la page](apercu.png)

## Fonctions

- Carte du monde cliquable (déplacement à la souris, zoom à la molette ou par pincement), échelle et flèche nord.
- Points d'actualité avec icône par thème : guerre, épidémie, politique, décès, people, économie, tech, climat, météo, société, culture.
- Filtres par région et par thème, recherche par mot-clé, sujets suivis (☆ Suivre).
- Bandeau FLASH défilant, 12 horloges mondiales, repères de marchés, agenda.
- Drapeaux des pays concernés pour chaque info.
- Presse locale proposée automatiquement pour le pays choisi (⚙ › Vue par défaut).
- Bouton « Rafraîchir les news » : sur Claude, lance la tâche de rafraîchissement (connecteur Claude Code Remote, suivi dans le document `refresh/status`) ; sur GitHub Pages et Android, recharge `news.json`.
- Thèmes clair, gris et sombre.

## Données

- `index.html` contient un instantané de départ (fin novembre – début décembre 2026).
- Si un fichier `news.json` est présent à côté de la page, il remplace cet instantané. Format : voir ci-dessous.
- Dans la version publiée sur Claude, les infos sont mises à jour chaque matin par une tâche programmée.

```json
{
  "updated": "2026-12-06T06:55:00+01:00",
  "items": [
    {"region": "Europe", "theme": "Société", "date": "6 déc.",
     "title": "…", "summary": "…", "source": "https://…",
     "lat": 50.63, "lon": 5.57, "city": "Liège", "flags": ["be"],
     "lead": false, "flash": false, "local": true}
  ],
  "markets": [{"label": "Brent (6 déc.)", "value": "≈ 90 $", "note": "…"}]
}
```

`region` : Europe, Ukraine–Russie, Moyen-Orient, Amériques, Asie, Afrique, Monde.
`theme` : Conflits, Santé, Politique, Décès, People, Économie, Tech, Climat, Météo, Société, Culture.

## Photos

Chaque info peut porter une photo libre de droits (Wikimedia Commons), trouvée par `tools/photos.py` :

```
python3 -I tools/photos.py news.json photos db 20
```

- Requête : champ `pq` de l'info (personne, lieu ou objet à photographier), sinon `city` + pays.
- Le script ajoute `photo` (clé), `photo_by` (auteur · licence) et `photo_url` (page Commons) à l'info,
  écrit `photos/<clé>.webp` (GitHub Pages) et `db/<clé>.json` (document `photos/<clé>` de la base de la page Claude,
  qui ne peut afficher que ses propres images).
- `photos/index.json` garde les photos déjà trouvées : une même requête n'est cherchée qu'une fois.
- Wikimedia limite le débit : le dernier argument est un budget en minutes ; les infos restantes sont complétées au passage suivant.

## Logos des sujets suivis

```
python3 -I tools/logos.py prefs.json logos db 20 domaines.json
```

- Pour un sujet qui a un site officiel (domaines.json), icône du site via le service de Google puis DuckDuckGo ; sinon logo Wikimedia Commons.
- Écrit `logos/<clé>.png`, `logos.json` (GitHub Pages) et `db/logos_index.json` (document `logos/index` de la base de la page Claude).
- Une tâche programmée passe toutes les heures de 7 h à 23 h.

## Publication

Activer GitHub Pages (branche `main`, dossier racine), puis ouvrir `https://skycrow2-cloud.github.io/le-monde-aujourdhui/`.

## Crédits

- Fonds de carte : Natural Earth via [world-atlas](https://github.com/topojson/world-atlas) (domaine public).
- Drapeaux : [flag-icons](https://github.com/lipis/flag-icons) (licence MIT).
- Sources des informations : liens « source » de chaque article.

© 2026 A. Legat. Tous droits réservés.

## Drapeaux de province

Dans les infos (pas dans le flash), le drapeau de la commune quand elle est reconnue (`flags/com.png`, `flags/com.json` : communes belges et grandes villes du monde), sinon un drapeau de province ou d'équivalent (État, Land, région, oblast…) suit les drapeaux de pays. Il est trouvé d'après la position (lat, lon) de l'info, grâce aux contours de `flags/prov.json` (d'après Natural Earth, domaine public) ; les drapeaux sont dans la planche `flags/prov.png` (d'après [niemela/flags](https://github.com/niemela/flags), images issues de Wikimedia Commons).
