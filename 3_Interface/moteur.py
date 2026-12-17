# -*- coding: utf-8 -*-
# =====================================================================
#  PROJET CL02 - Moteur de l'interface
#
#  - lit les instances et prépare la géométrie de l'entrepôt ;
#  - lance Gurobi (1_Methode_exacte_Gurobi/modele_hcop.py) et ALTS
#    (runner_alts.py -> 2_ALTS/alts.py) dans des processus séparés ;
#  - lit en direct leurs fichiers de suivi (une ligne JSON par événement) ;
#  - met les plannings au même format pour le replay et le Gantt ;
#  - relit les calculs passés (historique) et la campagne du PC (onglet Résultats).
# =====================================================================

import os
import sys
import json
import csv
import time
import subprocess
import threading
import importlib.util
from datetime import datetime

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
DOSSIER_GUROBI = os.path.join(RACINE, "1_Methode_exacte_Gurobi")
DOSSIER_ALTS = os.path.join(RACINE, "2_ALTS")
DOSSIER_RUNS = os.path.join(ICI, "runs")

INSTANCES = ["6p_2r", "8p_2r", "10p_2r", "15p_2r", "20p_3r", "30p_4r", "40p_4r",
             "50p_4r", "60p_4r", "70p_4r", "80p_5r", "90p_5r", "100p_5r"]
ECHELLE = {"10p_2r": "Scale 1", "20p_3r": "Scale 2", "30p_4r": "Scale 3", "40p_4r": "Scale 4",
           "50p_4r": "Scale 5", "60p_4r": "Scale 6", "70p_4r": "Scale 7", "80p_5r": "Scale 8",
           "90p_5r": "Scale 9", "100p_5r": "Scale 10"}
# Références : moyenne ALTS de l'article (tableau IX), ou optimum Gurobi pour 6p, 8p, 15p
REFERENCE = {"6p_2r": 16.5, "8p_2r": 18.3, "10p_2r": 20.40, "15p_2r": 27.3,
             "20p_3r": 45.90, "30p_4r": 69.33, "40p_4r": 93.81, "50p_4r": 139.50,
             "60p_4r": 217.23, "70p_4r": 216.54, "80p_5r": 181.26, "90p_5r": 236.28,
             "100p_5r": 311.67}
# Valeurs publiées dans l'article (Zhao et al. 2024) :
#  - ARTICLE_ALTS   : makespan MOYEN d'ALTS sur 10 runs (tableau IX)
#  - ARTICLE_GUROBI : makespan de Gurobi limité à 1 h (au-delà de 40 pods : mémoire insuffisante)
# Les instances 6p, 8p et 15p ne sont pas dans l'article : on les compare à l'optimum prouvé par
# notre Gurobi (OPTIMUM).
ARTICLE_ALTS = {"10p_2r": 20.40, "20p_3r": 45.90, "30p_4r": 69.33, "40p_4r": 93.81, "50p_4r": 139.50,
                "60p_4r": 217.23, "70p_4r": 216.54, "80p_5r": 181.26, "90p_5r": 236.28, "100p_5r": 311.67}
ARTICLE_GUROBI = {"10p_2r": 20.40, "20p_3r": 55.80, "30p_4r": 93.89, "40p_4r": 132.89}
OPTIMUM = {"6p_2r": 16.5, "8p_2r": 18.3, "10p_2r": 20.40, "15p_2r": 27.3}
CAMPAGNE = os.path.join(RACINE, "tableau_recap.csv")
GUROBI_MAX_PODS = 40     # au-delà : mémoire insuffisante (constaté sur le PC et dans l'article)

CREATION = 0x08000000 if os.name == "nt" else 0   # Windows : pas de fenêtre console


def gurobi_installe():
    return importlib.util.find_spec("gurobipy") is not None


def licence_academique():
    """True si un fichier gurobi.lic est trouvé. Sans lui, gurobipy (pip) utilise une
    licence restreinte (2 000 variables / contraintes) : seules 6p_2r et 8p_2r passent."""
    chemins = [os.environ.get("GRB_LICENSE_FILE", ""),
               os.path.join(DOSSIER_GUROBI, "gurobi.lic"),
               os.path.join(os.path.expanduser("~"), "gurobi.lic"),
               r"C:\gurobi\gurobi.lic", "/opt/gurobi/gurobi.lic",
               "/Library/gurobi/gurobi.lic"]
    return any(c and os.path.isfile(c) for c in chemins)


