# -*- coding: utf-8 -*-
# =====================================================================
#  PROJET CL02 - Interface "salle de contrôle" (Dash, en localhost)
#
#  Lancer : ouvrir ce fichier dans Spyder puis F5 (ou : python app.py)
#  Le navigateur s'ouvre sur http://127.0.0.1:8050
#  Arrêter : Ctrl+C dans la console (ou redémarrer le noyau dans Spyder)
#
#  - choix de l'instance : l'entrepôt s'affiche (grille, pods, station, robots)
#  - choix du mode : Gurobi, ALTS ou Duel (ALTS puis Gurobi, l'un après l'autre)
#  - pendant le calcul : la meilleure solution s'affiche et s'améliore en direct
#  - à la fin : replay animé des meilleurs plannings (les deux côte à côte en Duel)
#    + diagrammes de Gantt comparés
#  - analyse ALTS : poids de la roulette ALNS (N1 / N2) et dispersion des runs
#  - historique : rouvrir un calcul passé sans le relancer ; export CSV / PNG
#  - onglet Résultats : la campagne complète du PC comparée à l'article
#  - panneau CI : lance les tests automatiques (les mêmes que GitHub Actions)
#
#  Principe de Dash (à savoir pour l'oral) :
#    - la MISE EN PAGE (app.layout) décrit la page : boutons, listes, graphiques ;
#    - chaque fonction précédée de @app.callback est appelée automatiquement
#      quand un élément change (Input) et met à jour d'autres éléments (Output) ;
#    - un minuteur (dcc.Interval, toutes les 0,6 s) appelle rafraichir()
#      pendant un calcul : c'est ce qui donne l'affichage « en direct ».
#  L'interface ne calcule rien elle-même : moteur.py lance Gurobi et ALTS dans
#  des processus séparés et lit les fichiers de suivi qu'ils écrivent.
#
#  Plan du fichier : mise en page -> instance et mode -> lancer / arrêter ->
#  historique -> rafraîchissement (cartes, verdict, graphiques) -> export ->
#  onglet Résultats -> tests -> démarrage.
# =====================================================================

import io
import os
import re
import sys
import json
import zipfile
import subprocess
import threading
import webbrowser

from dash import Dash, html, dcc, Input, Output, State, ctx, no_update
import plotly.graph_objects as go
from plotly.subplots import make_subplots

import moteur

ICI = os.path.dirname(os.path.abspath(__file__))
PORT = 8050
PALETTE = ["#22d3ee", "#f472b6", "#a3e635", "#fbbf24", "#a78bfa"]
COULEUR = {"gurobi": "#5e5ce6", "alts": "#0a84ff"}
COULEUR_N = {"N1": "#0a84ff", "N2": "#ff9f0a"}     # voisinages d'ALTS
NOM = {"gurobi": "Gurobi", "alts": "ALTS"}

SESSION = moteur.Session()
VUE = SESSION          # ce qui est affiché : le calcul en cours, ou un calcul passé (historique)
GUROBI_OK = moteur.gurobi_installe()

app = Dash(__name__, title="HCOP · Control Room", update_title=None)


# =====================================================================
#  Mise en page
# =====================================================================

def puces(id_, options, valeur, classe="puces"):
    return dcc.RadioItems(id=id_, options=options, value=valeur, className=classe,
                          inline=True, inputStyle={"display": "none"})


def champ(id_, label, valeur, pas=1):
    return html.Div([html.Label(label), dcc.Input(id=id_, type="text", value=str(valeur), inputMode="decimal",
                                                  debounce=True)], className="param")


panneau_config = html.Div([
    html.Div([
        html.H3("Instance"),
        puces("instance", [{"label": n.replace("_", "·"), "value": n} for n in moteur.INSTANCES], "20p_3r"),
        html.Div(id="carte-instance", className="carte-instance"),
    ], className="panneau"),
    html.Div([
        html.H3("Mode"),
        puces("mode", [{"label": "Gurobi", "value": "gurobi"}, {"label": "ALTS", "value": "alts"},
                       {"label": "Duel", "value": "duel"}], "duel", "modes"),
        html.Div("Duel : ALTS tourne d'abord, puis Gurobi, jamais en même temps (chacun a tout le "
                 "processeur), puis comparaison.", className="aide"),
        html.Div([
            html.Div("Gurobi · limite de temps", className="nom g"),
            puces("temps-gurobi", [{"label": l, "value": v} for l, v in
                                   [("10 s", 10), ("30 s", 30), ("1 min", 60), ("5 min", 300),
                                    ("15 min", 900), ("1 h", 3600)]], 60),
        ], id="bloc-gurobi", className="bloc-param"),
        html.Div([
            html.Div("ALTS · paramètres de l'article", className="nom a"),
            html.Div([html.Label("Nombre de runs", className="etiquette"),
                      puces("runs", [{"label": str(v), "value": v} for v in (1, 3, 5, 10)], 3)],
                     style={"marginBottom": "10px"}),
            html.Div([
                champ("iter-ext", "Itérations extérieures", 500),
                champ("iter-int", "Voisins par itération", 50),
                champ("d-min", "Durée tabou min", 4),
                champ("d-max", "Durée tabou max", 20),
                champ("p", "Pénalité P", 0.1, 0.05),
                champ("rho", "ρ (roulette)", 0.5, 0.05),
            ], className="parametres"),
        ], id="bloc-alts", className="bloc-param"),
        html.Div([
            html.Button("LANCER", id="btn-lancer", className="btn btn-go"),
            html.Button("ARRÊTER", id="btn-arreter", className="btn btn-stop"),
        ], className="boutons"),
        html.Div(id="message", className="message"),
    ], className="panneau"),
    html.Div([
        html.H3("Historique"),
        dcc.Dropdown(id="historique", options=[], placeholder="Calculs passés…", clearable=False,
                     searchable=False, className="liste-historique"),
        html.Button("OUVRIR", id="btn-historique", className="btn-secondaire"),
        html.Div("Rouvre un calcul déjà fait (dossier 3_Interface/runs) : entrepôt, courbes, replay et "
                 "Gantt, sans rien relancer.", className="aide"),
    ], className="panneau"),
])

panneau_scene = html.Div([
    html.Div([
        html.H3("Entrepôt"),
        html.Div([
            html.Div(id="wh-alts", className="vue"),
            html.Div(id="wh-gurobi", className="vue g"),
        ], id="scene", className="scene duel"),
        html.Div(id="replay-bar"),
        html.Div([
            html.Span([html.I(style={"background": c}), f"Robot {k + 1}"]) for k, c in enumerate(PALETTE)
        ] + [html.Span("Pod coloré = choisi (couleur du robot) · chiffre = rang dans la tournée du robot · "
                       "remplissage = stock du pod · clic sur un pod = son détail")], className="legende"),
    ], className="panneau"),
])

panneau_droite = html.Div([
    html.Div([
        html.Div([html.H3("Moteurs"), html.Button("Exporter", id="btn-export", className="btn-export")],
                 className="tete-panneau"),
        html.Div([
            html.Button("Résultats et plannings · CSV (zip)", id="exp-zip", className="item-export"),
            html.Button("Entrepôt · PNG", id="exp-wh", className="item-export"),
            html.Button("Convergence · PNG", id="exp-conv", className="item-export"),
            html.Button("Gantt · PNG", id="exp-gantt", className="item-export"),
            html.Button("Roulette ALNS · PNG", id="exp-alns", className="item-export"),
            html.Button("Dispersion des runs · PNG", id="exp-runs", className="item-export"),
        ], id="menu-export", className="menu-export", style={"display": "none"}),
        html.Div(id="metriques"), html.Div(id="verdict")], className="panneau"),
    html.Div([html.H3("Journal"), html.Div(id="journal", className="journal")], className="panneau"),
], className="colonne-droite")

panneau_bas = html.Div([
    html.Div([
        html.H3("Convergence · meilleur makespan au cours du temps"),
        html.Div([
            puces("axes-temps", [{"label": "Deux échelles", "value": "deux"},
                                 {"label": "Échelle commune", "value": "commun"}], "deux"),
            html.Div("Deux échelles : chaque moteur a son axe de temps sous la courbe (comparer les "
                     "trajectoires). Échelle commune : le vrai temps de chacun (comparer les vitesses).",
                     className="aide", style={"marginTop": "6px"}),
        ], style={"marginBottom": "4px"}),
        dcc.Graph(id="graphe-convergence", config={"displayModeBar": False}, style={"height": "490px"}),
    ], className="panneau"),
    html.Div([
        html.H3("Planning · diagramme de Gantt"),
        puces("choix-gantt", [{"label": "Comparer", "value": "comparer"}, {"label": "Gurobi", "value": "gurobi"},
                              {"label": "ALTS", "value": "alts"}], "comparer"),
        dcc.Graph(id="graphe-gantt", config={"displayModeBar": False}, style={"height": "460px"}),
    ], className="panneau"),
], className="bas")

