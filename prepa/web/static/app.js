"use strict";
/* Interface MPSI. Aucune dependance, aucune etape de compilation.
 *
 * Le jeton arrive dans l'URL a la premiere ouverture, puis vit dans
 * sessionStorage : on le retire aussitot de la barre d'adresse pour qu'il ne
 * traine ni dans l'historique ni dans une capture d'ecran.
 */

const JETON = (() => {
  const params = new URLSearchParams(location.search);
  const depuisUrl = params.get("jeton");
  if (depuisUrl) {
    try { sessionStorage.setItem("jeton", depuisUrl); } catch (e) { /* mode prive */ }
    history.replaceState(null, "", location.pathname);
    return depuisUrl;
  }
  try { return sessionStorage.getItem("jeton") || ""; } catch (e) { return ""; }
})();

const $ = (sel) => document.querySelector(sel);
const creer = (balise, attributs = {}, texte = null) => {
  const noeud = document.createElement(balise);
  for (const [cle, valeur] of Object.entries(attributs)) {
    if (valeur !== null && valeur !== undefined) noeud.setAttribute(cle, valeur);
  }
  if (texte !== null) noeud.textContent = texte;
  return noeud;
};

function alerter(message) {
  const zone = $("#alerte");
  if (!message) { zone.hidden = true; zone.textContent = ""; return; }
  zone.textContent = message;
  zone.hidden = false;
  zone.scrollIntoView({ block: "nearest" });
}

async function appeler(chemin, options = {}) {
  const config = {
    method: options.corps ? "POST" : "GET",
    headers: { "X-Jeton": JETON },
  };
  if (options.corps) {
    config.headers["Content-Type"] = "application/json";
    config.body = JSON.stringify(options.corps);
  }
  const url = options.params
    ? `${chemin}?${new URLSearchParams(options.params)}`
    : chemin;
  let reponse;
  try {
    reponse = await fetch(url, config);
  } catch (e) {
    throw new Error("le serveur ne répond pas — il s'est peut-être arrêté");
  }
  const donnees = await reponse.json().catch(() => ({ erreur: "réponse illisible" }));
  if (!reponse.ok) throw new Error(donnees.erreur || `erreur ${reponse.status}`);
  return donnees;
}

/* --- Tableaux ---------------------------------------------------------- */

function tableau(entetes, lignes, options = {}) {
  const nombres = options.nombres || new Set();
  const textes = options.textes || new Set();
  const table = creer("table");
  const thead = creer("thead");
  const tr = creer("tr");
  entetes.forEach((titre, i) => {
    const th = creer("th", nombres.has(i) ? { class: "nombre" } : {}, titre);
    tr.appendChild(th);
  });
  thead.appendChild(tr);
  table.appendChild(thead);

  const tbody = creer("tbody");
  for (const ligne of lignes) {
    const rangee = creer("tr", ligne.total ? { class: "total" } : {});
    (ligne.cellules || ligne).forEach((valeur, i) => {
      const classes = [];
      if (nombres.has(i)) classes.push("nombre");
      if (textes.has(i)) classes.push("texte");
      rangee.appendChild(creer("td", classes.length ? { class: classes.join(" ") } : {},
                               valeur === null || valeur === undefined ? "" : String(valeur)));
    });
    tbody.appendChild(rangee);
  }
  table.appendChild(tbody);
  return table;
}

function remplir(selecteur, noeud, messageVide) {
  const zone = $(selecteur);
  zone.textContent = "";
  if (!noeud) { zone.appendChild(creer("p", { class: "vide" }, messageVide)); return; }
  zone.appendChild(noeud);
}

function aujourdhui() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

/* --- Onglets ----------------------------------------------------------- */

const CHARGEURS = {};

function montrer(nom) {
  document.querySelectorAll(".vue").forEach((v) => { v.hidden = v.id !== `vue-${nom}`; });
  document.querySelectorAll("#onglets button").forEach((b) => {
    b.setAttribute("aria-selected", String(b.dataset.vue === nom));
  });
  alerter("");
  if (CHARGEURS[nom]) CHARGEURS[nom]().catch((e) => alerter(e.message));
}

document.querySelectorAll("#onglets button").forEach((bouton) => {
  bouton.addEventListener("click", () => montrer(bouton.dataset.vue));
});

