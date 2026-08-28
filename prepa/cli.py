"""Racine Typer et montage dynamique des modules.

Un module absent (fichier supprime) est simplement absent du CLI : rien d'autre
ne casse. C'est le contrat de suppression.
"""

from __future__ import annotations

import importlib
import os
import sys

import typer

from prepa import db

MODULES = ["chapitres", "carnet", "colles", "indexation", "calcul", "anki",
           "anglais", "citations", "web"]

app = typer.Typer(
    no_args_is_help=True,
    add_completion=False,
    rich_markup_mode=None,  # aide en texte brut : plus lisible en terminal, et ~75 ms de moins
    help="Outil personnel d'assistance MPSI.",
)


@app.callback()
def racine() -> None:
    """Outil personnel d'assistance MPSI.

    Ce rappel vide garantit que la racine reste un groupe de commandes meme
    quand un seul module est monte : sans lui, Typer replierait le CLI sur
    cette unique commande.
    """


@app.command()
def init() -> None:
    """Cree la base et applique les migrations en attente."""
    try:
        conn = db.connexion()
    except db.ErreurMigration as exc:
        print(str(exc), file=sys.stderr)
        raise typer.Exit(1) from exc
    print(f"base : {db.chemin_base()} (version {db.version(conn)})")


@app.command()
def cout() -> None:
    """Ce que les appels au modele ont coute jusqu'ici.

    Un etat, pas un suivi : aucun historique, aucune tendance, aucun objectif.
    La question a laquelle cette commande repond est « combien ai-je depense »,
    et rien d'autre.
    """
    try:
        from prepa import llm
    except ImportError:
        print("le module `prepa.llm` est absent : aucun appel n'a pu avoir lieu")
        return
    from prepa.util import tableau

    conn = db.connexion()
    if not db.table_existe(conn, "llm_appels"):
        print("aucun appel enregistre")
        return
    resume = llm.resume_cout(conn)
    if not resume["appels"]:
        print("aucun appel enregistre")
        return

    corps = [
        [
            d["operation"], d["modele"], d["appels"], d["reseau"], d["caches"] or 0,
            d["tokens_in"], d["tokens_out"], f"{d['centimes']:.1f}",
        ]
        for d in resume["operations"]
    ]
    print(tableau(
        ["operation", "modele", "appels", "reseau", "cache", "tok_in", "tok_out", "centimes"],
        corps,
    ))
    euros = resume["centimes"] / 100
    print(
        f"\ntotal : {resume['appels']} appels dont {resume['caches']} servis par le cache"
        f"  |  {resume['tokens_in']} + {resume['tokens_out']} tokens"
        f"  |  {resume['centimes']:.1f} centimes" + (f" ({euros:.2f} $)" if euros >= 1 else "")
    )


def monter_modules() -> None:
    """Monte les modules metier disponibles sous leur nom de commande."""
    for nom in MODULES:
        try:
            module = importlib.import_module(f"prepa.{nom}")
        except ImportError:
            # Module supprime ou dependance optionnelle absente : on continue.
            # PREPA_DEBUG=1 remonte l'erreur, pour ne pas masquer une vraie panne.
            if os.environ.get("PREPA_DEBUG"):
                raise
            continue
        app.add_typer(module.app, name=module.NOM_COMMANDE)


monter_modules()
