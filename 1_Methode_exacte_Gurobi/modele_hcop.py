# -*- coding: utf-8 -*-
# =====================================================================
#  PROJET CL02 - Modèle MIP du problème HCOP
#  Article : Zhao et al. (2024), "Order Picking Optimization in Smart
#            Warehouses With Human-Robot Collaboration"
#
#  Ce programme :
#    1. lit une instance (fichier JSON fourni par les auteurs)
#    2. écrit le modèle mathématique de l'article (objectif + contraintes)
#    3. enregistre le modèle dans le fichier "modele.lp"
#       (ce fichier s'ouvre avec un éditeur de texte)
#    4. résout le modèle avec Gurobi et affiche la solution
#
#  Utilisation :
#    - Spyder / VS Code : choisir l'instance à la ligne INSTANCE, puis lancer (F5)
#    - Terminal         : python modele_hcop.py 20p_3r
#    - Terminal, avec une limite de temps (en s) : python modele_hcop.py 20p_3r 60
#    - Interface        : lancé automatiquement par 3_Interface/app.py
#
#  Licence : la licence académique WLS (fichier gurobi.lic) est cherchée
#  d'abord dans ce dossier, sinon dans le dossier personnel (C:\Users\<nom>).
#
#  Résultats (dossier "sortie") :
#    - resultats_gurobi.csv : une ligne par exécution (s'ouvre avec Excel)
#    - resultat_<instance>.txt : la solution détaillée
#    - log_<instance>.txt      : le journal complet de Gurobi
# =====================================================================

import os
import sys
import json
import csv
import time
from datetime import datetime

# Le dossier du projet = le dossier où se trouve ce fichier
DOSSIER = os.path.dirname(os.path.abspath(__file__))

# Si gurobi.lic est posé dans le dossier du projet, Gurobi l'utilise
# (à faire AVANT d'importer gurobipy)
LICENCE_LOCALE = os.path.join(DOSSIER, "gurobi.lic")
if os.path.exists(LICENCE_LOCALE):
    os.environ["GRB_LICENSE_FILE"] = LICENCE_LOCALE

import gurobipy as gp
from gurobipy import GRB

INSTANCE = "6p_2r"    # 6p_2r, 8p_2r, 10p_2r, 15p_2r, 20p_3r, 30p_4r, 40p_4r, ...
TEMPS_MAX = 3600      # temps de calcul maximum, en secondes (1 h, comme dans l'article)

# Si une instance est donnée dans le terminal (python modele_hcop.py 30p_4r),
# elle remplace celle de la ligne INSTANCE
if len(sys.argv) > 1:
    INSTANCE = sys.argv[1]
if len(sys.argv) > 2:             # limite de temps donnée dans le terminal ou par l'interface
    TEMPS_MAX = float(sys.argv[2])

FICHIER = os.path.join(DOSSIER, "instances", INSTANCE + ".json")

# Dossier des résultats : "sortie" par défaut.
# L'interface (3_Interface) donne son propre dossier pour ne pas mélanger ses essais
# avec les résultats de la campagne officielle.
SORTIE = os.environ.get("HCOP_SORTIE", os.path.join(DOSSIER, "sortie"))
os.makedirs(SORTIE, exist_ok=True)


# =====================================================================
#  ÉTAPE 1 : LECTURE DES DONNÉES
# =====================================================================

fichier = open(FICHIER)
donnees = json.load(fichier)[0]   # le fichier contient une liste avec une seule instance
fichier.close()

n_pods = donnees["n_pod"]               # nombre de pods        (|I| dans l'article)
n_robots = donnees["n_robot"]           # nombre de robots      (|R|)
n_commandes = donnees["n_order"]        # nombre de commandes   (|O|)
n_refs = donnees["n_commodity_type"]    # nombre de références  (|C|)