/* --- Chapitres, partages par plusieurs vues ---------------------------- */

let CHAPITRES = { matieres: [], chapitres: [] };

async function chargerChapitres() {
  CHAPITRES = await appeler("/api/chapitres");

  const selectErreur = $("#erreur-chap");
  selectErreur.textContent = "";
  selectErreur.appendChild(creer("option", { value: "-" }, "— aucun —"));
  for (const c of CHAPITRES.chapitres) {
    selectErreur.appendChild(
      creer("option", { value: c.etiquette }, `${c.etiquette}  ${c.titre}`));
  }

  const selectColle = $("#colle-cible");
  selectColle.textContent = "";
  const groupeChap = creer("optgroup", { label: "Chapitres" });
  for (const c of CHAPITRES.chapitres) {
    groupeChap.appendChild(creer("option", { value: c.etiquette }, `${c.etiquette}  ${c.titre}`));
  }
  const groupeMat = creer("optgroup", { label: "Matières (sans chapitre)" });
  for (const m of CHAPITRES.matieres) {
    groupeMat.appendChild(creer("option", { value: m }, m));
  }
  if (CHAPITRES.chapitres.length) selectColle.appendChild(groupeChap);
  selectColle.appendChild(groupeMat);
}

/* --- Noter une erreur -------------------------------------------------- */

async function chargerOptionsErreur() {
  const options = await appeler("/api/carnet/options");
  const type = $("#erreur-type");
  type.textContent = "";
  for (const t of options.types) type.appendChild(creer("option", { value: t }, t));
  const contexte = $("#erreur-contexte");
  contexte.textContent = "";
  for (const c of options.contextes) {
    const noeud = creer("option", { value: c }, c);
    if (c === "DS") noeud.selected = true;
    contexte.appendChild(noeud);
  }
}

async function chargerErreurs() {
  const { erreurs } = await appeler("/api/carnet", { params: { nombre: 25 } });
  if (!erreurs.length) { remplir("#erreur-liste", null, "aucune erreur notée"); return; }
  const lignes = erreurs.map((e) => {
    const supprimer = creer("button", { type: "button", "data-id": e.id }, "×");
    supprimer.title = "supprimer";
    supprimer.addEventListener("click", async () => {
      if (!confirm(`Supprimer « ${e.description} » ?`)) return;
      try {
        await appeler("/api/carnet/supprimer", { corps: { id: e.id } });
        await chargerErreurs();
      } catch (err) { alerter(err.message); }
    });
    return { cellules: [e.date, e.chapitre, e.type, e.contexte, e.points, e.description, supprimer] };
  });
  const table = tableau(["date", "chap", "type", "contexte", "pts", "ce qui a raté", ""],
                        lignes, { nombres: new Set([4]), textes: new Set([5]) });
  // Le bouton est un noeud, pas du texte : on le replace apres coup.
  table.querySelectorAll("tbody tr").forEach((tr, i) => {
    const cellule = tr.lastElementChild;
    cellule.textContent = "";
    cellule.appendChild(lignes[i].cellules[6]);
  });
  remplir("#erreur-liste", table);
}

$("#form-erreur").addEventListener("submit", async (evenement) => {
  evenement.preventDefault();
  alerter("");
  const donnees = Object.fromEntries(new FormData(evenement.target).entries());
  try {
    const erreur = await appeler("/api/carnet", { corps: donnees });
    $("#erreur-echo").textContent = `enregistrée — #${erreur.id} ${erreur.reference}`;
    $("#erreur-description").value = "";
    $("#erreur-description").focus();
    await chargerErreurs();
  } catch (e) { alerter(e.message); }
});

CHARGEURS.erreur = async () => {
  if (!$("#erreur-type").options.length) {
    $("#erreur-date").value = aujourdhui();
    await chargerChapitres();
    await chargerOptionsErreur();
  }
  await chargerErreurs();
};

/* --- Statistiques ------------------------------------------------------ */

