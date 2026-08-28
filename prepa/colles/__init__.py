"""Commandes `prepa colles`. Affichage seul : le metier est dans `logique.py`."""

from __future__ import annotations

import sys

import typer

from prepa import db
from prepa.colles import logique
from prepa.colles.logique import (               # noqa: F401 - surface publique
    normaliser_sujet,
    resoudre_matiere_ou_chapitre,
)
from prepa.util import ErreurSaisie, confirmer, tableau

NOM_COMMANDE = "colles"

app = typer.Typer(no_args_is_help=True, rich_markup_mode=None, help="Colles : sujets et colleurs.")

# L'id est en premiere colonne : c'est lui qu'on retape dans `colles rm`.
ENTETES = ["id", "date", "colleur", "matiere", "chap", "note", "sujet", "blocage"]


def _echouer(exc) -> None:
    print(str(exc), file=sys.stderr)
    raise typer.Exit(1)


def _cellules(ligne) -> list[object]:
    return [
        ligne["id"],
        ligne["date"],
        ligne["colleur"],
        ligne["matiere"],
        f"{ligne['chap_matiere'][0]}{ligne['chap_numero']}" if ligne["chap_matiere"] else "",
        "" if ligne["note"] is None else ligne["note"],
        ligne["sujet"],
        ligne["blocage"] or "",
    ]


@app.command("add")
def ajouter(
    colleur: str = typer.Argument(..., help="nom du colleur"),
    matiere_ou_chap: str = typer.Argument(
        ...,
        metavar="MATIERE|CHAP",
        help="une matiere (maths) ou un chapitre (m7), dont la matiere est alors deduite",
    ),
    sujet: str = typer.Argument(..., help="ce qui est tombe"),
    chap: str = typer.Option(None, "--chap", help="chapitre concerne, par exemple m7"),
    blocage: str = typer.Option(None, "--bloc", help="ce qui a bloque"),
    note: float = typer.Option(None, "-n", "--note", help="note sur 20"),
    date: str = typer.Option(None, "-d", "--date", help="defaut : aujourd'hui"),
) -> None:
    """Enregistre une colle.

    Forme recommandee : `prepa colles add Dupont m7 "suites adjacentes" -n 14`.
    La matiere est deduite du chapitre, il n'y a plus rien a saisir deux fois.
    """
    conn = db.connexion()
    try:
        colle = logique.ajouter(conn, colleur, matiere_ou_chap, sujet, chap, blocage, note, date)
    except ErreurSaisie as exc:
        _echouer(exc)
    note_affichee = "" if colle["note"] is None else format(colle["note"], "g") + "/20"
    print(
        f"#{colle['id']}  {colle['date']}  {colle['colleur']}  {colle['matiere']}  "
        f"{note_affichee}".rstrip()
    )


@app.command("ls")
def lister(
    colleur: str = typer.Option(None, "--colleur", help="restreindre a un colleur"),
    depuis: str = typer.Option(None, "--depuis", help="30j, 6s, 3m, annee, ou une date"),
    nombre: int = typer.Option(20, "-n", help="nombre de lignes (0 = tout)"),
) -> None:
    """Liste les colles, de la plus recente a la plus ancienne."""
    conn = db.connexion()
    try:
        lignes = logique.lister(conn, colleur, depuis, nombre)
    except ErreurSaisie as exc:
        _echouer(exc)
    if not lignes:
        print("aucune colle")
        return
    print(tableau(ENTETES, [_cellules(l) for l in lignes], droite={0, 5}))


@app.command("rm")
def supprimer(
    identifiant: int = typer.Argument(..., metavar="ID", help="id affiche par `prepa colles ls`"),
    force: bool = typer.Option(False, "--force", help="supprimer sans confirmation"),
) -> None:
    """Supprime une colle mal saisie."""
    conn = db.connexion()
    ligne = logique.par_id(conn, identifiant)
    if ligne is None:
        print(f"aucune colle d'id {identifiant} (voir `prepa colles ls`)", file=sys.stderr)
        raise typer.Exit(1)
    if not force:
        print(tableau(ENTETES, [_cellules(ligne)], droite={0, 5}))
        if not confirmer("supprimer cette colle ?"):
            print("annule, rien n'a ete supprime", file=sys.stderr)
            raise typer.Exit(1)
    logique.supprimer(conn, identifiant)
    print(f"supprime : colle #{identifiant}")


@app.command("themes")
def themes(
    colleur: str = typer.Option(None, "--colleur", help="restreindre a un colleur"),
    matiere: str = typer.Option(None, "--matiere", help="restreindre a une matiere"),
    depuis: str = typer.Option(None, "--depuis", help="30j, 6s, 3m, annee, ou une date"),
) -> None:
    """Ce qui revient chez chaque colleur, du plus frequent au moins frequent."""
    conn = db.connexion()
    try:
        groupes = logique.themes(conn, colleur, matiere, depuis)
    except ErreurSaisie as exc:
        _echouer(exc)
    if not groupes:
        print("aucune colle")
        return
    for rang, groupe in enumerate(groupes):
        if rang:
            print()
        total = groupe["total"]
        print(f"{groupe['colleur']}  ({total} passage{'s' if total > 1 else ''})")
        corps = [
            [
                f"{s['passages']} passage{'s' if s['passages'] > 1 else ''}",
                s["dernier"],
                f"{s['moyenne']:.1f}" if s["moyenne"] is not None else "",
                s["libelle"],
            ]
            for s in groupe["sujets"]
        ]
        print(tableau(["", "dernier", "moy", "sujet"], corps, droite={0, 2}))
