# -*- coding: utf-8 -*-
# =====================================================================
#  PROJET CL02 - Tests automatiques (intégration continue)
#
#  Lancer :  python -m unittest discover -s tests -v   (depuis 3_Interface)
#  Les mêmes tests tournent sur GitHub Actions à chaque push
#  (.github/workflows/ci.yml) et depuis le panneau CI de l'interface.
# =====================================================================

import os
import sys
import json
import random
import tempfile
import subprocess
import itertools
import unittest
import importlib.util

ICI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RACINE = os.path.dirname(ICI)
sys.path.insert(0, ICI)
sys.path.insert(0, os.path.join(RACINE, "2_ALTS"))

import alts      # noqa: E402
import moteur    # noqa: E402
import runner_alts  # noqa: E402

OPTIMUM = {"6p_2r": 16.5, "8p_2r": 18.3}


def verifier_planning(test, d, makespan, trajets, picking):
    """Contrôles de faisabilité d'un planning (format commun Gurobi / ALTS)."""
    eps = 1e-6
    # 1) chaque robot : un trajet à la fois, aller à vide Tp puis retour chargé Td
    for r in range(d["n_robot"]):
        libre = 0.0
        for tr in sorted([t for t in trajets if t["robot"] == r], key=lambda t: t["rang"]):
            i = tr["pod"]
            test.assertGreaterEqual(tr["prise"] - d["Tp"][i], libre - eps, "robot parti avant d'être libre")
            test.assertAlmostEqual(tr["arrivee"] - tr["prise"], d["Td"][i], places=5)
            libre = tr["arrivee"]
    # 2) chaque pod transporté au plus une fois
    pods = [t["pod"] for t in trajets]
    test.assertEqual(len(pods), len(set(pods)))
    # 3) préparateur : un pod à la fois, jamais avant son arrivée
    arrivee = {t["pod"]: t["arrivee"] for t in trajets}
    fin_prec = 0.0
    for p in sorted(picking, key=lambda p: p["debut"]):
        test.assertGreaterEqual(p["debut"], arrivee[p["pod"]] - eps, "picking avant l'arrivée du pod")
        test.assertGreaterEqual(p["debut"], fin_prec - eps, "deux pods traités en même temps")
        test.assertAlmostEqual(p["fin"] - p["debut"], d["Th"] * p["articles"], places=5)
        fin_prec = p["fin"]
    # 4) toute la demande est servie et le makespan est la fin du dernier picking
    test.assertEqual(sum(p["articles"] for p in picking), sum(d["demande"]))
    test.assertAlmostEqual(makespan, max(p["fin"] for p in picking), places=5)


class Test1Donnees(unittest.TestCase):

    def test_les_13_instances_se_chargent(self):
        for nom in moteur.INSTANCES:
            inf = moteur.infos_instance(nom)
            self.assertEqual(len(inf["loc_pods"]), inf["pods"])
            self.assertGreater(inf["articles"], 0)

    def test_temps_de_trajet_coherents_avec_la_grille(self):
        # Tp = distance de Manhattan pod-station, Td = 2 x Tp (robot chargé plus lent)
        for nom in moteur.INSTANCES:
            d = moteur.lire_instance(nom)
            sx, sy = d["loc_station"]
            for (x, y), tp, td in zip(d["loc_pod"], d["Tp"], d["Td"]):
                self.assertAlmostEqual(abs(x - sx) + abs(y - sy), tp)
                self.assertAlmostEqual(td, 2 * tp)

    def test_le_stock_couvre_la_demande(self):
        for nom in moteur.INSTANCES:
            d = moteur.lire_instance(nom)
            for c in range(d["n_commodity_type"]):
                self.assertGreaterEqual(sum(l[c] for l in d["A"]), d["demande"][c])


class Test2ALTS(unittest.TestCase):

    def test_decodage_exhaustif_retrouve_l_optimum_6p(self):
        d = alts.lire_instance("6p_2r")
        meilleur = min(alts.decoder(list(p), d)[0] for p in itertools.permutations(range(d["n_pod"])))
        self.assertAlmostEqual(meilleur, OPTIMUM["6p_2r"])

    def test_alts_retrouve_l_optimum_sur_8p(self):
        d = alts.lire_instance("8p_2r")
        anciens = alts.ITER_EXT
        alts.ITER_EXT = 150
        try:
            _, f = alts.alts(d, graine=1)
        finally:
            alts.ITER_EXT = anciens
        self.assertAlmostEqual(f, OPTIMUM["8p_2r"])

    def test_planning_alts_faisable(self):
        for nom in ("10p_2r", "30p_4r", "100p_5r"):
            d = alts.lire_instance(nom)
            liste = list(range(d["n_pod"]))
            random.Random(3).shuffle(liste)
            makespan, _, _, trajets, picking = runner_alts.planning(liste, d)
            verifier_planning(self, d, makespan, trajets, picking)

    def test_suivi_ne_change_pas_le_resultat(self):
        d = alts.lire_instance("10p_2r")
        anciens = alts.ITER_EXT
        alts.ITER_EXT = 60
        try:
            _, f_sans = alts.alts(d, graine=7)
            appels = []
            _, f_avec = alts.alts(d, graine=7, suivi=lambda it, f, l: appels.append(f))
        finally:
            alts.ITER_EXT = anciens
        self.assertEqual(f_sans, f_avec)
        self.assertEqual(len(appels), 60)
        self.assertEqual(appels, sorted(appels, reverse=True))   # le meilleur ne fait que baisser

    def test_suivi_alns_ne_change_pas_le_resultat(self):
        d = alts.lire_instance("10p_2r")
        anciens = alts.ITER_EXT
        alts.ITER_EXT = 40
        try:
            _, f_sans = alts.alts(d, graine=3)
            poids = []
            _, f_avec = alts.alts(d, graine=3, suivi_alns=lambda it, p, n: poids.append((p, n)))
        finally:
            alts.ITER_EXT = anciens
        self.assertEqual(f_sans, f_avec)
        self.assertEqual(len(poids), 40)
        self.assertEqual(sum(poids[-1][1].values()), 40 * alts.ITER_INT)   # chaque voisin vient d'un tirage
        self.assertTrue(all(v > 0 for v in poids[-1][0].values()))