async function chargerStats() {
  const donnees = Object.fromEntries(new FormData($("#form-stats")).entries());
  const stats = await appeler("/api/carnet/stats", { params: donnees });
  if (!stats.lignes.length) { remplir("#stats-tableau", null, "aucune erreur sur la période"); return; }

  if (stats.axe) {
    const lignes = stats.lignes.map((l) => ({ cellules: [l.cle, l.nb, l.points] }));
    lignes.push({ total: true, cellules: ["TOTAL", stats.total_nb, stats.total_points] });
    remplir("#stats-tableau", tableau([stats.axe, "nb", "pts"], lignes,
                                      { nombres: new Set([1, 2]), textes: new Set([0]) }));
    return;
  }

  const types = stats.types;
  const entetes = ["chap", "titre", ...types.map((t) => t.slice(0, 5)), "nb", "pts"];
  const lignes = stats.lignes.map((l) => ({
    cellules: [
      l.matiere ? `${l.matiere[0]}${l.numero}` : "-",
      l.titre || "(chapitre supprimé)",
      ...types.map((t) => l[t]), l.total, l.points,
    ],
  }));
  const t = stats.totaux;
  lignes.push({ total: true, cellules: ["TOTAL", "", ...types.map((x) => t[x]), t.total, t.points] });
  const nombres = new Set(entetes.map((_, i) => i).filter((i) => i >= 2));
  remplir("#stats-tableau", tableau(entetes, lignes, { nombres, textes: new Set([1]) }));
}

$("#form-stats").addEventListener("submit", (e) => {
  e.preventDefault();
  chargerStats().catch((err) => alerter(err.message));
});

CHARGEURS.stats = chargerStats;

/* --- Colles ------------------------------------------------------------ */

async function chargerThemes() {
  const { colleurs } = await appeler("/api/colles/themes");
  const zone = $("#colles-themes");
  zone.textContent = "";
  if (!colleurs.length) { zone.appendChild(creer("p", { class: "vide" }, "aucune colle")); return; }
  for (const groupe of colleurs) {
    const bloc = creer("div", { class: "colleur" });
    const pluriel = groupe.total > 1 ? "s" : "";
    bloc.appendChild(creer("h3", {}, `${groupe.colleur} — ${groupe.total} passage${pluriel}`));
    const lignes = groupe.sujets.map((s) => ({
      cellules: [s.passages, s.dernier, s.moyenne === null ? "" : s.moyenne.toFixed(1), s.libelle],
    }));
    bloc.appendChild(creer("div", { class: "tableau" })).appendChild(
      tableau(["passages", "dernier", "moy", "sujet"], lignes,
              { nombres: new Set([0, 2]), textes: new Set([3]) }));
    zone.appendChild(bloc);
  }
}

$("#form-colle").addEventListener("submit", async (evenement) => {
  evenement.preventDefault();
  alerter("");
  const donnees = Object.fromEntries(new FormData(evenement.target).entries());
  if (donnees.note === "") delete donnees.note;
  try {
    const colle = await appeler("/api/colles", { corps: donnees });
    $("#colle-echo").textContent = `enregistrée — #${colle.id} ${colle.colleur}`;
    evenement.target.querySelector("[name=sujet]").value = "";
    evenement.target.querySelector("[name=blocage]").value = "";
    evenement.target.querySelector("[name=note]").value = "";
    await chargerThemes();
  } catch (e) { alerter(e.message); }
});

CHARGEURS.colles = async () => {
  if (!$("#colle-cible").options.length) {
    $("#colle-date").value = aujourdhui();
    await chargerChapitres();
  }
  await chargerThemes();
};

/* --- Calcul ------------------------------------------------------------ */

let ITEM = null;
let DEPART = 0;
const BILAN = { juste: 0, faux: 0, passe: 0 };

async function chargerFamilles() {
  const { familles } = await appeler("/api/calcul/familles");
  const select = $("#calcul-famille");
  if (select.options.length <= 1) {
    for (const f of familles) select.appendChild(creer("option", { value: f.nom }, f.nom));
  }
  const lignes = familles.map((f) => ({
    cellules: [
      f.nom, f.templates, f.posees,
      f.taux_erreur === null || f.taux_erreur === undefined ? "" : `${Math.round(f.taux_erreur * 100)} %`,
      f.mediane_ms === null || f.mediane_ms === undefined ? "" : (f.mediane_ms / 1000).toFixed(1),
      f.poids.toFixed(2),
    ],
  }));
  remplir("#calcul-familles",
          tableau(["famille", "types", "posées", "erreurs", "médian s", "poids"], lignes,
                  { nombres: new Set([1, 2, 3, 4, 5]) }));
}

