"""Tirage pondere, boucle chronometree, persistance.

La ponderation est une formule fermee, deterministe et documentee ci-dessous.
Aucun LLM, aucun modele : le poids d'une famille se lit dans `prepa calcul familles`.
"""

from __future__ import annotations

import random
import statistics
import sys
import time
from datetime import date, timedelta

from prepa import db
from prepa.calcul.base import GenerateurSeme, Item, TemplateBase
from prepa.calcul.registre import charger, familles
from prepa.util import tableau

FENETRE_JOURS = 30      # sur quoi se calculent taux d'erreur et temps medians
OUBLI_JOURS = 14        # au-dela, la famille est consideree comme oubliee
BONUS_OUBLI = 1.0       # ce que rapporte l'oubli, pour que tout ressorte
PLANCHER = 0.1          # plancher strictement positif : rien ne disparait jamais
GRAINE_MAX = 2**31 - 1

# Plafond du chronometrage d'un item, en millisecondes. Toute la ponderation
# sert a reinterroger la ou l'on est lent ; une seule entree a vingt minutes —
# un Chromebook referme au milieu d'une serie — fausse la mediane d'une famille
# entiere. Au-dela de cinq minutes, l'item n'a pas ete cherche, il a ete
# abandonne : la perte de donnee honnete est nulle.
DUREE_MAX_MS = 5 * 60 * 1000


class ErreurCalcul(RuntimeError):
    """Erreur d'usage du module, avec un message affichable."""


def _debut_fenetre() -> str:
    return (date.today() - timedelta(days=FENETRE_JOURS)).isoformat()


def statistiques_familles(conn) -> dict[str, dict]:
    """Taux d'erreur et temps medians par famille, sur la fenetre courante.

    Les comptages se font en SQL ; les medianes en Python, SQLite n'ayant pas
    de fonction d'agregation mediane. Une question passee compte comme une
    erreur — passer, c'est ne pas savoir — mais son temps est ecarte des
    medianes, ou il ne mesurerait que la vitesse a taper « ? ».
    """
    debut = _debut_fenetre()
    comptes = {
        ligne["famille"]: dict(ligne)
        for ligne in db.lignes(
            conn,
            "SELECT famille, COUNT(*) AS total,"
            " SUM(CASE WHEN resultat = 'juste' THEN 1 ELSE 0 END) AS justes,"
            " SUM(CASE WHEN resultat = 'passe' THEN 1 ELSE 0 END) AS passees"
            " FROM calcul_tentatives WHERE date >= ? GROUP BY famille",
            (debut,),
        )
    }
    dernieres = {
        ligne["famille"]: ligne["derniere"]
        for ligne in db.lignes(
            conn, "SELECT famille, MAX(date) AS derniere FROM calcul_tentatives GROUP BY famille"
        )
    }
    durees: dict[str, list[int]] = {}
    for ligne in db.lignes(
        conn,
        "SELECT famille, duree_ms FROM calcul_tentatives"
        " WHERE date >= ? AND resultat <> 'passe'",
        (debut,),
    ):
        durees.setdefault(ligne["famille"], []).append(ligne["duree_ms"])

    toutes_durees = [duree for liste in durees.values() for duree in liste]
    mediane_globale = statistics.median(toutes_durees) if toutes_durees else None

    resultat: dict[str, dict] = {}
    for famille in set(comptes) | set(dernieres) | set(durees):
        compte = comptes.get(famille, {"total": 0, "justes": 0, "passees": 0})
        total = compte["total"] or 0
        resultat[famille] = {
            "total": total,
            "taux_erreur": (total - (compte["justes"] or 0)) / total if total else 0.0,
            "mediane": statistics.median(durees[famille]) if durees.get(famille) else None,
            "mediane_globale": mediane_globale,
            "derniere": dernieres.get(famille),
        }
    return resultat


def poids(stats: dict | None, aujourdhui: date | None = None) -> float:
    """Poids d'une famille.

        poids = 1
              + 3 x taux d'erreur sur 30 jours
              + 2 x max(0, mediane de la famille / mediane globale - 1)
              + 1 si la famille n'a pas ete tiree depuis 14 jours

    Deterministe, sans etat cache. Le terme de temps ne penalise une famille
    que si elle est plus lente que la moyenne des autres ; le bonus d'oubli
    garantit que rien ne disparait definitivement du tirage.
    """
    aujourdhui = aujourdhui or date.today()
    if stats is None:
        return 1.0 + BONUS_OUBLI
    valeur = 1.0 + 3.0 * stats["taux_erreur"]
    mediane, globale = stats["mediane"], stats["mediane_globale"]
    if mediane and globale:
        valeur += 2.0 * max(0.0, mediane / globale - 1.0)
    derniere = stats["derniere"]
    if derniere is None:
        valeur += BONUS_OUBLI
    else:
        jour = date.fromisoformat(derniere[:10])
        if (aujourdhui - jour).days >= OUBLI_JOURS:
            valeur += BONUS_OUBLI
    return max(PLANCHER, valeur)


