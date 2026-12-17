/* =====================================================================
   PROJET CL02 - Vue de l'entrepôt (canvas)
   - aperçu de l'instance choisie (grille, pods, station, robots)
   - solution courante pendant le calcul (pods choisis, couleurs par robot)
   - replay animé du meilleur planning (robots, pods transportés, picking)
   - clic sur un pod : son détail (robot, horaires, attente) ; il est entouré dans les deux vues
   - export PNG des vues et des graphiques (bouton « Exporter »)
   Les données arrivent de Dash via window.HCOP.update(...)
   ===================================================================== */
(function () {
  "use strict";

  const PALETTE = ["#22d3ee", "#f472b6", "#a3e635", "#fbbf24", "#a78bfa"];
  const MOTEURS = ["gurobi", "alts"];
  const NOMS = { gurobi: "Gurobi · méthode exacte", alts: "ALTS · métaheuristique" };
  const COULEUR_MOTEUR = { gurobi: "#5e5ce6", alts: "#0a84ff" };
  // Thème clair
  const POLICE = '-apple-system, BlinkMacSystemFont, "SF Pro Display", "Segoe UI Variable Display", "Segoe UI", Inter, sans-serif';
  const TEXTE = "#1d1d1f", GRIS = "#6e6e73", GRIS_CLAIR = "#c7c7cc", ACCENT = "#0a84ff", VERT = "#30b158", ORANGE = "#f29d0c";

  const H = (window.HCOP = {
    infos: null, mode: "alts", live: {}, plans: {}, liveId: null, replayId: null,
    phase: "apercu", t: 0, tmax: 1, playing: false, vitesse: 1, base: 1,
    enCours: false, dernierTemps: null, controles: null, selection: null,
  });

  // ------------------------------------------------------------------
  //  Données venant de Dash
  // ------------------------------------------------------------------
  H.update = function (infos, live, replay, mode, enCours) {
    if (infos && (!H.infos || infos.nom !== H.infos.nom)) {
      H.infos = infos; H.live = {}; H.plans = {}; H.phase = "apercu"; H.selection = null; fermerInfo();
      H.t = 0; H.playing = false; H.replayId = null; H.liveId = null;
    }
    H.mode = mode || H.mode;
    H.enCours = !!enCours;
    if (live && live.id && live.instance === (H.infos && H.infos.nom)) {
      if (live.id !== H.liveId) {               // nouvelle exécution lancée
        H.liveId = live.id; H.plans = {}; H.replayId = null; H.playing = false; H.t = 0;
        H.phase = "live";
      }
      H.live = live;
    }
    if (replay && replay.id && replay.id !== H.replayId && replay.plans &&
        Object.keys(replay.plans).length > 0 && replay.instance === (H.infos && H.infos.nom)) {
      H.replayId = replay.id;
      H.plans = replay.plans;
      H.tmax = Math.max(...Object.values(H.plans).map(p => p.makespan)) || 1;
      H.base = H.tmax / 20;                      // le replay complet dure ~20 s à vitesse x1
      H.t = 0; H.vitesse = 1; H.playing = true; H.phase = "replay";
      majControles();
    }
  };

  // ------------------------------------------------------------------
  //  Géométrie
  // ------------------------------------------------------------------
  function geometrie(W, Ht) {
    const inf = H.infos;
    const cols = inf.largeur, rows = inf.longueur + 2.1;
    const haut = 78, marge = 18;
    const cell = Math.min((W - 2 * marge) / cols, (Ht - haut - 2 * marge) / rows);
    const ox = (W - cols * cell) / 2;
    const oy = haut + marge + (Ht - haut - 2 * marge - rows * cell) / 2;
    return {
      cell, ox, oy, cols,
      px: (x) => ox + (x + 0.5) * cell,
      py: (y) => oy + (y + 0.5) * cell,
      sx: inf.station[0], sy: inf.longueur + 0.25,
      repos: (r) => [inf.station[0] + (r - (inf.robots - 1) / 2) * 0.46, inf.longueur + 0.25],
      ys: inf.longueur + 1.15,
      lst: Math.max(cell * 1.5, 112),          // largeur de la station (px)
    };
  }

  // Chemin en L (distance de Manhattan) : station -> pod, ou pod -> station
  function surChemin(depuis, vers, f, versPod) {
    const [x0, y0] = depuis, [x1, y1] = vers;
    const a = Math.abs(x1 - x0), b = Math.abs(y1 - y0), tot = a + b || 1;
    let s = Math.max(0, Math.min(1, f)) * tot;
    if (versPod) {                     // d'abord l'allée horizontale, puis la colonne
      if (s <= a) return [x0 + Math.sign(x1 - x0) * s, y0];
      return [x1, y0 + Math.sign(y1 - y0) * (s - a)];
    }
    if (s <= b) return [x0, y0 + Math.sign(y1 - y0) * s];   // retour : colonne puis allée
    return [x0 + Math.sign(x1 - x0) * (s - b), y1];
  }

  // ------------------------------------------------------------------
  //  État à l'instant t (replay)
  // ------------------------------------------------------------------
  function etatReplay(plan, t, G) {
    const inf = H.infos, R = inf.robots;
    const robots = [], porte = {};
    for (let r = 0; r < R; r++) {
      const trajets = plan.trajets.filter(tr => tr.robot === r);
      let pos = G.repos(r), charge = null, actif = false;
      for (const tr of trajets) {
        const pod = inf.loc_pods[tr.pod];
        if (t < tr.depart) break;
        if (t < tr.prise) {
          pos = surChemin(G.repos(r), pod, (t - tr.depart) / (tr.prise - tr.depart || 1), true);
          actif = true; break;
        }
        if (t < tr.arrivee) {
          pos = surChemin(pod, G.repos(r), (t - tr.prise) / (tr.arrivee - tr.prise || 1), false);
          charge = tr.pod; actif = true; porte[tr.pod] = r; break;
        }
      }
      robots.push({ r, pos, charge, actif });
    }
    const etats = {};      // pod -> "maison" | "porte" | "attente" | "picking" | "fini"
    const robotDuPod = {};
    for (const tr of plan.trajets) robotDuPod[tr.pod] = tr.robot;
    let articles = 0, total = 0, faits = 0, courant = null;
    for (const p of plan.picking) {
      total += p.articles;
      const tr = plan.trajets.find(x => x.pod === p.pod);
      if (t >= p.fin) { etats[p.pod] = "fini"; articles += p.articles; faits++; }
      else if (t >= p.debut) {
        etats[p.pod] = "picking"; courant = p;
        articles += p.articles * (t - p.debut) / (p.fin - p.debut || 1);
      }
      else if (t >= p.arrivee) etats[p.pod] = "attente";
      else if (tr && t >= tr.prise) etats[p.pod] = "porte";
      else etats[p.pod] = "maison";
    }
    // temps où le préparateur attend un pod (là où un planning perd du temps)
    let inactif = 0, prec = 0;
    for (const p of [...plan.picking].sort((a, b) => a.debut - b.debut)) {
      if (t <= p.debut) { inactif += Math.max(0, t - prec); prec = null; break; }
      inactif += p.debut - prec;
      if (t < p.fin) { prec = null; break; }
      prec = p.fin;
    }
    return { robots, etats, robotDuPod, articles, total, faits, courant, inactif };
  }

  // ------------------------------------------------------------------
  //  Dessin
  // ------------------------------------------------------------------
  function rond(ctx, x, y, w, h, r) {
    ctx.beginPath();
    ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + h, r); ctx.arcTo(x + w, y + h, x, y + h, r);
    ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r); ctx.closePath();
  }

  function estActif(moteur) {
    return H.phase !== "replay" && !!(H.live && H.live.actifs && H.live.actifs.indexOf(moteur) >= 0);
  }

  function dessinerSol(ctx, G, W, Ht, now, moteur) {
    const inf = H.infos;
    // dalles de la grille de stockage
    ctx.fillStyle = "rgba(118,118,128,0.05)";
    ctx.fillRect(G.ox, G.oy, inf.largeur * G.cell, inf.longueur * G.cell);
    ctx.strokeStyle = "rgba(15,23,42,0.06)"; ctx.lineWidth = 1;
    for (let x = 0; x <= inf.largeur; x++) {
      ctx.beginPath(); ctx.moveTo(G.ox + x * G.cell, G.oy); ctx.lineTo(G.ox + x * G.cell, G.oy + inf.longueur * G.cell); ctx.stroke();
    }
    for (let y = 0; y <= inf.longueur; y++) {
      ctx.beginPath(); ctx.moveTo(G.ox, G.oy + y * G.cell); ctx.lineTo(G.ox + inf.largeur * G.cell, G.oy + y * G.cell); ctx.stroke();
    }
    // allée de la station
    const ya = G.py(G.sy);
    const grad = ctx.createLinearGradient(G.ox, 0, G.ox + inf.largeur * G.cell, 0);
    grad.addColorStop(0, "rgba(10,132,255,0)"); grad.addColorStop(0.5, "rgba(10,132,255,0.10)"); grad.addColorStop(1, "rgba(10,132,255,0)");
    ctx.fillStyle = grad; ctx.fillRect(G.ox, ya - G.cell * 0.32, inf.largeur * G.cell, G.cell * 0.64);
    // balayage : UNIQUEMENT sur le moteur qui calcule en ce moment
    if (estActif(moteur)) {
      const yb = G.oy + ((now / 1800) % 1) * inf.longueur * G.cell;
      const g2 = ctx.createLinearGradient(0, yb - 40, 0, yb + 2);
      g2.addColorStop(0, "rgba(10,132,255,0)"); g2.addColorStop(1, "rgba(10,132,255,0.14)");
      ctx.fillStyle = g2; ctx.fillRect(G.ox, yb - 40, inf.largeur * G.cell, 42);
    }
  }

  function dessinerStation(ctx, G, prep) {
    const x = G.px(G.sx), y = G.py(G.ys), w = G.lst, h = Math.max(G.cell * 0.62, 34);
    ctx.save();
    ctx.shadowColor = "rgba(15,23,42,0.12)"; ctx.shadowBlur = 14; ctx.shadowOffsetY = 3;
    rond(ctx, x - w / 2, y - h / 2, w, h, 12);
    ctx.fillStyle = "rgba(255,255,255,0.95)"; ctx.fill();
    ctx.restore();
    rond(ctx, x - w / 2, y - h / 2, w, h, 12);
    ctx.strokeStyle = prep ? ACCENT : "rgba(15,23,42,0.10)"; ctx.lineWidth = prep ? 2 : 1; ctx.stroke();
    ctx.fillStyle = TEXTE; ctx.font = `600 ${Math.min(13, Math.max(10, G.cell * 0.17))}px ${POLICE}`;
    ctx.textAlign = "center"; ctx.textBaseline = "middle";
    ctx.fillText("Station", x, y - h * 0.14);
    ctx.fillStyle = prep ? ACCENT : GRIS; ctx.font = `${Math.min(11, Math.max(9, G.cell * 0.13))}px ${POLICE}`;
    ctx.fillText(prep ? "picking…" : "préparateur", x, y + h * 0.24);
  }

  function dessinerPod(ctx, G, x, y, couleur, opts) {
    const s = G.cell * (opts.taille || 0.62);
    const X = G.px(x) - s / 2, Y = G.py(y) - s / 2;
    ctx.save();
    ctx.globalAlpha = opts.alpha == null ? 1 : opts.alpha;
    if (opts.glow) { ctx.shadowColor = "rgba(15,23,42,0.16)"; ctx.shadowBlur = Math.min(10, opts.glow); ctx.shadowOffsetY = 2; }
    rond(ctx, X, Y, s, s, Math.max(3, s * 0.2));
    ctx.fillStyle = opts.fond || "#ffffff"; ctx.fill();
    ctx.shadowColor = "transparent";
    ctx.strokeStyle = couleur; ctx.lineWidth = opts.trait || 1.8;
    if (opts.pointille) ctx.setLineDash([3, 3]);
    ctx.stroke();
    if (opts.remplissage) {
      ctx.globalAlpha = (opts.alpha == null ? 1 : opts.alpha) * 0.30;
      ctx.fillStyle = couleur;
      const hh = s * opts.remplissage;
      rond(ctx, X + 2, Y + s - hh + 1, s - 4, hh - 3, 2); ctx.fill();
    }
    ctx.restore();
    if (opts.texte != null) {
      ctx.fillStyle = opts.couleurTexte || TEXTE;
      ctx.font = `600 ${Math.max(8, s * 0.36)}px ${POLICE}`;
      ctx.textAlign = "center"; ctx.textBaseline = "middle";
      ctx.fillText(opts.texte, G.px(x), G.py(y) + 1);
    }
  }

  function dessinerRobot(ctx, G, pos, r, actif) {
    const x = G.px(pos[0]), y = G.py(pos[1]), rad = Math.max(G.cell * 0.2, 9);
    const c = PALETTE[r % PALETTE.length];
    ctx.save();
    ctx.shadowColor = "rgba(15,23,42,0.22)"; ctx.shadowBlur = actif ? 10 : 5; ctx.shadowOffsetY = 2;
    ctx.beginPath(); ctx.arc(x, y, rad, 0, Math.PI * 2);
    ctx.fillStyle = "#ffffff"; ctx.fill();
    ctx.restore();
    ctx.beginPath(); ctx.arc(x, y, rad, 0, Math.PI * 2);
    ctx.lineWidth = 3; ctx.strokeStyle = c; ctx.stroke();
    ctx.fillStyle = TEXTE; ctx.font = `700 ${Math.max(8, rad * 0.85)}px ${POLICE}`;
    ctx.textAlign = "center"; ctx.textBaseline = "middle";
    ctx.fillText("R" + (r + 1), x, y + 1);
  }

  function chemin(ctx, G, pod, couleur, alpha) {
    ctx.save();
    ctx.globalAlpha = alpha; ctx.strokeStyle = couleur; ctx.lineWidth = 1.4; ctx.setLineDash([3, 4]);
    ctx.beginPath(); ctx.moveTo(G.px(G.sx), G.py(G.sy));
    ctx.lineTo(G.px(pod[0]), G.py(G.sy)); ctx.lineTo(G.px(pod[0]), G.py(pod[1])); ctx.stroke();
    ctx.restore();
  }

  function entete(ctx, W, moteur, droite, couleurDroite, now) {
    // pastille de couleur du moteur (elle pulse quand ce moteur calcule)
    const actif = estActif(moteur);
    ctx.save();
    if (actif) {
      const r = 5 + 3 * (0.5 + 0.5 * Math.sin((now || 0) / 300));
      ctx.globalAlpha = 0.25; ctx.fillStyle = COULEUR_MOTEUR[moteur];
      ctx.beginPath(); ctx.arc(21, 21, r + 3, 0, Math.PI * 2); ctx.fill();
    }
    ctx.globalAlpha = 1; ctx.fillStyle = COULEUR_MOTEUR[moteur];
    ctx.beginPath(); ctx.arc(21, 21, 5, 0, Math.PI * 2); ctx.fill();
    ctx.restore();
    ctx.fillStyle = TEXTE;
    ctx.font = `600 13px ${POLICE}`; ctx.textAlign = "left"; ctx.textBaseline = "top";
    const nom = W < 430 ? NOMS[moteur].split(" ·")[0] : NOMS[moteur];   // nom court si la vue est étroite
    ctx.fillText(nom, 33, 14);
    if (droite) {
      ctx.textAlign = "right"; ctx.fillStyle = couleurDroite || TEXTE;
      ctx.font = `600 13px ${POLICE}`;
      ctx.fillText(droite, W - 16, 14);
    }
    ctx.textAlign = "left";
  }

  function sousTitre(ctx, ligne1, ligne2, couleur2) {
    ctx.fillStyle = GRIS; ctx.font = `12px ${POLICE}`; ctx.textAlign = "left"; ctx.textBaseline = "top";
    if (ligne1) ctx.fillText(ligne1, 16, 34);
    if (ligne2) { ctx.fillStyle = couleur2 || GRIS; ctx.fillText(ligne2, 16, 50); }
  }

  function barre(ctx, x, y, w, f, c) {
    ctx.fillStyle = "rgba(118,118,128,0.15)"; rond(ctx, x, y, w, 4, 2); ctx.fill();
    const l = w * Math.max(0, Math.min(1, f));
    if (l > 2) { ctx.fillStyle = c; rond(ctx, x, y, l, 4, 2); ctx.fill(); }
  }

  function dessinerSelection(ctx, G, now) {
    if (H.selection == null || !H.infos) return;
    const p = H.infos.loc_pods[H.selection]; if (!p) return;
    const s = G.cell * 0.62 + 9 + 2 * Math.sin(now / 250);
    ctx.save();
    ctx.strokeStyle = ACCENT; ctx.lineWidth = 2; ctx.setLineDash([4, 3]);
    rond(ctx, G.px(p[0]) - s / 2, G.py(p[1]) - s / 2, s, s, Math.max(5, s * 0.25)); ctx.stroke();
    ctx.restore();
  }

  function dessinerVue(moteur, canvas, now) {
    const dpr = window.devicePixelRatio || 1;
    const W = canvas.clientWidth, Ht = canvas.clientHeight;
    if (!W || !Ht) return;
    if (canvas.width !== Math.round(W * dpr) || canvas.height !== Math.round(Ht * dpr)) {
      canvas.width = Math.round(W * dpr); canvas.height = Math.round(Ht * dpr);
    }
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, W, Ht);
    if (!H.infos) return;
    const inf = H.infos, G = geometrie(W, Ht);
    dessinerSol(ctx, G, W, Ht, now, moteur);
    const stockMax = Math.max(...inf.stock) || 1;

    const plan = H.phase === "replay" ? H.plans[moteur] : null;
    const live = H.phase !== "apercu" ? (H.live[moteur] || null) : null;

    if (plan) {
      // ------------------------- REPLAY -------------------------
      const t = Math.min(H.t, plan.makespan);
      const E = etatReplay(plan, t, G);
      for (let i = 0; i < inf.pods; i++) {
        const p = inf.loc_pods[i], e = E.etats[i];
        if (e === undefined) {
          dessinerPod(ctx, G, p[0], p[1], GRIS_CLAIR, { alpha: 0.7, remplissage: inf.stock[i] / stockMax });
          continue;
        }
        const c = PALETTE[E.robotDuPod[i] % PALETTE.length];
        if (e === "maison") dessinerPod(ctx, G, p[0], p[1], c, { glow: 6, remplissage: inf.stock[i] / stockMax });
        else if (e === "fini") dessinerPod(ctx, G, p[0], p[1], c, { alpha: 0.4, texte: "✓", couleurTexte: c });
        else dessinerPod(ctx, G, p[0], p[1], c, { alpha: 0.4, pointille: true });
      }
      // file d'attente à la station
      const attente = plan.picking.filter(p => E.etats[p.pod] === "attente");
      // positions en pixels autour de la station, reconverties en coordonnées de grille
      const versGrille = (X) => (X - G.ox) / G.cell - 0.5;
      const xs = G.px(G.sx), pas = Math.max(G.cell * 0.6, 26);
      const place = Math.max(1, Math.floor((W - 12 - (xs + G.lst / 2 + 10 + pas / 2)) / pas) + 1);
      const tailleFile = Math.min(0.48, 22 / G.cell * 1.1);
      attente.slice(0, place).forEach((p, k) => {
        const c = PALETTE[E.robotDuPod[p.pod] % PALETTE.length];
        dessinerPod(ctx, G, versGrille(xs + G.lst / 2 + 10 + pas / 2 + k * pas), G.ys, c,
          { taille: Math.max(tailleFile, 0.48), glow: 8, texte: String(p.pod) });
      });
      if (attente.length > place) {
        ctx.fillStyle = GRIS; ctx.font = `11px ${POLICE}`; ctx.textAlign = "right";
        ctx.fillText(`+${attente.length - place} en attente`, W - 12, G.py(G.ys) + Math.max(G.cell * 0.45, 24));
      }
      dessinerStation(ctx, G, !!E.courant);
      if (E.courant) {
        const c = PALETTE[E.robotDuPod[E.courant.pod] % PALETTE.length];
        dessinerPod(ctx, G, versGrille(xs - G.lst / 2 - 10 - pas / 2), G.ys, c,
          { taille: Math.max(0.56, 26 / G.cell), glow: 22, texte: String(E.courant.pod), trait: 2.4 });
      }
      for (const rb of E.robots) {
        if (rb.charge !== null) {
          const c = PALETTE[rb.r % PALETTE.length];
          dessinerPod(ctx, G, rb.pos[0], rb.pos[1] - 0.08, c, { taille: 0.58, glow: 16, trait: 2.2 });
        }
        dessinerRobot(ctx, G, rb.pos, rb.r, rb.actif);
      }
      dessinerSelection(ctx, G, now);
      const fini = H.t >= plan.makespan;
      entete(ctx, W, moteur, `T ${t.toFixed(1)} / ${plan.makespan.toFixed(1)}`, fini ? VERT : TEXTE, now);
      sousTitre(ctx, `articles ${Math.floor(E.articles)}/${E.total} · pods ${E.faits}/${plan.picking.length}`,
        `préparateur inactif ${E.inactif.toFixed(1)}`, E.inactif > 0.05 ? ORANGE : GRIS);
      barre(ctx, 16, 68, W - 32, E.articles / (E.total || 1), fini ? VERT : COULEUR_MOTEUR[moteur]);
      if (fini) {
        const bw = Math.min(W - 40, 300), bh = 58;
        ctx.save();
        ctx.shadowColor = "rgba(15,23,42,0.18)"; ctx.shadowBlur = 24; ctx.shadowOffsetY = 6;
        rond(ctx, (W - bw) / 2, Ht / 2 - bh / 2, bw, bh, 16);
        ctx.fillStyle = "rgba(255,255,255,0.92)"; ctx.fill();
        ctx.restore();
        ctx.fillStyle = VERT; ctx.font = `600 12px ${POLICE}`; ctx.textAlign = "center"; ctx.textBaseline = "middle";
        ctx.fillText("✓ Terminé", W / 2, Ht / 2 - 11);
        ctx.fillStyle = TEXTE; ctx.font = `600 17px ${POLICE}`;
        ctx.fillText(`makespan ${plan.makespan.toFixed(2)}`, W / 2, Ht / 2 + 10);
      }
      return;
    }

    // ------------------- APERÇU OU SOLUTION COURANTE -------------------
    const robotDuPod = {}, rangDuPod = {};
    if (live) {
      live.robots.forEach((seq, r) => seq.forEach((i, k) => { robotDuPod[i] = r; rangDuPod[i] = k + 1; }));
      for (const i in robotDuPod) chemin(ctx, G, inf.loc_pods[i], PALETTE[robotDuPod[i] % PALETTE.length], 0.55);
    }
    const pulse = 0.5 + 0.5 * Math.sin(now / 380);
    for (let i = 0; i < inf.pods; i++) {
      const p = inf.loc_pods[i];
      if (live && robotDuPod[i] !== undefined) {
        const c = PALETTE[robotDuPod[i] % PALETTE.length];
        dessinerPod(ctx, G, p[0], p[1], c, { glow: estActif(moteur) ? 4 + 6 * pulse : 6, texte: String(rangDuPod[i]), remplissage: inf.stock[i] / stockMax });
      } else if (live) {
        dessinerPod(ctx, G, p[0], p[1], GRIS_CLAIR, { alpha: 0.6 });
      } else {
        dessinerPod(ctx, G, p[0], p[1], "#aeb4c0", { glow: 4, remplissage: inf.stock[i] / stockMax });
      }
    }
    dessinerStation(ctx, G, false);
    for (let r = 0; r < inf.robots; r++)
      dessinerRobot(ctx, G, G.repos(r), r, false);
    dessinerSelection(ctx, G, now);

    const actif = estActif(moteur);
    const fini = H.live && H.live.finis && H.live.finis.indexOf(moteur) >= 0;
    if (live) {
      const n = Object.keys(robotDuPod).length;
      entete(ctx, W, moteur, actif ? "● en calcul" : (fini ? "✓ terminé" : ""), actif ? ACCENT : VERT, now);
      sousTitre(ctx, `${actif ? "meilleure solution actuelle" : "meilleure solution"} · makespan ${live.obj.toFixed(2)}`,
        `${n} pods choisis sur ${inf.pods} · trouvée à t = ${live.t.toFixed(1)} s`);
    } else if (H.phase !== "apercu" && H.live.attente && H.live.attente.indexOf(moteur) >= 0) {
      entete(ctx, W, moteur, "en attente", GRIS, now);
      sousTitre(ctx, "démarre quand ALTS a terminé", "(pas de calcul en parallèle)");
    } else if (actif) {
      entete(ctx, W, moteur, "● en calcul", ACCENT, now);
      sousTitre(ctx, moteur === "gurobi" ? "construction du modèle," : "démarrage,", "recherche d'une première solution…");
    } else {
      entete(ctx, W, moteur, H.phase === "apercu" ? "prêt" : "", GRIS, now);
      sousTitre(ctx, `${inf.pods} pods · ${inf.robots} robots`, `${inf.articles} articles à prélever`);
    }
  }

  // ------------------------------------------------------------------
  //  Barre de contrôle du replay
  // ------------------------------------------------------------------
  function creerControles(hote) {
    hote.innerHTML = `
      <button class="rp-btn" data-a="debut" title="Revenir au début">⏮</button>
      <button class="rp-btn rp-play" data-a="play" title="Lecture / pause (barre d'espace)">▶</button>
      <button class="rp-btn" data-a="fin" title="Aller à la fin">⏭</button>
      <div class="rp-vitesses">
        <button class="rp-v" data-v="0.5">×0.5</button><button class="rp-v" data-v="1">×1</button>
        <button class="rp-v" data-v="2">×2</button><button class="rp-v" data-v="5">×5</button>
        <button class="rp-v" data-v="10">×10</button>
      </div>
      <input class="rp-range" type="range" min="0" max="1000" value="0">
      <span class="rp-temps">replay disponible à la fin du calcul</span>`;
    hote.addEventListener("click", (ev) => {
      const b = ev.target.closest("button"); if (!b || H.phase !== "replay") return;
      if (b.dataset.a === "debut") { H.t = 0; }
      if (b.dataset.a === "fin") { H.t = H.tmax; H.playing = false; }
      if (b.dataset.a === "play") { if (H.t >= H.tmax) H.t = 0; H.playing = !H.playing; }
      if (b.dataset.v) H.vitesse = parseFloat(b.dataset.v);
      majControles();
    });
    hote.querySelector(".rp-range").addEventListener("input", (ev) => {
      if (H.phase !== "replay") return;
      H.t = (ev.target.value / 1000) * H.tmax; H.playing = false; majControles();
    });
    H.controles = hote;
  }

  function majControles() {
    const c = H.controles; if (!c) return;
    const actif = H.phase === "replay";
    c.classList.toggle("rp-inactif", !actif);
    c.querySelector(".rp-play").textContent = H.playing ? "❚❚" : "▶";
    c.querySelectorAll(".rp-v").forEach(b => b.classList.toggle("rp-on", parseFloat(b.dataset.v) === H.vitesse));
    if (actif) {
      c.querySelector(".rp-range").value = Math.round((H.t / H.tmax) * 1000);
      c.querySelector(".rp-temps").textContent = `T = ${H.t.toFixed(1)} / ${H.tmax.toFixed(1)}`;
    }
  }

  // ------------------------------------------------------------------
  //  Clic sur un pod : son détail
  // ------------------------------------------------------------------
  function podSous(canvas, ev) {
    if (!H.infos) return null;
    const rect = canvas.getBoundingClientRect();
    const mx = ev.clientX - rect.left, my = ev.clientY - rect.top;
    const G = geometrie(canvas.clientWidth, canvas.clientHeight);
    let best = null, dmin = Math.max(G.cell * 0.45, 8);
    H.infos.loc_pods.forEach((p, i) => {
      const d = Math.max(Math.abs(G.px(p[0]) - mx), Math.abs(G.py(p[1]) - my));
      if (d < dmin) { dmin = d; best = i; }
    });
    return best === null ? null : { pod: best, x: mx, y: my };
  }

  function fermerInfo() {
    document.querySelectorAll(".info-pod").forEach(e => e.remove());
  }

  function texteInfo(moteur, i) {
    const inf = H.infos, f = (v) => v.toFixed(1);
    const L = [`<b>Pod ${i}</b> · position (${inf.loc_pods[i][0]}, ${inf.loc_pods[i][1]}) · stock ${inf.stock[i]} articles`];
    const plan = H.phase === "replay" ? H.plans[moteur] : null;
    const live = H.phase !== "apercu" ? (H.live[moteur] || null) : null;
    if (plan) {
      const tr = plan.trajets.find(x => x.pod === i), p = plan.picking.find(x => x.pod === i);
      if (!tr) { L.push("non choisi dans ce planning"); return L; }
      const tournee = plan.trajets.filter(x => x.robot === tr.robot).length;
      L.push(`<span style="color:${PALETTE[tr.robot % PALETTE.length]}">●</span> Robot ${tr.robot + 1} · pod n°${tr.rang + 1} de sa tournée (${tournee})`);
      L.push(`part ${f(tr.depart)} → pris ${f(tr.prise)} → à la station ${f(tr.arrivee)}`);
      if (p) {
        const att = p.debut - p.arrivee;
        L.push(`attente à la station ${f(att)}${att > 0.05 ? "" : " (traité dès son arrivée)"}`);
        L.push(`picking ${f(p.debut)} → ${f(p.fin)} · ${p.articles} article(s)`);
      }
      return L;
    }
    if (live) {
      let r = null, k = null;
      live.robots.forEach((seq, rr) => { const j = seq.indexOf(i); if (j >= 0) { r = rr; k = j; } });
      L.push(r === null ? "non choisi dans la solution actuelle"
        : `<span style="color:${PALETTE[r % PALETTE.length]}">●</span> Robot ${r + 1} · rang ${k + 1} dans la solution actuelle`);
      return L;
    }
    L.push(`trajet à vide ${inf.Tp[i]} · retour chargé ${inf.Td[i]}`);
    return L;
  }

  function surClic(moteur, zone, canvas, ev) {
    fermerInfo();
    const s = podSous(canvas, ev);
    if (!s) { H.selection = null; return; }
    H.selection = s.pod;
    const div = document.createElement("div");
    div.className = "info-pod";
    div.innerHTML = texteInfo(moteur, s.pod).map(l => `<div>${l}</div>`).join("");
    zone.appendChild(div);
    const w = div.offsetWidth, h = div.offsetHeight;
    div.style.left = Math.min(Math.max(8, s.x + 14), zone.clientWidth - w - 8) + "px";
    div.style.top = Math.min(Math.max(8, s.y + 14), zone.clientHeight - h - 8) + "px";
  }

  // ------------------------------------------------------------------
  //  Export PNG (bouton « Exporter »)
  // ------------------------------------------------------------------
  function telecharger(url, nom) {
    const a = document.createElement("a");
    a.href = url; a.download = nom; document.body.appendChild(a); a.click(); a.remove();
  }

  window.HCOP_EXPORT = function (quoi) {
    const inst = (H.infos && H.infos.nom) || "hcop";
    const graphes = { "exp-conv": ["graphe-convergence", "convergence"], "exp-gantt": ["graphe-gantt", "gantt"],
      "exp-alns": ["graphe-alns", "roulette_alns"], "exp-runs": ["graphe-runs", "dispersion_runs"],
      "res-exp-mk": ["res-makespan", "campagne_makespan"], "res-exp-tps": ["res-temps", "campagne_temps"] };
    if (graphes[quoi]) {
      const el = document.querySelector("#" + graphes[quoi][0] + " .js-plotly-plot");
      if (!el || !window.Plotly) return;
      const prefixe = quoi.startsWith("res-") ? "HCOP" : "HCOP_" + inst;
      window.Plotly.downloadImage(el, { format: "png", scale: 2, width: el.clientWidth, height: el.clientHeight,
        filename: `${prefixe}_${graphes[quoi][1]}` });
      return;
    }
    if (quoi === "exp-wh") {
      const cvs = MOTEURS.map(m => document.getElementById("wh-" + m))
        .filter(z => z && z.offsetParent !== null).map(z => z.querySelector("canvas")).filter(Boolean);
      // ordre d'affichage : ALTS à gauche, Gurobi à droite
      cvs.sort((a, b) => a.getBoundingClientRect().left - b.getBoundingClientRect().left);
      if (!cvs.length) return;
      const ecart = 24, W = cvs.reduce((s, c) => s + c.width, 0) + ecart * (cvs.length - 1);
      const Hh = Math.max(...cvs.map(c => c.height));
      const out = document.createElement("canvas"); out.width = W; out.height = Hh;
      const ctx = out.getContext("2d"); ctx.fillStyle = "#ffffff"; ctx.fillRect(0, 0, W, Hh);
      let x = 0; for (const c of cvs) { ctx.drawImage(c, x, 0); x += c.width + ecart; }
      telecharger(out.toDataURL("image/png"), `HCOP_${inst}_entrepot.png`);
    }
  };

  document.addEventListener("keydown", (ev) => {
    if (ev.code !== "Space" || H.phase !== "replay") return;
    const tag = (document.activeElement && document.activeElement.tagName) || "";
    if (["INPUT", "TEXTAREA", "SELECT", "BUTTON"].indexOf(tag) >= 0) return;
    ev.preventDefault();
    if (H.t >= H.tmax) H.t = 0;
    H.playing = !H.playing; majControles();
  });

  // ------------------------------------------------------------------
  //  Boucle d'animation
  // ------------------------------------------------------------------
  function boucle(now) {
    const dt = H.dernierTemps == null ? 0 : (now - H.dernierTemps) / 1000;
    H.dernierTemps = now;
    if (H.phase === "replay" && H.playing) {
      H.t = Math.min(H.tmax, H.t + dt * H.base * H.vitesse);
      if (H.t >= H.tmax) H.playing = false;
      majControles();
    }
    const hote = document.getElementById("replay-bar");
    if (hote && hote !== H.controles) creerControles(hote), majControles();
    for (const m of MOTEURS) {
      const zone = document.getElementById("wh-" + m);
      if (!zone || zone.offsetParent === null) continue;
      let cv = zone.querySelector("canvas");
      if (!cv) {
        cv = document.createElement("canvas"); zone.appendChild(cv);
        cv.addEventListener("click", (ev) => surClic(m, zone, cv, ev));
        cv.addEventListener("mousemove", (ev) => { cv.style.cursor = podSous(cv, ev) ? "pointer" : "default"; });
      }
      zone.classList.toggle("actif", estActif(m));
      dessinerVue(m, cv, now);
    }
    requestAnimationFrame(boucle);
  }
  requestAnimationFrame(boucle);
})();