async function questionSuivante() {
  const famille = $("#calcul-famille").value;
  ITEM = await appeler("/api/calcul/item", { params: famille ? { famille } : {} });
  $("#calcul-libelle").textContent = ITEM.libelle;
  $("#calcul-enonce").textContent = ITEM.enonce;
  $("#calcul-reponse").value = "";
  $("#calcul-reponse").focus();
  // Le chronometre part quand la question s'affiche : le temps de reseau
  // n'est pas du temps de reflexion, et il est deja passe.
  DEPART = performance.now();
}

async function repondre(texte) {
  if (!ITEM) return;
  const duree = Math.max(0, Math.round(performance.now() - DEPART));
  const resultat = await appeler("/api/calcul/reponse", {
    corps: { template: ITEM.template, seed: ITEM.seed, reponse: texte, duree_ms: duree },
  });
  BILAN[resultat.resultat] += 1;
  const verdict = $("#calcul-verdict");
  verdict.className = resultat.resultat;
  if (resultat.resultat === "juste") {
    verdict.textContent = `juste — ${(duree / 1000).toFixed(1)} s`;
  } else if (resultat.resultat === "faux") {
    verdict.textContent = `faux — attendu : ${resultat.attendu}`;
  } else {
    verdict.textContent = `passé — ${resultat.attendu}`;
  }
  $("#calcul-bilan").textContent =
    `${BILAN.juste} justes, ${BILAN.faux} faux, ${BILAN.passe} passées`;
  await questionSuivante();
}

$("#form-calcul").addEventListener("submit", async (e) => {
  e.preventDefault();
  alerter("");
  $("#calcul-zone").hidden = false;
  $("#calcul-verdict").textContent = "";
  try { await questionSuivante(); } catch (err) { alerter(err.message); }
});

$("#form-reponse").addEventListener("submit", async (e) => {
  e.preventDefault();
  try { await repondre($("#calcul-reponse").value); } catch (err) { alerter(err.message); }
});

$("#calcul-passer").addEventListener("click", async () => {
  try { await repondre(""); } catch (err) { alerter(err.message); }
});

$("#calcul-arreter").addEventListener("click", async () => {
  ITEM = null;
  $("#calcul-zone").hidden = true;
  try { await chargerFamilles(); } catch (err) { alerter(err.message); }
});

CHARGEURS.calcul = chargerFamilles;

/* --- Demarrage --------------------------------------------------------- */

if (!JETON) {
  alerter("Jeton absent. Rouvre l'application depuis l'icône du lanceur.");
} else {
  montrer("erreur");
}

/* ======================================================================
 * Phase C : cartes, anglais, citations, documents, coût.
 * ====================================================================== */

/* --- Tâches longues ----------------------------------------------------
 * Un appel au modèle dure une quinzaine de secondes. On ne bloque jamais :
 * le serveur rend un identifiant tout de suite, on interroge l'état, et la
 * page reste utilisable — les autres onglets répondent pendant ce temps.
 */

async function suivre(identifiant, zone, libelle) {
  const debut = performance.now();
  const afficher = () => {
    const secondes = Math.round((performance.now() - debut) / 1000);
    zone.textContent = "";
    zone.appendChild(creer("span", { class: "encours" },
                           `${libelle}… ${secondes} s`));
  };
  afficher();
  const battement = setInterval(afficher, 1000);
  try {
    for (;;) {
      await new Promise((r) => setTimeout(r, 700));
      const etat = await appeler("/api/tache", { params: { id: identifiant } });
      if (etat.etat === "fini") return etat.resultat;
      if (etat.etat === "erreur") throw new Error(etat.erreur);
    }
  } finally {
    clearInterval(battement);
    zone.textContent = "";
  }
}

/* --- Cartes ------------------------------------------------------------ */

let DEVIS = null;

async function chargerChapCartes() {
  const select = $("#cartes-chap");
  if (select.options.length) return;
  if (!CHAPITRES.chapitres.length) await chargerChapitres();
  select.appendChild(creer("option", { value: "" }, "— aucun —"));
  for (const c of CHAPITRES.chapitres) {
    select.appendChild(creer("option", { value: c.etiquette }, `${c.etiquette}  ${c.titre}`));
  }
}

