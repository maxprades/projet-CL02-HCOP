# Guide de l'interface HCOP · « Salle de contrôle »

Interface web locale (Dash, `http://127.0.0.1:8050`) demandée pour le projet CL02. Elle lance la méthode exacte (Gurobi) et la métaheuristique ALTS sur les instances de Zhao et al. (2024), montre les calculs en direct, rejoue les plannings obtenus et compare tout à l'article.

Toutes les captures de ce guide (dossier [`4_Captures_interface`](../4_Captures_interface)) montrent des **calculs réels faits sur le PC fixe** le 10 décembre 2026 :

- un **Duel sur 20p_3r** : ALTS avec 10 runs, puis Gurobi limité à 5 min ;
- **ALTS seul sur 100p_5r** avec 5 runs.

Leurs journaux ont été rejoués à la vitesse d'origine pour prendre les captures. Les chiffres cités ci-dessous sont ceux de ces calculs.

Trois calculs sont fournis dans `3_Interface/runs` et se rouvrent dans l'onglet Replay, même sans licence Gurobi : Duel 8p_2r (Gurobi optimal 18,3 en 3,3 s), Duel 20p_3r (celui des captures : Gurobi 50,10 à 300 s, ALTS 46,38 en moyenne) et ALTS 100p_5r (10 runs, moyenne 322,98).

---

## Sommaire

