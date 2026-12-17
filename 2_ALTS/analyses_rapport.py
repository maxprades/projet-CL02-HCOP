# -*- coding: utf-8 -*-
# =====================================================================
#  PROJET CL02 - Analyses complémentaires du rapport (section 7)
#
#  Ce fichier recalcule les chiffres du rapport qui ne sortent pas
#  directement d'alts.py ou de modele_hcop.py :
#    1. notre borne inférieure LB et l'écart GapLB (tableau 5) ;
#    2. le test de Student (version de Welch) : nos 10 runs contre la
#       moyenne et la variance publiées dans l'article (tableau IX) ;
#    3. la robustesse : la meilleure liste d'ALTS rejouée 1 000 fois avec
#       des temps de trajet tirés au hasard entre -20 % et +20 %.
#
#  Il lit les résultats officiels (sortie/resultat_alts_<instance>.txt) :
#  il ne relance pas la campagne. Seule la partie 3 relance ALTS, sur
#  trois instances, pour retrouver la meilleure liste (même graine).
#
#  Utilisation : python analyses_rapport.py   (environ 1 minute)
#  Résultat    : affiché et écrit dans sortie/analyses_rapport.txt
#  Bibliothèque nécessaire : scipy (pip install scipy)
# =====================================================================

import os
import re
import math
import random
import statistics

import numpy as np
from scipy.optimize import milp, LinearConstraint, Bounds
from scipy import stats

import alts

DOSSIER = os.path.dirname(os.path.abspath(__file__))

# Tableau IX de l'article : moyenne f* et variance v d'ALTS sur 10 runs
ARTICLE = {"10p_2r": (20.40, 0.00), "20p_3r": (45.90, 0.00), "30p_4r": (69.33, 1.87),
           "40p_4r": (93.81, 0.82), "50p_4r": (139.50, 2.48), "60p_4r": (217.23, 9.13),
           "70p_4r": (216.54, 8.32), "80p_5r": (181.26, 3.46), "90p_5r": (236.28, 9.44),
           "100p_5r": (311.67, 20.53)}

lignes = []


def afficher(texte=""):
    print(texte)
    lignes.append(texte)


def runs_officiels(nom):
    """Les 10 makespans de la campagne officielle (fichier écrit par alts.py)."""
    with open(os.path.join(DOSSIER, "sortie", "resultat_alts_" + nom + ".txt"), encoding="utf-8") as f:
        texte = f.read()
    valeurs = re.search(r"Makespan par run : (.*)", texte).group(1)
    return [float(v) for v in valeurs.split(",")]


# =====================================================================
#  1. Borne inférieure LB
#     LB = max(LB_prep, LB_rob)
#     - LB_prep : le préparateur prélève les D articles (0,3 par article)
#       et ne peut pas commencer avant l'arrivée du premier pod.
#     - LB_rob  : les pods apportés doivent couvrir la demande. W* = temps
#       de trajet total minimal d'un ensemble de pods qui couvre la
#       demande (petit programme linéaire en 0-1). Partagé entre les
#       robots, puis suivi d'au moins un prélèvement.
# =====================================================================

def borne_inferieure(d):
    n = d["n_pod"]
    trajet = [d["Tp"][i] + d["Td"][i] for i in range(n)]      # aller à vide + retour chargé
    D = sum(d["demande"])

    lb_prep = min(trajet) + d["Th"] * D

    # min somme(trajet[i] * x[i])  avec  somme(A[i][c] * x[i]) >= demande[c],  x[i] = 0 ou 1
    stock = np.array(d["A"], dtype=float).T                    # une ligne par référence
    res = milp(c=np.array(trajet, dtype=float),
               constraints=LinearConstraint(stock, lb=np.array(d["demande"], dtype=float)),
               integrality=np.ones(n), bounds=Bounds(0, 1))
    lb_rob = res.fun / d["n_robot"] + d["Th"]

    return max(lb_prep, lb_rob)


