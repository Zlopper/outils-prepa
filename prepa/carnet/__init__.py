"""Commandes `prepa carnet`. Affichage seul : le metier est dans `logique.py`.

La commande de reference tient sur une ligne :
    prepa carnet add m7 calc "signe oublie en integrant par parties" -p 2
"""

from __future__ import annotations

import sys

import typer

from prepa import db
from prepa.carnet import logique
from prepa.carnet.logique import CONTEXTES, TYPES     # noqa: F401 - surface publique
from prepa.util import ErreurSaisie, confirmer, tableau

NOM_COMMANDE = "carnet"

app = typer.Typer(no_args_is_help=True, rich_markup_mode=None, help="Carnet d'erreurs.")

# L'id est en premiere colonne : c'est lui qu'on retape dans `carnet rm`.
ENTETES = ["id", "date", "chap", "type", "contexte", "pts", "description"]


def _echouer(exc) -> None:
    print(str(exc), file=sys.stderr)
    raise typer.Exit(1)


def _cellules(ligne) -> list[object]:
    return [
        ligne["id"],
        ligne["date"],
        f"{ligne['matiere'][0]}{ligne['numero']}" if ligne["matiere"] else "",
        ligne["type_erreur"],
        ligne["contexte"],
        ligne["points_perdus"],
        ligne["description"],
    ]


@app.command("add")
def ajouter(
    chap: str = typer.Argument(..., help="chapitre (m7, un id, un titre) ou `-` si aucun"),
    type_erreur: str = typer.Argument(..., help="calc, red, meth, cours, etou"),
    description: str = typer.Argument(..., help="ce qui a rate, en une phrase"),
    points: float = typer.Option(0.0, "-p", "--points", help="points perdus"),
    contexte: str = typer.Option("autre", "-c", "--contexte", help="ds, dm, colle, td, tp, autre"),
    date: str = typer.Option(None, "-d", "--date", help="AAAA-MM-JJ, JJ/MM, hier (defaut : aujourd'hui)"),
) -> None:
    """Note une erreur."""
    conn = db.connexion()
    try:
        erreur = logique.ajouter(conn, chap, type_erreur, description, points, contexte, date)
    except ErreurSaisie as exc:
        _echouer(exc)
    print(
        f"#{erreur['id']}  {erreur['date']}  {erreur['reference']}  "
        f"{erreur['type_erreur']}  {erreur['points_perdus']:g} pt"
    )


@app.command("ls")
def lister(
    depuis: str = typer.Option(None, "--depuis", help="30j, 6s, 3m, annee, ou une date"),
    chap: str = typer.Option(None, "--chap", help="restreindre a un chapitre"),
    type_erreur: str = typer.Option(None, "--type", help="restreindre a un type d'erreur"),
    contexte: str = typer.Option(None, "--contexte", help="restreindre a un contexte"),
    nombre: int = typer.Option(20, "-n", help="nombre de lignes (0 = tout)"),
) -> None:
    """Liste les erreurs, de la plus recente a la plus ancienne."""
    conn = db.connexion()
    try:
        lignes = logique.lister(conn, depuis, chap, type_erreur, contexte, nombre)
    except ErreurSaisie as exc:
        _echouer(exc)
    if not lignes:
        print("aucune erreur")
        return
    print(tableau(ENTETES, [_cellules(l) for l in lignes], droite={0, 5}))


@app.command("rm")
def supprimer(
    identifiant: int = typer.Argument(..., metavar="ID", help="id affiche par `prepa carnet ls`"),
    force: bool = typer.Option(False, "--force", help="supprimer sans confirmation"),
) -> None:
    """Supprime une erreur mal saisie. Retaper la ligne coute moins qu'une syntaxe d'edition."""
    conn = db.connexion()
    ligne = logique.par_id(conn, identifiant)
    if ligne is None:
        print(
            f"aucune erreur d'id {identifiant} (voir `prepa carnet ls`)",
            file=sys.stderr,
        )
        raise typer.Exit(1)
    if not force:
        print(tableau(ENTETES, [_cellules(ligne)], droite={0, 5}))
        if not confirmer("supprimer cette erreur ?"):
            print("annule, rien n'a ete supprime", file=sys.stderr)
            raise typer.Exit(1)
    logique.supprimer(conn, identifiant)
    print(f"supprime : erreur #{identifiant}")


@app.command("stats")
def statistiques(
    depuis: str = typer.Option(None, "--depuis", help="30j, 6s, 3m, annee, ou une date"),
    par: str = typer.Option(
        None, "--par", help="chapitre, type, matiere ou contexte (defaut : chapitre x type)"
    ),
) -> None:
    """Ou est-ce que je saigne : croisement chapitre x type d'erreur.

    Toutes les agregations sont faites en SQL.
    """
    conn = db.connexion()
    try:
        stats = logique.statistiques(conn, depuis, par)
    except ErreurSaisie as exc:
        _echouer(exc)
    if not stats["lignes"]:
        print("aucune erreur sur la periode")
        return
    if stats["axe"]:
        _afficher_axe(stats)
    else:
        _afficher_croisement(stats)


def _afficher_croisement(stats) -> None:
    types, totaux = stats["types"], stats["totaux"]
    corps = [
        [
            f"{l['matiere'][0]}{l['numero']}" if l["matiere"] else "-",
            (l["titre"] or "(chapitre supprime)")[:32],
            *[l[t] for t in types],
            l["total"],
            l["points"],
        ]
        for l in stats["lignes"]
    ]
    corps.append(["TOTAL", "", *[totaux[t] for t in types], totaux["total"], totaux["points"]])
    entetes = ["chap", "titre", *[t[:5] for t in types], "nb", "pts"]
    print(tableau(entetes, corps, droite=set(range(2, len(entetes)))))


def _afficher_axe(stats) -> None:
    corps = [[l["cle"], l["nb"], l["points"]] for l in stats["lignes"]]
    corps.append(["TOTAL", stats["total_nb"], stats["total_points"]])
    print(tableau([stats["axe"], "nb", "pts"], corps, droite={1, 2}))