panneau_analyse = html.Div([
    html.Div([
        html.H3("ALTS · apprentissage de la roulette (ALNS)"),
        dcc.Graph(id="graphe-alns", config={"displayModeBar": False}, style={"height": "330px"}),
        html.Div("Formule (23) de l'article : un voisinage qui améliore la solution marque plus de points, "
                 "son poids monte et il est tiré plus souvent. N1 échange 2 pods, N2 échange 2 blocs de 2 pods. "
                 "Les poids repartent de 1 à chaque run.", className="aide"),
    ], className="panneau"),
    html.Div([
        html.H3("ALTS · dispersion des runs"),
        dcc.Graph(id="graphe-runs", config={"displayModeBar": False}, style={"height": "330px"}),
        html.Div("Chaque point est le meilleur makespan d'un run (graine différente). Une boîte étroite = "
                 "un algorithme robuste. L'article compare la MOYENNE des runs : c'est elle qu'on confronte à sa valeur.",
                 className="aide"),
    ], className="panneau"),
], className="bas analyse")

panneau_tests = html.Div([
    html.Div([
        html.H3("Intégration continue · tests automatiques"),
        html.Button("LANCER LES TESTS", id="btn-tests", className="btn-test"),
    ], className="tests-tete"),
    html.Div("Les mêmes tests tournent sur GitHub Actions à chaque push (.github/workflows/ci.yml).",
             className="aide"),
    dcc.Loading(html.Div(id="resultat-tests"), type="dot", color="#30b158"),
], className="panneau", style={"marginTop": "16px"})

app.layout = html.Div([
    html.Div([
        html.Div([
            html.Div("CL02", className="logo-mark"),
            html.Div([
                html.Div(["HCOP ", html.Span("· picking collaboratif humain-robot")], className="titre"),
                html.Div("Projet CL02 · UTT · d'après Zhao et al., IEEE Internet of Things Journal, 2024",
                         className="sous-titre"),
            ]),
        ], className="logo"),
        html.Div([
            html.Span("Gurobi disponible" if GUROBI_OK else "Gurobi absent : ALTS seul",
                      className="pastille " + ("ok" if GUROBI_OK else "ko")),
            html.Span(f"Python {sys.version.split()[0]}", className="pastille"),
            html.Span("En veille", id="pastille-etat", className="pastille"),
        ], className="pastilles"),
    ], className="entete"),
    html.Div(puces("onglet", [{"label": "Salle de contrôle", "value": "controle"},
                              {"label": "Résultats de la campagne", "value": "resultats"}], "controle", "onglets"),
             className="barre-onglets"),
    html.Div([
        html.Div([panneau_config, panneau_scene, panneau_droite], className="grille"),
        panneau_bas,
        panneau_analyse,
        panneau_tests,
    ], id="page-controle"),
    (PAGE_RESULTATS := html.Div(id="page-resultats", style={"display": "none"})),
    dcc.Download(id="telechargement"),
    dcc.Store(id="store-infos"), dcc.Store(id="store-live"), dcc.Store(id="store-replay"),
    dcc.Store(id="store-vide"), dcc.Store(id="store-signature"), dcc.Store(id="store-vide-2"),
    dcc.Store(id="store-vide-3"),
    dcc.Interval(id="horloge", interval=600),
], className="app")


# =====================================================================
#  Instance et mode
# =====================================================================

def kpi(valeur, label):
    return html.Div([html.Div(valeur, className="v"), html.Div(label, className="l")], className="kpi-mini")


@app.callback(Output("store-infos", "data"), Output("carte-instance", "children"), Input("instance", "value"))
def choisir_instance(nom):
    inf = moteur.infos_instance(nom)
    ref = f"{inf['reference']:.2f}" if inf["reference"] else "—"
    if not inf["gurobi_possible"]:
        etat_gurobi = "non (mémoire > 40 pods)"
    elif inf["pods"] > moteur.PODS_SANS_LICENCE and not moteur.licence_academique():
        etat_gurobi = "licence académique requise (sans licence : 6p_2r et 8p_2r seulement)"
    else:
        etat_gurobi = "possible"
    carte = [kpi(inf["pods"], "pods"), kpi(inf["robots"], "robots"), kpi(inf["commandes"], "commandes"),
             kpi(inf["references"], "références"), kpi(inf["articles"], "articles"),
             kpi(ref, "article (moy. ALTS)" if inf["dans_article"] else "optimum"),
             html.Div(f"{inf['echelle']} · grille {inf['largeur']} × {inf['longueur']} · "
                      f"Gurobi {etat_gurobi}",
                      className="note")]
    return inf, carte


@app.callback(Output("scene", "className"), Output("wh-gurobi", "style"), Output("wh-alts", "style"),
              Output("bloc-gurobi", "className"), Output("bloc-alts", "className"),
              Input("mode", "value"))
def choisir_mode(mode):
    cache = {"display": "none"}
    return ("scene duel" if mode == "duel" else "scene",
            None if mode in ("gurobi", "duel") else cache,
            None if mode in ("alts", "duel") else cache,
            "bloc-param" + ("" if mode in ("gurobi", "duel") else " desactive"),
            "bloc-param" + ("" if mode in ("alts", "duel") else " desactive"))


# =====================================================================
#  Lancer / arrêter
# =====================================================================

@app.callback(Output("message", "children"),
              Input("btn-lancer", "n_clicks"), Input("btn-arreter", "n_clicks"),
              State("instance", "value"), State("mode", "value"), State("temps-gurobi", "value"),
              State("runs", "value"), State("iter-ext", "value"), State("iter-int", "value"),
              State("d-min", "value"), State("d-max", "value"), State("p", "value"), State("rho", "value"),
              prevent_initial_call=True)
def lancer(n1, n2, instance, mode, temps, runs, it_ext, it_int, d_min, d_max, p, rho):
    global VUE
    if ctx.triggered_id == "btn-arreter":
        SESSION.arreter()
        return "Calcul arrêté."
    inf = moteur.infos_instance(instance)
    if mode in ("gurobi", "duel"):
        if not GUROBI_OK:
            return "gurobipy n'est pas installé sur ce poste : choisir le mode ALTS."
        if not inf["gurobi_possible"]:
            return "Gurobi n'est pas proposé au-delà de 40 pods (mémoire insuffisante). Choisir ALTS."
        if inf["pods"] > moteur.PODS_SANS_LICENCE and not moteur.licence_academique():
            return ("Pas de licence académique Gurobi sur ce poste : la licence restreinte de pip "
                    "ne résout que 6p_2r et 8p_2r. Choisir une de ces instances ou le mode ALTS.")
    try:
        nombre = lambda v: float(str(v).replace(",", "."))
        params = {"temps_gurobi": int(temps), "runs": int(runs), "iter_ext": int(nombre(it_ext)),
                  "iter_int": int(nombre(it_int)), "d_min": int(nombre(d_min)), "d_max": int(nombre(d_max)),
                  "P": nombre(p), "rho": nombre(rho)}
    except (TypeError, ValueError):
        return "Paramètre ALTS invalide."
    if params["d_min"] > params["d_max"] or min(params["iter_ext"], params["iter_int"]) < 1:
        return "Paramètres ALTS incohérents (itérations ≥ 1, durée tabou min ≤ max)."
    if not SESSION.lancer(instance, mode, params):
        return "Un calcul est déjà en cours : attendre la fin ou cliquer sur ARRÊTER."
    VUE = SESSION
    return ""


# =====================================================================
#  Historique : rouvrir un calcul passé
# =====================================================================

@app.callback(Output("historique", "options"), Input("pastille-etat", "children"))
def lister_historique(_):
    return [{"label": r["libelle"], "value": r["dossier"]} for r in moteur.lister_runs()]


@app.callback(Output("instance", "value"), Output("mode", "value"),
              Output("message", "children", allow_duplicate=True),
              Input("btn-historique", "n_clicks"), State("historique", "value"), prevent_initial_call=True)
def ouvrir_historique(_, dossier):
    global VUE
    if not dossier:
        return no_update, no_update, "Choisir un calcul dans la liste."
    racine = os.path.realpath(moteur.DOSSIER_RUNS)
    dossier = os.path.realpath(dossier)
    if os.path.commonpath([racine, dossier]) != racine:
        return no_update, no_update, "Dossier invalide."
    if SESSION.en_cours():
        return no_update, no_update, "Un calcul est en cours : attendre la fin pour ouvrir l'historique."
    try:
        VUE = moteur.Archive(dossier)
    except (OSError, ValueError, KeyError) as e:
        return no_update, no_update, f"Lecture impossible : {e}"
    return VUE.instance, VUE.mode, ""


# =====================================================================
#  Rafraîchissement en direct
# =====================================================================

def fmt(v, n=2):
    return "—" if v is None else f"{v:.{n}f}"