A = donnees["A"]     # A[i][c] = quantité de la référence c rangée dans le pod i
B = donnees["B"]     # B[o][c] = quantité de la référence c demandée par la commande o
TP = donnees["Tp"]   # TP[i]   = temps pour aller de la station jusqu'au pod i (robot vide)
TQ = donnees["Td"]   # TQ[i]   = temps pour ramener le pod i jusqu'à la station (robot chargé)
TH = donnees["Th"]   # TH      = temps pour prélever 1 article (le même pour toutes les références)

# En Python, on compte à partir de 0 :
# les pods vont de 0 à n_pods - 1, les robots de 0 à n_robots - 1, etc.
pods = range(n_pods)
robots = range(n_robots)
commandes = range(n_commandes)
refs = range(n_refs)

# Un "rang" k est une position dans une séquence :
# k = 0 pour la 1re mission d'un robot, k = 1 pour la 2e, etc.
rangs = range(n_pods)

# Demande totale = nombre total d'articles à prélever
demande_totale = 0
for o in commandes:
    for c in refs:
        demande_totale = demande_totale + B[o][c]

# M = le "grand nombre" de l'article (sa valeur n'est pas donnée dans l'article).
# On prend un temps qu'aucune date ne peut dépasser : un seul robot apporte
# tous les pods, puis le préparateur prélève tous les articles.
M = sum(TP) + sum(TQ) + TH * demande_totale + max(TP)

print("Instance :", FICHIER)
print("Pods :", n_pods, "| Robots :", n_robots, "| Commandes :", n_commandes, "| Références :", n_refs)
print("Articles à prélever :", demande_totale, "| M =", M)


# =====================================================================
#  ÉTAPE 2 : CRÉATION DU MODÈLE ET DES VARIABLES (tableau III de l'article)
# =====================================================================

m = gp.Model("HCOP")

# x[i, r, k] = 1 si le pod i est la k-ième mission du robot r, sinon 0
x = {}
for i in pods:
    for r in robots:
        for k in rangs:
            x[i, r, k] = m.addVar(vtype=GRB.BINARY, name=f"x_{i}_{r}_{k}")

# y[i, k] = 1 si le pod i est le k-ième pod traité par le préparateur, sinon 0
y = {}
for i in pods:
    for k in rangs:
        y[i, k] = m.addVar(vtype=GRB.BINARY, name=f"y_{i}_{k}")

# z[i, o, c] = nombre d'articles de la référence c pris dans le pod i pour la commande o
z = {}
for i in pods:
    for o in commandes:
        for c in refs:
            z[i, o, c] = m.addVar(vtype=GRB.INTEGER, lb=0, name=f"z_{i}_{o}_{c}")

# Dates (nombres réels positifs)
tP = {}   # tP[i] = date à laquelle un robot soulève le pod i
tD = {}   # tD[i] = date à laquelle le pod i est déposé à la station
tH = {}   # tH[i] = date à laquelle le préparateur commence à prélever dans le pod i
for i in pods:
    tP[i] = m.addVar(lb=0, name=f"tP_{i}")
    tD[i] = m.addVar(lb=0, name=f"tD_{i}")
    tH[i] = m.addVar(lb=0, name=f"tH_{i}")

# Cmax = date de fin du dernier prélèvement (le makespan)
Cmax = m.addVar(lb=0, name="Cmax")


# =====================================================================
#  ÉTAPE 3 : QUELQUES SOMMES UTILES
#  (on les calcule une fois pour ne pas les réécrire dans chaque contrainte)
# =====================================================================

# temps_picking[i] = temps que le préparateur passe sur le pod i
#                  = TH x (nombre d'articles pris dans le pod i)
temps_picking = {}
for i in pods:
    temps_picking[i] = 0
    for o in commandes:
        for c in refs:
            temps_picking[i] = temps_picking[i] + TH * z[i, o, c]

# transporte[i] = 1 si le pod i est transporté par un robot, 0 sinon
transporte = {}
for i in pods:
    transporte[i] = 0
    for r in robots:
        for k in rangs:
            transporte[i] = transporte[i] + x[i, r, k]

