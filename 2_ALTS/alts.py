# -*- coding: utf-8 -*-
# =====================================================================
#  PROJET CL02 - Partie 2 : la métaheuristique ALTS
#  Article : Zhao et al. (2024), section IV
#
#  ALTS = recherche tabou (TS) + choix adaptatif du voisinage (ALNS)
#
#  L'idée en 3 phrases :
#    1. Une solution est une LISTE DE PODS dans un certain ordre.
#    2. Le DÉCODAGE transforme cette liste en planning complet
#       (pods choisis, robots, préparateur) et calcule le makespan.
#    3. ALTS modifie la liste petit à petit (en échangeant des pods)
#       et garde la meilleure liste trouvée.
#
#  Utilisation : F5 lance ALTS sur toutes les instances de la liste INSTANCES.
#  Pas besoin de Gurobi ni de licence.
# =====================================================================

import os
import sys
import json
import random
import time
import csv
from datetime import datetime

# Instances lancées à la suite (F5 lance toute la liste).
# Pour n'en lancer qu'une : INSTANCES = ["20p_3r"]
INSTANCES = ["6p_2r", "8p_2r", "10p_2r", "15p_2r", "20p_3r", "30p_4r", "40p_4r",
             "50p_4r", "60p_4r", "70p_4r", "80p_5r", "90p_5r", "100p_5r"]
NB_RUNS = 10          # nombre d'exécutions indépendantes (10 dans l'article)

# Paramètres de l'article (section V-B, calibrés par la méthode de Taguchi)
ITER_EXT = 500        # itérations extérieures : 1 mouvement effectué à chaque fois
ITER_INT = 50         # voisins testés par itération -> 500 x 50 = 25 000 évaluations
D_MIN = 4             # durée tabou minimale (en itérations extérieures)
D_MAX = 20            # durée tabou maximale
P = 0.1               # pénalité de la mémoire long terme
RHO = 0.5             # poids de l'historique dans la mise à jour des poids, formule (23)

# Nos choix là où l'article n'est pas précis (section 6.3 du rapport) :
#   - la durée tabou est comptée en itérations EXTÉRIEURES (un mouvement par itération) ;
#   - un mouvement est identifié par les PODS échangés, pas par leurs positions ;
#   - la liste tabou et la pénalité portent sur le mouvement réellement effectué ;
#   - dans N2, les deux blocs échangés ne doivent pas se chevaucher.
# Les résultats sont reproductibles : le run n utilise la graine n (random.seed).

# Valeurs de l'article, pour comparer (makespan moyen d'ALTS sur 10 runs,
# ou optimum de Gurobi pour les petites instances)
REFERENCE = {"6p_2r": 16.5, "8p_2r": 18.3, "10p_2r": 20.40, "15p_2r": 27.3,
             "20p_3r": 45.90, "30p_4r": 69.33, "40p_4r": 93.81,
             "50p_4r": 139.50, "60p_4r": 217.23, "70p_4r": 216.54,
             "80p_5r": 181.26, "90p_5r": 236.28, "100p_5r": 311.67}

DOSSIER = os.path.dirname(os.path.abspath(__file__))


# =====================================================================
#  1. LECTURE DE L'INSTANCE
# =====================================================================

def lire_instance(nom):
    """Lit le fichier JSON des auteurs et calcule la demande totale par référence."""
    with open(os.path.join(DOSSIER, "instances", nom + ".json")) as f:
        d = json.load(f)[0]

    # demande[c] = nombre total d'articles de la référence c à prélever
    d["demande"] = [0] * d["n_commodity_type"]
    for commande in d["B"]:
        for c in range(d["n_commodity_type"]):
            d["demande"][c] += commande[c]
    return d


# =====================================================================
#  2. LE DÉCODAGE EN 4 ÉTAPES (section IV-A)
#     liste de pods  ->  planning  ->  makespan
# =====================================================================