def carte_moteur(nom, m, infos, params):
    """Carte d'un moteur (Gurobi ou ALTS) : état, meilleur makespan, chiffres clés,
    barre de progression. Gurobi : borne et gap ; ALTS : évaluations et runs."""
    classe = "moteur g" if nom == "gurobi" else "moteur a"
    fin, pr, deb = m["fin"], m["progres"], m["debut"]
    if m["en_attente"]:
        etat, cl = "en attente de son tour", "etat"
    elif m["erreur"]:
        etat, cl = "erreur", "etat err"
    elif fin:
        etat, cl = fin.get("statut", "terminé"), "etat ok"
    elif nom == "gurobi" and not deb:
        etat, cl = "construction du modèle", "etat run"
    elif nom == "gurobi":
        etat, cl = "branch-and-bound", "etat run"
    else:
        etat, cl = (f"run {pr.get('run', 1)}/{params.get('runs', 1)} · it {pr.get('it', 0)}" if pr else "démarrage"), "etat run"
    meilleur = fin.get("obj") if fin and fin.get("obj") is not None else m["meilleur"]
    if nom == "gurobi":
        borne = m["borne"]
        gap = 100 * (meilleur - borne) / meilleur if meilleur and borne is not None else None
        t = fin["temps"] if fin else pr.get("t", 0)
        lignes = [html.Div([html.Span("borne inf."), fmt(borne)]),
                  html.Div([html.Span("gap"), f"{gap:.1f} %" if gap is not None else "—"]),
                  html.Div([html.Span("nœuds"), f"{int((fin or pr).get('noeuds') or 0):,}".replace(",", " ")]),
                  html.Div([html.Span("temps solveur"), f"{t:.1f} s"]),
                  html.Div([html.Span("variables"), f"{deb.get('variables', 0):,}".replace(",", " ") if deb else "—"]),
                  html.Div([html.Span("contraintes"), f"{deb.get('contraintes', 0):,}".replace(",", " ") if deb else "—"])]
        avance = 1 if fin else min(1, t / max(1, params.get("temps_gurobi", 60)))
    else:
        total = params.get("runs", 1) * params.get("iter_ext", 500) * params.get("iter_int", 50)
        ev = total if fin else pr.get("evaluations", 0)
        lignes = [html.Div([html.Span("évaluations"), f"{ev:,}".replace(",", " ")]),
                  html.Div([html.Span("runs terminés"), f"{len(m['runs'])}/{params.get('runs', 1)}"]),
                  html.Div([html.Span("moyenne runs"), fmt(fin.get("moyenne")) if fin else "—"]),
                  html.Div([html.Span("écart-type"), fmt(fin.get("ecart_type")) if fin else "—"]),
                  html.Div([html.Span("temps total"), f"{(fin or pr).get('t' if not fin else 'temps', 0):.1f} s"]),
                  html.Div([html.Span("temps / run"), f"{fin['temps_run']:.1f} s" if fin else "—"])]
        avance = ev / total if total else 0
    if nom == "gurobi":
        sous = html.Div([html.Span("meilleur makespan"), html.Span(
            [f"borne inf. {fmt(borne)} · gap ", html.B(f"{gap:.1f} %" if gap is not None else "—")],
            className="gap-live")], className="petit ligne-gap")
    else:
        sous = html.Div("meilleur makespan" + (f" · moyenne des runs {fmt(fin.get('moyenne'))}" if fin else ""),
                        className="petit")
    return html.Div([
        html.Div([html.Span(NOM[nom].upper(), className="nom"), html.Span(etat, className=cl)], className="tete"),
        html.Div(fmt(meilleur), className="grand"),
        sous,
        html.Div(lignes, className="lignes"),
        html.Div(html.Div(style={"width": f"{100 * avance:.0f}%"}), className="progression"),
        html.Div(m["erreur"], className="erreur") if m["erreur"] else None,
    ], className=classe)


def ecart_pct(nous, ref):
    """Écart en % à la référence ; « + 0.0 » évite d'afficher « -0,0 % »."""
    return None if (nous is None or not ref) else round(100 * (nous - ref) / ref, 1) + 0.0


def tableau_references(ms, infos, params):
    """Notre résultat face à l'article (ou à l'optimum pour 6p, 8p, 15p)."""
    if not infos:
        return None
    dans_article = infos.get("dans_article")
    lignes = []
    for nom in ("alts", "gurobi"):
        if nom not in ms or not ms[nom]["fin"] or ms[nom]["fin"].get("obj") is None:
            continue
        f = ms[nom]["fin"]
        if nom == "alts":
            nous, quoi = f.get("moyenne", f["obj"]), f"moyenne de {len(f.get('valeurs', [])) or 1} run(s)"
            ref = infos.get("ref_alts") if dans_article else infos.get("optimum")
            quoi_ref = "moyenne de 10 runs" if dans_article else "optimum prouvé"
        else:
            nous, quoi = f["obj"], f"limite {params.get('temps_gurobi', '?')} s" if f.get("statut") != "optimal" else "optimal"
            ref = infos.get("ref_gurobi") if dans_article else infos.get("optimum")
            quoi_ref = ("Gurobi 1 h" if ref else "mémoire insuffisante") if dans_article else "optimum prouvé"
        e = ecart_pct(nous, ref)
        cl = "neutre" if e is None else ("bon" if e <= 0.5 else ("moyen" if e <= 5 else "mauvais"))
        lignes.append(html.Tr([
            html.Td(html.Span(NOM[nom], className="g" if nom == "gurobi" else "a")),
            html.Td([html.B(fmt(nous)), html.Div(quoi, className="mini")]),
            html.Td([html.B(fmt(ref)), html.Div(quoi_ref, className="mini")]),
            html.Td(f"{e:+.1f} %" if e is not None else "—", className="ecart " + cl)]))
    if not lignes:
        return None
    titre = "article" if dans_article else "optimum"
    return html.Table([html.Thead(html.Tr([html.Th(""), html.Th("nous"), html.Th(titre), html.Th("écart")])),
                       html.Tbody(lignes)], className="t-ref")


def verdict(etat, infos, params):
    """Encadré de fin de calcul. En Duel, compare le makespan de Gurobi au MEILLEUR
    run d'ALTS (ce que chaque méthode fournirait en pratique), puis les deux à l'article."""
    ms = etat["moteurs"]
    if etat["en_cours"] or not ms or any(m["fin"] is None or m["fin"].get("obj") is None for m in ms.values()):
        return None
    table = tableau_references(ms, infos, params)
    note = None
    if "gurobi" in ms and infos and infos.get("dans_article") and params.get("temps_gurobi", 3600) < 3600 \
            and ms["gurobi"]["fin"].get("statut") != "optimal":
        note = html.Div(f"Gurobi limité à {params['temps_gurobi']} s ici, contre 1 h dans l'article.", className="mini")
    if len(ms) == 2:
        g, a = ms["gurobi"]["fin"], ms["alts"]["fin"]
        if abs(g["obj"] - a["obj"]) < 1e-6:
            titre = "ÉGALITÉ"
            sous = f"même makespan · ALTS {g['temps'] / max(a['temps'], 1e-3):.0f}× plus rapide"
        else:
            gagnant = "gurobi" if g["obj"] < a["obj"] else "alts"
            autre = "alts" if gagnant == "gurobi" else "gurobi"
            ecart = 100 * (ms[autre]["fin"]["obj"] - ms[gagnant]["fin"]["obj"]) / ms[autre]["fin"]["obj"]
            titre = f"{NOM[gagnant].upper()} GAGNE"
            sous = f"makespan {ecart:.1f} % plus court"
        detail = [f"Gurobi : {g['obj']:.2f} en {g['temps']:.1f} s ({g['statut']}, gap {g['gap']:.1f} %)",
                  f"ALTS : {a['obj']:.2f} en {a['temps']:.1f} s (meilleur de {len(a['valeurs'])} runs)"]
        couleur = COULEUR["gurobi"] if titre.startswith("GUROBI") else (COULEUR["alts"] if titre.startswith("ALTS") else "#30b158")
        return html.Div([html.Div("VERDICT DU DUEL", className="titre-v"),
                         html.Div(titre, className="gagnant", style={"color": couleur}),
                         html.Div([html.Div(sous)] + [html.Div(d) for d in detail], className="detail"),
                         table, note], className="verdict")
    nom, m = next(iter(ms.items()))
    f = m["fin"]["obj"]
    lignes = [f"{NOM[nom]} : makespan {f:.2f} en {m['fin']['temps']:.1f} s"]
    if nom == "gurobi":
        lignes.append(f"{m['fin']['statut']} · borne inf. {fmt(m['fin'].get('borne'))} · gap {m['fin'].get('gap', 0):.1f} %")
    return html.Div([html.Div("RÉSULTAT", className="titre-v"),
                     html.Div(f"{f:.2f}", className="gagnant", style={"color": COULEUR[nom]}),
                     html.Div([html.Div(l) for l in lignes], className="detail"), table, note], className="verdict")


def figure_vide(texte):
    fig = go.Figure()
    fig.update_layout(template="plotly_white", paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                      margin=dict(l=10, r=10, t=10, b=10), xaxis=dict(visible=False), yaxis=dict(visible=False),
                      annotations=[dict(text=texte, showarrow=False, font=dict(color="#a1a1a6", size=13, family=POLICE))])
    return fig


POLICE = '-apple-system, BlinkMacSystemFont, "SF Pro Display", "Segoe UI Variable Display", "Segoe UI", Inter, sans-serif'
GRILLE = "rgba(15,23,42,0.07)"