PODS_SANS_LICENCE = 8    # plus grande instance résolue avec la licence restreinte de pip


# ---------------------------------------------------------------------
#  Instances
# ---------------------------------------------------------------------

def lire_instance(nom):
    with open(os.path.join(DOSSIER_ALTS, "instances", nom + ".json")) as f:
        d = json.load(f)[0]
    d["demande"] = [sum(commande[c] for commande in d["B"]) for c in range(d["n_commodity_type"])]
    return d


def infos_instance(nom):
    """Ce que l'interface affiche dès qu'on choisit une instance."""
    d = lire_instance(nom)
    return {
        "nom": nom,
        "echelle": ECHELLE.get(nom, "validation"),
        "pods": d["n_pod"], "robots": d["n_robot"], "commandes": d["n_order"],
        "references": d["n_commodity_type"], "articles": sum(d["demande"]),
        "largeur": d["weight"], "longueur": d["length"],
        "loc_pods": d["loc_pod"], "station": d["loc_station"],
        "Tp": d["Tp"], "Td": d["Td"], "Th": d["Th"],
        "stock": [sum(ligne) for ligne in d["A"]],
        "reference": REFERENCE.get(nom),
        "ref_alts": ARTICLE_ALTS.get(nom), "ref_gurobi": ARTICLE_GUROBI.get(nom),
        "optimum": OPTIMUM.get(nom), "dans_article": nom in ARTICLE_ALTS,
        "libelle_ref": ("moyenne ALTS de l'article" if nom in ARTICLE_ALTS
                        else "optimum (Gurobi, instance hors article)"),
        "gurobi_possible": d["n_pod"] <= GUROBI_MAX_PODS,
    }


# ---------------------------------------------------------------------
#  Lecture d'un fichier de suivi (incrémentale)
# ---------------------------------------------------------------------