@unittest.skipIf(importlib.util.find_spec("gurobipy") is None, "gurobipy non installé")
class Test3Gurobi(unittest.TestCase):

    def test_mip_optimal_et_planning_faisable_6p(self):
        with tempfile.TemporaryDirectory() as dossier:
            live = os.path.join(dossier, "live.jsonl")
            env = dict(os.environ, HCOP_SORTIE=dossier, HCOP_LIVE=live, PYTHONIOENCODING="utf-8")
            res = subprocess.run([sys.executable, os.path.join(RACINE, "1_Methode_exacte_Gurobi", "modele_hcop.py"),
                                  "6p_2r", "60"], env=env, capture_output=True, text=True, timeout=300)
            self.assertEqual(res.returncode, 0, res.stdout[-800:] + res.stderr[-800:])
            with open(live, encoding="utf-8") as f:
                evts = [json.loads(l) for l in f if l.strip()]
        fin = [e for e in evts if e["type"] == "fin"][0]
        self.assertEqual(fin["statut"], "optimal")
        self.assertAlmostEqual(fin["obj"], OPTIMUM["6p_2r"], places=4)
        self.assertTrue(any(e["type"] == "solution" for e in evts))
        d = alts.lire_instance("6p_2r")
        verifier_planning(self, d, fin["obj"], fin["trajets"], fin["picking"])


class Test4Interface(unittest.TestCase):

    def test_l_interface_se_construit(self):
        os.environ["HCOP_SANS_NAVIGATEUR"] = "1"
        import app
        self.assertIsNotNone(app.app.layout)

    def test_lecture_du_suivi_fins_de_ligne_windows(self):
        # Bug constaté sur le PC : fichier de suivi écrit avec \r\n et lu par morceaux
        with tempfile.TemporaryDirectory() as dossier:
            f = os.path.join(dossier, "live.jsonl")
            s = moteur.Suivi("alts", f, f + ".txt", [], {}, dossier)
            s.t0 = 0
            lignes = [json.dumps({"type": "progres", "t": i, "run": 1, "it": i, "evaluations": i * 50,
                                  "obj": 50 - i * 0.1, "horloge": i}) for i in range(30)]
            lignes.append(json.dumps({"type": "fin", "statut": "terminé", "obj": 47.0, "horloge": 99}))
            for k in range(0, len(lignes), 4):
                with open(f, "ab") as h:
                    h.write(("\r\n".join(lignes[k:k + 4]) + "\r\n").encode("utf-8"))
                    if k == 8:
                        h.write(b'{"type": "progres", "t"')      # ligne en cours d'écriture
                s.lire()
                if k == 8:
                    with open(f, "ab") as h:
                        h.write(b': 7.5, "obj": 49.0, "horloge": 7.5}\r\n')
            s.lire()
            self.assertIsNotNone(s.fin)
            self.assertEqual(s.fin["obj"], 47.0)
            self.assertEqual(len(s.courbe), 32)

    def test_historique_relit_un_calcul_alts(self):
        with tempfile.TemporaryDirectory() as racine:
            dossier = os.path.join(racine, "20261210_120000_000_8p_2r_alts")
            os.makedirs(dossier)
            with open(os.path.join(dossier, "parametres.json"), "w", encoding="utf-8") as f:
                json.dump({"instance": "8p_2r", "mode": "alts", "params": {"runs": 2}}, f)
            res = subprocess.run([sys.executable, os.path.join(ICI, "runner_alts.py"), "8p_2r", "2", "30", "20",
                                  "4", "20", "0.1", "0.5", os.path.join(dossier, "alts_live.jsonl")],
                                 capture_output=True, text=True, timeout=120)
            self.assertEqual(res.returncode, 0, res.stderr[-800:])
            archive = moteur.Archive(dossier)
            m = archive.etat()["moteurs"]["alts"]
            self.assertIsNotNone(m["fin"])
            self.assertIsNone(m["erreur"])
            self.assertEqual(len(m["runs"]), 2)
            self.assertGreater(len(m["alns"]), 0)
            ancien, moteur.DOSSIER_RUNS = moteur.DOSSIER_RUNS, racine
            try:
                liste = moteur.lister_runs()
            finally:
                moteur.DOSSIER_RUNS = ancien
            self.assertEqual(len(liste), 1)
            self.assertIn("8p_2r", liste[0]["libelle"])

    def test_campagne_du_pc_lisible(self):
        lignes = moteur.lire_campagne()
        self.assertEqual([l["instance"] for l in lignes], moteur.INSTANCES)
        self.assertTrue(all(l["a_moy"] for l in lignes))

    def test_conversion_du_planning(self):
        d = alts.lire_instance("15p_2r")
        makespan, robots, ordre, trajets, picking = runner_alts.planning(list(range(d["n_pod"])), d)
        plan = moteur.planning_final({"trajets": trajets, "picking": picking}, moteur.infos_instance("15p_2r"))
        self.assertAlmostEqual(plan["makespan"], makespan)
        for tr in plan["trajets"]:
            self.assertAlmostEqual(tr["prise"] - tr["depart"], d["Tp"][tr["pod"]])


if __name__ == "__main__":
    unittest.main(verbosity=2)