$("#form-cartes").addEventListener("submit", async (evenement) => {
  evenement.preventDefault();
  alerter("");
  const texte = $("#cartes-texte").value;
  if (!texte.trim()) { alerter("Colle d'abord des notes."); return; }
  const chap = $("#cartes-chap").value;
  try {
    const devis = await appeler("/api/anki/estimer", { corps: { texte, contexte: chap } });
    DEVIS = { texte, chap, devis };
    $("#cartes-devis-texte").innerHTML = "";
    $("#cartes-devis-texte").append(
      `Envoyer ${devis.caracteres} caractères à ${devis.modele} coûtera environ `,
      creer("strong", {}, `${devis.centimes} centime${devis.centimes >= 2 ? "s" : ""}`),
      devis.accord_requis
        ? ` — au-delà du seuil de ${devis.seuil} centimes. Confirme si c'est voulu.`
        : ".");
    $("#cartes-devis").hidden = false;
  } catch (e) { alerter(e.message); }
});

$("#cartes-annuler").addEventListener("click", () => {
  $("#cartes-devis").hidden = true;
  DEVIS = null;
});

$("#cartes-confirmer").addEventListener("click", async () => {
  if (!DEVIS) return;
  $("#cartes-devis").hidden = true;
  const echo = $("#cartes-echo");
  try {
    const { tache } = await appeler("/api/anki/proposer", {
      corps: { texte: DEVIS.texte, chap: DEVIS.chap, oui: true },
    });
    const resultat = await suivre(tache, echo, "découpage en cours");
    echo.textContent = `${resultat.cartes} carte(s) en brouillon — à relire ci-dessous`;
    $("#cartes-texte").value = "";
    await chargerRelecture();
  } catch (e) { echo.textContent = ""; alerter(e.message); }
  DEVIS = null;
});

async function chargerRelecture() {
  const { statuts } = await appeler("/api/anki/compter");
  const compteurs = $("#cartes-compteurs");
  compteurs.textContent = "";
  for (const [nom, n] of Object.entries(statuts)) {
    compteurs.appendChild(creer("span", {}, `${nom} ${n}`));
  }

  const { cartes } = await appeler("/api/anki", { params: { statut: "brouillon" } });
  const zone = $("#cartes-relecture");
  zone.textContent = "";
  if (!cartes.length) {
    zone.appendChild(creer("p", { class: "vide" }, "aucun brouillon à relire"));
    return;
  }
  for (const carte of cartes) zone.appendChild(bloc_carte(carte));
}

function bloc_carte(carte) {
  const bloc = creer("div", { class: "carte" });
  const chap = carte.chapitre ? `  ·  ${carte.chapitre}` : "";
  bloc.appendChild(creer("p", { class: "meta" }, `#${carte.id}  ${carte.type}${chap}`));

  const recto = creer("textarea", { rows: "2" });
  recto.value = carte.recto;
  const verso = creer("textarea", { rows: "3" });
  verso.value = carte.verso;
  bloc.append(creer("label", {}, "Recto"), recto, creer("label", {}, "Verso"), verso);

  const decider = async (decision) => {
    try {
      await appeler("/api/anki/decider", {
        corps: { id: carte.id, decision, recto: recto.value, verso: verso.value },
      });
      await chargerRelecture();
    } catch (e) { alerter(e.message); }
  };

  const actions = creer("div", { class: "actions" });
  const valider = creer("button", { type: "button", class: "principal" }, "Valider");
  valider.addEventListener("click", () => decider("validee"));
  const rejeter = creer("button", { type: "button" }, "Rejeter");
  rejeter.addEventListener("click", () => decider("rejetee"));
  actions.append(valider, rejeter);
  bloc.appendChild(actions);
  return bloc;
}

$("#form-export-cartes").addEventListener("submit", async (evenement) => {
  evenement.preventDefault();
  alerter("");
  const donnees = Object.fromEntries(new FormData(evenement.target).entries());
  const echo = $("#cartes-export-echo");
  try {
    const bilan = await appeler("/api/anki/export", { corps: donnees });
    echo.textContent = `${bilan.cartes} carte(s) écrites dans ${bilan.chemin}`;
    await chargerRelecture();
  } catch (e) { echo.textContent = ""; alerter(e.message); }
});

