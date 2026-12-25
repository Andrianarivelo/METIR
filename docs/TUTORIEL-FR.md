# De la figure ASCA+ à une hypothèse sur le plasma de rat

**Objectif** — retrouver les signaux qui contribuent à une différence entre groupes et décider lesquels méritent une vérification expérimentale. La démo utilise uniquement des données simulées.

![Parcours de démonstration](tour.gif)

## Démarrer

[Le manuel illustré](MANUAL.md) présente les étapes en anglais avec seize animations. Dans METIR, ouvre **Guide → Illustrated manual** pour le consulter hors ligne.

Pour comparer des familles, ouvre **Blocks** en mode **POS**. Dans la démo, choisis **Amino acids**. Parmi les 13 signaux testés, 5 ont un q inférieur à 0,05. Examine les changements, l’ACP du bloc et les mesures individuelles. Les anneaux indiquent, de l’extérieur vers le centre, la détection, le sens de variation, la significativité et ton appréciation biologique.

Avec **Edit blocks**, coche des familles ou colle les identifiants `1042, 1079, 1116`. Nomme le bloc, choisis **Of interest** ou **Background**, indique pourquoi puis clique sur **Apply**. Cette appréciation reste indépendante du q. Un même composé peut produire plusieurs signaux. Utilise **Review** pour filtrer et exporter les résultats, puis sauvegarde le projet. [Voir la démonstration](MANUAL.md#compare-molecular-blocks).

Pour personnaliser un graphique, clique sur **Style**. Règle la palette, les symboles et les légendes, puis choisis **Add to board**. Depuis **Export → Figure board**, organise les panneaux et utilise **All + CSV.zip** pour récupérer le PDF vectoriel, le SVG, le PNG et un CSV par panneau. La planche est enregistrée avec l’étude. Ajoute de nouveau les panneaux concernés après une nouvelle analyse.

Avec un tableau XCMS ou MS-DIAL, choisis **Import → Map columns**, vérifie l’unité du temps de rétention et sélectionne uniquement les intensités des échantillons. Pour comparer deux spectres, choisis **MZmine → Browse spectra** puis **Try example pair**.

[Télécharge METIR Studio v0.7.0 pour ton ordinateur](../README.md#start-here). Python, Java et la base locale ChEBI sont inclus.

- **Windows x64** — lance le fichier `.exe`, puis ouvre **METIR Studio** depuis le menu Démarrer.
- **Mac** — dans **menu Pomme → À propos de ce Mac**, repère la puce Apple ou le processeur Intel. Ouvre le `.dmg` correspondant et glisse **METIR** dans **Applications**.
- **Ubuntu 24.04 x86-64** — ouvre le `.deb` avec le gestionnaire de logiciels. Pour la version portable Linux, décompresse tout le dossier et lance `./METIR/METIR`.

L’installeur Windows n’est pas signé et les applications Mac ne sont pas notariées par Apple. Si ton système bloque l’application, utilise Conda. Si elle s’ouvre, passe directement à [Essayer les nouveaux outils](#essayer-les-nouveaux-outils).

Pour travailler avec les sources, [télécharge la branche principale](https://github.com/Andrianarivelo/METIR/archive/refs/heads/main.zip) et décompresse le dossier. Ouvre un terminal dans le dossier contenant `install.py` et `environment.yml`.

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

## Combiner RPOS et RNEG

Ouvre **Combine** depuis le menu de gauche. Pour essayer sans tes données, choisis **Try simulated ion families and shared pathways** dans la démo.

1. Importe les deux tables alignées d’origine dans la même étude, chacune dans son mode. Ajoute les candidats SIRIUS et les classeurs ASCA+ correspondants. Si tu as déjà deux projets, ouvre le premier, puis **Combine** et sélectionne l’autre fichier `.metir`. METIR crée une copie.
2. Choisis l’identifiant unique du prélèvement. Un identifiant animal répété à plusieurs phases ne suffit pas. Pour commencer sans les aires, garde **Coverage only**. Sinon, choisis le facteur commun et vérifie le sens du contraste. **Paired** nécessite un sujet unique dans chaque groupe.
3. Vérifie la tolérance en ppm et en minutes. Si les standards sortent 9 secondes plus tard en RNEG, saisis 0,15 minute dans **RNEG − RPOS**. Clique sur **Combine modes**.
4. Dans **Shared candidates**, distingue les clés complètes communes des hypothèses fondées sur la masse et le temps. Clique sur un ion pour retrouver la mesure. **Ion families** regroupe les adduits et les isotopes du carbone. **Grouping audit** indique les ambiguïtés et les conflits.
5. Dans **Changes**, compare les variations du même contraste. Dans **Pathways**, les barres représentent la couverture. Pour tester une voie, il faut au moins deux composés communs quantifiables. Un résultat concordant sur les mêmes prélèvements ne remplace pas une validation indépendante.
6. Clique sur **French report · HTML**. Ouvre le rapport hors ligne, puis imprime-le en PDF. Exporte chaque tableau avec **All rows · CSV**. Lorsque la figure porte un seul identifiant confirmé et sélectionné pour la MS², tu peux choisir un contraste pour inclure ces figures et tes notes de revue. Les deux notebooks seuls permettent surtout de comparer les effets globaux et la sensibilité à l’ordre d’injection.

![Exemple simulé de combinaison des deux modes](../metir/static/guide-dual.gif)

## Essayer les nouveaux outils

Le bouton **Tour** propose 21 étapes. Dans **Guide**, tu peux commencer directement au chapitre qui t’intéresse. Échap te ramène à la page d’origine.

![Démonstration avec des données simulées](discovery.gif)

1. Dans **Metadata**, clique sur **Presets** pour ajouter les champs de l’étude. Sélectionne une cellule puis fais Maj + clic sur la dernière. Choisis une valeur au-dessus de la grille. Ctrl+D recopie vers le bas et Ctrl+R vers la droite. **Pattern** prévisualise une série de groupes. Vérifie le tri et les filtres avant de valider.
2. Pour une étude réelle, importe les aires puis utilise **Paste table** pour coller un tableau avec ses en-têtes. Vérifie les identifiants appariés, les absents et les conflits. Tu peux aussi charger un fichier XLSX, ODS, CSV, TSV, JSON ou JSONL. Les modifications de la fiche invalident les calculs concernés.
3. Dans la démo **POS**, ouvre **Search → Scan offline** et filtre sur 1042. Compare les formules, les erreurs en ppm et les InChIKey. **Pin hypothesis** conserve une piste sans modifier le classement SIRIUS. Plusieurs isomères ont la même masse. Vérifie la fragmentation et le temps de rétention avec un standard.
4. Dans **Insights**, compare **Enriched** à **Control** pour **Diet** avec ajustement sur **Sex**. Choisis `score_test` et l’ion 1042 comme ancre, puis **Run insights**. Compare les intervalles d’effet, les points individuels et la fréquence de détection. **Co-variation** montre les ions qui varient ensemble après ajustement.
5. Dans **Scores**, compare 1042 et 1079. Le nuage montre les observations avant ajustement. La corrélation tient compte des groupes et des ajustements. Dans la démo, le score est construit en partie à partir de 1042. Pour l’étude réelle, charge les scores mesurés et vérifie les valeurs manquantes.
6. Dans **Families**, examine les ions de chaque famille. Dans **Neural map**, clique sur un animal pour examiner les signaux les moins bien reconstruits. Dans **Prediction**, compare les prédictions sur les animaux laissés de côté aux 39 essais avec étiquettes mélangées. Ces modèles restent exploratoires et sensibles aux effets de lot.

**View CSV** exporte les résultats de l’onglet. **Export → HTML report** rassemble les comparaisons et les hypothèses épinglées. Consulte le [guide des méthodes et des limites](DISCOVERY.md).

## Comparer des voies et des profils

1. Dans la démo **POS**, ouvre **Pathways**. Choisis **Pathway panels**, **Welch**, **Diet**, puis **Control** et **Enriched**. Clique sur **Compare sets**.
2. Sur les 24 groupes proposés, cinq ont au moins deux candidats mesurés. Deux scores passent le seuil q de 0,05. Les groupes sans score manquent de données.
3. Sélectionne **Aromatic amino acids**. Dans cette simulation, le tryptophane et la tyrosine augmentent, tandis que la phénylalanine diminue. La moyenne peut masquer des réponses opposées. Vérifie chaque ion, les fragments et les contrôles qualité.
4. Passe à **Group means** pour comparer les moyennes, puis à **Enrichment** pour vérifier si les candidats significatifs sont surreprésentés. Le bouton **Edit as block** ouvre la liste des ions à enregistrer ensemble.
5. Pour des mesures répétées, utilise **Paired** avec un identifiant par sujet et une mesure par condition. Pour plusieurs groupes indépendants, utilise **Kruskal–Wallis**. Un résultat global ne précise pas quels groupes diffèrent.
6. Sans noms de molécules, essaie **Spearman clusters** ou **Neural map**. Les groupes appris sur la cohorte restent exploratoires. Teste-les sur une cohorte indépendante. Pour tes propres listes, colle un tableau sans en-tête dans **Feature GMT** avec un nom, une description et un identifiant par colonne.
7. Exporte **Mapping CSV**, **Sets CSV** et **Scores CSV**, puis sauvegarde le projet. Un signal d’abondance ne suffit pas à démontrer une activation biologique.

## Reprendre l'étude RPPOS

1. Dans **Pipeline**, nomme le projet et choisis **POS**. Ouvre **Import MZmine table** pour garder les identifiants de la table alignée. Pour un nouvel alignement, choisis **Process injections**. Les identifiants changeront.
2. Sous **Metadata**, charge le classeur des animaux avec **Metadata**, puis la séquence avec **Injection order**. Vérifie la feuille, la clé de correspondance et les conflits avant de valider. La table de référence contient 99 échantillons biologiques et 29 QC. Conserve les positions réelles, y compris les trous laissés par les sept injections sans aire alignée.
3. Colle des plages depuis Excel, filtre les lignes, corrige les valeurs et choisis les **Factors**. Mets les blancs et les exclusions à part. Les modifications portent sur la copie du projet. Elles invalident les calculs concernés.
4. Dans **Processing**, choisis **Theo · RPPOS** pour la table de référence. Vérifie le standard interne 2907 avant de lancer **Process + PCA**. Examine les courbes avant et après correction, les motifs de rejet et les projections des QC dans **Study PCA**.
5. Vérifie le lien entre les composantes et l'ordre d'injection avant de poursuivre avec **ASCA+** ou **Statistics**. Quand deux groupes ont été injectés dans des blocs séparés, un effet de dérive peut imiter une différence biologique.

L'application locale enregistre les modifications dans **Projects**. Clique sur la version enregistrée pour ouvrir une ancienne révision sous forme de copie. **Save** exporte l'état actuel au format `.metir`. Garde les acquisitions et les classeurs originaux séparément.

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

Dans **SIRIUS**, relie les injections d’origine avec **Link RAW or mzML** ou importe un MGF avec **Attach MGF** en conservant `FEATURE_ID` et `PEPMASS`. Vérifie la couverture avec **Check coverage**. Le CSV des aires ne contient pas les fragments.

**Match MS² locally** compare les spectres à GNPS et aux références locales. Installe MS2Query pour la polarité active. Les analogues restent visibles sans recevoir de points d’identité. MIST analyse automatiquement les spectres positifs compatibles, y compris dans **ASCA+ → Match significant**. Si les téléchargements sont autorisés, la première installation utilise environ 480 Mo. Ajuste les seuils dans **Settings**.

Pour les spectres positifs mesurés, la voie fondée sur une référence MS² exige aussi un cosinus MIST ≥ 0,80, au moins trois fragments attribués et une avance ≥ 0,05 sur la meilleure autre connectivité de même formule et de même adduit lorsqu’elle est disponible. Un temps de rétention sur étalon authentique avec corroboration peut aussi justifier **Good**. Cette mention décrit une annotation provisoire. **Methods & validation** permet de télécharger la règle appliquée et de mesurer la précision et la couverture sur des étalons indépendants, avec des intervalles à 95 %.

Pour lancer SIRIUS depuis METIR, ouvre **SIRIUS account**, connecte-toi puis utilise **Check login**. Vérifie le profil instrumental, les tolérances, les adduits et les bases. **Run SIRIUS + match** réintègre les résultats. CSI:FingerID et CANOPUS demandent une autorisation distincte pour chaque envoi de spectres.

Dans **Evidence**, le rang fourni par SIRIUS est prioritaire. Un score négatif de −8 est supérieur à −130. Vérifie le spectre, les alternatives et la stéréochimie avant de retenir un nom. L’InChIKey complet permet de chercher le nom IUPAC dans PubChem. NPClassifier propose des classes à partir du SMILES. Chaque interrogation externe nécessite un choix explicite.

## Demander une seule probabilité par ion

**Open-world odds** donne un seul pourcentage par ion, par exemple 96 %. La réponse « aucun de ceux-ci » reste toujours possible.

![Choisir Open-world odds, lancer Auto-match et comparer un nom épinglé, un isomère non résolu et un ion sans épingle](../metir/static/guide-odds.gif)

1. Relie d’abord les spectres MS² mesurés dans **SIRIUS** avec **Link RAW or mzML** ou **Attach MGF**. Les acquisitions traitées dans **MZmine** les contiennent déjà. La démo intégrée n’a pas de spectres MS². Ses ions y restent **Not judged**.
2. Ouvre **Search → Settings** et choisis **Open-world odds** sous **Identification workflow**.
3. Sous **Reference libraries**, clique sur **Download GNPS2 collections** (2,3 Go, une seule fois). Dans notre test, cette bibliothèque a doublé le nombre de noms corrects.
4. Enregistre, puis lance **Auto-match**. À partir de **85 %**, le nom est épinglé. Si une erreur coûte cher, règle **Min confidence** sur 0,95. Le bouton **Strict** fait de même et réduit aussi la fenêtre de masse à 3 ppm.
5. Sélectionne un ion et lis **What the odds rest on**.

**Comment ça marche ?** METIR compare le spectre aux références mesurées. Il découpe aussi chaque structure candidate avec des « ciseaux virtuels » et vérifie si les morceaux expliquent les fragments. Il peut donc juger un composé sans spectre de référence.

**Est-ce fiable ?** Le test porte sur 4 476 spectres publics de composés purs. Les bases contenaient la bonne structure pour environ 2 700 d’entre eux. Pour ceux-là, la question est posée une seconde fois sans elle. Chaque nom épinglé à ce second tour compte comme une erreur. Les deux méthodes ont reçu les mêmes spectres de référence.

| Méthode et bibliothèque | Noms corrects | Erreurs | Précision |
| --- | ---: | ---: | ---: |
| Evidence tiers, GNPS | 148 | 34 | 81 % |
| **Open-world odds, GNPS** | **336** | 36 | **90 %** |
| Evidence tiers, bibliothèque étendue | 406 | 76 | 84 % |
| **Open-world odds, bibliothèque étendue** | **687** | 75 | **90 %** |

« Correct » signifie que les atomes sont reliés de la bonne façon. La stéréochimie n’est pas vérifiée. La plupart des ions restent sans épingle : Open-world odds a trouvé le bon nom pour 12 % des spectres dont la réponse figurait dans les bases avec GNPS, et 25 % avec la bibliothèque étendue. Evidence tiers n’a reçu les spectres étendus que pour cette comparaison. Dans METIR, seul Open-world odds lit cette bibliothèque.

**Garde en tête ces limites.**

- Une partie du gain vient des noms épinglés dont le stéréoisomère reste ouvert. Ils portent la mention « (isomer not resolved) ». Sans cette mention, le stéréoisomère indiqué peut aussi être faux.
- Avec la bibliothèque étendue, le pourcentage affiché était trop élevé d’environ 3 points.
- Pour les composés rares, mesurés par un seul laboratoire, il était beaucoup trop élevé.
- Les masses des ions et les signaux isotopiques du test étaient simulés.
- Les anciennes méthodes ont été testées sans MS2Query ni SIRIUS.
- Aucune étude biologique réelle n’a été testée. Confirme les résultats importants avec un standard.

[Fonctionnement détaillé](AUTO_MATCH.md#open-world-odds) · [Test complet](ANNOTATION_VALIDATION.md#open-world-odds) (en anglais)

## Examiner toutes les molécules

1. Dans **ASCA+**, choisis un effet puis **Review all**. METIR examine toutes les lignes de la polarité active et conserve les choix précédents. **Match significant** limite la recherche aux lignes qui passent le seuil.
2. Dans **Search → Overview**, clique sur **Good**, **Average** ou **Poor** pour ouvrir la liste correspondante. Ces niveaux décrivent les preuves en faveur de la structure. **Near significance** signale séparément les valeurs q proches du seuil. Par défaut, pour ASCA+, 0,05 < q ≤ 0,06 reste non significatif.
3. Clique sur **Review** à droite de la ligne. Compare les familles, les identifiants, les structures et les spectres. **Next check** suggère une vérification adaptée aux données disponibles.
4. **Pin manually** ou **Replace pin** permet de choisir une autre hypothèse. Son niveau de confiance et la valeur q restent inchangés. **Evidence CSV** conserve les autres candidats et le choix retenu.

![Examen de molécules sur des données simulées](../metir/static/guide-matching.gif)

## Conserver une décision vérifiable

Dans **Review**, note la présence éventuelle dans les blancs, l’alimentation, le traitement, l’anticoagulant, les molécules proches et les références bibliographiques. Une entrée dans une base humaine ne démontre pas la présence dans le plasma de rat.

Utilise **Save** avant de quitter. Le fichier `.metir` conserve les deux polarités, les alternatives et les notes. **Export** permet de produire un rapport HTML, un CSV de revue ou une liste de numéros. Le rapport peut être imprimé en PDF.


## Traiter les acquisitions dans METIR

Le moteur intégré utilise des méthodes Java de mzmine 4.11.15. Le programme d’installation fournit l’environnement Java. Aucune installation séparée de MZmine n’est nécessaire.

1. Depuis la démo, cliquer sur **MZmine → Try two simulated runs**. Trois ions apparaissent. Le deuxième porte un spectre MS² et le troisième manque dans une injection.
2. Pour une nouvelle étude, ouvrir le menu du projet puis **New study**. Sélectionner la polarité. Dans **MZmine → Set up processing**, choisir les fichiers Thermo RAW, `.mzML` ou `.mzML.gz` de la série. Pour les fichiers Thermo, le logiciel propose d'installer un convertisseur local. Convertir les fichiers des autres fabricants en mzML au préalable. Régler le bruit, la hauteur, la durée et les tolérances sur les blancs et les QC.
3. Cliquer sur une ligne pour voir son chromatogramme. Vérifier les profils de courant ionique total par injection. **Areas CSV** fournit les aires. **All MS² · MGF** conserve un spectre représentatif par ion apparié. Pour une sélection, cliquer sur le numéro, puis **Select for MS² → SIRIUS → Selected MS²**.
4. Pour reprendre une ASCA+ existante, charger la table MZmine alignée d’origine via **Aligned table**. Un nouvel alignement renumérote les lignes. Les anciens identifiants doivent rester associés à leur table initiale.
5. Dans **Evidence**, charger le classeur de résultats, consulter les tests globaux et observer l’effet de l’ordre d’injection dans **Contrasts**. **Ion links** signale des relations de masse possibles. Vérifier charge, blancs, coélution et fragmentation avant attribution.

[Voir la démonstration](lcms.gif) · [Paramètres et limites](MZMINE.md)
