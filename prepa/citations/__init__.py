"""Commandes `prepa cit`. Affichage seul : le metier est dans `logique.py`.

Ce module n'a aucune dependance lourde et n'appelle jamais le LLM : la seule
chargee au moment de l'export est `genanki`, par la bibliotheque `apkg`.
"""

from __future__ import annotations

import sys

import typer

from prepa import db
from prepa.citations import logique
from prepa.util import tableau

NOM_COMMANDE = "cit"

app = typer.Typer(
    no_args_is_help=True, rich_markup_mode=None,
    help="Citations de lecture : saisie manuelle, recherche par notion.",
)


def _echouer(exc) -> None:
    print(str(exc), file=sys.stderr)
    raise typer.Exit(1)


def _tronquer(texte: str, largeur: int) -> str:
    texte = " ".join((texte or "").split())
    return texte if len(texte) <= largeur else texte[: largeur - 1] + "…"


@app.command("add")
def ajouter(
    texte: str = typer.Argument(..., help="la citation, mot pour mot"),
    oeuvre: str = typer.Option(..., "--oeuvre", help="l'oeuvre d'ou elle vient"),
    notion: str = typer.Option(..., "--notion", help="la notion qu'elle sert"),
    auteur: str = typer.Option(None, "--auteur", help="l'auteur"),
    page: str = typer.Option(None, "--page", help="la page, pour pouvoir y revenir"),
    contre: str = typer.Option(None, "--contre", help="ce qu'on peut lui opposer"),
) -> None:
    """Enregistre une citation.

    Le `--contre` n'est pas decoratif : une citation qu'on ne sait pas retourner
    ne sert qu'a etre recitee.
    """
    conn = db.connexion()
    try:
        citation = logique.ajouter(conn, texte, oeuvre, notion, auteur, page, contre)
    except logique.ErreurCitation as exc:
        _echouer(exc)
    reference = " — ".join(p for p in (citation["auteur"], citation["oeuvre"]) if p)
    print(f"#{citation['id']}  [{citation['notion']}]  {reference}"
          + (f", p. {citation['page']}" if citation["page"] else ""))
    if not citation["contre_argument"]:
        print("  (aucun contre-argument : `--contre` quand tu en trouveras un)")


@app.command("find")
def trouver(
    terme: str = typer.Argument(..., help="une notion, une oeuvre, ou un mot du texte"),
    nombre: int = typer.Option(50, "-n", help="nombre de resultats"),
) -> None:
    """Cherche une citation. Les accents et les ligatures sont replies."""
    conn = db.connexion()
    try:
        resultats = logique.trouver(conn, terme, nombre)
    except logique.ErreurCitation as exc:
        _echouer(exc)
    if not resultats:
        print(f"aucune citation pour {terme!r}")
        return
    for citation in resultats:
        reference = " — ".join(p for p in (citation["auteur"], citation["oeuvre"]) if p)
        print(f"\n#{citation['id']}  [{citation['notion']}]  {reference}"
              + (f", p. {citation['page']}" if citation["page"] else ""))
        print(f"  « {citation['texte']} »")
        if citation["contre_argument"]:
            print(f"  contre : {citation['contre_argument']}")
    print(f"\n{len(resultats)} citation(s)")


@app.command("ls")
def lister(
    notion: str = typer.Option(None, "--notion", help="restreindre a une notion"),
    nombre: int = typer.Option(100, "-n", help="nombre de lignes"),
) -> None:
    """Liste les citations."""
    conn = db.connexion()
    citations = logique.lister(conn, notion, nombre)
    if not citations:
        print("aucune citation" + (f" pour la notion {notion!r}" if notion else ""))
        return
    print(tableau(
        ["id", "notion", "oeuvre", "page", "citation", "contre"],
        [[c["id"], c["notion"], _tronquer(c["oeuvre"], 22), c["page"] or "",
          _tronquer(c["texte"], 40), "oui" if c["contre_argument"] else ""]
         for c in citations],
    ))


@app.command("notions")
def notions() -> None:
    """Les notions couvertes, et celles qui manquent de contre-arguments."""
    conn = db.connexion()
    lignes = logique.notions(conn)
    if not lignes:
        print("aucune citation")
        return
    print(tableau(
        ["notion", "citations", "avec contre"],
        [[l["notion"], l["n"], l["avec_contre"] or 0] for l in lignes],
    ))


@app.command("export")
def exporter(
    deck: str = typer.Option("MPSI::Citations", "--deck", help="nom du deck"),
    sortie_fichier: str = typer.Option(..., "-o", "--sortie", help="fichier .apkg a ecrire"),
    notion: str = typer.Option(None, "--notion", help="restreindre a une notion"),
) -> None:
    """Ecrit un paquet Anki des citations."""
    conn = db.connexion()
    try:
        bilan = logique.exporter(conn, deck, sortie_fichier, notion)
    except logique.ErreurCitation as exc:
        _echouer(exc)
    print(f"{bilan['cartes']} citation(s) ecrites dans {bilan['chemin']} (deck {bilan['deck']})")


@app.command("rm")
def supprimer(
    citation_id: int = typer.Argument(..., metavar="ID", help="identifiant de la citation"),
    force: bool = typer.Option(False, "--force", help="ne pas demander confirmation"),
) -> None:
    """Supprime une citation et sa carte."""
    from prepa.util import confirmer

    conn = db.connexion()
    try:
        citation = logique.lister(conn, limite=10_000)
        cible = next((c for c in citation if c["id"] == citation_id), None)
        if cible is None:
            raise logique.ErreurCitation(f"aucune citation #{citation_id}")
        if not force and not confirmer(f"supprimer #{citation_id} « {_tronquer(cible['texte'], 50)} » ?"):
            print("abandon")
            return
        logique.supprimer(conn, citation_id)
    except logique.ErreurCitation as exc:
        _echouer(exc)
    print(f"#{citation_id} supprimee")
