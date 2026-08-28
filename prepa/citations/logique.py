"""Citations de lecture : saisie manuelle, recherche par notion, export.

**Aucun appel LLM, nulle part dans ce module.** C'est la lecture de
l'utilisateur, pas celle d'une machine : une citation approximative placee dans
une dissertation est une faute que le correcteur voit et que l'etudiant ne peut
pas defendre. Le module ne fabrique rien, il range.

Le contre-argument est un champ de premiere classe et non une note libre : une
citation qu'on ne sait pas retourner ne sert qu'a etre recitee, et une
dissertation qui recite ne va pas loin.

La recherche replie les accents et les ligatures : « oeuvre » trouve « œuvre ».
Aucun affichage ici : les fonctions retournent des donnees.
"""

from __future__ import annotations

import uuid

from prepa import apkg, db
from prepa.util import normaliser

TYPE_CARTE = "citation"

# Les cartes de citation naissent validees : leur texte a ete tape a la main,
# donc la relecture a eu lieu au moment de la saisie. C'est la difference de
# fond avec les cartes du LLM, qui n'ont ete relues par personne.
STATUT_INITIAL = apkg.STATUT_EXPORTABLE


class ErreurCitation(Exception):
    """Erreur metier du module : message destine a l'utilisateur."""


# --- Requetes SQL, toutes regroupees ici ---------------------------------

def _inserer(conn, champs):
    return conn.execute(
        "INSERT INTO citations (texte, texte_sa, oeuvre, oeuvre_sa, auteur, page,"
        " notion, notion_sa, contre_argument, carte_id)"
        " VALUES (:texte, :texte_sa, :oeuvre, :oeuvre_sa, :auteur, :page,"
        " :notion, :notion_sa, :contre_argument, :carte_id)",
        champs,
    ).lastrowid


def _inserer_carte(conn, guid, recto, verso):
    return conn.execute(
        "INSERT INTO cartes (guid, type_carte, recto, verso, statut, valide_le)"
        " VALUES (?, ?, ?, ?, ?, datetime('now'))",
        (guid, TYPE_CARTE, recto, verso, STATUT_INITIAL),
    ).lastrowid


def _par_id(conn, citation_id):
    return db.une_ligne(conn, "SELECT * FROM citations WHERE id = ?", (citation_id,))


def _rechercher(conn, terme_sa, limite):
    motif = f"%{terme_sa}%"
    return db.lignes(
        conn,
        "SELECT * FROM citations WHERE notion_sa LIKE ? OR oeuvre_sa LIKE ?"
        " OR texte_sa LIKE ? ORDER BY notion_sa, id LIMIT ?",
        (motif, motif, motif, limite),
    )


def _toutes(conn, notion_sa=None, limite=100):
    if notion_sa:
        return db.lignes(
            conn, "SELECT * FROM citations WHERE notion_sa = ? ORDER BY id LIMIT ?",
            (notion_sa, limite),
        )
    return db.lignes(conn, "SELECT * FROM citations ORDER BY notion_sa, id LIMIT ?", (limite,))


def _notions(conn):
    return db.lignes(
        conn,
        "SELECT notion, COUNT(*) AS n, SUM(contre_argument IS NOT NULL) AS avec_contre"
        " FROM citations GROUP BY notion_sa ORDER BY n DESC, notion",
    )


def _cartes_a_exporter(conn, notion_sa=None):
    sql = (
        "SELECT c.* FROM cartes c JOIN citations t ON t.carte_id = c.id"
        " WHERE c.statut = ?"
    )
    params = [apkg.STATUT_EXPORTABLE]
    if notion_sa:
        sql += " AND t.notion_sa = ?"
        params.append(notion_sa)
    return db.lignes(conn, sql + " ORDER BY c.id", params)


def _marquer_exportees(conn, ids):
    clause, params = db.clause_in("id", ids)
    conn.execute(f"UPDATE cartes SET statut = 'exportee' WHERE {clause}", params)