def style_figure(fig, titre_x, titre_y):
    fig.update_layout(
        template="plotly_white", paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(255,255,255,0.55)",
        font=dict(family=POLICE, size=11.5, color="#1d1d1f"),
        margin=dict(l=55, r=15, t=10, b=45), hovermode="closest",
        hoverlabel=dict(bgcolor="white", bordercolor="rgba(15,23,42,0.12)", font=dict(family=POLICE, color="#1d1d1f")),
        legend=dict(orientation="h", y=1.02, x=0, yanchor="bottom", bgcolor="rgba(0,0,0,0)"),
        xaxis=dict(title=titre_x, gridcolor=GRILLE, zeroline=False, linecolor=GRILLE),
        yaxis=dict(title=titre_y, gridcolor=GRILLE, zeroline=False, linecolor=GRILLE))
    return fig


def graduations_log(tmin, tmax):
    """Graduations lisibles pour un axe de temps en échelle log : 1, 2, 5 × 10^k secondes."""
    import math
    for multiples in ((1, 2, 5), (1, 1.5, 2, 3, 4, 5, 6, 7, 8, 9)):   # plus fin si l'axe est court
        vals = []
        for k in range(math.floor(math.log10(tmin)) - 1, math.ceil(math.log10(tmax)) + 1):
            for m in multiples:
                v = round(m * 10 ** k, 10)
                if tmin <= v <= tmax:
                    vals.append(v)
        if len(vals) >= 4:
            break
    texte = [(f"{v:g} s" if v >= 1 else f"{v:g}") for v in vals]
    return vals, texte


def figure_convergence(etat, infos, axes="deux"):
    """Meilleur makespan au cours du temps (échelle log).
    axes = "deux"   : en Duel, chaque moteur a SON axe de temps, placé sous le graphique :
                      les deux courbes occupent toute la largeur et se superposent ;
    axes = "commun" : un seul axe de temps commun (temps réel de chaque moteur)."""
    ms = etat["moteurs"]
    noms = [n for n in etat.get("ordre", list(ms)) if n in ms and ms[n]["courbe"]]
    if not noms:
        return figure_vide("Lancez un calcul : la courbe se construit en direct")
    fig = go.Figure()
    etendue = {}
    for k, nom in enumerate(noms):
        m, axe = ms[nom], ("x" if (k == 0 or axes == "commun") else "x2")
        pts = sorted(m["courbe"])
        xs = [max(p[0], 0.01) for p in pts]                 # échelle log : pas de temps nul
        best, ys = float("inf"), []
        for p in pts:
            best = min(best, p[1]); ys.append(best)
        if m["en_cours"]:
            xs.append(max(m["ecoule"], 0.01)); ys.append(ys[-1])
        elif m["fin"]:
            xs.append(max(m["fin"]["mur"], xs[-1])); ys.append(ys[-1])
        etendue[nom] = (min(xs), max(max(xs), min(xs) * 1.5))     # l'axe s'arrête à la fin du calcul
        fig.add_trace(go.Scatter(x=xs, y=ys, xaxis=axe, mode="lines", name=f"{NOM[nom]} · meilleure solution",
                                 line=dict(color=COULEUR[nom], width=2.6, shape="hv"),
                                 hovertemplate=f"{NOM[nom]}<br>t = %{{x:.2f}} s<br>makespan %{{y:.2f}}<extra></extra>"))
        if nom == "gurobi":
            bornes = [(max(p[0], 0.01), p[2]) for p in pts if p[2] is not None]
            if bornes:
                bx, by = [b[0] for b in bornes], [b[1] for b in bornes]
                if m["en_cours"]:
                    bx.append(max(m["ecoule"], 0.01)); by.append(by[-1])
                fig.add_trace(go.Scatter(x=bx, y=by, xaxis=axe, mode="lines", name="Gurobi · borne inférieure",
                                         line=dict(color=COULEUR[nom], width=1.5, dash="dot", shape="hv"),
                                         opacity=0.6, hovertemplate="borne inférieure %{y:.2f}<extra></extra>"))
    if infos and infos.get("dans_article"):
        if "alts" in noms and infos.get("ref_alts"):
            fig.add_hline(y=infos["ref_alts"], line=dict(color="#30b158", dash="dash", width=1.2),
                          annotation_text=f"article · moyenne ALTS {infos['ref_alts']:.2f}",
                          annotation_position="top left", annotation_font=dict(color="#30b158", size=10))
        if "gurobi" in noms and infos.get("ref_gurobi") and infos.get("ref_gurobi") != infos.get("ref_alts"):
            fig.add_hline(y=infos["ref_gurobi"], line=dict(color=COULEUR["gurobi"], dash="dash", width=1),
                          opacity=0.6, annotation_text=f"article · Gurobi 1 h {infos['ref_gurobi']:.2f}",
                          annotation_position="top right", annotation_font=dict(color=COULEUR["gurobi"], size=10))
    elif infos and infos.get("optimum"):
        fig.add_hline(y=infos["optimum"], line=dict(color="#30b158", dash="dash", width=1.2),
                      annotation_text=f"optimum {infos['optimum']:.2f}", annotation_position="top left",
                      annotation_font=dict(color="#30b158", size=10))
    style_figure(fig, None, "makespan")
    import math
    if axes == "commun" or len(noms) == 1:
        a = min(e[0] for e in etendue.values()); b = max(e[1] for e in etendue.values())
        vals, textes = graduations_log(a, b)
        titre = ("temps depuis le démarrage de chaque moteur (s, échelle log commune)" if len(noms) == 2
                 else f"{NOM[noms[0]]} · temps depuis son démarrage (s, log)")
        fig.update_layout(xaxis=dict(type="log", range=[math.log10(a / 1.08), math.log10(b * 1.02)],
                                     tickvals=vals, ticktext=textes, gridcolor=GRILLE, zeroline=False,
                                     showline=True, linecolor=GRILLE, title=dict(text=titre, standoff=4)))
        return fig
    deux = len(noms) == 2
    for k, nom in enumerate(noms):
        cle = "xaxis" if k == 0 else "xaxis2"
        a, b = etendue[nom]
        vals, textes = graduations_log(a, b)
        reglage = dict(type="log", range=[math.log10(a / 1.08), math.log10(b * 1.02)],
                       tickvals=vals, ticktext=textes,
                       gridcolor=GRILLE if k == 0 else "rgba(0,0,0,0)", zeroline=False,
                       linecolor=COULEUR[nom], linewidth=2, showline=True,
                       tickfont=dict(color=COULEUR[nom], size=10.5),
                       title=dict(text=f"{NOM[nom]} · temps depuis son démarrage (s, log)",
                                  font=dict(color=COULEUR[nom], size=11), standoff=4))
        if k == 1:
            reglage.update(overlaying="x", anchor="free", position=0.0, side="bottom")
        fig.update_layout({cle: reglage})
    if deux:
        fig.update_layout(yaxis=dict(domain=[0.19, 1]), margin=dict(l=55, r=15, t=10, b=10))
    return fig


def traces_gantt(fig, plan, ligne=None):
    """Barres du Gantt d'un planning (robots + préparateur), dans la sous-figure 'ligne'."""
    pos = dict(row=ligne, col=1) if ligne else {}
    robot_du_pod = {tr["pod"]: tr["robot"] for tr in plan["trajets"]}
    for r in range(plan["robots"]):
        trs = [tr for tr in plan["trajets"] if tr["robot"] == r]
        c = PALETTE[r % len(PALETTE)]
        if not trs:
            continue
        fig.add_trace(go.Bar(
            y=[f"Robot {r + 1}"] * len(trs), x=[tr["prise"] - tr["depart"] for tr in trs],
            base=[tr["depart"] for tr in trs], orientation="h", marker=dict(color=c, opacity=0.28),
            showlegend=False,
            hovertemplate=[f"R{r + 1} → pod {tr['pod']} (à vide)<br>{tr['depart']:.1f} → {tr['prise']:.1f}<extra></extra>" for tr in trs]), **pos)
        fig.add_trace(go.Bar(
            y=[f"Robot {r + 1}"] * len(trs), x=[tr["arrivee"] - tr["prise"] for tr in trs],
            base=[tr["prise"] for tr in trs], orientation="h", marker=dict(color=c, opacity=0.95),
            text=[str(tr["pod"]) for tr in trs], textposition="inside", insidetextanchor="middle",
            showlegend=False,
            hovertemplate=[f"R{r + 1} ramène le pod {tr['pod']}<br>{tr['prise']:.1f} → {tr['arrivee']:.1f}<extra></extra>" for tr in trs]), **pos)
    pk = sorted(plan["picking"], key=lambda p: p["debut"])
    fig.add_trace(go.Bar(
        y=["Préparateur"] * len(pk), x=[p["fin"] - p["debut"] for p in pk], base=[p["debut"] for p in pk],
        orientation="h", showlegend=False,
        marker=dict(color=[PALETTE[robot_du_pod.get(p["pod"], 0) % len(PALETTE)] for p in pk],
                    line=dict(color="white", width=1)),
        text=[str(p["pod"]) for p in pk], textposition="inside", insidetextanchor="middle",
        hovertemplate=[f"pod {p['pod']} : {p['articles']} articles<br>{p['debut']:.1f} → {p['fin']:.2f}<extra></extra>" for p in pk]), **pos)
    # temps morts du préparateur (il attend un pod) : bandes hachurées
    prec, trous = 0.0, []
    for p in pk:
        if p["debut"] - prec > 1e-6:
            trous.append((prec, p["debut"]))
        prec = p["fin"]
    if trous:
        fig.add_trace(go.Bar(
            y=["Préparateur"] * len(trous), x=[b - a for a, b in trous], base=[a for a, b in trous],
            orientation="h", showlegend=False, marker=dict(color="rgba(242,157,12,0.08)",
                                                           line=dict(color="rgba(242,157,12,0.55)", width=1),
                                                           pattern=dict(shape="/", fgcolor="rgba(242,157,12,0.55)")),
            hovertemplate=[f"préparateur inactif<br>{a:.1f} → {b:.1f} ({b - a:.1f})<extra></extra>" for a, b in trous]), **pos)
    inactif = sum(b - a for a, b in trous)
    fig.add_vline(x=plan["makespan"], line=dict(color="#30b158", dash="dash", width=1.2), **pos)
    lignes = ["Préparateur"] + [f"Robot {r + 1}" for r in range(plan["robots"])]
    fig.update_yaxes(categoryorder="array", categoryarray=list(reversed(lignes)), **pos)
    return inactif