1. [Installer et lancer](#1-installer-et-lancer)
2. [Vue d'ensemble](#2-vue-densemble)
3. [Choisir l'instance et les paramètres](#3-choisir-linstance-et-les-paramètres)
4. [Le Duel pas à pas](#4-le-duel-pas-à-pas)
5. [Verdict et comparaison à l'article](#5-verdict-et-comparaison-à-larticle)
6. [Replay animé et détail d'un pod](#6-replay-animé-et-détail-dun-pod)
7. [Courbe de convergence](#7-courbe-de-convergence)
8. [Diagramme de Gantt](#8-diagramme-de-gantt)
9. [Analyse d'ALTS : roulette ALNS et dispersion des runs](#9-analyse-dalts--roulette-alns-et-dispersion-des-runs)
10. [Une grande instance : 100 pods](#10-une-grande-instance--100-pods)
11. [Exporter](#11-exporter)
12. [Historique](#12-historique)
13. [Onglet « Résultats de la campagne »](#13-onglet--résultats-de-la-campagne-)
14. [Tests automatiques (CI)](#14-tests-automatiques-ci)
15. [Hypothèse simplificatrice du modèle](#15-hypothèse-simplificatrice-du-modèle)
16. [Comment c'est construit](#16-comment-cest-construit)
17. [Dépannage](#17-dépannage)

---

## 1. Installer et lancer

**Installation (une seule fois).** Spyder refuse `%pip install` dans sa console. Coller plutôt ces deux lignes dans la console :

```python
import sys, subprocess
subprocess.run([sys.executable, "-m", "pip", "install", "dash"])
```

Ensuite, redémarrer le noyau (Console → Redémarrer le noyau). `plotly` est installé avec `dash`, et `gurobipy` l'est déjà pour la partie 1.

**Lancer.**

1. Ouvrir `3_Interface/app.py` dans Spyder, puis F5 (ou `python app.py` dans un terminal).
2. Le navigateur s'ouvre sur `http://127.0.0.1:8050`.

**Après une modification d'un fichier `.py`**, Spyder garde l'ancienne version en mémoire :

1. Fichier → Réinitialiser, dans l'onglet du fichier ;
2. Console → Redémarrer le noyau ;
3. F5.

**Gurobi** utilise la licence académique installée sur le PC. Sans licence, Gurobi n'est proposé que sur 6p_2r et 8p_2r (licence restreinte de pip, 2 000 variables) et la fiche de l'instance l'indique ; le mode ALTS fonctionne sur toutes les instances.

---

## 2. Vue d'ensemble

![Accueil](../4_Captures_interface/01_accueil.png)

L'écran est organisé en trois colonnes :

| Zone | Rôle |
|---|---|
| **Gauche** | Instance, mode, paramètres, boutons LANCER / ARRÊTER, historique |
| **Centre** | L'entrepôt : grille de stockage, pods (le remplissage indique le stock), station du préparateur, robots R1 à R5 |
| **Droite** | Cartes des moteurs (chiffres en direct), verdict, journal des améliorations |

Sous ces trois colonnes viennent la courbe de convergence et le Gantt, puis l'analyse d'ALTS et le panneau des tests.

En haut de la page, deux onglets : **Salle de contrôle** (calculs) et **Résultats de la campagne** (toutes les instances déjà calculées).

Les pastilles en haut à droite indiquent :
- si Gurobi est disponible ;
- la version de Python ;
- l'état : en veille, « ● ALTS en calcul », « ● Gurobi en calcul », Terminé, ou Historique.

---

## 3. Choisir l'instance et les paramètres

![Paramètres](../4_Captures_interface/02_parametres.png)

**Instance.** Les 13 instances de `6p_2r` à `100p_5r`. Le nom se lit « nombre de pods, nombre de robots ». Dès qu'on en choisit une, l'entrepôt s'affiche avec ses chiffres clés. Pour 20p_3r : 20 pods, 3 robots, 80 commandes, 25 références, 100 articles à prélever, grille 4 × 7. La case « article (moy. ALTS) » donne la valeur publiée, ici 45,90. Pour 6p, 8p et 15p, qui ne sont pas dans l'article, elle donne l'optimum.

**Mode.**

| Mode | Ce qui tourne |
|---|---|
| Gurobi | La méthode exacte (MIP), proposée jusqu'à 40 pods. Au-delà, le modèle ne tient plus en mémoire, comme dans l'article. |
| ALTS | La métaheuristique seule, sur n'importe quelle instance. |
| Duel | ALTS d'abord, puis Gurobi une fois ALTS terminé, puis la comparaison. Jamais en même temps : chaque moteur a tout le processeur, ce qui rend la comparaison équitable. |

**Paramètres de Gurobi.** La limite de temps : 10 s, 30 s, 1 min, 5 min, 15 min ou 1 h. L'article utilise 1 h.

**Paramètres d'ALTS** (valeurs de l'article, section V-B, modifiables) :

| Paramètre | Valeur | Signification |
|---|---|---|
| Nombre de runs | 10 | Exécutions indépendantes, chacune avec une graine différente |
| Itérations extérieures | 500 | Nombre de mouvements effectués |
| Voisins par itération | 50 | Voisins testés à chaque mouvement, soit 25 000 évaluations par run |
| Durée tabou min / max | 4 / 20 | Un mouvement fait est interdit pendant un nombre d'itérations tiré entre ces deux valeurs |
| Pénalité P | 0,1 | Pénalise les mouvements déjà faits souvent (mémoire à long terme) |
| ρ (roulette) | 0,5 | Poids de l'historique dans la mise à jour des poids N1 / N2, formule (23) |

---

## 4. Le Duel pas à pas

### ALTS calcule (le premier)

![Duel : ALTS en calcul](../4_Captures_interface/03_duel_alts_en_calcul.png)

- **Dans l'entrepôt**, à gauche, s'affiche la meilleure solution trouvée jusqu'ici. Un pod coloré est choisi, sa couleur est celle du robot qui le transporte, et son chiffre est son rang dans la tournée de ce robot. Les pointillés montrent le trajet. Pods gris : non choisis.
- **Seule la vue du moteur actif** a le cadre bleu, l'effet de balayage et la mention « ● en calcul ». Gurobi attend : « démarre quand ALTS a terminé ».
- **Mesures :**
  - ALTS trouve **45,90 en 0,3 s**, la valeur publiée par l'article, avec 11 pods choisis sur 20 ;
  - la carte ALTS compte les évaluations (116 350 au run 5/10) et les runs terminés ;
  - le journal liste chaque amélioration.

### Gurobi calcule (le second)

![Duel : Gurobi en calcul](../4_Captures_interface/04_duel_gurobi_en_calcul.png)

- **ALTS est terminé** : 10 runs en 27,6 s, soit 2,8 s par run. Meilleur 45,90, moyenne 46,38, écart-type 0,70.
- **Gurobi construit son modèle** (41 661 variables, 31 696 contraintes) en 6,4 s. Il trouve une première solution à 142,5 après 8,5 s, puis l'améliore au fil du branch-and-bound.
- Sur la capture, à 51 s, il en est à **55,20**.

### Borne inférieure et gap en direct

![Gurobi : borne et gap](../4_Captures_interface/05_gurobi_borne_et_gap.png)

La carte Gurobi affiche en direct :
- la **borne inférieure** : aucun planning ne peut faire mieux que cette valeur ;
- le **gap** = (meilleure solution − borne) / meilleure solution.

Sur la capture, prise quelques secondes plus tard (47 s de solveur), Gurobi en est à 54,60, avec une borne à 17,00 et un gap de 68,9 %. Un gap de 0 % signifie que l'optimum est prouvé. Ici, il reste élevé jusqu'à la fin : 66,1 % au bout de 5 min. Sur 20 pods, la borne du MIP est très faible.

---

## 5. Verdict et comparaison à l'article

![Verdict](../4_Captures_interface/06_verdict.png)

À la fin du Duel, le verdict donne le gagnant et l'écart.

**Exemple :** « ALTS GAGNE, makespan 8,4 % plus court ». ALTS obtient 45,90 en 27,6 s. Gurobi obtient 50,10 en 300,5 s, arrêté par la limite de temps avec un gap de 66,1 %.

Le tableau « nous / article / écart » confronte nos résultats à l'article :

| Moteur | Nous | Article | Écart |
|---|---|---|---|
| ALTS | 46,38 (moyenne de 10 runs) | 45,90 (moyenne de 10 runs) | +1,0 % |
| Gurobi | 50,10 (limite 300 s) | 55,80 (Gurobi 1 h) | −10,2 % |

- Pour ALTS, on compare la **moyenne** des runs à la moyenne publiée, car l'article ne donne que la moyenne. Le meilleur de 10 runs est toujours inférieur ou égal à la moyenne : comparer notre meilleur run à leur moyenne serait biaisé en notre faveur. La moyenne est aussi ce qu'obtient quelqu'un qui lance ALTS une seule fois.
- Pour Gurobi, une note rappelle que la limite était de 5 min ici, contre 1 h dans l'article. Notre Gurobi fait mieux en 5 min que celui de l'article en 1 h : version plus récente du solveur et PC différent.
- Couleur de l'écart : vert si l'écart est ≤ 0,5 % (égal ou meilleur), gris jusqu'à 5 %, orange au-delà.

---

## 6. Replay animé et détail d'un pod

![Replay](../4_Captures_interface/07_replay.png)

À la fin du calcul, le meilleur planning de chaque moteur est rejoué. En Duel, les deux replays sont côte à côte et synchronisés.

- **Les robots** suivent des trajets en L (distance de Manhattan) : aller à vide jusqu'au pod, puis retour chargé à la station.
- **À la station :** le pod en cours de picking est à gauche, la file d'attente à droite.
- **En haut de chaque vue :** le temps, les articles prélevés, les pods traités, et le temps où le **préparateur est inactif** parce qu'il attend un pod (en orange). Sur la capture, à T = 29,3, ALTS a prélevé 54 articles sur 100 et Gurobi 38. Le préparateur a déjà attendu 12,9 avec ALTS, contre 17,7 avec Gurobi. Sur tout le planning : 15,9 contre 20,1.
- **Commandes :** ⏮ début, ▶ / ❚❚ lecture/pause (ou barre d'espace), ⏭ fin, vitesse ×0,5 à ×10, curseur de temps.
- **À la fin**, une carte « ✓ Terminé » rappelle le makespan.

### Clic sur un pod

![Clic sur un pod](../4_Captures_interface/08_clic_sur_un_pod.png)

Un clic sur un pod affiche :
- son stock et sa position ;
- le robot qui le transporte et son rang dans la tournée ;
- les horaires : départ du robot, prise du pod, arrivée à la station ;
- son **attente à la station** et son picking (début, fin, nombre d'articles).

Le pod est entouré en pointillés **dans les deux vues**, ce qui permet de voir comment chaque méthode le traite.

**Exemple de la capture :** pod 7 (stock 13 articles). Dans le planning d'ALTS, le robot 1 part à 34,5, prend le pod à 37,0 et arrive à la station à 42,0 ; c'est le 4e pod de sa tournée. Le pod est traité dès son arrivée (attente 0) : picking de 42,0 à 43,8, pour 6 articles. Côté Gurobi, au même instant, ce pod est déjà en cours de picking (à gauche de la station).

---

## 7. Courbe de convergence

![Convergence, deux échelles](../4_Captures_interface/09_convergence_deux_echelles.png)

C'est le meilleur makespan au cours du temps, en échelle logarithmique. En pointillés : la borne inférieure de Gurobi. En tirets : la valeur de l'article (moyenne ALTS en vert, Gurobi 1 h en violet).

**« Deux échelles » (affichage par défaut).** Chaque moteur a son propre axe de temps, sous le graphique et à sa couleur : ALTS de 0,06 à 28 s, Gurobi de 8 à 300 s. Les deux trajectoires occupent toute la largeur et se superposent, ce qui permet de comparer leur forme.

![Convergence, échelle commune](../4_Captures_interface/10_convergence_echelle_commune.png)

**« Échelle commune ».** Un seul axe : le vrai temps de chaque moteur depuis son démarrage, ce qui permet de comparer leurs vitesses. ALTS atteint 45,90 en 0,3 s et termine ses 10 runs en 28 s. Gurobi met 8,5 s à trouver sa première solution (142,5) et 213 s à atteindre 50,10.

---

## 8. Diagramme de Gantt

![Gantt comparé](../4_Captures_interface/11_gantt.png)

C'est le planning détaillé. Avec « Comparer », les deux Gantt sont l'un sous l'autre, sur le même axe de temps. On peut aussi n'afficher que Gurobi ou qu'ALTS.

- **Lignes robots :** trajet à vide en clair, pod transporté en couleur pleine (avec le numéro du pod).
- **Ligne préparateur :** picking de chaque pod, à la couleur du robot qui l'a apporté.
- **Hachures orange :** le préparateur attend un pod. C'est là qu'un planning perd du temps.
- **Exemple :** ALTS (makespan 45,90) laisse le préparateur inactif 15,9, contre 20,1 pour Gurobi (makespan 50,10).

---

## 9. Analyse d'ALTS : roulette ALNS et dispersion des runs

### Les deux voisinages

Une solution d'ALTS est une **liste ordonnée de tous les pods**. Le décodage prend les premiers pods jusqu'à couvrir la demande : ce sont les pods choisis. L'ordre fixe ensuite l'affectation aux robots et l'ordre d'arrivée à la station. Pour fabriquer un voisin, on échange des pods dans la liste.

| Voisinage | Mouvement | Exemple (les 4 premiers sont choisis) | Effet |
|---|---|---|---|
| **N1** | Échanger un pod choisi avec un autre pod, choisi ou non | `[4, 7, 2, 9 \| 1, 5]` → `[4, 1, 2, 9 \| 7, 5]` | Petit mouvement : fait entrer un nouveau pod ou change l'ordre |
| **N2** | Échanger deux blocs de 2 pods consécutifs | `[4, 7, 2, 9 \| 1, 5]` → `[1, 5, 2, 9 \| 4, 7]` | Mouvement plus gros : aide à sortir d'un optimum local |

### Roulette ALNS

![Roulette ALNS](../4_Captures_interface/12_roulette_alns.png)

Avant chaque voisin, on tire N1 ou N2 au hasard, avec une probabilité proportionnelle à leur poids. Le voisinage tiré marque des points :
- **5** s'il donne une nouvelle meilleure solution ;
- **2** s'il fait mieux que la solution courante ;
- **0,6** sinon.

Son poids est ensuite mis à jour par la formule (23) : poids = 0,5 × ancien poids + 0,5 × (points ÷ tirages).

**Lecture du graphique (20p, 10 runs à la suite) :**
- **Pic au début de chaque run.** Les poids repartent de 1, et presque chaque tirage améliore la solution.
- **Descente vers 0,6 environ.** Quand la solution est bonne, les améliorations deviennent rares et chaque tirage rapporte 0,6.
- **N1 et N2 restent presque confondus** (0,61 et 0,61 à la fin). Les tirages se partagent à peu près 50/50 : 12 383 pour N1 et 12 617 pour N2 sur le dernier run. Sur ces instances, aucun voisinage ne domine : ils sont complémentaires.

### Dispersion des runs

![Dispersion des runs](../4_Captures_interface/13_dispersion_des_runs.png)

Chaque point est le meilleur makespan d'un run. La boîte va du 1er au 3e quartile ; le trait plein est la médiane, le pointillé la moyenne.

- **Sur 20p :** 10 runs, moyenne 46,38, écart-type 0,70, meilleur 45,90 (6 runs sur 10), pire 47,70.
- La moyenne de l'article (45,90, tirets verts) est au bord bas de la boîte, au niveau de nos meilleurs runs. Gurobi à 5 min (50,10, pointillés violets) est au-delà du pire run d'ALTS.

---

## 10. Une grande instance : 100 pods

![ALTS sur 100 pods](../4_Captures_interface/14_alts_100p.png)

Sur 100 pods, Gurobi n'est pas proposé, car le modèle ne tient pas en mémoire. ALTS seul, 5 runs :
- **meilleur 318,60**, moyenne 324,90, écart-type 3,75 ;
- 170,9 s au total, soit 34 s par run dans l'interface (28 s par run lors de la campagne lancée sans interface) ;
- 62 pods choisis.

La moyenne de l'article est 311,67, soit un écart de +4,2 % sur 5 runs. La campagne complète à 10 runs donne +3,6 % (voir la section 13).

![Dispersion des 10 runs sur 100 pods](../4_Captures_interface/21_dispersion_100p.png)

**Avec 10 runs** (relancés dans l'interface, mêmes valeurs que la campagne) : moyenne 322,98, écart-type 9,32, meilleur **303,30**, pire 340,80.

- **Comparaison principale, moyenne contre moyenne :** 322,98 contre 311,67, soit +3,6 %.
- **En complément :** notre meilleur run (303,30) est **2,7 % sous la moyenne de l'article**. C'est le point isolé à gauche de la ligne verte.
- La largeur de la boîte montre que nos runs sont plus dispersés que ceux de l'article (écart-type 9,3 contre environ 4,5). Selon la graine, ALTS trouve parfois bien mieux et parfois moins bien : c'est ce qui donne un meilleur run très bas et une moyenne un peu au-dessus de l'article.

Le replay montre les 5 robots qui circulent dans la grille 10 × 15, avec la file d'attente à la station. Sur la capture, à T = 233,6, 513 articles sur 600 sont prélevés et 46 pods sur 62 traités. Le préparateur a déjà attendu 79,5 ; sur tout le planning, il attend 138,6. Il est souvent à court de pods : les robots, et non le préparateur, sont le goulot.

---

## 11. Exporter

![Menu Exporter](../4_Captures_interface/15_exporter.png)

Le bouton **Exporter** (panneau Moteurs) ouvre un menu. Il agit sur le calcul affiché, en cours, terminé ou rouvert depuis l'historique.

| Choix | Contenu |
|---|---|
| Résultats et plannings · CSV (zip) | `resume.csv` (makespan, temps, statut, borne, gap, moyenne, écart à l'article) ; `robots_<moteur>.csv` (trajets de chaque robot) ; `preparateur_<moteur>.csv` (arrivée, picking et attente de chaque pod) ; `convergence_<moteur>.csv` ; `runs_alts.csv` ; `parametres.json` |
| Entrepôt · PNG | Les vues de l'entrepôt telles qu'affichées (côte à côte en Duel) |
| Convergence, Gantt, Roulette ALNS, Dispersion · PNG | Le graphique correspondant, en haute définition |

Les CSV utilisent le séparateur `;` et la virgule décimale : ils s'ouvrent directement dans Excel en français.

---

## 12. Historique

![Historique](../4_Captures_interface/16_historique.png)

Chaque calcul lancé depuis l'interface est enregistré dans `3_Interface/runs/`, dans un dossier par lancement. La liste « Historique » les affiche du plus récent au plus ancien, avec la date, l'instance, le mode et le résultat. Exemple : « 10/12 22:44 · 20p_3r · Duel · ALTS 45.90 / Gurobi 50.10 ».

**OUVRIR** réaffiche le calcul sans rien relancer : entrepôt, cartes, verdict, courbes, replay, Gantt et export. Utile en soutenance pour montrer un calcul de 5 min ou de 1 h en quelques secondes.

Les calculs faits avant l'ajout du graphique de la roulette (avant le 10/12 à 22 h 30) s'ouvrent sans ce graphique.

---

## 13. Onglet « Résultats de la campagne »

![Résultats de la campagne](../4_Captures_interface/17_resultats.png)

Cet onglet présente la campagne complète faite sur le PC fixe : Gurobi limité à 1 h et ALTS 10 runs, sur les 13 instances. Rien n'est relancé : la source est `tableau_recap.csv`.

**Les cinq chiffres clés :**
- **+1,8 %** : écart moyen de notre ALTS à l'article, de −0,3 à +3,6 % selon l'instance ;
- **6 à 26 %** : ALTS plus court que Gurobi limité à 1 h, de 20 à 40 pods ;
- **15 pods** : plus grande instance où Gurobi prouve l'optimum (ALTS le retrouve à chaque run) ;
- **28 s** : temps d'un run d'ALTS sur 100 pods. Gurobi manque de mémoire dès 50 pods ;
- **7 instances** : notre meilleur run bat la moyenne de l'article (jusqu'à −3,3 % sur 90 pods).

**Les deux graphiques :**
- le makespan selon la taille de l'instance : ALTS avec ses barres meilleur / pire, Gurobi (point plein = optimal, point creux = limite 1 h), et les valeurs de l'article en pointillés ;
- le temps de calcul, en échelle log : Gurobi atteint la limite de 1 h dès 20 pods, ALTS reste sous 30 s par run.

![Tableau de la campagne](../4_Captures_interface/18_tableau_campagne.png)

**Le tableau** donne, instance par instance :
- Gurobi : résultat, borne, gap, temps, statut, valeur de l'article ;
- ALTS : moyenne, meilleur et pire run, écart-type, temps par run, valeur de l'article ;
- l'écart à l'article (moyenne contre moyenne), le **meilleur run face à la moyenne de l'article** en complément, et l'avance d'ALTS sur Gurobi.

![À retenir](../4_Captures_interface/19_a_retenir.png)

**« À retenir »** résume les conclusions, calculées à partir du tableau.

Sur la fidélité d'ALTS : pour 8 instances sur 9, l'écart à l'article est inférieur à 1,5 écart-type de nos runs, donc du même ordre que le hasard d'un run à l'autre. L'exception est 80p_5r, où la moyenne de l'article (181,26) est meilleure que notre meilleur run (183,0). L'écart est positif sur 8 instances sur 10 : c'est un léger biais, probablement dû à des détails que l'article ne précise pas (générateur aléatoire, départage des égalités, solution initiale).

Le bouton **Exporter** de l'onglet donne le tableau en CSV et les deux graphiques en PNG.

---

## 14. Tests automatiques (CI)

![Tests](../4_Captures_interface/20_tests_ci.png)

Le bouton **LANCER LES TESTS** exécute les 14 tests unitaires et affiche le pipeline : Données → ALTS → Gurobi → Interface. Ce sont les mêmes tests que ceux lancés par GitHub Actions à chaque push (`.github/workflows/ci.yml`). En ligne de commande, depuis `3_Interface` :

```bash
python -m unittest discover -s tests -v
```

| Groupe | Ce qui est vérifié |
|---|---|
| Données | Les 13 instances se chargent ; temps de trajet = distance de Manhattan (retour chargé = 2 × aller) ; le stock couvre la demande |
| ALTS | Décodage exhaustif sur 6p = optimum 16,5 ; ALTS retrouve l'optimum 18,3 sur 8p ; plannings faisables ; les suivis (progression, roulette) ne changent pas le résultat |
| Gurobi | 6p_2r résolu à l'optimum 16,5, planning faisable (test ignoré si gurobipy est absent) |
| Interface | L'application se construit ; lecture des fichiers de suivi Windows ; conversion des plannings ; relecture d'un calcul passé ; lecture de la campagne |

---

## 15. Hypothèse simplificatrice du modèle

**Les robots ne ramènent pas les pods en stockage : c'est normal, c'est le modèle de l'article.**

Un robot apporte son pod à la station, le dépose et repart aussitôt vers sa mission suivante. Le pod attend dans la file, puis le préparateur le traite. Le retour du pod à son emplacement après le picking n'est pas modélisé : c'est une hypothèse de l'article, reprise dans notre MIP et dans ALTS. Dans le replay, un pod traité réapparaît donc à sa place avec un ✓, sans robot pour le ramener.

**Piste d'amélioration :** modéliser ce retour, soit par le même robot avant sa mission suivante, soit par un autre robot. Les tournées s'allongeraient, et donc le makespan.

---

## 16. Comment c'est construit

```
3_Interface/
├── app.py           l'interface : mise en page, rafraîchissement toutes les 0,6 s, graphiques, export
├── moteur.py        lance les calculs dans des processus séparés et lit leur suivi ;
│                    historique (Archive) et lecture de la campagne (tableau_recap.csv)
├── runner_alts.py   lance 2_ALTS/alts.py avec ses fonctions de suivi
├── assets/
│   ├── entrepot.js  vue animée de l'entrepôt (canvas), replay, clic sur un pod, export PNG
│   └── style.css    thème clair « verre dépoli »
├── tests/           tests automatiques (unittest)
└── runs/            créé automatiquement : un dossier par calcul lancé
```

- **Processus séparés.** Chaque moteur tourne dans son propre processus Python : l'interface ne gèle jamais, et ARRÊTER coupe le calcul proprement.
- **Suivi en direct.** Le moteur écrit une ligne JSON par événement dans `runs/<date>_<instance>_<mode>/<moteur>_live.jsonl` (début, nouvelle solution, progression, poids de la roulette, fin de run, fin). L'interface relit ce fichier toutes les 0,6 s.
- **Aucun changement de modèle ni d'algorithme.**
  - `modele_hcop.py` accepte une limite de temps en 2e argument et écrit son suivi seulement si l'interface le demande.
  - `alts.py` accepte deux fonctions de suivi facultatives (`suivi`, `suivi_alns`). Elles lisent l'état de l'algorithme sans le modifier, ce que vérifient les tests.
  - Lancés seuls avec F5, les deux codes se comportent exactement comme avant.
- **Duel séquentiel.** Gurobi démarre au moment où ALTS se termine. Chaque moteur a son propre chronomètre, qui part de son démarrage.

---

## 17. Dépannage

| Symptôme | Solution |
|---|---|
| Les modifications du code n'apparaissent pas | Fichier → Réinitialiser dans Spyder, puis redémarrer le noyau, puis F5 |
| « Address already in use » au lancement | L'interface tourne déjà : redémarrer le noyau, puis F5 |
| Erreur « Callback function not found » dans la console | Un onglet ouvert sur l'ancienne version : recharger la page du navigateur |
| Gurobi refusé ou « licence académique requise » | Pas de `gurobi.lic` sur ce poste : choisir 6p_2r, 8p_2r ou le mode ALTS, ou installer sa propre licence académique |
| Gurobi non proposé | Instance de plus de 40 pods : mémoire insuffisante, utiliser ALTS |