def decoder(liste, d):
    A = d["A"]                 # A[i][c] = stock de la référence c dans le pod i
    TP = d["Tp"]               # trajet à vide : station -> pod i
    TQ = d["Td"]               # trajet chargé : pod i -> station
    TH = d["Th"]               # temps pour prélever 1 article
    refs = range(d["n_commodity_type"])

    # ---- Étape 1 : choix des pods ----
    # On prend les pods dans l'ordre de la liste jusqu'à avoir assez de
    # stock pour couvrir toute la demande (contrainte 22 de l'article).
    choisis = []
    stock = [0] * len(d["demande"])
    for i in liste:
        choisis.append(i)
        for c in refs:
            stock[c] += A[i][c]
        if all(stock[c] >= d["demande"][c] for c in refs):
            break

    # Puis on retire les pods qui ne serviraient à rien : ceux dont tout
    # le contenu utile est déjà fourni par les pods placés avant eux.
    reste = list(d["demande"])
    utiles = []
    for i in choisis:
        sert_a_quelque_chose = False
        for c in refs:
            pris = min(A[i][c], reste[c])
            if pris > 0:
                reste[c] -= pris
                sert_a_quelque_chose = True
        if sert_a_quelque_chose:
            utiles.append(i)
    choisis = utiles

    # ---- Étape 2 : robots ----
    # Chaque pod choisi, dans l'ordre de la liste, est confié au robot
    # qui se libère le plus tôt (à égalité : le plus petit numéro).
    libre = [0.0] * d["n_robot"]          # date où chaque robot est libre, à la station
    robots = [[] for r in range(d["n_robot"])]
    arrivee = {}                          # date d'arrivée de chaque pod à la station
    for i in choisis:
        r = libre.index(min(libre))       # le robot libre le plus tôt
        arrivee[i] = libre[r] + TP[i] + TQ[i]   # aller à vide + retour chargé
        libre[r] = arrivee[i]
        robots[r].append(i)

    # ---- Étape 3 : préparateur ----
    # Il traite les pods dans leur ordre d'arrivée et prend dans chaque
    # pod le maximum d'articles encore demandés.
    # (L'article sert d'abord la plus petite commande : cela change QUELLE
    #  commande reçoit les articles, pas leur nombre, donc pas le makespan.)
    ordre = sorted(choisis, key=lambda i: arrivee[i])
    reste = list(d["demande"])
    t = 0.0                               # date où le préparateur est libre
    picking = []                          # (pod, arrivée, début, fin)
    for i in ordre:
        nb_articles = 0
        for c in refs:
            pris = min(A[i][c], reste[c])
            reste[c] -= pris
            nb_articles += pris
        debut = max(t, arrivee[i])        # il attend le pod s'il n'est pas arrivé
        fin = debut + TH * nb_articles
        picking.append((i, arrivee[i], debut, fin))
        t = fin

    # ---- Étape 4 : makespan ----
    # Une fois tous les choix fixés, le MIP devient un simple calcul de dates :
    # chaque tâche commence au plus tôt. C'est ce qu'on vient de faire.
    makespan = round(t, 6)
    planning = {"choisis": choisis, "robots": robots, "picking": picking}
    return makespan, planning


# =====================================================================
#  3. LES DEUX VOISINAGES (section IV-B-3)
#     Un "mouvement" = un petit changement de la liste.
#     nb_choisis = nombre de pods choisis (la partie utile, au début de la liste).
# =====================================================================

def voisin_N1(liste, nb_choisis):
    """N1 : échanger un pod choisi avec un autre pod (choisi ou non)."""
    a = random.randrange(nb_choisis)
    b = random.randrange(len(liste))
    while b == a:
        b = random.randrange(len(liste))
    nouvelle = liste[:]                               # copie de la liste
    nouvelle[a], nouvelle[b] = liste[b], liste[a]
    mouvement = ("N1", frozenset([liste[a], liste[b]]))   # identité du mouvement
    return nouvelle, mouvement


def voisin_N2(liste, nb_choisis):
    """N2 : échanger deux blocs de 2 pods consécutifs (le 1er bloc commence dans les choisis)."""
    n = len(liste)
    a = random.randrange(min(nb_choisis, n - 1))      # bloc 1 = positions a et a+1
    b = random.randrange(n - 1)                       # bloc 2 = positions b et b+1
    while abs(b - a) < 2:                             # les deux blocs ne doivent pas se chevaucher
        b = random.randrange(n - 1)
    nouvelle = liste[:]
    nouvelle[a], nouvelle[a + 1] = liste[b], liste[b + 1]
    nouvelle[b], nouvelle[b + 1] = liste[a], liste[a + 1]
    mouvement = ("N2", frozenset([(liste[a], liste[a + 1]), (liste[b], liste[b + 1])]))
    return nouvelle, mouvement


def roulette(poids):
    """Tire 'N1' ou 'N2' au hasard, proportionnellement à leur poids."""
    tirage = random.uniform(0, sum(poids.values()))
    cumul = 0
    for nom in poids:
        cumul += poids[nom]
        if tirage <= cumul:
            return nom
    return nom


# =====================================================================
#  4. ALTS (Algorithme 1 de l'article)
# =====================================================================