def legende_gantt(fig):
    for nom_l, couleur, op in [("à vide", "#8e8e93", 0.28), ("pod transporté", "#8e8e93", 0.95),
                               ("picking", "#8e8e93", 0.95), ("préparateur inactif", "#f29d0c", 0.6)]:
        fig.add_trace(go.Bar(x=[None], y=[None], orientation="h", name=nom_l,
                             marker=dict(color=couleur, opacity=op)))


def figure_gantt(plans, choix):
    """Un Gantt, ou les deux l'un sous l'autre sur le même axe de temps (choix 'comparer')."""
    if choix == "comparer":
        dispo = [n for n in ("gurobi", "alts") if plans.get(n)]
    else:
        dispo = [choix] if plans.get(choix) else []
    if not dispo:
        return figure_vide("Le Gantt apparaît à la fin du calcul")
    titres = []
    fig = make_subplots(rows=len(dispo), cols=1, shared_xaxes=True, vertical_spacing=0.12,
                        subplot_titles=[" "] * len(dispo))
    for k, n in enumerate(dispo, start=1):
        inactif = traces_gantt(fig, plans[n], ligne=k)
        titres.append(f"{NOM[n]} · makespan {plans[n]['makespan']:.2f} · préparateur inactif {inactif:.1f}")
    for k, titre in enumerate(titres):
        fig.layout.annotations[k].update(text=titre, font=dict(size=11, color=COULEUR[dispo[k]]), x=0, xanchor="left")
    legende_gantt(fig)
    style_figure(fig, None, None)
    fig.update_layout(barmode="overlay", bargap=0.3, margin=dict(l=80, r=15, t=30, b=95),
                      legend=dict(orientation="h", y=-0.13, x=0, yanchor="top", bgcolor="rgba(0,0,0,0)"))
    fig.update_xaxes(gridcolor=GRILLE, zeroline=False)
    fig.update_yaxes(gridcolor=GRILLE)
    fig.update_xaxes(title_text="temps (unités de l'article)", row=len(dispo), col=1)
    fig.update_traces(textfont=dict(size=9, color="#1d1d1f"), selector=dict(type="bar"))
    return fig


def figure_alns(etat, params):
    """Poids de la roulette ALNS (N1, N2) au fil des itérations, runs à la suite."""
    m = etat["moteurs"].get("alts")
    if not m or not m["alns"]:
        if m and etat.get("archive"):
            return figure_vide("Calcul fait avant l'ajout du suivi de la roulette : relancer pour voir les poids")
        return figure_vide("Mode ALTS ou Duel : les poids N1 / N2 de la roulette s'affichent pendant le calcul")
    ie = int(params.get("iter_ext", 500)) or 500
    pts = m["alns"]
    xs = [(r - 1) * ie + it for (_, r, it, _, _) in pts]
    fig = go.Figure()
    for v in ("N1", "N2"):
        fig.add_trace(go.Scatter(
            x=xs, y=[p[3].get(v, 0) for p in pts], mode="lines", name=f"poids {v}",
            line=dict(color=COULEUR_N[v], width=2.2),
            customdata=[[p[1], p[2]] for p in pts],
            hovertemplate=f"{v}<br>run %{{customdata[0]}} · itération %{{customdata[1]}}<br>poids %{{y:.2f}}<extra></extra>"))
    runs = sorted({p[1] for p in pts})
    for r in runs:
        if r > 1:
            fig.add_vline(x=(r - 1) * ie, line=dict(color="rgba(15,23,42,0.18)", width=1, dash="dot"))
    tir = pts[-1][4] or {}
    total = sum(tir.values()) or 1
    style_figure(fig, "itération extérieure (les runs à la suite)", "poids de la roulette")
    fig.update_layout(margin=dict(l=55, r=15, t=34, b=45))
    fig.add_annotation(
        text=(f"run {pts[-1][1]} · part des tirages : N1 {100 * tir.get('N1', 0) / total:.0f} % · "
              f"N2 {100 * tir.get('N2', 0) / total:.0f} %"),
        xref="paper", yref="paper", x=1, y=1.02, xanchor="right", yanchor="bottom", showarrow=False,
        font=dict(size=11, color="#6e6e73"))
    if len(runs) > 1:
        fig.update_xaxes(tickvals=[(r - 1) * ie for r in runs], ticktext=[f"run {r}" for r in runs])
    return fig


def figure_runs(etat, infos):
    """Meilleur makespan de chaque run d'ALTS, face à la moyenne de l'article et à Gurobi."""
    m = etat["moteurs"].get("alts")
    if not m or not m["runs"]:
        return figure_vide("Mode ALTS ou Duel : chaque run terminé ajoute un point")
    vals = [r["obj"] for r in m["runs"]]
    n = len(vals)
    moyenne = sum(vals) / n
    sigma = (sum((v - moyenne) ** 2 for v in vals) / n) ** 0.5
    fig = go.Figure(go.Box(
        x=vals, y=["runs"] * n, orientation="h", boxpoints="all", jitter=0.8, pointpos=0,
        marker=dict(color=COULEUR["alts"], size=9, opacity=0.85, line=dict(color="white", width=1)),
        line=dict(color=COULEUR["alts"], width=1.4), fillcolor="rgba(10,132,255,0.08)",
        boxmean=True, name="ALTS", showlegend=False,
        customdata=[r["run"] for r in m["runs"]],
        hovertemplate="run %{customdata}<br>makespan %{x:.2f}<extra></extra>"))
    repere = []
    if infos and infos.get("dans_article") and infos.get("ref_alts"):
        repere.append((infos["ref_alts"], "#30b158", "article (moyenne)", "dash"))
    elif infos and infos.get("optimum"):
        repere.append((infos["optimum"], "#30b158", "optimum", "dash"))
    g = etat["moteurs"].get("gurobi")
    if g and g["fin"] and g["fin"].get("obj") is not None:
        repere.append((g["fin"]["obj"], COULEUR["gurobi"], "Gurobi", "dot"))
    for k, (x, c, nom, tiret) in enumerate(repere):
        fig.add_vline(x=x, line=dict(color=c, dash=tiret, width=1.4))
        fig.add_annotation(x=x, y=1.0 + 0.09 * k, xref="x", yref="paper", text=f"{nom} {x:.2f}",
                           showarrow=False, yanchor="bottom", font=dict(size=10.5, color=c))
    style_figure(fig, None, None)
    tout = vals + [r[0] for r in repere]
    marge = max(0.5, 0.08 * (max(tout) - min(tout)))
    fig.update_layout(margin=dict(l=45, r=15, t=46, b=45))
    fig.update_xaxes(range=[min(tout) - marge, max(tout) + marge])
    fig.update_yaxes(showticklabels=False)
    fig.add_annotation(text=f"{n} run(s) · moyenne {moyenne:.2f} · écart-type {sigma:.2f} · "
                            f"meilleur {min(vals):.2f} · pire {max(vals):.2f}",
                       xref="paper", yref="paper", x=0, y=-0.02, xanchor="left", yanchor="top", yshift=-22,
                       showarrow=False, font=dict(size=11, color="#6e6e73"))
    fig.update_layout(margin=dict(l=20, r=15, t=46, b=62))
    return fig


def journal(etat):
    evts = []
    ordre = etat.get("ordre", [])
    for nom, m in etat["moteurs"].items():
        rang = ordre.index(nom) if nom in ordre else 0
        best = float("inf")
        for s in m["courbe"]:
            if s[1] < best - 1e-9:
                best = s[1]
                evts.append((rang, s[0], nom, s[1]))
        if m["fin"]:
            evts.append((rang, m["fin"]["mur"] + 1e-6, nom, None))
    evts.sort(reverse=True)          # le moteur en cours (ou le dernier) en haut, le plus récent d'abord
    lignes = []
    for _, t, nom, v in evts[:14]:
        cl = "g" if nom == "gurobi" else "a"
        if v is None:
            lignes.append(html.Div([f"{t:7.1f} s  ", html.Span(NOM[nom], className=cl), " · ", html.B("terminé")]))
        else:
            lignes.append(html.Div([f"{t:7.1f} s  ", html.Span(NOM[nom], className=cl),
                                    " · nouvelle meilleure solution ", html.B(f"{v:.2f}")]))
    return lignes or [html.Div("En attente d'un lancement…")]