class Suivi:
    """État d'un moteur (Gurobi ou ALTS) pendant et après son exécution."""

    def __init__(self, moteur, fichier, console, commande, env, dossier, archive=False):
        self.moteur = moteur
        self.fichier = fichier
        self.console = console
        self.commande, self.env, self.dossier = commande, env, dossier
        self.verrou = threading.RLock()   # plusieurs onglets peuvent interroger le serveur en même temps
        self.processus = None     # pas encore lancé (en mode Duel, le 2e moteur attend le 1er)
        self.t0 = None            # heure de démarrage de CE moteur
        self.annule = False
        self.position = 0
        self.courbe = []          # (t, meilleur makespan, borne)
        self.solutions = []       # (t, makespan) à chaque amélioration
        self.derniere = None      # dernière solution : robots + ordre du préparateur
        self.progres = {}
        self.debut = {}
        self.fin = None
        self.runs = []
        self.alns = []            # ALTS : (t, run, it, poids de la roulette, tirages)
        self.archive = archive    # calcul passé relu depuis le disque (historique)
        if archive:
            self.t0 = self._t0_archive()

    def demarrer(self):
        sortie = open(self.console, "w", encoding="utf-8")
        self.t0 = time.time()
        try:
            with open(os.path.join(self.dossier, f"t0_{self.moteur}.txt"), "w") as f:
                f.write(repr(self.t0))       # pour pouvoir relire ce calcul plus tard (historique)
        except OSError:
            pass
        self.processus = subprocess.Popen(self.commande, stdout=sortie, stderr=subprocess.STDOUT,
                                          env=self.env, creationflags=CREATION, cwd=self.dossier)

    def _t0_archive(self):
        try:
            with open(os.path.join(self.dossier, f"t0_{self.moteur}.txt")) as f:
                return float(f.read())
        except (OSError, ValueError):
            pass
        try:                                   # anciens calculs : premier événement du fichier
            with open(self.fichier, "rb") as f:
                return json.loads(f.readline().decode("utf-8"))["horloge"]
        except (OSError, ValueError, KeyError):
            return 0.0

    @property
    def en_attente(self):
        return self.processus is None and not self.annule and not self.archive

    def lire(self):
        with self.verrou:
            self._lire()

    def _lire(self):
        if self.t0 is None or not os.path.exists(self.fichier):
            return
        # Lecture en binaire : sous Windows les lignes finissent par \r\n ; en mode texte,
        # la position (en octets) se décalait d'un octet par ligne et coupait les lignes.
        with open(self.fichier, "rb") as f:
            f.seek(self.position)
            bloc = f.read()
        dernier_saut = bloc.rfind(b"\n")
        if dernier_saut < 0:
            return                                   # ligne pas encore complète
        self.position += dernier_saut + 1
        for ligne in bloc[:dernier_saut + 1].decode("utf-8", errors="replace").splitlines():
            ligne = ligne.strip()
            if not ligne:
                continue
            try:
                evenement = json.loads(ligne)
            except ValueError:
                continue                             # ligne abîmée : on l'ignore sans tout bloquer
            self._traiter(evenement)

    def _traiter(self, e):
        t = e.get("horloge", time.time()) - self.t0
        genre = e["type"]
        if genre == "debut":
            self.debut = dict(e, mur=t)
        elif genre == "solution":
            self.derniere = {"robots": e["robots"], "ordre": e["ordre"], "obj": e["obj"], "t": t}
            self.solutions.append((t, e["obj"], e.get("run")))
            self.courbe.append((t, e["obj"], e.get("borne")))
        elif genre == "progres":
            self.progres = dict(e, mur=t)
            if e.get("obj") is not None and e["obj"] < 1e20:
                self.courbe.append((t, e["obj"], e.get("borne")))
        elif genre == "alns":
            self.alns.append((t, e.get("run", 1), e.get("it", 0), e["poids"], e.get("tirages", {})))
        elif genre == "run":
            self.runs.append(e)
        elif genre == "fin":
            self.fin = dict(e, mur=t)
            if e.get("obj") is not None:
                self.courbe.append((t, e["obj"], e.get("borne")))

    @property
    def en_cours(self):
        return self.processus is not None and self.processus.poll() is None

    def erreur(self):
        """Message d'erreur si le processus s'est arrêté sans résultat."""
        if self.archive:
            self.lire()
            return None if self.fin is not None else "calcul interrompu (pas de résultat final)"
        if self.annule and self.processus is None:
            return "non lancé : calcul arrêté avant son tour"
        if self.en_attente or self.en_cours or self.fin is not None:
            return None
        if self.annule:
            return "arrêté à la demande"
        self.lire()                      # le processus vient de finir : dernière lecture du fichier
        if self.fin is not None:
            return None
        try:
            with open(self.console, encoding="utf-8", errors="replace") as f:
                lignes = f.read().strip().splitlines()
        except OSError:
            lignes = []
        # On garde les lignes qui parlent d'erreur ou de licence (« Error », « GurobiError »,
        # « license »), sinon les 4 dernières lignes de la console.
        utiles = [l for l in lignes if "rror" in l or "icense" in l] or lignes[-4:]
        return " | ".join(utiles[-3:]) if utiles else "arrêt sans résultat"

    def resume(self):
        meilleur = self.courbe[-1][1] if self.courbe else None
        if self.solutions:
            meilleur = min(meilleur, min(s[1] for s in self.solutions)) if meilleur else None
        return {
            "moteur": self.moteur,
            "en_cours": self.en_cours,
            "en_attente": self.en_attente,
            "ecoule": ((self.fin or self.progres).get("mur", 0) if self.archive
                       else (time.time() - self.t0) if self.t0 else 0),
            "meilleur": meilleur,
            "borne": self.progres.get("borne") if self.fin is None else self.fin.get("borne"),
            "progres": self.progres,
            "debut": self.debut,
            "courbe": self.courbe,
            "derniere": self.derniere,
            "fin": self.fin,
            "runs": self.runs,
            "alns": self.alns,
            "erreur": self.erreur(),
        }


# ---------------------------------------------------------------------
#  Lancement
# ---------------------------------------------------------------------