def alts(d, graine, suivi=None, suivi_alns=None):
    """suivi (facultatif) : fonction appelée à la fin de chaque itération extérieure
    avec (itération, meilleur makespan, meilleure liste). Utilisée par l'interface
    pour afficher la progression en direct ; elle ne change rien à l'algorithme.
    suivi_alns (facultatif) : appelée au même moment avec (itération, poids de la
    roulette, nombre de tirages de N1 et N2), pour afficher l'apprentissage de l'ALNS."""
    random.seed(graine)                    # graine = numéro du run, pour pouvoir le refaire

    # Solution de départ : une liste au hasard
    s = list(range(d["n_pod"]))
    random.shuffle(s)
    f_s, plan_s = decoder(s, d)
    meilleure, f_meilleure = s[:], f_s     # meilleure solution trouvée (s* dans l'article)

    poids = {"N1": 1.0, "N2": 1.0}         # poids de la roulette (ALNS)
    score = {"N1": 0.0, "N2": 0.0}         # S(n) : points accumulés par chaque voisinage
    nb_tirages = {"N1": 0, "N2": 0}        # U(n) : nombre de fois où il a été tiré
    tabou = {}                             # mémoire court terme : mouvement -> interdit jusqu'à l'itération...
    nb_executions = {}                     # mémoire long terme : T(m) = nombre de fois où m a été fait

    if d["n_pod"] < 5:                     # N2 a besoin d'au moins 5 pods
        poids["N2"] = 0.0

    for it in range(ITER_EXT):
        nb_choisis = len(plan_s["choisis"])
        retenu = None                      # meilleur voisin retenu à cette itération
        f_retenu_penalise = float("inf")   # sa valeur pénalisée (f*_P dans l'article)

        for k in range(ITER_INT):
            # (ALNS) choisir un voisinage par roulette, puis un mouvement au hasard
            nom = roulette(poids)
            if nom == "N1":
                s2, m = voisin_N1(s, nb_choisis)
            else:
                s2, m = voisin_N2(s, nb_choisis)
            f2, plan2 = decoder(s2, d)

            # (ALNS) récompenser le voisinage, puis mettre à jour son poids (formule 23)
            if f2 < f_meilleure:
                score[nom] += 5            # nouvelle meilleure solution
            elif f2 < f_s:
                score[nom] += 2            # mieux que la solution courante
            else:
                score[nom] += 0.6          # autres cas
            nb_tirages[nom] += 1
            poids[nom] = (1 - RHO) * poids[nom] + RHO * score[nom] / nb_tirages[nom]

            # (TS) valeur pénalisée : on décourage les mouvements déjà faits souvent
            f2_penalise = f2 + P * nb_executions.get(m, 0)
            est_tabou = tabou.get(m, -1) >= it

            if f2 < f_meilleure:
                # Critère d'aspiration : meilleur que tout ce qu'on a vu -> accepté même si tabou
                meilleure, f_meilleure = s2[:], f2
                retenu = (s2, f2, plan2, m)
                f_retenu_penalise = f2_penalise
            elif f2_penalise < f_retenu_penalise and not est_tabou:
                retenu = (s2, f2, plan2, m)
                f_retenu_penalise = f2_penalise

        # On se déplace vers le voisin retenu (même s'il est moins bon : c'est
        # ce qui permet de sortir des optimums locaux)
        if retenu is not None:
            s, f_s, plan_s, m = retenu
            tabou[m] = it + random.randint(D_MIN, D_MAX)          # mémoire court terme
            nb_executions[m] = nb_executions.get(m, 0) + 1        # mémoire long terme

        if suivi_alns is not None:
            suivi_alns(it + 1, dict(poids), dict(nb_tirages))
        if suivi is not None:
            suivi(it + 1, f_meilleure, meilleure)

    return meilleure, f_meilleure


# =====================================================================
#  5. PROGRAMME PRINCIPAL : 10 runs sur chaque instance de la liste
# =====================================================================