CHARGEURS.cartes = async () => {
  await chargerChapCartes();
  await chargerRelecture();
};

/* --- Anglais ----------------------------------------------------------- */

async function chargerAnglais() {
  const etat = await appeler("/api/anglais");
  $("#anglais-semaine").placeholder = etat.semaine;
  $("#anglais-flux").textContent = etat.probleme
    ? etat.probleme
    : `${etat.flux.length} flux configuré(s) dans config.toml`;

  remplir("#anglais-digests",
    etat.digests.length
      ? tableau(["semaine", "généré le", "articles", "fiche"],
                etat.digests.map((d) => ({
                  cellules: [d.semaine, (d.genere_le || "").slice(0, 10), d.articles,
                             d.chemin_md || ""],
                })), { nombres: new Set([2]), textes: new Set([3]) })
      : null,
    "aucun digest produit");

  remplir("#anglais-vocab",
    etat.vocabulaire.length
      ? tableau(["terme", "traduction", "statut"],
                etat.vocabulaire.map((v) => ({
                  cellules: [v.affichage, v.traduction || "", v.statut || "—"],
                })), { textes: new Set([1]) })
      : null,
    "aucun vocabulaire enregistré");
}

$("#form-anglais").addEventListener("submit", async (evenement) => {
  evenement.preventDefault();
  alerter("");
  const donnees = Object.fromEntries(new FormData(evenement.target).entries());
  const echo = $("#anglais-echo");
  try {
    const { tache } = await appeler("/api/anglais/digest", { corps: { ...donnees, oui: true } });
    const bilan = await suivre(tache, echo, "articles en cours d'analyse");
    echo.textContent =
      `${bilan.articles.length} article(s), ${bilan.mots} mot(s) neufs, ` +
      `${bilan.deja_vus} déjà vus — fiche : ${bilan.fiche}`;
    await chargerAnglais();
  } catch (e) { echo.textContent = ""; alerter(e.message); }
});

CHARGEURS.anglais = chargerAnglais;

/* --- Citations --------------------------------------------------------- */

async function chargerCitations(terme) {
  const params = terme ? { q: terme } : {};
  const donnees = await appeler("/api/citations", { params });

  remplir("#citations-notions",
    donnees.notions.length
      ? tableau(["notion", "citations", "avec contre"],
                donnees.notions.map((n) => ({
                  cellules: [n.notion, n.n, n.avec_contre || 0],
                })), { nombres: new Set([1, 2]) })
      : null,
    "aucune citation");

  const zone = $("#citations-liste");
  zone.textContent = "";
  if (!donnees.citations.length) {
    zone.appendChild(creer("p", { class: "vide" },
      terme ? `aucune citation pour « ${terme} »` : "aucune citation"));
    return;
  }
  for (const c of donnees.citations) {
    const bloc = creer("div", { class: "citation" });
    const reference = [c.auteur, c.oeuvre].filter(Boolean).join(" — ")
      + (c.page ? `, p. ${c.page}` : "");
    bloc.appendChild(creer("p", { class: "reference" }, `[${c.notion}]  ${reference}`));
    bloc.appendChild(creer("blockquote", {}, `« ${c.texte} »`));
    if (c.contre_argument) {
      bloc.appendChild(creer("p", { class: "contre" }, `Contre : ${c.contre_argument}`));
    } else {
      bloc.appendChild(creer("p", { class: "manque" },
        "aucun contre-argument — une citation qu'on ne sait pas retourner ne sert qu'à être récitée"));
    }
    const supprimer = creer("button", { type: "button" }, "Supprimer");
    supprimer.addEventListener("click", async () => {
      if (!confirm(`Supprimer « ${c.texte.slice(0, 60)} » ?`)) return;
      try {
        await appeler("/api/citations/supprimer", { corps: { id: c.id } });
        await chargerCitations($("#citations-q").value.trim());
      } catch (e) { alerter(e.message); }
    });
    bloc.appendChild(supprimer);
    zone.appendChild(bloc);
  }
}