# traite[i] = 1 si le pod i est traité par le préparateur, 0 sinon
traite = {}
for i in pods:
    traite[i] = 0
    for k in rangs:
        traite[i] = traite[i] + y[i, k]


# =====================================================================
#  ÉTAPE 4 : OBJECTIF (1)
#  L'article minimise max( tH[i] + temps_picking[i] ) sur tous les pods.
#  Un "max" ne s'écrit pas directement : on minimise Cmax et on impose
#  que Cmax soit plus grand que la fin de picking de chaque pod.
# =====================================================================

m.setObjective(Cmax, GRB.MINIMIZE)

for i in pods:
    m.addConstr(Cmax >= tH[i] + temps_picking[i], name=f"C1_{i}")


# =====================================================================
#  ÉTAPE 5 : CONTRAINTES DE SÉLECTION DES PODS (2) à (4)
# =====================================================================

# (2) On ne prend pas dans un pod plus que ce qu'il contient
for i in pods:
    for c in refs:
        somme = 0
        for o in commandes:
            somme = somme + z[i, o, c]
        m.addConstr(somme <= A[i][c], name=f"C2_{i}_{c}")

# (3) Chaque commande reçoit exactement la quantité demandée de chaque référence
for o in commandes:
    for c in refs:
        somme = 0
        for i in pods:
            somme = somme + z[i, o, c]
        m.addConstr(somme == B[o][c], name=f"C3_{o}_{c}")

# (4) z est un nombre entier positif : déjà imposé à la création de z


# =====================================================================
#  ÉTAPE 6 : CONTRAINTES DES ROBOTS (5) à (12)
# =====================================================================

# (5) Chaque pod est transporté au plus une fois, par un seul robot
for i in pods:
    m.addConstr(transporte[i] <= 1, name=f"C5_{i}")

# (6) Un robot n'a qu'un seul pod à chaque rang (il porte un pod à la fois)
for r in robots:
    for k in rangs:
        somme = 0
        for i in pods:
            somme = somme + x[i, r, k]
        m.addConstr(somme <= 1, name=f"C6_{r}_{k}")

# (7) Pas de "trou" dans la séquence d'un robot :
#     s'il a une mission au rang k+1, il en a forcément une au rang k
for r in robots:
    for k in range(n_pods - 1):
        somme_k = 0
        somme_k_plus_1 = 0
        for i in pods:
            somme_k = somme_k + x[i, r, k]
            somme_k_plus_1 = somme_k_plus_1 + x[i, r, k + 1]
        m.addConstr(somme_k >= somme_k_plus_1, name=f"C7_{r}_{k}")

# (8) Les robots partent de la station : pour sa 1re mission (rang 0),
#     un robot ne peut pas soulever le pod i avant la date TP[i]
for i in pods:
    premiere_mission = 0
    for r in robots:
        premiere_mission = premiere_mission + x[i, r, 0]
    m.addConstr(tP[i] >= TP[i] * premiere_mission, name=f"C8_{i}")

# (9) Le pod arrive à la station TQ[i] après avoir été soulevé
for i in pods:
    m.addConstr(tD[i] == tP[i] + TQ[i], name=f"C9_{i}")

# (10) Si le robot r transporte le pod i puis le pod j juste après,
#      il doit d'abord déposer i, puis aller chercher j :
#      tP[j] >= tD[i] + TP[j]
#      Astuce du "grand M" : si i et j se suivent bien chez le robot r,
#      x[i,r,k] + x[j,r,k+1] - 2 = 0 et la contrainte s'applique.
#      Sinon, ce terme vaut -M ou -2M et la contrainte ne bloque rien.
for r in robots:
    for k in range(n_pods - 1):
        for i in pods:
            for j in pods:
                if i != j:
                    m.addConstr(tP[j] >= tD[i] + TP[j] + (x[i, r, k] + x[j, r, k + 1] - 2) * M,
                                name=f"C10_{i}_{j}_{r}_{k}")

# (11) et (12) : x est binaire et les dates sont des réels, déjà imposé à la création


