"""Commandes `prepa anglais`. Affichage seul : le metier est dans `logique.py`.

Les imports de tete se limitent a ce que le CLI charge de toute facon. La seule
dependance lourde du module, `feedparser`, est chargee par `logique.py` au
moment de recuperer les flux — jamais au demarrage.
"""

from __future__ import annotations

import sys

import typer

from prepa import db
from prepa.anglais import logique

NOM_COMMANDE = "anglais"

app = typer.Typer(
    no_args_is_help=True, rich_markup_mode=None,
    help="Digest de presse anglophone : vocabulaire et faits chiffres.",
)


def _echouer(exc) -> None:
    print(str(exc), file=sys.stderr)
    raise typer.Exit(1)


@app.command("digest")
def digest(
    semaine: str = typer.Option(None, "--semaine", help="par defaut : la semaine courante"),
    nombre: int = typer.Option(logique.ARTICLES_PAR_DIGEST, "-n", help="nombre d'articles"),
    dossier: str = typer.Option(None, "-o", "--dossier", help="ou ecrire la fiche"),
    oui: bool = typer.Option(False, "--oui", help="accepter un envoi au-dela du seuil"),
) -> None:
    """Fabrique la fiche de la semaine a partir des flux configures.

    Les cartes de vocabulaire naissent en brouillon : elles passent par
    `prepa anki valider` puis `prepa anki export`, comme toutes les autres.
    """
    conn = db.connexion()
    try:
        bilan = logique.produire(conn, semaine, nombre, oui=oui, dossier=dossier, sortie=print)
    except logique.ErreurAnglais as exc:
        _echouer(exc)

    print(f"\nsemaine {bilan['semaine']} — {len(bilan['articles'])} article(s)")
    for article in bilan["articles"]:
        print(f"  {article['source']} : {article['titre'][:60]}  (+{article['mots']} mots)")
    print(
        f"\n{bilan['mots']} mot(s) de vocabulaire, {bilan['deja_vus']} deja vu(s) et ignore(s), "
        f"{bilan['faits']} fait(s) chiffre(s)"
    )
    print(f"fiche : {bilan['fiche']}")
    if bilan["mots"]:
        print(
            f"{bilan['mots']} carte(s) en brouillon : valide-les avec `prepa anki valider`,"
            "\nrien ne s'exporte avant."
        )


@app.command("ls")
def lister() -> None:
    """Liste les digests produits."""
    from prepa.util import tableau

    conn = db.connexion()
    digests = logique.lister(conn)
    if not digests:
        print("aucun digest")
        return
    print(tableau(
        ["semaine", "genere_le", "articles", "fiche"],
        [[d["semaine"], (d["genere_le"] or "")[:10], d["articles"], d["chemin_md"] or ""]
         for d in digests],
    ))


@app.command("vocab")
def vocabulaire(
    nombre: int = typer.Option(30, "-n", help="nombre de mots"),
) -> None:
    """Le vocabulaire deja rencontre. Un mot vu ne sera pas represente."""
    from prepa.util import tableau

    conn = db.connexion()
    mots = logique.vocabulaire_vu(conn, nombre)
    if not mots:
        print("aucun vocabulaire enregistre")
        return
    print(tableau(
        ["terme", "traduction", "statut"],
        [[m["affichage"], (m["traduction"] or "")[:44], m["statut"] or "—"] for m in mots],
    ))
    print(f"\n{len(mots)} mot(s) affiche(s)")


@app.command("fiche")
def refaire_fiche(
    semaine: str = typer.Argument(..., help="par exemple 2026-W38"),
    dossier: str = typer.Option(None, "-o", "--dossier", help="ou ecrire la fiche"),
) -> None:
    """Reecrit la fiche markdown d'un digest deja produit, sans rien rappeler."""
    conn = db.connexion()
    try:
        digest_existant = logique.digest_de(conn, semaine)
        if digest_existant is None:
            raise logique.ErreurAnglais(f"aucun digest pour la semaine {semaine}")
        chemin = logique.ecrire_fiche(conn, digest_existant["id"], semaine, dossier)
    except logique.ErreurAnglais as exc:
        _echouer(exc)
    print(f"fiche : {chemin}")