$("#form-citation").addEventListener("submit", async (evenement) => {
  evenement.preventDefault();
  alerter("");
  const donnees = Object.fromEntries(new FormData(evenement.target).entries());
  try {
    const citation = await appeler("/api/citations", { corps: donnees });
    $("#citation-echo").textContent = `enregistrée — #${citation.id} [${citation.notion}]`;
    evenement.target.reset();
    await chargerCitations("");
  } catch (e) { alerter(e.message); }
});

$("#form-citations-recherche").addEventListener("submit", (e) => {
  e.preventDefault();
  chargerCitations($("#citations-q").value.trim()).catch((err) => alerter(err.message));
});

$("#citations-tout").addEventListener("click", () => {
  $("#citations-q").value = "";
  chargerCitations("").catch((err) => alerter(err.message));
});

$("#form-export-citations").addEventListener("submit", async (evenement) => {
  evenement.preventDefault();
  const donnees = Object.fromEntries(new FormData(evenement.target).entries());
  const echo = $("#citations-export-echo");
  try {
    const bilan = await appeler("/api/citations/export", { corps: donnees });
    echo.textContent = `${bilan.cartes} citation(s) écrites dans ${bilan.chemin}`;
  } catch (e) { echo.textContent = ""; alerter(e.message); }
});

CHARGEURS.citations = () => chargerCitations("");

/* --- Documents --------------------------------------------------------- */

let TYPES_DOC_CHARGES = false;

async function chercherDocuments() {
  const requete = $("#documents-q").value.trim();
  if (!requete) { remplir("#documents-resultats", null, "tape quelque chose à chercher"); return; }
  const params = { requete };
  const type = $("#documents-type").value;
  if (type) params.type = type;
  const donnees = await appeler("/api/index", { params });

  if (!TYPES_DOC_CHARGES) {
    for (const t of donnees.types) {
      $("#documents-type").appendChild(creer("option", { value: t }, t));
    }
    TYPES_DOC_CHARGES = true;
  }
  remplir("#documents-resultats",
    donnees.resultats.length
      ? tableau(["matière", "type", "n°", "chap", "fichier"],
                donnees.resultats.map((r) => ({
                  cellules: [r.matiere, r.type, r.numero === null ? "" : r.numero,
                             r.chapitre, r.chemin],
                })), { nombres: new Set([2]), textes: new Set([4]) })
      : null,
    `aucun résultat pour « ${requete} »`);
}

$("#form-documents").addEventListener("submit", (e) => {
  e.preventDefault();
  alerter("");
  chercherDocuments().catch((err) => alerter(err.message));
});

$("#form-scan").addEventListener("submit", async (evenement) => {
  evenement.preventDefault();
  alerter("");
  const formulaire = new FormData(evenement.target);
  const echo = $("#scan-echo");
  try {
    const { tache } = await appeler("/api/index/scan", {
      corps: { dossier: formulaire.get("dossier"), force: formulaire.get("force") === "on" },
    });
    const bilan = await suivre(tache, echo, "indexation en cours");
    echo.textContent =
      `${bilan.nouveaux} nouveaux, ${bilan.maj} mis à jour, ` +
      `${bilan.inchanges} inchangés, ${bilan.sans_contenu} sans contenu`;
  } catch (e) { echo.textContent = ""; alerter(e.message); }
});

CHARGEURS.documents = async () => {};

/* --- Coût -------------------------------------------------------------- */

async function chargerCout() {
  const resume = await appeler("/api/cout");
  if (!resume.appels) {
    remplir("#cout-tableau", null, "aucun appel au modèle enregistré");
    $("#cout-total").textContent = "";
    return;
  }
  const lignes = resume.operations.map((o) => ({
    cellules: [o.operation, o.modele, o.appels, o.reseau, o.caches || 0,
               o.tokens_in, o.tokens_out, o.centimes.toFixed(1)],
  }));
  remplir("#cout-tableau",
    tableau(["opération", "modèle", "appels", "réseau", "cache", "tok. in", "tok. out", "centimes"],
            lignes, { nombres: new Set([2, 3, 4, 5, 6, 7]) }));
  const euros = resume.centimes / 100;
  $("#cout-total").textContent =
    `${resume.appels} appels dont ${resume.caches} servis par le cache — ` +
    `${resume.centimes.toFixed(1)} centimes` + (euros >= 1 ? ` (${euros.toFixed(2)} $)` : "");
}

CHARGEURS.cout = chargerCout;