# =====================================================================
#  ÉTAPE 7 : CONTRAINTES DU PRÉPARATEUR (13) à (18)
# =====================================================================

# (13) Le préparateur traite un seul pod à chaque rang
for k in rangs:
    somme = 0
    for i in pods:
        somme = somme + y[i, k]
    m.addConstr(somme <= 1, name=f"C13_{k}")

# (14) Chaque pod est traité au plus une fois
for i in pods:
    m.addConstr(traite[i] <= 1, name=f"C14_{i}")

# (15) Pas de "trou" dans la séquence du préparateur
#      (dans l'article, le "pour tout i" de cette contrainte est une coquille)
for k in range(n_pods - 1):
    somme_k = 0
    somme_k_plus_1 = 0
    for i in pods:
        somme_k = somme_k + y[i, k]
        somme_k_plus_1 = somme_k_plus_1 + y[i, k + 1]
    m.addConstr(somme_k >= somme_k_plus_1, name=f"C15_{k}")

# (16) Si le préparateur traite le pod i puis le pod j juste après,
#      il commence j seulement quand il a fini i :
#      tH[j] >= tH[i] + temps_picking[i]   (même astuce du grand M)
for k in range(n_pods - 1):
    for i in pods:
        for j in pods:
            if i != j:
                m.addConstr(tH[j] >= tH[i] + temps_picking[i] + (y[i, k] + y[j, k + 1] - 2) * M,
                            name=f"C16_{i}_{j}_{k}")

# (17) et (18) : y est binaire et tH est un réel, déjà imposé à la création


# =====================================================================
#  ÉTAPE 8 : CONTRAINTES QUI RELIENT LES 3 SOUS-PROBLÈMES (19) à (21)
# =====================================================================

# (19) Un pod dans lequel on prend des articles doit être transporté.
#      Ici, le "grand nombre" est la demande totale : un pod ne peut
#      jamais fournir plus d'articles que la demande totale.
for i in pods:
    articles_pris = 0
    for o in commandes:
        for c in refs:
            articles_pris = articles_pris + z[i, o, c]
    m.addConstr(demande_totale * transporte[i] >= articles_pris, name=f"C19_{i}")

# (20) Un pod transporté est traité par le préparateur, et inversement
for i in pods:
    m.addConstr(traite[i] == transporte[i], name=f"C20_{i}")

# (21) Le préparateur ne commence un pod qu'une fois le pod arrivé à la station
for i in pods:
    m.addConstr(tH[i] >= tD[i], name=f"C21_{i}")


# =====================================================================
#  ÉTAPE 9 : ENREGISTREMENT DU MODÈLE
# =====================================================================

m.update()
print("Nombre de variables :", m.NumVars)
print("Nombre de contraintes :", m.NumConstrs)

# Le fichier .lp n'est écrit que pour les petites instances :
# au-delà, il pèse des dizaines de Mo et ne sert à rien
if m.NumVars < 10000:
    m.write(os.path.join(SORTIE, "modele_" + INSTANCE + ".lp"))
    print("Modèle enregistré dans sortie/modele_" + INSTANCE + ".lp")


# =====================================================================
#  ÉTAPE 10 : RÉSOLUTION
# =====================================================================

m.Params.TimeLimit = TEMPS_MAX
m.Params.LogFile = os.path.join(SORTIE, "log_" + INSTANCE + ".txt")   # journal Gurobi

# ---------------------------------------------------------------------
#  Suivi en direct pour l'interface (inactif quand on lance ce fichier seul)
#  L'interface donne un fichier dans HCOP_LIVE. À chaque nouvelle solution,
#  Gurobi y écrit une ligne : makespan, borne, séquences des robots et du
#  préparateur. Cela ne change ni le modèle ni la résolution.
# ---------------------------------------------------------------------
FICHIER_LIVE = os.environ.get("HCOP_LIVE")
variables_x = list(x.values())
cles_x = list(x.keys())
variables_y = list(y.values())
cles_y = list(y.keys())
dernier_envoi = [-1.0]

