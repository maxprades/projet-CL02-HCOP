# -*- coding: utf-8 -*-
# =====================================================================
#  PROJET CL02 - Vérification du décodage d'ALTS
#
#  Sur les petites instances, on peut tester TOUTES les listes possibles
#  (6 pods -> 720 listes, 8 pods -> 40 320 listes). Si le meilleur
#  makespan trouvé est égal à l'optimum prouvé par Gurobi, cela montre
#  que le décodage est correct et qu'il peut atteindre l'optimum.
#
#  Utilisation : F5 (quelques secondes).
# =====================================================================

import itertools
from alts import lire_instance, decoder

OPTIMUM_GUROBI = {"6p_2r": 16.5, "8p_2r": 18.3}

for nom in OPTIMUM_GUROBI:
    d = lire_instance(nom)
    meilleur = float("inf")
    for liste in itertools.permutations(range(d["n_pod"])):   # toutes les listes possibles
        makespan, planning = decoder(list(liste), d)
        meilleur = min(meilleur, makespan)

    verdict = "OK" if abs(meilleur - OPTIMUM_GUROBI[nom]) < 1e-6 else "DIFFÉRENT"
    print(f"{nom} : meilleur makespan par décodage = {meilleur}"
          f" | optimum Gurobi = {OPTIMUM_GUROBI[nom]} -> {verdict}")