def lancer_instance(nom):
    """10 runs d'ALTS sur une instance, affichage et enregistrement des résultats."""
    d = lire_instance(nom)
    print("=" * 60)
    print("Instance :", nom, "| Pods :", d["n_pod"], "| Robots :", d["n_robot"],
          "| Articles à prélever :", sum(d["demande"]))
    print("ALTS :", NB_RUNS, "runs de", ITER_EXT, "x", ITER_INT, "évaluations")
    print()

    resultats = []
    for run in range(1, NB_RUNS + 1):
        debut = time.time()
        liste, makespan = alts(d, graine=run)
        duree = time.time() - debut
        resultats.append((run, makespan, duree, liste))
        print(f"Run {run:2d} : makespan = {makespan:7.2f}   ({duree:.1f} s)")

    # Statistiques sur les runs (comme les tableaux VII à X de l'article)
    valeurs = [r[1] for r in resultats]
    moyenne = sum(valeurs) / len(valeurs)
    variance = sum((v - moyenne) ** 2 for v in valeurs) / len(valeurs)
    ecart_type = variance ** 0.5
    temps_moyen = sum(r[2] for r in resultats) / len(resultats)
    meilleur_run = min(resultats, key=lambda r: r[1])
    reference = REFERENCE.get(nom)
    ecart_ref = 100 * (moyenne - reference) / reference if reference else None

    # Tout ce qui suit est affiché ET écrit dans sortie/resultat_alts_<instance>.txt
    sortie = os.path.join(DOSSIER, "sortie")
    os.makedirs(sortie, exist_ok=True)
    lignes = []
    def afficher(*morceaux):
        ligne = " ".join(str(mo) for mo in morceaux)
        print(ligne)
        lignes.append(ligne)

    afficher()
    afficher("=================== RÉSULTAT ALTS ===================")
    afficher("Instance         :", nom, "|", NB_RUNS, "runs de", ITER_EXT, "x", ITER_INT)
    afficher("Makespan par run :", ", ".join(str(round(v, 2)) for v in valeurs))
    afficher("Makespan moyen   :", round(moyenne, 2))
    afficher("Meilleur / pire  :", round(min(valeurs), 2), "/", round(max(valeurs), 2))
    afficher("Variance         :", round(variance, 2), "| écart-type :", round(ecart_type, 2))
    afficher("Temps moyen      :", round(temps_moyen, 1), "s par run")
    if reference:
        if nom in ["6p_2r", "8p_2r", "15p_2r"]:
            afficher("Référence        :", reference, "(optimum Gurobi, instance hors article)")
        else:
            afficher("Référence        :", reference, "(ALTS dans l'article)")
        afficher("Écart moyenne / référence :", round(ecart_ref, 2), "%")

    # Planning détaillé de la meilleure solution
    makespan, plan = decoder(meilleur_run[3], d)
    afficher()
    afficher("Meilleure solution (run", meilleur_run[0], ") :")
    for r in range(d["n_robot"]):
        afficher("  Robot", r, ": pods", plan["robots"][r])
    for (i, arrivee, debut, fin) in plan["picking"]:
        afficher(f"  Pod {i:3d} : arrive à {arrivee:6.1f} | picking de {debut:6.1f} à {fin:6.1f}")

    with open(os.path.join(sortie, "resultat_alts_" + nom + ".txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(lignes) + "\n")

    # Une ligne par instance dans resultats_alts.csv (séparateur ; et virgule décimale pour Excel)
    nombre = lambda x: str(round(x, 2)).replace(".", ",")
    chemin = os.path.join(sortie, "resultats_alts.csv")
    nouveau = not os.path.exists(chemin)
    with open(chemin, "a", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        if nouveau:
            w.writerow(["date", "instance", "runs", "moyenne", "meilleur", "pire",
                        "variance", "ecart_type", "temps_moyen_s", "reference", "ecart_ref_%"])
        w.writerow([datetime.now().strftime("%d/%m/%Y %H:%M"), nom, NB_RUNS,
                    nombre(moyenne), nombre(min(valeurs)), nombre(max(valeurs)),
                    nombre(variance), nombre(ecart_type), nombre(temps_moyen),
                    nombre(reference) if reference else "",
                    nombre(ecart_ref) if reference else ""])
    print()
    return moyenne, min(valeurs), temps_moyen, reference


if __name__ == "__main__":
    if len(sys.argv) > 1:                  # python alts.py 20p_3r 30p_4r
        INSTANCES = sys.argv[1:]

    debut_campagne = time.time()
    bilan = []
    for nom in INSTANCES:
        moyenne, meilleur, temps_moyen, reference = lancer_instance(nom)
        bilan.append((nom, moyenne, meilleur, temps_moyen, reference))

    # Récapitulatif final de la campagne
    print("=" * 60)
    print("BILAN DE LA CAMPAGNE ALTS (" + str(NB_RUNS) + " runs par instance)")
    print(f"{'Instance':<10}{'Moyenne':>10}{'Meilleur':>10}{'Référence':>11}{'Écart':>9}{'Temps/run':>11}")
    for nom, moyenne, meilleur, temps_moyen, reference in bilan:
        ref = f"{reference:.2f}" if reference else "-"
        ecart = f"{100 * (moyenne - reference) / reference:+.1f} %" if reference else "-"
        print(f"{nom:<10}{moyenne:>10.2f}{meilleur:>10.2f}{ref:>11}{ecart:>9}{temps_moyen:>9.1f} s")
    print("Durée totale :", round((time.time() - debut_campagne) / 60, 1), "min")
    print("Résultats : sortie/resultats_alts.csv et sortie/resultat_alts_<instance>.txt")
