# Fond de carte de Paris

Les rues, les empreintes des bâtiments, les arbres, les ponts, la Seine et les espaces verts proviennent des contributions à OpenStreetMap. L’extrait Île-de-France de Geofabrik utilisé dans Uchi porte l’horodatage du 29 novembre 2026 à 21 h 21 UTC. Le périmètre couvre les vingt arrondissements, les bois de Boulogne et de Vincennes et leurs abords. [Extrait régional de Geofabrik](https://download.geofabrik.de/europe/france/ile-de-france.html) · [Données © contributeurs OpenStreetMap, ODbL 1.0](https://www.openstreetmap.org/copyright)

`manifest.js` liste les cellules disponibles. `overview.js` contient les géométries simplifiées pour la vue d’ensemble ; la carte le charge après la liste d’annonces. Les fichiers dans `cells` couvrent des carrés d’un kilomètre de côté et se chargent localement au zoom quartier. Une empreinte traversant une limite de cellule figure des deux côtés avec le même identifiant. Les îlots de la vue générale sont calculés à partir des empreintes de bâtiments. Les hauteurs manquantes sont estimées à partir des étages ou du type de bâtiment.

Le dessin des façades et des toits ainsi que les trois palettes reprennent le moteur iso-cities. Le sélecteur Auto utilise les horaires solaires calculés pour Paris par SunCalc. Les stations restent issues du référentiel de transport indiqué dans « Sources et données » sur la carte. [iso-cities, version du moteur](https://github.com/RayNCooper/iso-cities/tree/bf09d9da33230f04f8cf18c1e39364569c484890) · [SunCalc](https://github.com/mourner/suncalc)

## Régénérer les données

Depuis le dossier Uchi, avec Osmium Tool et un environnement Python contenant osmium, Shapely 2.1 ou ultérieur, NumPy, Pillow, Rasterio et affine, les commandes suivantes produisent les cellules à partir d’un extrait régional téléchargé. La stratégie `smart` préserve les membres des multipolygones, y compris les îles et les cours.

```sh
osmium extract -b 2.210,48.802,2.480,48.916 -s smart \
  --output-header=osmosis_replication_timestamp! \
  ile-de-france-latest.osm.pbf -o paris.osm.pbf
python3 preparer_fond_paris.py paris.osm.pbf
node --test tests/test_fond_pixel.cjs
```