def poids_familles(conn, noms: list[str]) -> dict[str, float]:
    """Poids de chaque famille du registre."""
    stats = statistiques_familles(conn)
    return {nom: poids(stats.get(nom)) for nom in noms}


def _selection(famille: str | None, template: str | None) -> dict[str, list[TemplateBase]]:
    """Templates retenus, regroupes par famille."""
    registre = charger()
    if template:
        if template not in registre:
            proches = ", ".join(sorted(registre)[:8])
            raise ErreurCalcul(f"template inconnu : {template!r} (par exemple : {proches}...)")
        choisi = registre[template]
        return {choisi.famille: [choisi]}
    groupes = familles(registre)
    if famille:
        if famille not in groupes:
            raise ErreurCalcul(
                f"famille inconnue : {famille!r} (voir `prepa calcul familles`)"
            )
        return {famille: groupes[famille]}
    return groupes


def tirer_template(groupes: dict, poids_par_famille: dict, rng: random.Random) -> TemplateBase:
    """Tire une famille au poids, puis un template uniformement dans la famille."""
    noms = sorted(groupes)
    valeurs = [max(PLANCHER, poids_par_famille.get(nom, 1.0)) for nom in noms]
    famille = rng.choices(noms, weights=valeurs, k=1)[0]
    return rng.choice(sorted(groupes[famille], key=lambda t: t.cle))


def enregistrer(conn, template: TemplateBase, item: Item, donnee: str | None,
                resultat: str, duree_ms: int) -> None:
    """Une ligne par question posee, y compris les passees."""
    conn.execute(
        "INSERT INTO calcul_tentatives"
        " (famille, template_cle, seed, enonce, reponse_attendue, reponse_donnee,"
        "  resultat, duree_ms)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            template.famille, template.cle, item.seed, item.enonce, item.reponse_str,
            donnee, resultat, max(0, int(duree_ms)),
        ),
    )


def _juger(choisi: TemplateBase, item: Item, texte: str) -> str:
    """Verdict d'une reponse : juste, faux, ou passe.

    Une saisie vide ou `?` passe la question. Le partage de cette decision
    entre la boucle du terminal et l'appel HTTP garantit qu'ils ne peuvent pas
    diverger : c'est la meme fonction qui tranche.
    """
    if texte in {"", "?"}:
        return "passe"
    return "juste" if choisi.verifier(item, texte) else "faux"


def proposer(conn, famille: str | None = None, template: str | None = None,
             graine: int | None = None) -> dict:
    """Tire un item et le decrit, sans rien attendre en retour.

    Le serveur ne retient rien : l'item se regenere a l'identique depuis
    (`template_cle`, `seed`), que l'appelant renvoie avec sa reponse. C'est ce
    qui permet a une interface web de chronometrer chez elle sans qu'une
    session vive cote serveur.
    """
    groupes = _selection(famille, template)
    poids_par_famille = poids_familles(conn, sorted(groupes))
    rng = random.Random(graine) if graine is not None else random.Random()
    choisi = tirer_template(groupes, poids_par_famille, rng)
    seed = rng.randint(0, GRAINE_MAX)
    item = choisi.generer(GenerateurSeme(seed))
    return {
        "template": choisi.cle,
        "famille": choisi.famille,
        "libelle": choisi.libelle,
        "enonce": item.enonce,
        "seed": seed,
    }


def borner_duree(duree_ms) -> int:
    """Ramene un chronometrage dans les bornes du plausible.

    Le temps vient du client — le navigateur mesure chez lui, parce que le
    temps de reseau n'est pas du temps de reflexion. On ne lui fait donc pas
    confiance : ni valeur negative, ni valeur illisible, ni abandon compte
    comme de la lenteur.
    """
    try:
        valeur = int(duree_ms)
    except (TypeError, ValueError):
        return 0
    return min(DUREE_MAX_MS, max(0, valeur))