class Session:
    """Une exécution lancée depuis l'interface (un ou deux moteurs)."""

    def __init__(self):
        self.verrou = threading.Lock()     # un seul lancement à la fois (double-clic, etc.)
        self.verrou_etat = threading.RLock()   # un seul onglet à la fois lit les fichiers de suivi
        self.suivis = {}
        self.instance = None
        self.mode = None
        self.dossier = None
        self.t0 = None

    def en_cours(self):
        return any(s.en_cours or s.en_attente for s in self.suivis.values())

    def lancer(self, instance, mode, params):
        """Lance un calcul. Refuse (renvoie False) si un calcul tourne déjà.
        Mode Duel : ALTS d'abord, puis Gurobi une fois ALTS terminé (jamais en même temps,
        pour que chaque moteur ait tout le processeur et que la comparaison soit équitable)."""
        if not self.verrou.acquire(blocking=False):
            return False
        try:
            if self.en_cours():
                return False
            horodatage = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
            dossier = os.path.join(DOSSIER_RUNS, f"{horodatage}_{instance}_{mode}")
            os.makedirs(dossier, exist_ok=True)
            with open(os.path.join(dossier, "parametres.json"), "w", encoding="utf-8") as f:
                json.dump({"instance": instance, "mode": mode, "params": params}, f, indent=2)
            self.dossier, self.t0 = dossier, time.time()
            suivis = {}
            if mode in ("alts", "duel"):
                suivis["alts"] = self._suivi_alts(instance, params)
            if mode in ("gurobi", "duel"):
                suivis["gurobi"] = self._suivi_gurobi(instance, params)
            next(iter(suivis.values())).demarrer()          # le 1er moteur démarre tout de suite
            self.instance, self.mode, self.suivis = instance, mode, suivis
            return True
        finally:
            self.verrou.release()

    def _suivi_gurobi(self, instance, params):
        fichier = os.path.join(self.dossier, "gurobi_live.jsonl")
        console = os.path.join(self.dossier, "gurobi_console.txt")
        env = dict(os.environ, HCOP_SORTIE=self.dossier, HCOP_LIVE=fichier, PYTHONIOENCODING="utf-8")
        commande = [sys.executable, os.path.join(DOSSIER_GUROBI, "modele_hcop.py"),
                    instance, str(params.get("temps_gurobi", 60))]
        return Suivi("gurobi", fichier, console, commande, env, self.dossier)

    def _suivi_alts(self, instance, params):
        fichier = os.path.join(self.dossier, "alts_live.jsonl")
        console = os.path.join(self.dossier, "alts_console.txt")
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        commande = [sys.executable, os.path.join(ICI, "runner_alts.py"), instance,
                    str(params.get("runs", 3)), str(params.get("iter_ext", 500)),
                    str(params.get("iter_int", 50)), str(params.get("d_min", 4)),
                    str(params.get("d_max", 20)), str(params.get("P", 0.1)),
                    str(params.get("rho", 0.5)), fichier]
        return Suivi("alts", fichier, console, commande, env, self.dossier)

    def arreter(self):
        for s in self.suivis.values():
            if s.en_attente:
                s.annule = True
            elif s.en_cours:
                s.annule = True
                s.processus.terminate()

    def etat(self):
        with self.verrou_etat:
            return self._etat()

    def _etat(self):
        suivis = list(self.suivis.values())
        for s in suivis:
            s.lire()
        # Duel : quand un moteur a fini, le suivant démarre
        for k, s in enumerate(suivis):
            if s.en_attente and all(not p.en_cours and not p.en_attente for p in suivis[:k]):
                s.demarrer()
        return {
            "instance": self.instance, "mode": self.mode,
            "ecoule": (time.time() - self.t0) if self.t0 else 0,
            "en_cours": self.en_cours(),
            "ordre": [s.moteur for s in suivis],
            "moteurs": {nom: s.resume() for nom, s in self.suivis.items()},
            "dossier": self.dossier,
        }


# ---------------------------------------------------------------------
#  Planning au format commun (replay et Gantt)
# ---------------------------------------------------------------------

def planning_final(fin, infos):
    """Trajets des robots et picking, avec l'heure de départ de chaque robot."""
    if not fin or not fin.get("trajets"):
        return None
    trajets = []
    for tr in fin["trajets"]:
        i = tr["pod"]
        trajets.append({"robot": tr["robot"], "rang": tr["rang"], "pod": i,
                        "depart": tr["prise"] - infos["Tp"][i],
                        "prise": tr["prise"], "arrivee": tr["arrivee"]})
    trajets.sort(key=lambda t: (t["robot"], t["rang"]))
    picking = sorted(fin["picking"], key=lambda p: p["debut"])
    makespan = max(p["fin"] for p in picking) if picking else 0
    return {"trajets": trajets, "picking": picking, "makespan": makespan,
            "robots": infos["robots"]}


# ---------------------------------------------------------------------
#  Historique : relire un calcul passé (dossier 3_Interface/runs)
# ---------------------------------------------------------------------

