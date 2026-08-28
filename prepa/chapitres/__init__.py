"""Commandes `prepa chap`. Affichage seul : le metier est dans `logique.py`.

Ce module est le pivot : les autres l'importent pour resoudre une reference de
chapitre. Les fonctions qu'ils utilisent sont reexportees ici, de sorte que
`from prepa import chapitres` continue de fonctionner tel quel.

`exiger_ref` est la variante CLI de `logique.exiger` : meme decisions, mais un
message sur stderr et un code de retour au lieu d'une exception. Elle vit ici
parce qu'elle appartient a la couche d'affichage, et nulle part ailleurs.
"""

from __future__ import annotations

import sys

import typer

from prepa import db
from prepa.chapitres import logique
from prepa.chapitres.logique import (          # noqa: F401 - surface publique du pivot
    MATIERES,
    MOTIF_REF,
    ChapitreExistant,
    ChapitreInconnu,
    ChapitreManquant,
    ChapitreReference,
    RefAmbigue,
    etiquette,
    libelle,
    references,
    resoudre_matiere,
    resoudre_ref,
)
from prepa.util import ErreurSaisie, tableau

NOM_COMMANDE = "chap"

app = typer.Typer(
    no_args_is_help=True, rich_markup_mode=None,
    help="Chapitres du programme (pivot de l'outil).",
)


def _echouer(exc) -> None:
    print(str(exc), file=sys.stderr)
    raise typer.Exit(1)


def exiger_ref(conn, ref: str | None, obligatoire: bool = True) -> int | None:
    """Variante CLI de `logique.exiger` : message sur stderr et code de retour 1."""
    try:
        return logique.exiger(conn, ref, obligatoire)
    except ErreurSaisie as exc:
        print(str(exc), file=sys.stderr)
        raise typer.Exit(1) from exc


@app.command("add")
def ajouter(
    matiere: str = typer.Argument(..., help="maths, physique, chimie, si, info, francais, anglais"),
    numero: int = typer.Argument(..., help="numero du chapitre dans la matiere"),
    titre: str = typer.Argument(..., help="titre du chapitre"),
) -> None:
    """Ajoute un chapitre."""
    conn = db.connexion()
    try:
        chapitre = logique.ajouter(conn, matiere, numero, titre)
    except ErreurSaisie as exc:
        _echouer(exc)
    print(f"{etiquette(chapitre)}  {chapitre['titre']}")


@app.command("ls")
def lister(
    matiere: str = typer.Argument(None, help="restreindre a une matiere"),
) -> None:
    """Liste les chapitres, tries par matiere puis numero."""
    conn = db.connexion()
    try:
        chapitres = logique.lister(conn, matiere)
    except ErreurSaisie as exc:
        _echouer(exc)
    if not chapitres:
        print("aucun chapitre (voir `prepa chap import`)")
        return
    print(
        tableau(
            ["ref", "matiere", "num", "titre"],
            [[etiquette(c), c["matiere"], c["numero"], c["titre"]] for c in chapitres],
            droite={2},
        )
    )


@app.command("mv")
def renommer(
    ref: str = typer.Argument(..., help="reference du chapitre, par exemple m7"),
    titre: str = typer.Argument(..., help="nouveau titre"),
) -> None:
    """Renomme un chapitre."""
    conn = db.connexion()
    try:
        nom = logique.renommer(conn, ref, titre)
    except ErreurSaisie as exc:
        _echouer(exc)
    print(nom)


@app.command("rm")
def supprimer(
    ref: str = typer.Argument(..., help="reference du chapitre, par exemple m7"),
    force: bool = typer.Option(False, "--force", help="supprimer meme si le chapitre est reference"),
) -> None:
    """Supprime un chapitre. Refuse s'il est reference, sauf avec --force.

    Les lignes qui le referencent ne sont jamais detruites : leur chapitre passe
    a NULL (ON DELETE SET NULL).
    """
    conn = db.connexion()
    try:
        nom = logique.supprimer(conn, ref, force)
    except ErreurSaisie as exc:
        _echouer(exc)
    print(f"supprime : {nom}")


@app.command("import")
def importer(
    fichier: str = typer.Argument(..., help="fichier texte, une ligne `matiere;numero;titre`"),
) -> None:
    """Importe le programme d'un coup depuis un fichier `matiere;numero;titre`.

    Les lignes vides et celles commencant par `#` sont ignorees ; un chapitre
    deja present est mis a jour plutot que rejete, pour que l'import soit rejouable.
    """
    conn = db.connexion()
    try:
        bilan = logique.importer(conn, fichier)
    except ErreurSaisie as exc:
        _echouer(exc)
    problemes = bilan["problemes"]
    print(f"{bilan['ajoutes']} ajoutes, {bilan['majs']} mis a jour, {len(problemes)} ignores")
    if problemes:
        print("lignes ignorees :", file=sys.stderr)
        print("\n".join(problemes), file=sys.stderr)
        raise typer.Exit(1)
