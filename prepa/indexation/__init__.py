"""Commandes `prepa index`. Affichage seul : le metier est dans `logique.py`."""

from __future__ import annotations

import sys
from pathlib import Path

import typer

from prepa import chapitres, db
from prepa.indexation import logique
from prepa.indexation.logique import (          # noqa: F401 - surface publique
    CONTENU_MAX,
    EXTENSIONS_TEXTE,
    TAILLE_MAX,
    TYPES_DOC,
    extraire_texte,
    fts_disponible,
    indexer,
    parse_nom,
    proposer_nom,
    rechercher,
)
from prepa.util import ErreurSaisie, tableau

NOM_COMMANDE = "index"

app = typer.Typer(no_args_is_help=True, rich_markup_mode=None, help="Index des documents.")


@app.command("scan")
def commande_scan(
    dossier: str = typer.Argument(..., help="dossier a parcourir, recursivement"),
    force: bool = typer.Option(False, "--force", help="reindexer meme les fichiers inchanges"),
) -> None:
    """Indexe un dossier. Incremental : seuls les fichiers modifies sont relus."""
    racine = Path(dossier).expanduser()
    if not racine.is_dir():
        print(f"dossier introuvable : {dossier}", file=sys.stderr)
        raise typer.Exit(1)
    conn = db.connexion()
    bilan = logique.indexer(conn, racine, force=force)
    print(
        f"{bilan['nouveaux']} nouveaux, {bilan['maj']} mis a jour, "
        f"{bilan['inchanges']} inchanges, {bilan['sans_contenu']} sans contenu"
    )
    if bilan["sans_outil"]:
        sys.stdout.flush()   # l'avertissement doit rester apres le bilan, meme en pipe
        print(
            f"avertissement : {bilan['sans_outil']} PDF indexes sans leur texte "
            "(installer l'extra : pip install -e \".[index]\")",
            file=sys.stderr,
        )


@app.command("find")
def commande_find(
    requete: str = typer.Argument(..., help="mots a chercher dans le contenu et les noms"),
    matiere: str = typer.Option(None, "--matiere", help="restreindre a une matiere"),
    type_doc: str = typer.Option(None, "--type", help="DS, DM, TD, TP, colle, cours, corrige"),
    chap: str = typer.Option(None, "--chap", help="restreindre a un chapitre, par exemple m7"),
    nombre: int = typer.Option(20, "-n", help="nombre de resultats"),
    sans_fts: bool = typer.Option(False, "--sans-fts", help="forcer la recherche LIKE"),
) -> None:
    """Cherche un document par son contenu ou son nom."""
    conn = db.connexion()
    try:
        nom_matiere = chapitres.resoudre_matiere(matiere) if matiere else None
        nom_type = logique.resoudre_type(type_doc) if type_doc else None
    except ErreurSaisie as exc:
        print(str(exc), file=sys.stderr)
        raise typer.Exit(1) from exc
    chapitre_id = chapitres.exiger_ref(conn, chap) if chap else None
    resultats = logique.rechercher(
        conn, requete, nom_matiere, nom_type, chapitre_id, nombre,
        fts=False if sans_fts else None,
    )
    if not resultats:
        print("aucun resultat")
        raise typer.Exit(1)
    print(
        tableau(
            ["matiere", "type", "num", "chap", "chemin"],
            [
                [
                    r["matiere"] or "",
                    r["type_doc"] or "",
                    r["numero"] if r["numero"] is not None else "",
                    (chapitres.libelle(conn, r["chapitre_id"]) or "").split(" ")[0],
                    r["chemin"],
                ]
                for r in resultats
            ],
            droite={2},
        )
    )


@app.command("reconstruire")
def commande_reconstruire() -> None:
    """Reconstruit l'index plein texte, s'il a derive de la table de contenu."""
    conn = db.connexion()
    bilan = logique.reconstruire(conn)
    if not bilan["fts"]:
        print("pas d'index plein texte sur cette base : la recherche utilise deja LIKE")
        return
    print(f"index plein texte reconstruit sur {bilan['documents']} documents")


@app.command("verifier")
def commande_verifier(
    dossier: str = typer.Argument(..., help="dossier a verifier"),
) -> None:
    """Liste les fichiers hors convention et propose un nom conforme."""
    racine = Path(dossier).expanduser()
    if not racine.is_dir():
        print(f"dossier introuvable : {dossier}", file=sys.stderr)
        raise typer.Exit(1)
    lignes = logique.hors_convention(racine)
    if not lignes:
        print("tous les fichiers respectent la convention")
        return
    print(tableau(["fichier", "proposition"], [list(l) for l in lignes]))
    print(f"{len(lignes)} fichiers hors convention", file=sys.stderr)
