# HCOP · Picking collaboratif humain-robot (projet CL02, UTT)

[![CI HCOP](https://github.com/maxprades/projet-CL02-HCOP/actions/workflows/ci.yml/badge.svg)](https://github.com/maxprades/projet-CL02-HCOP/actions/workflows/ci.yml)

Nicolas Mossmann · Maxime Prades — UV CL02 (Entreposage), Université de Technologie de Troyes, automne 2026.

Ce projet reproduit et analyse l'article :

> Zhao Z., Cheng J., Liang J., Liu S., Zhou M., Al-Turki Y. (2024).
> *Order Picking Optimization in Smart Warehouses With Human-Robot Collaboration.*
> IEEE Internet of Things Journal, 11(9), 16314-16324. DOI : [10.1109/JIOT.2024.3352658](https://doi.org/10.1109/JIOT.2024.3352658)

Dans un entrepôt robotisé (RMFS), des robots apportent des étagères mobiles (« pods ») à une station où un préparateur prélève les articles des commandes. Le problème **HCOP** consiste à choisir en même temps :

- quels pods utiliser,
- quel robot va chercher quel pod, et dans quel ordre,
- dans quel ordre le préparateur traite les pods,

afin de **minimiser le makespan**, c'est-à-dire la date de fin du dernier prélèvement.

Le dépôt contient :

1. **une méthode exacte** : le modèle MIP de l'article, résolu avec Gurobi ;
2. **une méthode approchée** : la métaheuristique ALTS de l'article (recherche tabou + ALNS), en Python pur ;
3. **une interface web locale** (Dash), qui lance l'une ou l'autre des méthodes, ou les deux en duel, et montre l'entrepôt, la convergence, un replay animé et un diagramme de Gantt ;
4. **des tests automatiques** et un pipeline d'intégration continue (GitHub Actions).

![Duel ALTS / Gurobi sur 20 pods : replay côte à côte](4_Captures_interface/07_replay.png)

---

## Démarrage rapide

```bash
git clone https://github.com/maxprades/projet-CL02-HCOP.git
cd projet-CL02-HCOP
pip install -r requirements.txt
python 3_Interface/app.py
```

Le navigateur s'ouvre sur **http://127.0.0.1:8050**. Choisissez une instance et un mode (ALTS, Gurobi ou Duel), puis cliquez sur **LANCER**.

- **ALTS fonctionne partout**, sans licence, sur les 13 instances (de 6 à 100 pods).
- **Gurobi** : voir [Licence Gurobi](#licence-gurobi) ci-dessous. Sans licence, seules 6p_2r et 8p_2r sont résolues.

Avec Spyder : ouvrir le fichier, puis F5. Si `%pip install` est refusé dans la console, utiliser plutôt :

```python
import sys, subprocess
subprocess.run([sys.executable, "-m", "pip", "install", "-r", "requirements.txt"])
```

---

## Organisation

| Dossier | Contenu |
|---|---|
| `1_Methode_exacte_Gurobi/` | `modele_hcop.py` (MIP de l'article, contraintes 1 à 21), instances, résultats de la campagne Gurobi (`sortie/`) |
| `2_ALTS/` | `alts.py` (ALTS, paramètres de l'article), `verifier_decodage.py`, `analyses_rapport.py` (borne LB, test de Welch, robustesse), résultats de la campagne ALTS (`sortie/`) |
| `3_Interface/` | `app.py` (interface Dash), `moteur.py`, `runner_alts.py`, `assets/` (style, vue animée), `tests/`. Guide complet : [`3_Interface/INFOS_UTILES_interface.md`](3_Interface/INFOS_UTILES_interface.md) |
| `4_Captures_interface/` | Captures de toutes les fonctions de l'interface, sur des calculs réels ; `recadrees/` : versions recadrées pour le rapport |
| `Guide_interface.pdf` | Le guide de l'interface en PDF, avec les captures |
| `Article/` | Référence de l'article et correspondance fichiers / échelles. Le PDF n'est pas publié (droits de l'éditeur) |
| `.github/workflows/ci.yml` | Pipeline GitHub Actions (tests à chaque push) |
| `tableau_recap.csv` | Tableau récapitulatif Gurobi / ALTS / article |

Chaque dossier contient un `INFOS_UTILES.txt` détaillé.

---

## Licence Gurobi

Ce dépôt est publié **sans licence Gurobi** : notre licence académique est personnelle et ne peut pas être diffusée (le fichier `gurobi.lic` est exclu par `.gitignore`).

| | Sans licence (dépôt tel quel) | Avec la licence académique |
|---|---|---|
| ALTS, interface, tests | tout fonctionne, 13 instances | idem |
| Gurobi | licence restreinte de pip : 2 000 variables et 2 000 contraintes au plus, donc **6p_2r et 8p_2r** seulement | toutes les instances jusqu'à 40 pods (au-delà : mémoire insuffisante) |

Sans licence, une instance trop grande affiche un message clair (dans la console et dans l'interface) au lieu de planter.

Les résultats Gurobi présentés dans le rapport ont été obtenus avec la licence académique, sur notre PC : ils sont dans `1_Methode_exacte_Gurobi/sortie/`, avec les journaux complets de Gurobi. **Les calculs sur les grandes instances pourront être relancés en direct lors de la soutenance, sur notre PC équipé de la licence.**

Pour reproduire chez vous : demander une licence académique gratuite (WLS) sur [gurobi.com](https://www.gurobi.com/academia/academic-program-and-licenses/), puis placer `gurobi.lic` dans `1_Methode_exacte_Gurobi/` ou dans votre dossier personnel.

### Utilisation sans l'interface

```bash
python 1_Methode_exacte_Gurobi/modele_hcop.py 20p_3r 3600   # instance, limite de temps (s)
python 2_ALTS/alts.py                                          # ALTS sur les 13 instances (10 runs chacune)
python 2_ALTS/alts.py 20p_3r 30p_4r                            # ALTS sur certaines instances
```

---

## Résultats

Machine utilisée : Ryzen 7 7700X, 32 Go, Windows 11, Python 3.12, Gurobi 14.0.0. Gurobi est limité à 1 h par instance. ALTS fait 10 runs de 500 × 50 évaluations.

| Instance | Échelle | Gurobi (1 h) | Borne inf. | ALTS moyenne | ALTS meilleur | Temps / run ALTS | ALTS article | Meilleur run vs article | ALTS vs Gurobi |
|---|---|---|---|---|---|---|---|---|---|
| 6p_2r | validation | **16,5** (optimal) | 16,5 | 16,5 | 16,5 | 0,4 s | 16,5* | = | = |
| 8p_2r | validation | **18,3** (optimal) | 18,3 | 18,3 | 18,3 | 0,4 s | 18,3* | = | = |
| 10p_2r | Scale 1 | **20,4** (optimal) | 20,4 | 20,4 | 20,4 | 0,7 s | 20,40 | = | = |
| 15p_2r | validation | **27,3** (optimal, 991 s) | 27,3 | 27,3 | 27,3 | 0,8 s | 27,3* | = | = |
| 20p_3r | Scale 2 | 49,2 | 17 | 46,38 | 45,9 | 2,7 s | 45,90 | = | −5,7 % |
| 30p_4r | Scale 3 | 93,6 | 20 | 69,15 | 67,8 | 6,5 s | 69,33 | **−2,2 %** | −26,1 % |
| 40p_4r | Scale 4 | 127,5 | 20 | 96,39 | 92,7 | 8,3 s | 93,81 | **−1,2 %** | −24,4 % |
| 50p_4r | Scale 5 | mémoire insuffisante | – | 140,61 | 137,1 | 13,2 s | 139,50 | **−1,7 %** | – |
| 60p_4r | Scale 6 | mémoire insuffisante | – | 221,82 | 212,7 | 15,4 s | 217,23 | **−2,1 %** | – |
| 70p_4r | Scale 7 | mémoire insuffisante | – | 221,67 | 216,0 | 18,2 s | 216,54 | **−0,2 %** | – |
| 80p_5r | Scale 8 | mémoire insuffisante | – | 186,99 | 183,0 | 18,1 s | 181,26 | +1,0 % | – |
| 90p_5r | Scale 9 | mémoire insuffisante | – | 241,41 | 228,6 | 25,3 s | 236,28 | **−3,3 %** | – |
| 100p_5r | Scale 10 | mémoire insuffisante | – | 322,98 | 303,3 | 28,0 s | 311,67 | **−2,7 %** | – |

\* Pour 6p, 8p et 15p, la référence est l'optimum Gurobi : ces instances ne figurent pas dans les tableaux de l'article.

« Meilleur run vs article » : notre meilleur run sur 10, comparé à la **moyenne** publiée. C'est un complément ; la comparaison principale reste moyenne contre moyenne (voir plus bas).

Ce que montrent ces résultats :

- **Le MIP est validé.** On retrouve l'optimum des auteurs jusqu'à 15 pods. Au-delà, la borne inférieure reste bloquée (17 à 20), car la relaxation linéaire est faible à cause des contraintes « big-M ».
- **ALTS est fidèle à l'article** : sa moyenne est à +1,8 % de celle publiée en moyenne (de −0,3 à +3,6 %). Pour 8 instances sur 9, l'écart reste inférieur à 1,5 écart-type de nos runs ; seule 80p s'en écarte nettement. Il atteint l'optimum à chaque run jusqu'à 15 pods, en moins d'une seconde.
- **On compare moyenne contre moyenne.** L'article ne publie que la moyenne de ses 10 runs ; le meilleur de 10 runs est toujours inférieur ou égal à la moyenne, donc comparer notre meilleur run à leur moyenne serait biaisé en notre faveur. En complément : nos meilleurs runs battent la moyenne de l'article sur 7 instances (par exemple 303,3 contre 311,67 sur 100p), mais nos runs sont plus dispersés que les siens.
- **ALTS passe à l'échelle.** À partir de 20 pods, il fait mieux que Gurobi limité à 1 h (de 6 à 26 % selon l'instance), et il traite 100 pods en 28 s par run, là où Gurobi manque de mémoire.

---

## Interface

Le mode d'emploi complet, fonction par fonction, avec captures et mesures, est dans [`3_Interface/INFOS_UTILES_interface.md`](3_Interface/INFOS_UTILES_interface.md).

| | |
|---|---|
| ![Duel, Gurobi en calcul](4_Captures_interface/04_duel_gurobi_en_calcul.png) | ![Verdict](4_Captures_interface/06_verdict.png) |
| ![Convergence](4_Captures_interface/09_convergence_deux_echelles.png) | ![Gantt comparé](4_Captures_interface/11_gantt.png) |
| ![Roulette ALNS](4_Captures_interface/12_roulette_alns.png) | ![Résultats de la campagne](4_Captures_interface/17_resultats.png) |

- **Duel** : ALTS tourne d'abord, puis Gurobi, jamais en même temps (chacun dispose de tout le processeur). Un verdict s'affiche ensuite.
- **Pendant le calcul** : la meilleure solution s'affiche en direct dans l'entrepôt. La couleur d'un pod indique son robot, le chiffre son rang dans la tournée.
- **À la fin** : un replay animé, synchronisé entre les deux méthodes, montre les robots, la file d'attente à la station et le temps d'inactivité du préparateur. Il est accompagné d'un Gantt comparé.
- **Convergence** : on peut afficher « deux échelles » (chaque moteur a son propre axe de temps) ou une « échelle commune ».
- **Comparaison à l'article** : le verdict met notre résultat face à la valeur publiée (moyenne ALTS, Gurobi 1 h), avec l'écart en %. La borne inférieure et le gap de Gurobi s'affichent en direct.
- **Analyse d'ALTS** : évolution des poids de la roulette ALNS (N1 / N2) et dispersion des runs.
- **Replay** : lecture, pause (barre d'espace), vitesse ×0,5 à ×10, curseur de temps. Un clic sur un pod donne son robot, ses horaires et son attente à la station ; il est entouré dans les deux vues.
- **Historique** : rouvre un calcul passé sans le relancer.
- **Export** (bouton « Exporter ») : résultats et plannings en CSV (zip), entrepôt et graphiques en PNG.
- **Onglet « Résultats de la campagne »** : les 13 instances calculées sur le PC, comparées à l'article, sans rien relancer.

### Hypothèse simplificatrice du modèle

Comme dans l'article, le retour du pod en stockage après le picking n'est pas modélisé. Un robot dépose son pod à la station et repart aussitôt chercher le suivant ; le pod attend dans la file puis est traité par le préparateur. Dans le replay, un pod traité réapparaît donc à sa place avec un ✓, sans robot pour le ramener. Modéliser ce retour (le robot ramène le pod avant sa mission suivante, ou un autre robot s'en charge) serait une extension naturelle du problème.

---

## Tests et intégration continue

```bash
cd 3_Interface
python -m unittest discover -s tests -v
```

Les 14 tests couvrent :

- les données (13 instances, temps de trajet égaux à la distance de Manhattan, stock suffisant) ;
- ALTS (décodage exhaustif sur 6p, optimum sur 8p, plannings faisables, suivis sans effet sur le résultat) ;
- Gurobi (6p_2r résolu à l'optimum) ;
- l'interface (construction de l'application, lecture des fichiers de suivi Windows, historique, campagne).

Le fichier `.github/workflows/ci.yml` relance ces tests sur GitHub à chaque push, sans licence : le test Gurobi porte sur 6p_2r, qui passe avec la licence restreinte de pip. Résultat visible dans l'onglet **Actions** du dépôt.

---

## Crédits

- Article, modèle et méthode ALTS : Zhao et al. (2024), voir la référence en haut de page.
- Instances : dépôt public des auteurs, [Zhao-Ziyan/G2P-Smart-Warehouse](https://github.com/Zhao-Ziyan/G2P-Smart-Warehouse).
- Implémentation, campagnes, interface : Nicolas Mossmann et Maxime Prades, projet de l'UV CL02, Université de Technologie de Troyes, 2026.
