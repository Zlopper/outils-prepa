"""Entrainement au calcul mental chronometre.

Ce fichier est importe au demarrage du CLI : il ne doit charger ni sympy, ni le
moteur, ni les templates. Tout cela arrive a l'interieur des commandes.
"""

from __future__ import annotations

import sys

import typer

NOM_COMMANDE = "calcul"

app = typer.Typer(
    no_args_is_help=True,
    rich_markup_mode=None,
    help="Entrainement au calcul : tirage pondere, correction par sympy.",
)


@app.command("entrainer")
def entrainer(
    nombre: int = typer.Option(10, "-n", help="nombre de questions"),
    famille: str = typer.Option(None, "--famille", help="se limiter a une famille"),
    template: str = typer.Option(None, "--template", help="se limiter a un template"),
    graine: int = typer.Option(None, "--seed", help="rejouer exactement la meme serie"),
) -> None:
    """Lance une serie chronometree. `?` passe la question, `q` arrete."""
    moteur = _moteur()

    try:
        moteur.session(nombre=nombre, famille=famille, template=template, graine=graine)
    except moteur.ErreurCalcul as exc:
        print(str(exc), file=sys.stderr)
        raise typer.Exit(1) from exc


@app.command("familles")
def familles(
    detail: bool = typer.Option(False, "--detail", help="detailler template par template"),
) -> None:
    """Liste les familles avec le poids que la formule de tirage leur donne aujourd'hui."""
    _moteur().afficher_poids(detail=detail)


def _moteur():
    """Charge le moteur — et donc sympy — seulement quand une commande s'execute."""
    try:
        from prepa.calcul import moteur
    except ImportError as exc:   # sympy absent : on explique au lieu de planter
        print(
            f"le module calcul a besoin de sympy ({exc}).\n"
            "  installer : pip install -e \".[index,dev]\"",
            file=sys.stderr,
        )
        raise typer.Exit(1) from exc
    return moteur