def retrouver(template_cle: str, seed: int) -> tuple[TemplateBase, Item]:
    """Regenere un item deja propose. Leve si la cle est inconnue."""
    templates = charger()
    if template_cle not in templates:
        raise ErreurCalcul(f"template inconnu : {template_cle!r}")
    choisi = templates[template_cle]
    return choisi, choisi.generer(GenerateurSeme(int(seed)))


def corriger(conn, template_cle: str, seed: int, donnee: str | None,
             duree_ms: int = 0) -> dict:
    """Corrige une reponse a un item deja propose, et l'enregistre.

    Le chronometrage vient de l'appelant : cote web c'est le navigateur qui
    mesure, parce que le temps de reseau n'est pas du temps de reflexion.
    """
    choisi, item = retrouver(template_cle, seed)
    texte = (donnee or "").strip()
    resultat = _juger(choisi, item, texte)
    duree = borner_duree(duree_ms)
    enregistrer(conn, choisi, item, texte or None, resultat, duree)
    return {
        "resultat": resultat,
        "attendu": item.reponse_str,
        "duree_ms": duree,
        "famille": choisi.famille,
    }


def session(nombre: int = 10, famille: str | None = None, template: str | None = None,
            graine: int | None = None, entree=None, sortie=None) -> dict[str, int]:
    """Boucle chronometree. `?` passe la question, `q` arrete la serie.

    `entree` et `sortie` sont resolus a l'appel et non a la definition : sinon
    la fonction capturerait le `input` d'origine et ignorerait toute
    redirection, y compris celle des tests.
    """
    entree = entree or input
    sortie = sortie or print
    if nombre <= 0:
        raise ErreurCalcul("le nombre de questions doit etre positif")
    conn = db.connexion()
    groupes = _selection(famille, template)
    poids_par_famille = poids_familles(conn, sorted(groupes))
    rng = random.Random(graine) if graine is not None else random.Random()

    bilan = {"juste": 0, "faux": 0, "passe": 0}
    durees: list[int] = []
    sortie("`?` pour passer, `q` pour arreter.")
    for numero in range(1, nombre + 1):
        choisi = tirer_template(groupes, poids_par_famille, rng)
        item = choisi.generer(GenerateurSeme(rng.randint(0, GRAINE_MAX)))
        sortie(f"[{numero}/{nombre}] {choisi.libelle}")
        sortie(f"  {item.enonce}")
        depart = time.monotonic_ns()
        try:
            donnee = entree("  = ")
        except (EOFError, KeyboardInterrupt):
            sortie("")
            break
        duree_ms = (time.monotonic_ns() - depart) // 1_000_000
        texte = donnee.strip()
        if texte == "q":
            break
        resultat = _juger(choisi, item, texte)
        if resultat == "passe":
            sortie(f"  passe   {item.reponse_str}")
        elif resultat == "juste":
            sortie(f"  juste   {duree_ms / 1000:.1f} s")
        else:
            sortie(f"  faux    attendu : {item.reponse_str}")
        bilan[resultat] += 1
        if resultat != "passe":
            durees.append(duree_ms)
        enregistrer(conn, choisi, item, texte or None, resultat, duree_ms)

    posees = sum(bilan.values())
    if posees:
        mediane = f", median {statistics.median(durees) / 1000:.1f} s" if durees else ""
        sortie(
            f"{posees} questions : {bilan['juste']} justes, {bilan['faux']} faux, "
            f"{bilan['passe']} passees{mediane}"
        )
    return bilan


def afficher_poids(detail: bool = False, sortie=None) -> None:
    """Rend la formule de tirage lisible : pourquoi telle famille revient."""
    sortie = sortie or print
    conn = db.connexion()
    groupes = familles()
    stats = statistiques_familles(conn)
    lignes = []
    for nom, templates in groupes.items():
        mesures = stats.get(nom)
        lignes.append([
            nom,
            len(templates),
            mesures["total"] if mesures else 0,
            f"{mesures['taux_erreur']:.0%}" if mesures and mesures["total"] else "",
            f"{mesures['mediane'] / 1000:.1f}"
            if mesures and mesures["mediane"] is not None else "",
            f"{poids(mesures):.2f}",
        ])
    lignes.sort(key=lambda ligne: float(ligne[-1]), reverse=True)
    sortie(tableau(
        ["famille", "tpl", "posees", "erreurs", "median_s", "poids"],
        lignes,
        droite={1, 2, 3, 4, 5},
    ))
    if detail:
        sortie("")
        sortie(tableau(
            ["cle", "famille", "libelle"],
            [[t.cle, t.famille, t.libelle] for t in charger().values()],
        ))