@app.callback(Output("metriques", "children"), Output("verdict", "children"), Output("journal", "children"),
              Output("graphe-convergence", "figure"), Output("graphe-gantt", "figure"),
              Output("store-live", "data"), Output("store-replay", "data"),
              Output("pastille-etat", "children"), Output("pastille-etat", "className"),
              Output("btn-lancer", "disabled"), Output("store-signature", "data"),
              Output("graphe-alns", "figure"), Output("graphe-runs", "figure"), Output("btn-arreter", "disabled"),
              Input("horloge", "n_intervals"), Input("choix-gantt", "value"), Input("axes-temps", "value"),
              State("store-infos", "data"),
              State("store-signature", "data"))
def rafraichir(_, choix_gantt, axes_temps, infos, signature_onglet):
    # La "signature" évite de renvoyer la même chose à chaque tic. Elle est gardée PAR ONGLET
    # (store-signature) : si l'interface est ouverte dans deux onglets, chacun reçoit la fin du calcul.
    vue = VUE
    if vue.t0 is None:
        if signature_onglet == "vide" and ctx.triggered_id == "horloge":
            return (no_update,) * 14
        return ([html.Div("Choisissez une instance et un mode, puis LANCER.", className="aide")],
                None, journal({"moteurs": {}}), figure_vide("Lancez un calcul : la courbe se construit en direct"),
                figure_vide("Le Gantt apparaît à la fin du calcul"), None, None, "En veille", "pastille", False,
                "vide", figure_alns({"moteurs": {}}, {}), figure_runs({"moteurs": {}}, None), True)
    etat = vue.etat()
    params = {}
    try:
        with open(os.path.join(vue.dossier, "parametres.json"), encoding="utf-8") as f:
            params = json.load(f)["params"]
    except (OSError, ValueError, KeyError):
        pass
    infos_run = moteur.infos_instance(vue.instance)
    signature = repr((etat["dossier"],
                      tuple((n, len(m["courbe"]), bool(m["fin"]), m["en_cours"], m["en_attente"],
                             bool(m["erreur"]), m["progres"].get("t")) for n, m in etat["moteurs"].items()),
                      choix_gantt, axes_temps))
    if signature == signature_onglet and ctx.triggered_id == "horloge" and not etat["en_cours"]:
        return (no_update,) * 14

    cartes = [carte_moteur(n, m, infos_run, params) for n, m in etat["moteurs"].items()]
    run_id = os.path.basename(etat["dossier"])
    live = {"id": run_id, "instance": etat["instance"], "enCours": etat["en_cours"],
            "attente": [n for n, m in etat["moteurs"].items() if m["en_attente"]],
            "actifs": [n for n, m in etat["moteurs"].items() if m["en_cours"]],
            "finis": [n for n, m in etat["moteurs"].items() if m["fin"]]}
    for n, m in etat["moteurs"].items():
        live[n] = m["derniere"]
    plans = {}
    if not etat["en_cours"]:
        for n, m in etat["moteurs"].items():
            p = moteur.planning_final(m["fin"], infos_run)
            if p:
                plans[n] = p
    replay = {"id": run_id + "-" + "-".join(sorted(plans)), "instance": etat["instance"], "plans": plans}
    plans_gantt = {n: moteur.planning_final(m["fin"], infos_run) for n, m in etat["moteurs"].items()}
    actifs = [NOM[n] for n, m in etat["moteurs"].items() if m["en_cours"]]
    pastille = ((f"● {' + '.join(actifs)} en calcul", "pastille live") if actifs else
                ("● En attente", "pastille live") if etat["en_cours"] else
                ("Historique · " + run_id[6:8] + "/" + run_id[4:6] + " " + run_id[9:11] + ":" + run_id[11:13],
                 "pastille histo") if etat.get("archive") else ("Terminé", "pastille ok"))
    return (cartes, verdict(etat, infos_run, params), journal(etat), figure_convergence(etat, infos_run, axes_temps),
            figure_gantt(plans_gantt, choix_gantt), live, replay, *pastille, etat["en_cours"], signature,
            figure_alns(etat, params), figure_runs(etat, infos_run), not SESSION.en_cours())


# Envoi des données à la vue canvas (assets/entrepot.js)
app.clientside_callback(
    """function(infos, live, replay, mode) {
        if (window.HCOP) window.HCOP.update(infos, live, replay, mode, live && live.enCours);
        return null;
    }""",
    Output("store-vide", "data"),
    Input("store-infos", "data"), Input("store-live", "data"), Input("store-replay", "data"),
    Input("mode", "value"))


# =====================================================================
#  Export (bouton « Exporter »)
# =====================================================================

app.clientside_callback(
    """function(n, style) {
        const ouvert = style && style.display !== "none";
        return {display: ouvert ? "none" : "grid"};
    }""",
    Output("menu-export", "style"), Input("btn-export", "n_clicks"), State("menu-export", "style"),
    prevent_initial_call=True)

app.clientside_callback(
    """function() {
        const t = dash_clientside.callback_context.triggered;
        if (t && t.length && window.HCOP_EXPORT) window.HCOP_EXPORT(t[0].prop_id.split(".")[0]);
        return null;
    }""",
    Output("store-vide-2", "data"),
    Input("exp-wh", "n_clicks"), Input("exp-conv", "n_clicks"), Input("exp-gantt", "n_clicks"),
    Input("exp-alns", "n_clicks"), Input("exp-runs", "n_clicks"),
    Input("res-exp-mk", "n_clicks"), Input("res-exp-tps", "n_clicks"),
    prevent_initial_call=True)


def csv_texte(lignes):
    """CSV pour Excel en français : séparateur ; et virgule décimale."""
    def cellule(v):
        if isinstance(v, float):
            return f"{v:.4f}".rstrip("0").rstrip(".").replace(".", ",")
        return "" if v is None else str(v)
    return "\ufeff" + "\r\n".join(";".join(cellule(v) for v in l) for l in lignes) + "\r\n"


@app.callback(Output("telechargement", "data"), Input("exp-zip", "n_clicks"), prevent_initial_call=True)
def exporter_zip(_):
    vue = VUE
    if vue.t0 is None:
        return no_update
    etat = vue.etat()
    infos = moteur.infos_instance(vue.instance)
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, "w", zipfile.ZIP_DEFLATED) as z:
        resume = [["moteur", "makespan", "temps_s", "statut", "borne_inf", "gap_%", "moyenne_runs",
                   "ecart_type_runs", "nb_runs", "reference", "type_reference", "ecart_reference_%"]]
        for nom, m in etat["moteurs"].items():
            f = m["fin"] or {}
            if nom == "alts":
                ref = infos["ref_alts"] if infos["dans_article"] else infos["optimum"]
                nous = f.get("moyenne")
            else:
                ref = infos["ref_gurobi"] if infos["dans_article"] else infos["optimum"]
                nous = f.get("obj")
            resume.append([NOM[nom], f.get("obj"), f.get("temps"), f.get("statut", "interrompu"), f.get("borne"),
                           f.get("gap"), f.get("moyenne"), f.get("ecart_type"), len(f.get("valeurs", [])) or None,
                           ref, "article" if infos["dans_article"] else "optimum", ecart_pct(nous, ref)])
            z.writestr(f"convergence_{nom}.csv", csv_texte(
                [["temps_s", "meilleur_makespan", "borne_inf"]] + [list(p) for p in m["courbe"]]))
            plan = moteur.planning_final(m["fin"], infos)
            if plan:
                z.writestr(f"robots_{nom}.csv", csv_texte(
                    [["robot", "rang", "pod", "depart", "prise_du_pod", "arrivee_station"]] +
                    [[tr["robot"] + 1, tr["rang"] + 1, tr["pod"], tr["depart"], tr["prise"], tr["arrivee"]]
                     for tr in plan["trajets"]]))
                z.writestr(f"preparateur_{nom}.csv", csv_texte(
                    [["pod", "arrivee", "debut_picking", "fin_picking", "articles", "attente_du_pod"]] +
                    [[p["pod"], p["arrivee"], p["debut"], p["fin"], p["articles"], p["debut"] - p["arrivee"]]
                     for p in plan["picking"]]))
            if nom == "alts" and m["runs"]:
                z.writestr("runs_alts.csv", csv_texte([["run", "makespan", "temps_s"]] +
                                                      [[r["run"], r["obj"], r.get("temps")] for r in m["runs"]]))
        z.writestr("resume.csv", csv_texte(resume))
        chemin = os.path.join(etat["dossier"], "parametres.json")
        if os.path.exists(chemin):
            z.write(chemin, "parametres.json")
    return dcc.send_bytes(tampon.getvalue(), f"HCOP_{os.path.basename(etat['dossier'])}.zip")