def _supprimer(conn, citation_id, carte_id):
    conn.execute("DELETE FROM citations WHERE id = ?", (citation_id,))
    if carte_id is not None:
        conn.execute("DELETE FROM cartes WHERE id = ?", (carte_id,))


# --- Saisie --------------------------------------------------------------

def ajouter(conn, texte, oeuvre, notion, auteur=None, page=None, contre=None) -> dict:
    """Enregistre une citation et la carte correspondante."""
    texte = (texte or "").strip()
    oeuvre = (oeuvre or "").strip()
    notion = (notion or "").strip()
    if not texte:
        raise ErreurCitation("le texte de la citation est vide")
    if not oeuvre:
        raise ErreurCitation("il faut nommer l'oeuvre : --oeuvre")
    if not notion:
        raise ErreurCitation("il faut nommer la notion : --notion")

    carte_id = _inserer_carte(conn, str(uuid.uuid4()), *_faces(texte, oeuvre, auteur, page, contre))
    citation_id = _inserer(conn, {
        "texte": texte, "texte_sa": normaliser(texte),
        "oeuvre": oeuvre, "oeuvre_sa": normaliser(oeuvre),
        "auteur": (auteur or "").strip() or None,
        "page": (page or "").strip() or None,
        "notion": notion, "notion_sa": normaliser(notion),
        "contre_argument": (contre or "").strip() or None,
        "carte_id": carte_id,
    })
    return dict(_par_id(conn, citation_id))


def _faces(texte, oeuvre, auteur, page, contre) -> tuple[str, str]:
    """Recto et verso de la carte.

    Le recto demande la citation a partir de sa reference : c'est le sens utile
    en dissertation, ou l'on part d'une idee et l'on cherche quoi citer.
    """
    reference = " — ".join(p for p in (auteur, oeuvre) if p)
    recto = f"{reference}" + (f", p. {page}" if page else "")
    verso = f"« {texte} »"
    if contre:
        verso += f"\n\n<b>Contre :</b> {contre}"
    return recto, verso


def supprimer(conn, citation_id: int) -> dict:
    ligne = _par_id(conn, citation_id)
    if ligne is None:
        raise ErreurCitation(f"aucune citation #{citation_id}")
    citation = dict(ligne)
    _supprimer(conn, citation_id, citation["carte_id"])
    return citation


# --- Lecture -------------------------------------------------------------

def trouver(conn, terme: str, limite: int = 50) -> list[dict]:
    """Cherche dans la notion, l'oeuvre et le texte, accents replies."""
    terme = (terme or "").strip()
    if not terme:
        raise ErreurCitation("il faut donner un terme a chercher")
    return [dict(l) for l in _rechercher(conn, normaliser(terme), limite)]


def lister(conn, notion: str | None = None, limite: int = 100) -> list[dict]:
    return [dict(l) for l in _toutes(conn, normaliser(notion) if notion else None, limite)]


def notions(conn) -> list[dict]:
    """Les notions couvertes, et combien ont un contre-argument."""
    return [dict(l) for l in _notions(conn)]


# --- Export --------------------------------------------------------------

def exporter(conn, deck: str, chemin, notion: str | None = None) -> dict:
    """Ecrit un paquet des cartes de citation validees.

    Comme partout ailleurs, cette fonction va chercher les cartes elle-meme et
    ne prend aucune carte en parametre : le verrou d'`apkg` est le meme pour
    les trois modules.
    """
    cartes = [dict(l) for l in _cartes_a_exporter(conn, normaliser(notion) if notion else None)]
    if not cartes:
        raise ErreurCitation(
            "aucune citation a exporter"
            + (f" pour la notion {notion!r}" if notion else "")
            + "\n  ajoute-en avec `prepa cit add`"
        )
    for carte in cartes:
        carte["tags"] = [TYPE_CARTE]
    try:
        nombre = apkg.ecrire(deck, cartes, chemin)
    except apkg.ErreurExport as exc:
        raise ErreurCitation(str(exc)) from exc
    _marquer_exportees(conn, [c["id"] for c in cartes])
    return {"deck": deck.strip(), "chemin": str(chemin), "cartes": nombre}
