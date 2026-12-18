# De la figure ASCA+ à une hypothèse sur le plasma de rat

**Objectif** — retrouver les signaux qui contribuent à une différence entre groupes et décider lesquels méritent une vérification expérimentale. La démo utilise uniquement des données simulées.

![Parcours de démonstration](tour.gif)

## Démarrer

[Télécharge la version actuelle](https://github.com/Andrianarivelo/METIR/archive/refs/heads/main.zip) et décompresse le dossier. Ouvre un terminal dans le dossier contenant `install.py` et `environment.yml`.

### Avec Conda

Depuis une invite Miniforge ou Anaconda, lance `python install.py --conda`. Cette commande crée ou met à jour l’environnement `metir` avec Python 3.12, vérifie les dépendances et ouvre METIR. Le moteur Java est fourni. Garde le dossier du projet en place.

Pour les lancements suivants, utilise les deux commandes ci-dessous.

```sh
conda activate metir
python run_metir.py
```

Après une mise à jour des sources, `python install.py --conda --no-launch` actualise les dépendances et lance le diagnostic. Dans VS Code, sélectionne l’interpréteur Conda `metir` avant d’ouvrir `run_metir.py`.

### Avec Python et un environnement local

Sous Windows, installe Python 3.12 en 64 bits, décompresse le dossier et lance **Install METIR.cmd**. Pour les sessions suivantes, ouvre **Start METIR.cmd**. En cas de problème, **Doctor.cmd** vérifie les dépendances. Dans VS Code, ouvre le dossier puis lance **run_metir.py** après l’installation.

Sous macOS ou Linux, lance `python3 install.py` depuis le dossier décompressé. Pour les sessions suivantes, lance `.venv/bin/python run_metir.py` dans le même dossier.

## Retrouver les bons identifiants

1. Dans **Import**, choisis le format Jupyter. Ouvre le message original téléchargé en `.eml` ou les deux fichiers `.ipynb` séparément. METIR lit les sorties sauvegardées sans exécuter le code. Les noms RPPOS et RNEG déterminent la polarité.
2. Dans **Figures**, parcours les sections 8, 9, 9bis et 9ter. Vérifie les numéros sur chaque figure. Pour une image seule, recopie les étiquettes. Vérifie sur quelques exemples que le numéro correspond à la colonne « row ID » de MZmine. Un indice de ligne peut changer après filtrage.
3. Donne un nom précis à chaque comparaison. Valide les identifiants avec **Add selection**. Un signal peut contribuer à plusieurs effets.
4. Importe la liste alignée et filtrée correspondante de MZmine. Vérifie les colonnes d’aire et la correspondance des échantillons. Dans **Study**, examine les lignes sans correspondance. Garde les polarités séparées.

## Interpréter le résultat

Dans **ASCA+**, lis d’abord la part de variation associée à l’effet et sa valeur q. Le test porte sur le profil global. Une contribution élevée désigne un signal à examiner. Elle ne suffit pas à démontrer une différence individuelle.

Dans **Explore**, sélectionne le signal. Regarde les points de chaque groupe et les éventuelles valeurs extrêmes. Pour une interaction, compare l’écart entre groupes à chaque niveau de l’autre facteur. Le signe du chargement peut changer si l’axe est inversé.

Dans **Statistics**, choisis les groupes de référence et de comparaison. L’ACP permet de repérer des échantillons atypiques. Le volcan affiche la différence des moyennes transformées et les q des tests de Welch. Ce contraste simple ne tient pas compte des autres facteurs. Pour des mesures répétées sur un même animal, il faut une analyse adaptée en dehors de cette version.

## Du spectre au candidat

Dans MZmine, exporte le MGF en conservant `FEATURE_ID`. Dans **SIRIUS**, utilise **Subset MGF**. Note les numéros absents et vérifie que les spectres MS² sont disponibles.

Dans le logiciel SIRIUS, vérifie le profil Orbitrap, la tolérance MS² de 15 ppm, les adduits, les bases disponibles et la recherche spectrale. Confirme les signes des adduits en mode négatif avec la plateforme. Lance le calcul dans SIRIUS puis réimporte les tableaux de structures, classes CANOPUS et correspondances spectrales.

Dans **Evidence**, le rang fourni par SIRIUS est prioritaire. Un score négatif de −8 est supérieur à −130. Vérifie le spectre, les alternatives et la stéréochimie avant de retenir un nom. L’InChIKey complet permet de chercher le nom IUPAC dans PubChem. NPClassifier propose des classes à partir du SMILES. Chaque interrogation externe nécessite un choix explicite.

## Conserver une décision vérifiable

Dans **Review**, note la présence éventuelle dans les blancs, l’alimentation, le traitement, l’anticoagulant, les molécules proches et les références bibliographiques. Une entrée dans une base humaine ne démontre pas la présence dans le plasma de rat.

Utilise **Save** avant de quitter. Le fichier `.metir` conserve les deux polarités, les alternatives et les notes. **Export** permet de produire un rapport HTML, un CSV de revue ou une liste de numéros. Le rapport peut être imprimé en PDF.


## Traiter les acquisitions dans METIR

Le moteur intégré utilise des méthodes Java de mzmine 4.11.15. Le programme d’installation fournit l’environnement Java. Aucune installation séparée de MZmine n’est nécessaire.

1. Depuis la démo, cliquer sur **MZmine → Try two simulated runs**. Trois ions apparaissent. Le deuxième porte un spectre MS² et le troisième manque dans une injection.
2. Pour une nouvelle étude, ouvrir le menu du projet puis **New study**. Sélectionner la polarité. Dans **MZmine → Set up processing**, choisir les fichiers `.mzML` ou `.mzML.gz` de la série. Convertir les fichiers propriétaires au préalable. Régler le bruit, la hauteur, la durée et les tolérances sur les blancs et les QC.
3. Cliquer sur une ligne pour voir son chromatogramme. Vérifier les profils de courant ionique total par injection. **Areas CSV** fournit les aires. **All MS² · MGF** conserve un spectre représentatif par ion apparié. Pour une sélection, cliquer sur le numéro, puis **Select for MS² → SIRIUS → Selected MS²**.
4. Pour reprendre une ASCA+ existante, charger la table MZmine alignée d’origine via **Aligned table**. Un nouvel alignement renumérote les lignes. Les anciens identifiants doivent rester associés à leur table initiale.
5. Dans **Evidence**, charger le classeur de résultats, consulter les tests globaux et observer l’effet de l’ordre d’injection dans **Contrasts**. **Ion links** signale des relations de masse possibles. Vérifier charge, blancs, coélution et fragmentation avant attribution.

[Voir la démonstration](lcms.gif) · [Paramètres et limites](MZMINE.md)