# =====================================================================
#  Onglet « Résultats de la campagne » (tableau_recap.csv, PC fixe)
# =====================================================================

def page_resultats():
    L = moteur.lire_campagne()
    if not L:
        return html.Div("tableau_recap.csv introuvable à la racine du projet.", className="panneau")
    art = [l for l in L if l["art_alts"] and l["a_moy"]]
    ecarts = [100 * (l["a_moy"] - l["art_alts"]) / l["art_alts"] for l in art]
    duel = [l for l in L if l["g_obj"] and l["a_moy"] and l["g_statut"] != "optimal"]
    gains = [100 * (l["g_obj"] - l["a_moy"]) / l["g_obj"] for l in duel]
    optimaux = [l["pods"] for l in L if l["g_statut"] == "optimal"]
    grand = L[-1]
    # fidélité : l'écart à l'article rapporté à la dispersion de nos runs (en écarts-types)
    en_sigma = [(l, (l["a_moy"] - l["art_alts"]) / l["a_sigma"]) for l in art if l["a_sigma"]]
    proches = [l for l, z in en_sigma if abs(z) <= 1.5]
    hors = [l for l in art if l["art_alts"] < l["a_min"] or l["art_alts"] > l["a_max"]]
    positifs = sum(1 for e in ecarts if e > 0.05)
    # en complément : notre MEILLEUR run face à la MOYENNE de l'article
    ecarts_meilleur = [(l, 100 * (l["a_min"] - l["art_alts"]) / l["art_alts"]) for l in art]
    meilleurs_mieux = [(l, e) for l, e in ecarts_meilleur if e < -0.05]
    record = min(ecarts_meilleur, key=lambda x: x[1])
    kpis = [
        (f"{sum(ecarts) / len(ecarts):+.1f} %", f"écart moyen de notre ALTS à l'article ({len(art)} instances, "
                                               f"de {min(ecarts):+.1f} à {max(ecarts):+.1f} %)"),
        (f"{min(gains):.0f} à {max(gains):.0f} %", f"ALTS plus court que Gurobi limité à 1 h "
                                                  f"({duel[0]['pods']} à {duel[-1]['pods']} pods)"),
        (f"{max(optimaux)} pods", "plus grande instance où Gurobi prouve l'optimum (ALTS le retrouve à chaque run)"),
        (f"{grand['a_temps']:.0f} s", f"par run d'ALTS sur {grand['pods']} pods ; Gurobi : mémoire insuffisante "
                                     f"dès 50 pods"),
        (f"{len(meilleurs_mieux)} instances", f"où notre meilleur run bat la moyenne de l'article (jusqu'à "
                                             f"{record[1]:+.1f} % sur {record[0]['pods']} pods)"),
    ]

    x = [l["pods"] for l in L]
    fig = go.Figure()
    fig.add_vrect(x0=45, x1=max(x) + 4, fillcolor="rgba(118,118,128,0.07)", line_width=0,
                  annotation_text="Gurobi : mémoire insuffisante", annotation_position="bottom left",
                  annotation_font=dict(size=10.5, color="#6e6e73"))
    a = [l for l in L if l["a_moy"] is not None]
    fig.add_trace(go.Scatter(
        x=[l["pods"] for l in a], y=[l["a_moy"] for l in a], mode="lines+markers",
        name="ALTS (PC) · moyenne, barres = meilleur / pire",
        line=dict(color=COULEUR["alts"], width=2.4), marker=dict(size=7),
        error_y=dict(type="data", symmetric=False, array=[l["a_max"] - l["a_moy"] for l in a],
                     arrayminus=[l["a_moy"] - l["a_min"] for l in a], color="rgba(10,132,255,0.45)", width=4),
        customdata=[l["instance"] for l in a],
        hovertemplate="%{customdata}<br>ALTS moyenne %{y:.2f}<extra></extra>"))
    g = [l for l in L if l["g_obj"] is not None]
    fig.add_trace(go.Scatter(
        x=[l["pods"] for l in g], y=[l["g_obj"] for l in g], mode="lines+markers",
        name="Gurobi (PC) · ● optimal, ○ limite 1 h",
        line=dict(color=COULEUR["gurobi"], width=2.2),
        marker=dict(size=9, symbol=["circle" if l["g_statut"] == "optimal" else "circle-open" for l in g],
                    line=dict(width=2, color=COULEUR["gurobi"])),
        customdata=[[l["instance"], l["g_statut"], l["g_gap"] or 0] for l in g],
        hovertemplate="%{customdata[0]}<br>Gurobi %{y:.2f}<br>%{customdata[1]} · gap %{customdata[2]:.1f} %<extra></extra>"))
    aa = [l for l in L if l["art_alts"]]
    fig.add_trace(go.Scatter(
        x=[l["pods"] for l in aa], y=[l["art_alts"] for l in aa], mode="lines+markers", name="ALTS · article",
        line=dict(color="#30b158", width=1.6, dash="dash"), marker=dict(size=6, symbol="diamond"),
        hovertemplate="article ALTS %{y:.2f}<extra></extra>"))
    ag = [l for l in L if l["art_gurobi"]]
    fig.add_trace(go.Scatter(
        x=[l["pods"] for l in ag], y=[l["art_gurobi"] for l in ag], mode="lines+markers",
        name="Gurobi · article (1 h)", line=dict(color="#a1a1f0", width=1.6, dash="dot"),
        marker=dict(size=6, symbol="diamond"), hovertemplate="article Gurobi %{y:.2f}<extra></extra>"))
    style_figure(fig, "nombre de pods de l'instance", "makespan")
    fig.update_layout(margin=dict(l=55, r=15, t=10, b=120), hovermode="x unified",
                      legend=dict(orientation="h", y=-0.2, x=0, yanchor="top", entrywidth=0.5,
                                  entrywidthmode="fraction", font=dict(size=11.5)))
    fig.update_xaxes(range=[0, max(x) + 4], tickvals=x)

    fig_t = go.Figure()
    fig_t.add_trace(go.Scatter(x=[l["pods"] for l in g], y=[l["g_temps"] for l in g], mode="lines+markers",
                               name="Gurobi (PC)", line=dict(color=COULEUR["gurobi"], width=2.2), marker=dict(size=7),
                               hovertemplate="Gurobi %{y:.1f} s<extra></extra>"))
    fig_t.add_trace(go.Scatter(x=[l["pods"] for l in a], y=[l["a_temps"] for l in a], mode="lines+markers",
                               name="ALTS (PC) · temps d'un run", line=dict(color=COULEUR["alts"], width=2.2),
                               marker=dict(size=7), hovertemplate="ALTS %{y:.2f} s / run<extra></extra>"))
    fig_t.add_hline(y=3600, line=dict(color="#ff3b30", dash="dash", width=1),
                    annotation_text="limite Gurobi : 1 h", annotation_position="bottom right",
                    annotation_font=dict(size=10.5, color="#ff3b30"))
    style_figure(fig_t, "nombre de pods de l'instance", "temps de calcul (s, log)")
    fig_t.update_layout(margin=dict(l=55, r=15, t=40, b=45), hovermode="x unified")
    graduations = [0.2, 0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 3600]
    fig_t.update_yaxes(type="log", tickvals=graduations, ticktext=[f"{v:g} s" for v in graduations])
    fig_t.update_xaxes(range=[0, max(x) + 4], tickvals=x)

    def ecart_cellule(v, inverse=False):
        if v is None:
            return html.Td("—", className="neutre")
        if inverse:
            return html.Td(f"{v:.1f} %", className="ecart " + ("bon" if v > 0.05 else "moyen"))
        cl = "bon" if v <= 0.5 else ("moyen" if v <= 5 else "mauvais")
        return html.Td(f"{v:+.1f} %", className="ecart " + cl)

    statut = {"optimal": "optimal", "limite de temps": "limite 1 h", "non lancé (mémoire)": "mémoire"}
    entete = ["Instance", "Échelle", "Gurobi PC", "Borne inf.", "Gap", "Temps", "Statut", "Gurobi article",
              "ALTS moyenne", "Meilleur / pire", "σ", "Temps / run", "ALTS article", "Écart à l'article",
              "Meilleur run / article", "ALTS plus court"]
    lignes = []
    for l in L:
        ref = l["art_alts"] if l["art_alts"] else l["optimum"]
        lignes.append(html.Tr([
            html.Td(html.B(l["instance"].replace("_", " · "))), html.Td(l["echelle"]),
            html.Td(fmt(l["g_obj"])), html.Td(fmt(l["g_borne"])),
            html.Td(f"{l['g_gap']:.1f} %" if l["g_gap"] is not None else "—"),
            html.Td(f"{l['g_temps']:.0f} s" if l["g_temps"] is not None else "—"),
            html.Td(statut.get(l["g_statut"], l["g_statut"]), className="statut " + ("ok" if l["g_statut"] == "optimal" else "")),
            html.Td(fmt(l["art_gurobi"]) if l["art_gurobi"] else ("—" if l["art_alts"] else "hors article")),
            html.Td(html.B(fmt(l["a_moy"]))), html.Td(f"{fmt(l['a_min'])} / {fmt(l['a_max'])}"),
            html.Td(fmt(l["a_sigma"])), html.Td(f"{l['a_temps']:.1f} s" if l["a_temps"] is not None else "—"),
            html.Td(fmt(l["art_alts"]) if l["art_alts"] else f"opt. {fmt(l['optimum'])}"),
            ecart_cellule(ecart_pct(l["a_moy"], ref)),
            ecart_cellule(ecart_pct(l["a_min"], ref)),
            ecart_cellule(100 * (l["g_obj"] - l["a_moy"]) / l["g_obj"] if l["g_obj"] else None, inverse=True),
        ]))
    tableau = html.Table([html.Thead(html.Tr([html.Th(h) for h in entete])), html.Tbody(lignes)],
                         className="t-campagne")

    return [
        html.Div([html.Div([html.Div(v, className="v"), html.Div(l, className="l")], className="kpi-res")
                  for v, l in kpis], className="kpis-res"),
        html.Div([
            html.Div([
                html.Div([html.H3("Makespan selon la taille de l'instance"),
                          html.Div([html.Button("Exporter", id="res-btn-export", className="btn-export"),
                                    html.Div([html.Button("Tableau · CSV", id="res-exp-csv", className="item-export"),
                                              html.Button("Graphique makespan · PNG", id="res-exp-mk", className="item-export"),
                                              html.Button("Graphique temps · PNG", id="res-exp-tps", className="item-export")],
                                             id="res-menu-export", className="menu-export flottant",
                                             style={"display": "none"})], className="export-flottant")],
                         className="tete-panneau"),
                dcc.Graph(id="res-makespan", figure=fig, config={"displayModeBar": False}, style={"height": "470px"}),
            ], className="panneau"),
            html.Div([html.H3("Temps de calcul"),
                      dcc.Graph(id="res-temps", figure=fig_t, config={"displayModeBar": False},
                                style={"height": "470px"})], className="panneau"),
        ], className="bas res"),
        html.Div([
            html.H3("Campagne complète · PC fixe (Gurobi limité à 1 h, ALTS : 10 runs avec les paramètres de l'article)"),
            html.Div(tableau, className="defile"),
            html.Div("Écart à l'article : notre moyenne ALTS face à la moyenne publiée (tableau IX), la comparaison "
                     "principale. Meilleur run / article : notre meilleur run sur 10 face à cette même moyenne, en "
                     "complément. Pour 6p, 8p et "
                     "15p, absentes de l'article, on compare à l'optimum prouvé par Gurobi. ALTS plus court : de combien "
                     "la moyenne d'ALTS est plus courte que le makespan de Gurobi. Source : tableau_recap.csv.", className="aide"),
        ], className="panneau", style={"marginTop": "18px"}),
        html.Div([
            html.H3("À retenir"),
            html.Ul([
                html.Li("Jusqu'à 15 pods, Gurobi prouve l'optimum et ALTS le retrouve à chaque run, en moins d'une seconde."),
                html.Li(f"Dès 20 pods, Gurobi n'a plus le temps de conclure en 1 h (gap de "
                        f"{min(l['g_gap'] for l in duel):.0f} à {max(l['g_gap'] for l in duel):.0f} %) "
                        f"et ALTS fait mieux de {min(gains):.0f} à {max(gains):.0f} %."),
                html.Li("Au-delà de 40 pods, le MIP ne tient plus en mémoire : seule la métaheuristique répond, "
                        f"en {grand['a_temps']:.0f} s par run pour {grand['pods']} pods."),
                html.Li([f"Notre ALTS reproduit l'article : notre moyenne sur 10 runs est en moyenne à "
                         f"{sum(ecarts) / len(ecarts):+.1f} % de la moyenne publiée (de {min(ecarts):+.1f} à "
                         f"{max(ecarts):+.1f} %). Pour {len(proches)} instances sur {len(en_sigma)}, l'écart est "
                         f"inférieur à 1,5 écart-type de nos runs : il est de l'ordre du hasard d'un run à l'autre. ",
                         (f"Exception : {', '.join(l['instance'] for l in hors)}, où la moyenne de l'article est "
                          f"meilleure que notre meilleur run. " if hors else ""),
                         f"L'écart est positif sur {positifs} instances sur {len(ecarts)} : un léger biais, "
                         "probablement dû à des détails que l'article ne précise pas (générateur aléatoire, "
                         "départage des égalités, solution initiale)."]),
                html.Li(f"La comparaison principale reste moyenne contre moyenne, mais nos meilleurs runs font "
                        f"mieux que la moyenne de l'article sur {len(meilleurs_mieux)} instances "
                        f"({', '.join(str(l['pods']) + 'p' for l, _ in meilleurs_mieux)}), jusqu'à "
                        f"{record[1]:+.1f} % sur {record[0]['pods']} pods ({fmt(record[0]['a_min'])} contre "
                        f"{fmt(record[0]['art_alts'])})."),
                html.Li("Hypothèse de l'article reprise dans notre modèle : le retour du pod en stockage après le "
                        "picking n'est pas modélisé (le robot repart aussitôt). C'est une piste d'amélioration."),
            ], className="retenir"),
        ], className="panneau", style={"marginTop": "18px"}),
    ]