def ecrire_live(ligne):
    ligne["horloge"] = time.time()       # heure réelle, pour comparer Gurobi et ALTS
    with open(FICHIER_LIVE, "a", encoding="utf-8") as f:
        f.write(json.dumps(ligne) + "\n")

def suivi_live(modele, ou):
    if ou == GRB.Callback.MIPSOL:                       # nouvelle solution trouvée
        valeurs_x = modele.cbGetSolution(variables_x)
        valeurs_y = modele.cbGetSolution(variables_y)
        sequences = [[None] * n_pods for r in robots]
        ordre = [None] * n_pods
        for (i, r, k), v in zip(cles_x, valeurs_x):
            if v > 0.5:
                sequences[r][k] = i
        for (i, k), v in zip(cles_y, valeurs_y):
            if v > 0.5:
                ordre[k] = i
        ecrire_live({"type": "solution",
                     "t": modele.cbGet(GRB.Callback.RUNTIME),
                     "obj": modele.cbGet(GRB.Callback.MIPSOL_OBJ),
                     "borne": modele.cbGet(GRB.Callback.MIPSOL_OBJBND),
                     "robots": [[i for i in s if i is not None] for s in sequences],
                     "ordre": [i for i in ordre if i is not None]})
    elif ou == GRB.Callback.MIP:                        # progression (au plus 2 fois par seconde)
        t = modele.cbGet(GRB.Callback.RUNTIME)
        if t - dernier_envoi[0] >= 0.5:
            dernier_envoi[0] = t
            meilleur = modele.cbGet(GRB.Callback.MIP_OBJBST)
            ecrire_live({"type": "progres", "t": t,
                         "obj": meilleur if meilleur < GRB.INFINITY else None,
                         "borne": modele.cbGet(GRB.Callback.MIP_OBJBND),
                         "noeuds": modele.cbGet(GRB.Callback.MIP_NODCNT)})

# Sans licence académique, gurobipy (installé par pip) utilise une licence
# restreinte : 2 000 variables et 2 000 contraintes au plus. Seules 6p_2r et
# 8p_2r passent. Au-delà, on affiche un message clair au lieu d'une erreur Python.
try:
    if FICHIER_LIVE:
        ecrire_live({"type": "debut", "variables": m.NumVars, "contraintes": m.NumConstrs})
        m.optimize(suivi_live)
    else:
        m.optimize()
except gp.GurobiError as erreur_gurobi:
    if "size-limited" not in str(erreur_gurobi):
        raise
    print()
    print("ERROR (size-limited license) : instance trop grande pour la licence restreinte de pip")
    print("(" + str(m.NumVars) + " variables, " + str(m.NumConstrs) + " contraintes ; limite : 2 000).")
    print("Sans licence académique, seules 6p_2r et 8p_2r sont résolues. Les grandes instances")
    print("demandent la licence académique Gurobi (voir INFOS_UTILES) : démonstration prévue à la soutenance.")
    sys.exit(1)


# =====================================================================
#  ÉTAPE 11 : AFFICHAGE DE LA SOLUTION
# =====================================================================

# afficher() écrit à la fois dans la console et dans sortie/resultat_<instance>.txt
fichier_resultat = open(os.path.join(SORTIE, "resultat_" + INSTANCE + ".txt"), "w", encoding="utf-8")

def afficher(*morceaux):
    ligne = " ".join(str(mo) for mo in morceaux)
    print(ligne)
    fichier_resultat.write(ligne + "\n")

afficher()
afficher("=================== RÉSULTAT ===================")
afficher("Instance :", INSTANCE, "| Variables :", m.NumVars, "| Contraintes :", m.NumConstrs)

if m.SolCount == 0:
    afficher("Aucune solution trouvée en", TEMPS_MAX, "secondes.")
