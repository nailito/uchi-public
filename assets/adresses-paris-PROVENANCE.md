# Adresses de Paris

L’index local est dérivé de la Base Adresse Nationale, département de Paris, version du 2 décembre 2026 à 01 h 49 UTC, sous Licence Ouverte 2.0. Il contient les 152 628 lignes du fichier départemental et 6 081 couples voie / code postal dans les 20 arrondissements. Les coordonnées de chaque numéro conservent la précision du CSV, six décimales en latitude et longitude. [Téléchargements officiels](https://adresse.data.gouv.fr/outils/telechargements) · [Fiche et licence du jeu de données](https://www.data.gouv.fr/datasets/base-adresse-nationale)

Le résultat d’une recherche de voie seule porte la mention « Voie » dans Uchi. Son repère est une adresse BAN proche du milieu des adresses connues sur cette voie et dans ce secteur postal. Avec un numéro, le résultat est le point publié par la BAN. Les répétitions « bis » et « ter » sont reconnues à la saisie et le résultat conserve le suffixe du référentiel.

## Mise à jour locale

Télécharger le [CSV historique du département 75](https://adresse.data.gouv.fr/data/ban/adresses/latest/csv/adresses-75.csv.gz), puis lancer depuis le dossier Uchi, avec la date de version du fichier téléchargé.

```sh
python3 preparer_adresses.py adresses-75.csv.gz --date 2026-12-02
node --test tests/test_adresses.cjs
```

Le fichier JavaScript généré contient sa version et l’empreinte SHA-256 du CSV compressé. Empreinte de cette livraison : `f8ccd0731789ce0304bad882bdcea42f6de01bd1c2b253bec7e2503a7e6cf11a`.
