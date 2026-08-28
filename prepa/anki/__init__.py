"""Commandes `prepa anki`. Affichage seul : le metier est dans `logique.py`.

Les imports de tete sont volontairement limites a ce qui est deja charge par le
CLI de toute facon : typer, le pivot et ses deux utilitaires. Ils y sont — et
non differes dans le corps des commandes — pour que la dependance au pivot soit
reelle : supprimer `chapitres.py` doit faire disparaitre `anki` du CLI, pas le
laisser monte pour qu'il echoue a la premiere commande.

`genanki` et `anthropic` sont les seules dependances lourdes, et elles sont
chargees par `logique.py` au moment de s'en servir, jamais au demarrage.
"""

from __future__ import annotations

import sys

import typer

from prepa import chapitres, db
from prepa.anki import logique
from prepa.util import ErreurSaisie, tableau

NOM_COMMANDE = "anki"

app = typer.Typer(
    no_args_is_help=True, rich_markup_mode=None,
    help="Cartes Anki : proposition par le LLM, validation manuelle, export.",
)


def _echouer(exc) -> None:
    print(str(exc), file=sys.stderr)
    raise typer.Exit(1)


@app.command("proposer")
def proposer(
    notes: str = typer.Argument(..., help="fichier de notes markdown"),
    chap: str = typer.Option(None, "--chap", help="chapitre concerne, par exemple m7"),
    oui: bool = typer.Option(False, "--oui", help="accepter un envoi au-dela du seuil"),
) -> None:
    """Decoupe des notes en cartes, inserees en brouillon.

    Rien n'est exporte : les cartes attendent `prepa anki valider`.
    """
    conn = db.connexion()
    try:
        chapitre_id = chapitres.exiger_ref(conn, chap, obligatoire=False)
        contexte = chapitres.libelle(conn, chapitre_id) if chapitre_id else ""
        cartes = logique.proposer(
            conn, notes, chapitre_id, contexte=contexte, oui=oui, sortie=print
        )
    except (logique.ErreurAnki, ErreurSaisie) as exc:
        _echouer(exc)

    if not cartes:
        print("aucune carte proposee pour ces notes")
        return
    for carte in cartes:
        print(f"#{carte['id']}  {carte['type_carte']}")
        print(f"  recto : {carte['recto']}")
        print(f"  verso : {carte['verso']}")
    print(
        f"\n{len(cartes)} carte{'s' if len(cartes) > 1 else ''} en brouillon."
        "\nvalide-les avec `prepa anki valider` : rien ne s'exporte avant."
    )


@app.command("valider")
def valider(
    chap: str = typer.Option(None, "--chap", help="restreindre a un chapitre"),
) -> None:
    """Passe les brouillons en revue, un par un. Reprenable a tout moment."""
    conn = db.connexion()
    try:
        chapitre_id = chapitres.exiger_ref(conn, chap, obligatoire=False)
        bilan = logique.valider(conn, chapitre_id, entree=input, sortie=print)
    except (logique.ErreurAnki, ErreurSaisie) as exc:
        _echouer(exc)

    if not any(bilan.values()):
        print("aucun brouillon a valider")
        return
    print(
        f"\n{bilan['validee']} validees, {bilan['rejetee']} rejetees, "
        f"{bilan['editee']} editions, {bilan['passe']} passees"
    )
    restants = logique.compter(conn)["brouillon"]
    if restants:
        print(f"{restants} brouillon(s) restant(s) : relance pour reprendre.")


@app.command("export")
def exporter(
    deck: str = typer.Option(..., "--deck", help="nom du deck, par exemple 'MPSI::Maths'"),
    sortie_fichier: str = typer.Option(..., "-o", "--sortie", help="fichier .apkg a ecrire"),
    chap: str = typer.Option(None, "--chap", help="restreindre a un chapitre"),
) -> None:
    """Ecrit un paquet Anki des cartes validees, et d'elles seules."""
    conn = db.connexion()
    try:
        chapitre_id = chapitres.exiger_ref(conn, chap, obligatoire=False)
        bilan = logique.exporter(conn, deck, sortie_fichier, chapitre_id)
    except (logique.ErreurAnki, ErreurSaisie) as exc:
        _echouer(exc)
    print(f"{bilan['cartes']} carte(s) ecrites dans {bilan['chemin']} (deck {bilan['deck']})")


@app.command("ls")
def lister(
    statut: str = typer.Option(None, "--statut", help="brouillon, validee, rejetee, exportee"),
    chap: str = typer.Option(None, "--chap", help="restreindre a un chapitre"),
) -> None:
    """Liste les cartes."""
    conn = db.connexion()
    try:
        chapitre_id = chapitres.exiger_ref(conn, chap, obligatoire=False)
        cartes = logique.lister(conn, statut, chapitre_id)
    except (logique.ErreurAnki, ErreurSaisie) as exc:
        _echouer(exc)

    if not cartes:
        print("aucune carte" + (f" au statut {statut}" if statut else ""))
        return
    entetes = ["id", "statut", "type", "chap", "recto"]
    corps = [
        [
            carte["id"], carte["statut"], carte["type_carte"],
            logique.etiquette_chapitre(carte), _tronquer(carte["recto"], 48),
        ]
        for carte in cartes
    ]
    print(tableau(entetes, corps))
    compte = logique.compter(conn)
    print("\n" + "  ".join(f"{nom} {compte[nom]}" for nom in logique.STATUTS if compte[nom]))


def _tronquer(texte: str, largeur: int) -> str:
    texte = " ".join(texte.split())
    return texte if len(texte) <= largeur else texte[: largeur - 1] + "…"