PAGE_RESULTATS.children = page_resultats()


@app.callback(Output("page-controle", "style"), Output("page-resultats", "style"), Input("onglet", "value"))
def changer_onglet(onglet):
    cache = {"display": "none"}
    return (cache, None) if onglet == "resultats" else (None, cache)


app.clientside_callback(
    """function(onglet) {
        setTimeout(function () { window.dispatchEvent(new Event("resize")); }, 80);
        return null;
    }""",
    Output("store-vide-3", "data"), Input("onglet", "value"))

app.clientside_callback(
    """function(n, style) {
        const ouvert = style && style.display !== "none";
        return {display: ouvert ? "none" : "grid"};
    }""",
    Output("res-menu-export", "style"), Input("res-btn-export", "n_clicks"), State("res-menu-export", "style"),
    prevent_initial_call=True)


@app.callback(Output("telechargement", "data", allow_duplicate=True), Input("res-exp-csv", "n_clicks"),
              prevent_initial_call=True)
def exporter_campagne(_):
    return dcc.send_file(moteur.CAMPAGNE)


# =====================================================================
#  Tests (intégration continue)
# =====================================================================

@app.callback(Output("resultat-tests", "children"), Input("btn-tests", "n_clicks"), prevent_initial_call=True)
def lancer_tests(_):
    try:
        res = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
                             cwd=ICI, capture_output=True, text=True, timeout=600,
                             encoding="utf-8", errors="replace", creationflags=moteur.CREATION)
        sortie = res.stderr + res.stdout
    except subprocess.TimeoutExpired:
        return html.Div("Tests trop longs (plus de 10 min).", className="erreur")
    tests = re.findall(r"^(test\w+) \(([\w.]+?)\)\s*\.\.\.\s*(.+)$", sortie, re.M)
    if not tests:
        return html.Pre(sortie[-1500:], className="erreur")
    groupes = {}
    for nom, chemin, statut in tests:
        classe = chemin.split(".")[-2] if chemin.count(".") >= 2 else chemin.split(".")[-1]
        groupes.setdefault(classe, []).append(statut.strip())
    etapes = []
    for k, (classe, statuts) in enumerate(groupes.items()):
        ok = all(s == "ok" or s.startswith("skip") for s in statuts)
        if k:
            etapes.append(html.Span("→", className="fleche"))
        etapes.append(html.Span(f"{'✓' if ok else '✗'} {classe}", className="etape " + ("ok" if ok else "ko")))
    lignes = []
    for nom, chemin, statut in tests:
        s = statut.strip()
        cl = "ok" if s == "ok" else ("skip" if s.startswith("skip") else "ko")
        lignes.append(html.Div([html.Span(nom.replace("test_", "").replace("_", " ")),
                                html.Span("OK" if cl == "ok" else ("ignoré" if cl == "skip" else s), className=cl)],
                               className="test"))
    bilan = re.search(r"Ran (\d+) tests? in ([\d.]+)s", sortie)
    resume = f"{bilan.group(1)} tests en {float(bilan.group(2)):.1f} s · " if bilan else ""
    resume += "TOUS VALIDÉS" if res.returncode == 0 else "ÉCHEC"
    return [html.Div(etapes, className="pipeline"),
            html.Div(resume, style={"fontWeight": 600, "fontSize": "13px",
                                    "color": "#30b158" if res.returncode == 0 else "#ff3b30",
                                    "marginBottom": "6px"}),
            html.Div(lignes)]


# =====================================================================
#  Démarrage
# =====================================================================

if __name__ == "__main__":
    url = f"http://127.0.0.1:{PORT}"
    print("Interface HCOP : " + url + "  (Ctrl+C pour arrêter)")
    if not os.environ.get("HCOP_SANS_NAVIGATEUR"):
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    try:
        app.run(host="127.0.0.1", port=PORT, debug=False)
    finally:
        SESSION.arreter()
