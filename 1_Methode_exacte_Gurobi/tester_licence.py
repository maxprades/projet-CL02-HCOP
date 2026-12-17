# -*- coding: utf-8 -*-
# Vérifie que Python, gurobipy et la licence académique fonctionnent.
import os
import sys

DOSSIER = os.path.dirname(os.path.abspath(__file__))
LICENCE_LOCALE = os.path.join(DOSSIER, "gurobi.lic")
if os.path.exists(LICENCE_LOCALE):
    os.environ["GRB_LICENSE_FILE"] = LICENCE_LOCALE
    print("Licence trouvée dans le dossier du projet.")
else:
    print("Pas de gurobi.lic dans le dossier du projet : recherche dans le dossier personnel.")

print("Python", sys.version.split()[0])
try:
    import gurobipy as gp
except ImportError:
    print("ERREUR : gurobipy n'est pas installé. Lancer installer.bat.")
    sys.exit(1)

print("Gurobi", ".".join(str(v) for v in gp.gurobi.version()))
try:
    env = gp.Env()
    m = gp.Model(env=env)
    x = m.addVars(3000, name="x")          # plus de 2000 variables :
    m.setObjective(x.sum())                # échoue avec la licence limitée
    m.Params.OutputFlag = 0
    m.optimize()
    print()
    print("OK : licence académique active, le modèle de test (3000 variables) est résolu.")
except gp.GurobiError as e:
    print()
    print("ERREUR de licence :", e)
    print("Vérifier que gurobi.lic est dans ce dossier ou dans C:\\Users\\<nom>\\ et que le PC est connecté à internet.")
    sys.exit(1)