else:
    if m.Status == GRB.OPTIMAL:
        afficher("Solution OPTIMALE (prouvée par Gurobi)")
    else:
        afficher("Temps limite atteint : meilleure solution trouvée, pas forcément optimale")

    afficher("Makespan         :", round(Cmax.X, 2))
    afficher("Borne inférieure :", round(m.ObjBound, 2))
    afficher("Gap              :", round(100 * m.MIPGap, 1), "%")
    afficher("Temps de calcul  :", round(m.Runtime, 1), "s")

    # Séquence de chaque robot : pods transportés, dans l'ordre
    afficher()
    for r in robots:
        sequence = []
        for k in rangs:
            for i in pods:
                if x[i, r, k].X > 0.5:
                    sequence.append(i)
        afficher("Robot", r, ": pods", sequence)

    # Ordre de traitement par le préparateur
    ordre = []
    for k in rangs:
        for i in pods:
            if y[i, k].X > 0.5:
                ordre.append(i)
    afficher("Préparateur : pods", ordre)

    # Dates de chaque pod, dans l'ordre de picking
    afficher()
    for i in ordre:
        fin = tH[i].X + temps_picking[i].getValue()
        afficher("Pod", i, ": arrive à", round(tD[i].X, 2),
              "| picking de", round(tH[i].X, 2), "à", round(fin, 2))

fichier_resultat.close()


# =====================================================================
#  ÉTAPE 12 : ENREGISTREMENT DANS LE TABLEAU RÉCAPITULATIF (CSV)
#  Séparateur ";" et virgule décimale pour qu'Excel (en français) l'ouvre bien
# =====================================================================

def nombre(valeur):
    return str(round(valeur, 2)).replace(".", ",")

if m.Status == GRB.OPTIMAL:
    statut = "optimal"
elif m.Status == GRB.TIME_LIMIT:
    statut = "limite de temps"
else:
    statut = "statut " + str(m.Status)

chemin_csv = os.path.join(SORTIE, "resultats_gurobi.csv")
nouveau = not os.path.exists(chemin_csv)
with open(chemin_csv, "a", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f, delimiter=";")
    if nouveau:
        w.writerow(["date", "instance", "variables", "contraintes", "makespan",
                    "borne_inf", "gap_%", "temps_s", "noeuds", "statut", "gurobi"])
    a_une_solution = m.SolCount > 0
    w.writerow([datetime.now().strftime("%d/%m/%Y %H:%M"), INSTANCE, m.NumVars, m.NumConstrs,
                nombre(m.ObjVal) if a_une_solution else "",
                nombre(m.ObjBound),
                nombre(100 * m.MIPGap) if a_une_solution else "",
                nombre(m.Runtime), int(m.NodeCount), statut,
                ".".join(str(v) for v in gp.gurobi.version())])

print()
print("Ligne ajoutée dans sortie/resultats_gurobi.csv")

# Planning final complet pour l'interface (dates exactes de Gurobi, pour le replay)
if FICHIER_LIVE:
    fin_ligne = {"type": "fin", "statut": statut, "temps": m.Runtime,
                 "borne": m.ObjBound, "noeuds": m.NodeCount,
                 "obj": m.ObjVal if m.SolCount > 0 else None,
                 "gap": 100 * m.MIPGap if m.SolCount > 0 else None}
    if m.SolCount > 0:
        trajets = []
        for r in robots:
            for k in rangs:
                for i in pods:
                    if x[i, r, k].X > 0.5:
                        trajets.append({"robot": r, "rang": k, "pod": i,
                                        "prise": tP[i].X, "arrivee": tD[i].X})
        picking = []
        for k in rangs:
            for i in pods:
                if y[i, k].X > 0.5:
                    picking.append({"pod": i, "arrivee": tD[i].X, "debut": tH[i].X,
                                    "fin": tH[i].X + temps_picking[i].getValue(),
                                    "articles": int(round(temps_picking[i].getValue() / TH))})
        fin_ligne["trajets"] = trajets
        fin_ligne["picking"] = picking
    ecrire_live(fin_ligne)
