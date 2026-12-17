# -*- coding: utf-8 -*-
# =====================================================================
#  PROJET CL02 - Lancement d'ALTS pour l'interface
#
#  Lancé par app.py dans un processus séparé (l'interface ne gèle pas).
#  Utilise alts.py SANS le modifier : on règle ses paramètres, puis on
#  appelle alts() avec une fonction de suivi qui écrit la progression
#  dans un fichier (une ligne JSON par événement), lu par l'interface.
#
#  python runner_alts.py <instance> <runs> <iter_ext> <iter_int> <d_min> <d_max> <P> <rho> <fichier_live>
# =====================================================================

import os
import sys
import json
import time

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(ICI), "2_ALTS"))
import alts  # noqa: E402


def ecrire(fichier, ligne):
    ligne["horloge"] = time.time()
    with open(fichier, "a", encoding="utf-8") as f:
        f.write(json.dumps(ligne) + "\n")


def planning(liste, d):
    """Planning complet (format commun à Gurobi et ALTS) à partir d'une liste de pods."""
    makespan, plan = alts.decoder(liste, d)
    trajets = []
    for r, sequence in enumerate(plan["robots"]):
        libre = 0.0
        for rang, i in enumerate(sequence):
            prise = libre + d["Tp"][i]
            arrivee = prise + d["Td"][i]
            trajets.append({"robot": r, "rang": rang, "pod": i, "prise": prise, "arrivee": arrivee})
            libre = arrivee
    picking = [{"pod": i, "arrivee": a, "debut": deb, "fin": fin,
                "articles": int(round((fin - deb) / d["Th"]))}
               for (i, a, deb, fin) in plan["picking"]]
    ordre = [p["pod"] for p in picking]
    return makespan, plan["robots"], ordre, trajets, picking


def main():
    nom, runs = sys.argv[1], int(sys.argv[2])
    alts.ITER_EXT, alts.ITER_INT = int(sys.argv[3]), int(sys.argv[4])
    alts.D_MIN, alts.D_MAX = int(sys.argv[5]), int(sys.argv[6])
    alts.P, alts.RHO = float(sys.argv[7]), float(sys.argv[8])
    fichier = sys.argv[9]

    d = alts.lire_instance(nom)
    debut = time.time()
    ecrire(fichier, {"type": "debut", "runs": runs, "iter_ext": alts.ITER_EXT,
                     "iter_int": alts.ITER_INT})

    etat = {"best": float("inf"), "liste": None, "dernier": 0.0}
    valeurs, temps = [], []

    for run in range(1, runs + 1):
        debut_run = time.time()

        def suivi_alns(it, poids, tirages, run=run):
            # poids de la roulette N1 / N2 toutes les 10 itérations (graphique "apprentissage ALNS")
            if it == 1 or it % 10 == 0 or it == alts.ITER_EXT:
                ecrire(fichier, {"type": "alns", "run": run, "it": it, "poids": poids, "tirages": tirages})

        def suivi(it, f_meilleure, meilleure, run=run):
            maintenant = time.time()
            if f_meilleure < etat["best"] - 1e-9:          # nouvelle meilleure solution globale
                etat["best"], etat["liste"] = f_meilleure, meilleure[:]
                makespan, robots, ordre, _, _ = planning(meilleure, d)
                ecrire(fichier, {"type": "solution", "t": maintenant - debut, "run": run,
                                 "it": it, "obj": makespan, "robots": robots, "ordre": ordre})
            if maintenant - etat["dernier"] >= 0.25 or it == alts.ITER_EXT:
                etat["dernier"] = maintenant
                ecrire(fichier, {"type": "progres", "t": maintenant - debut, "run": run, "it": it,
                                 "evaluations": ((run - 1) * alts.ITER_EXT + it) * alts.ITER_INT,
                                 "obj": etat["best"], "obj_run": f_meilleure})

        _, f = alts.alts(d, graine=run, suivi=suivi, suivi_alns=suivi_alns)
        valeurs.append(f)
        temps.append(time.time() - debut_run)
        ecrire(fichier, {"type": "run", "run": run, "obj": f, "temps": temps[-1]})

    moyenne = sum(valeurs) / len(valeurs)
    variance = sum((v - moyenne) ** 2 for v in valeurs) / len(valeurs)
    makespan, robots, ordre, trajets, picking = planning(etat["liste"], d)
    ecrire(fichier, {"type": "fin", "statut": "terminé", "obj": makespan, "moyenne": moyenne,
                     "pire": max(valeurs), "ecart_type": variance ** 0.5, "valeurs": valeurs,
                     "temps": time.time() - debut, "temps_run": sum(temps) / len(temps),
                     "robots": robots, "ordre": ordre, "trajets": trajets, "picking": picking})


if __name__ == "__main__":
    main()