afficher("1. BORNE INFÉRIEURE LB ET ÉCART GapLB = (moyenne ALTS - LB) / LB")
afficher(f"{'Instance':<10}{'LB':>9}{'Moy. ALTS':>11}{'GapLB':>9}")
for nom in alts.INSTANCES:
    d = alts.lire_instance(nom)
    lb = borne_inferieure(d)
    moyenne = statistics.mean(runs_officiels(nom))
    afficher(f"{nom:<10}{lb:>9.2f}{moyenne:>11.2f}{100 * (moyenne - lb) / lb:>8.1f} %")
afficher()


# =====================================================================
#  2. Test de Welch : notre moyenne est-elle vraiment différente de
#     celle de l'article ? (seuil 5 %, 10 runs de chaque côté)
# =====================================================================

afficher("2. TEST DE WELCH : nos 10 runs contre la moyenne et la variance de l'article")
afficher(f"{'Instance':<10}{'Nous':>9}{'Article':>9}{'Écart':>9}{'p-valeur':>10}  Conclusion")
significatifs = 0
for nom, (moy_art, var_art) in ARTICLE.items():
    x = runs_officiels(nom)
    moy = statistics.mean(x)
    if statistics.stdev(x) == 0 and var_art == 0:
        afficher(f"{nom:<10}{moy:>9.2f}{moy_art:>9.2f}{'':>9}{'-':>10}  identique (aucune dispersion)")
        continue
    p = stats.ttest_ind_from_stats(moy, statistics.stdev(x), 10,
                                   moy_art, math.sqrt(var_art), 10, equal_var=False).pvalue
    if p < 0.05:
        significatifs += 1
    afficher(f"{nom:<10}{moy:>9.2f}{moy_art:>9.2f}{100 * (moy - moy_art) / moy_art:>+8.1f} %{p:>10.3f}  "
             + ("écart significatif" if p < 0.05 else "écart dû au hasard possible"))
afficher(f"Écart significatif sur {significatifs} instances sur 9 (10p_2r : identique).")
afficher()


# =====================================================================
#  3. Robustesse : temps de trajet réels différents du modèle
#     On rejoue la meilleure liste d'ALTS 1 000 fois. À chaque fois,
#     chaque trajet (aller et retour, tirés séparément) est multiplié
#     par un nombre au hasard entre 0,8 et 1,2, puis la liste est
#     décodée à nouveau avec ces temps.
# =====================================================================

afficher("3. ROBUSTESSE : meilleure liste d'ALTS, temps de trajet à +/- 20 %, 1 000 tirages")
for nom in ("20p_3r", "40p_4r", "100p_5r"):
    d = alts.lire_instance(nom)
    x = runs_officiels(nom)
    graine = x.index(min(x)) + 1                  # le run n est lancé avec la graine n
    liste, makespan = alts.alts(d, graine=graine)

    hasard = random.Random(2026)                  # graine fixe : résultat reproductible
    hausses = []
    for _ in range(1000):
        d_perturbe = dict(d)
        d_perturbe["Tp"] = [t * hasard.uniform(0.8, 1.2) for t in d["Tp"]]
        d_perturbe["Td"] = [t * hasard.uniform(0.8, 1.2) for t in d["Td"]]
        nouveau, _ = alts.decoder(liste, d_perturbe)
        hausses.append(100 * (nouveau - makespan) / makespan)
    hausses.sort()
    afficher(f"{nom:<10} makespan {makespan:7.2f} | hausse moyenne {statistics.mean(hausses):+.1f} % | "
             f"95 % des cas sous {hausses[949]:+.1f} %")

with open(os.path.join(DOSSIER, "sortie", "analyses_rapport.txt"), "w", encoding="utf-8") as f:
    f.write("\n".join(lignes) + "\n")
print("\nRésultats écrits dans sortie/analyses_rapport.txt")
