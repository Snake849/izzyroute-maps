# Cartes IzzyRoute

Fichiers de routes et de limites de vitesse utilisés hors ligne par l'appli IzzyRoute.

- `zones.json` : la liste des pays et régions à préparer.
- `tools/build_zones.py` : le programme qui prépare les fichiers.
- `.github/workflows/cartes.yml` : la préparation automatique, chaque mois.

L'appli télécharge `catalog.json` puis les fichiers `.izr.gz` depuis la dernière Release.

Données © contributeurs OpenStreetMap, sous licence ODbL : https://www.openstreetmap.org/copyright
