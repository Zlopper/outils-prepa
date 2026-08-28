"""Ecriture des paquets Anki, et le verrou qui la garde.

Trois modules produisent des cartes — `anki` a partir de notes de cours,
`anglais` a partir d'articles, `citations` a partir de lectures. Ils ecrivent
tous par ici, et c'est deliberе : **le verrou d'export n'existe qu'en un seul
exemplaire**. Recopie dans trois modules, il aurait fini par diverger, et la
copie oubliee aurait ete celle qui laisse passer un brouillon.

La regle : une carte ne sort d'ici que si son statut vaut `validee`. Une carte
fausse apprise par coeur coute plus cher que celle qu'on n'a pas apprise, et
l'erreur ne se voit qu'au concours.

Ce fichier n'est pas un module metier : aucune commande, aucun statut de pivot.
C'est une bibliotheque, comme `db` ou `llm`.
"""

from __future__ import annotations

import zlib
from pathlib import Path

# Le seul statut exportable. Nomme une fois, lu partout : une liste de statuts
# autorises finirait par en accueillir un second « juste pour tester ».
STATUT_EXPORTABLE = "validee"

# Identifiant de modele Anki, fixe une fois pour toutes. Le changer ferait
# apparaitre toutes les cartes existantes comme un nouveau type de note.
MODELE_ANKI_ID = 1607392319


class ErreurExport(Exception):
    """L'ecriture du paquet a ete refusee. Message destine a l'utilisateur."""


def ecrire(deck: str, cartes: list[dict], chemin: str | Path) -> int:
    """Serialise des cartes validees en un paquet Anki. Retourne leur nombre.

    Verifie le statut de chaque carte avant d'ecrire quoi que ce soit : en cas
    d'intrus, rien n'est ecrit du tout. Le lot est refuse en bloc, pas filtre —
    filtrer silencieusement masquerait l'erreur de l'appelant.
    """
    if not deck or not deck.strip():
        raise ErreurExport("il faut nommer le deck, par exemple --deck 'MPSI::Maths'")
    if not cartes:
        raise ErreurExport("aucune carte a exporter")

    intrus = [c for c in cartes if c.get("statut") != STATUT_EXPORTABLE]
    if intrus:
        raise ErreurExport(
            f"refus d'exporter {len(intrus)} carte(s) non validee(s) : "
            f"statuts {sorted({c.get('statut') for c in intrus})}"
        )

    genanki = _genanki()
    modele = genanki.Model(
        MODELE_ANKI_ID, "prepa MPSI",
        fields=[{"name": "Recto"}, {"name": "Verso"}],
        templates=[{
            "name": "recto-verso",
            "qfmt": "{{Recto}}",
            "afmt": "{{FrontSide}}<hr id=answer>{{Verso}}",
        }],
    )
    paquet = genanki.Deck(id_deck(deck.strip()), deck.strip())
    for carte in cartes:
        note = genanki.Note(
            model=modele,
            fields=[carte["recto"], carte["verso"]],
            tags=[t for t in carte.get("tags", []) if t],
        )
        # Le guid stocke remplace celui que genanki calculerait : c'est lui qui
        # fait qu'un re-export met a jour la note au lieu de la dupliquer.
        note.guid = carte["guid"]
        paquet.add_note(note)

    chemin = Path(chemin)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    genanki.Package(paquet).write_to_file(str(chemin))
    return len(cartes)


def id_deck(deck: str) -> int:
    """Identifiant stable derive du nom : le meme nom vise toujours le meme deck."""
    return zlib.crc32(deck.encode("utf-8")) | (1 << 31)


def _genanki():
    try:
        import genanki
    except ImportError as exc:
        raise ErreurExport(
            "la bibliotheque `genanki` n'est pas installee\n"
            "  installe-la avec : pip install 'prepa[anki]'"
        ) from exc
    return genanki