class Archive:
    """Un calcul terminé, relu depuis son dossier. Même interface que Session (etat())."""

    def __init__(self, dossier):
        self.dossier = dossier
        with open(os.path.join(dossier, "parametres.json"), encoding="utf-8") as f:
            p = json.load(f)
        self.instance, self.mode = p["instance"], p["mode"]
        noms = [n for n in ("alts", "gurobi") if os.path.exists(os.path.join(dossier, f"{n}_live.jsonl"))]
        self.suivis = {n: Suivi(n, os.path.join(dossier, f"{n}_live.jsonl"),
                                os.path.join(dossier, f"{n}_console.txt"), [], {}, dossier, archive=True)
                       for n in noms}
        self.t0 = min([s.t0 for s in self.suivis.values()] or [0.0])
        for s in self.suivis.values():
            s.lire()

    def en_cours(self):
        return False

    def arreter(self):
        pass

    def etat(self):
        return {"instance": self.instance, "mode": self.mode, "ecoule": 0, "en_cours": False,
                "ordre": list(self.suivis), "archive": True,
                "moteurs": {nom: s.resume() for nom, s in self.suivis.items()}, "dossier": self.dossier}


def _derniere_fin(fichier):
    """Ligne "fin" d'un fichier de suivi (lue depuis la fin du fichier), ou None."""
    try:
        with open(fichier, "rb") as f:
            f.seek(0, 2)
            taille = f.tell()
            f.seek(max(0, taille - 400000))
            lignes = f.read().decode("utf-8", errors="replace").splitlines()
    except OSError:
        return None
    for ligne in reversed(lignes):
        if '"fin"' in ligne:
            try:
                e = json.loads(ligne)
            except ValueError:
                continue
            if e.get("type") == "fin":
                return e
    return None


def lister_runs(maximum=40):
    """Calculs passés, du plus récent au plus ancien : [{dossier, libelle}]."""
    if not os.path.isdir(DOSSIER_RUNS):
        return []
    sortie = []
    for nom in sorted(os.listdir(DOSSIER_RUNS), reverse=True):
        dossier = os.path.join(DOSSIER_RUNS, nom)
        if not os.path.exists(os.path.join(dossier, "parametres.json")):
            continue
        try:
            with open(os.path.join(dossier, "parametres.json"), encoding="utf-8") as f:
                p = json.load(f)
            quand = datetime.strptime(nom[:15], "%Y%m%d_%H%M%S").strftime("%d/%m %H:%M")
        except (OSError, ValueError, KeyError):
            continue
        resultats = []
        for m in ("alts", "gurobi"):
            fin = _derniere_fin(os.path.join(dossier, f"{m}_live.jsonl"))
            if fin and fin.get("obj") is not None:
                resultats.append(f"{'ALTS' if m == 'alts' else 'Gurobi'} {fin['obj']:.2f}")
        mode = {"alts": "ALTS", "gurobi": "Gurobi", "duel": "Duel"}.get(p.get("mode"), p.get("mode"))
        libelle = f"{quand} · {p.get('instance')} · {mode} · " + (" / ".join(resultats) or "interrompu")
        sortie.append({"dossier": dossier, "libelle": libelle})
        if len(sortie) >= maximum:
            break
    return sortie


# ---------------------------------------------------------------------
#  Campagne complète du PC (tableau_recap.csv) pour l'onglet Résultats
# ---------------------------------------------------------------------

def lire_campagne():
    """Une ligne par instance : résultats Gurobi et ALTS du PC + valeurs de l'article."""
    def nombre(v):
        v = (v or "").strip().replace(",", ".")
        try:
            return float(v)
        except ValueError:
            return None
    lignes = []
    try:
        with open(CAMPAGNE, encoding="utf-8-sig") as f:
            for r in csv.DictReader(f, delimiter=";"):
                nom = r["instance"]
                pods, robots = (int(x[:-1]) for x in nom.split("_"))
                lignes.append({
                    "instance": nom, "pods": pods, "robots": robots, "echelle": r["echelle"],
                    "g_obj": nombre(r["gurobi_makespan"]), "g_borne": nombre(r["gurobi_borne_inf"]),
                    "g_gap": nombre(r["gurobi_gap_UB_%"]), "g_temps": nombre(r["gurobi_temps_s"]),
                    "g_statut": r["gurobi_statut"],
                    "a_moy": nombre(r["alts_moyenne"]), "a_min": nombre(r["alts_meilleur"]),
                    "a_max": nombre(r["alts_pire"]), "a_sigma": nombre(r["alts_ecart_type"]),
                    "a_temps": nombre(r["alts_temps_run_s"]),
                    "art_alts": ARTICLE_ALTS.get(nom), "art_gurobi": ARTICLE_GUROBI.get(nom),
                    "optimum": OPTIMUM.get(nom),
                })
    except (OSError, KeyError, ValueError):
        return []
    return sorted(lignes, key=lambda l: l["pods"])
