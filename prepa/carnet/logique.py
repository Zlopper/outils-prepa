"""Carnet d'erreurs : saisie, filtrage, statistiques. Aucun affichage.

L'agregation se fait en SQL et non en Python : la question « ou est-ce que je
saigne » se pose sur toute l'annee, et le croisement chapitre x type est
exactement ce qu'un GROUP BY sait faire.
"""

from __future__ import annotations

from prepa import db
from prepa.chapitres import logique as chapitres
from prepa.util import ErreurSaisie, parse_date, parse_duree, resoudre_prefixe

TYPES = ["calcul", "redaction", "methode", "cours", "etourderie"]
CONTEXTES = ["DS", "DM", "colle", "TD", "TP", "autre"]
AXES = ["chapitre", "type", "matiere", "contexte"]

REQUETE_LIGNE = (
    "SELECT e.*, c.matiere, c.numero FROM erreurs e"
    " LEFT JOIN chapitres c ON c.id = e.chapitre_id"
)


class ErreurCarnet(ErreurSaisie):
    """Erreur metier du module : message destine a l'utilisateur."""


# --- Requetes SQL, toutes regroupees ici ---------------------------------

def _inserer(conn, jour, chapitre_id, contexte, type_erreur, description, points):
    return conn.execute(
        "INSERT INTO erreurs (date, chapitre_id, contexte, type_erreur, description,"
        " points_perdus) VALUES (?, ?, ?, ?, ?, ?)",
        (jour, chapitre_id, contexte, type_erreur, description, points),
    ).lastrowid


def _selectionner(conn, conditions, params, nombre):
    sql = f"{REQUETE_LIGNE} WHERE {' AND '.join(conditions)} ORDER BY e.date DESC, e.id DESC"
    if nombre and nombre > 0:
        sql += " LIMIT ?"
        params = [*params, nombre]
    return db.lignes(conn, sql, params)


def _par_id(conn, identifiant):
    return db.une_ligne(conn, f"{REQUETE_LIGNE} WHERE e.id = ?", (identifiant,))


def _supprimer(conn, identifiant):
    conn.execute("DELETE FROM erreurs WHERE id = ?", (identifiant,))


# Les noms de types viennent d'une constante du module, jamais de la saisie :
# leur interpolation dans le SQL est sans risque.
def _colonnes_types() -> str:
    return ", ".join(
        f"SUM(CASE WHEN e.type_erreur = '{t}' THEN 1 ELSE 0 END) AS {t}" for t in TYPES
    )


def _croisement(conn, debut):
    return db.lignes(
        conn,
        "SELECT c.matiere, c.numero, c.titre,"
        f" {_colonnes_types()},"
        " COUNT(*) AS total, ROUND(SUM(e.points_perdus), 2) AS points"
        " FROM erreurs e LEFT JOIN chapitres c ON c.id = e.chapitre_id"
        " WHERE e.date >= ?"
        " GROUP BY e.chapitre_id"
        " ORDER BY points DESC, total DESC",
        (debut,),
    )


def _croisement_totaux(conn, debut):
    return db.une_ligne(
        conn,
        f"SELECT {_colonnes_types()}, COUNT(*) AS total,"
        " ROUND(SUM(e.points_perdus), 2) AS points"
        " FROM erreurs e WHERE e.date >= ?",
        (debut,),
    )


def _par_axe(conn, debut, axe):
    expressions = {
        "chapitre": (
            "COALESCE(c.matiere || ' ' || c.numero || ' ' || c.titre, '(sans chapitre)')",
            "LEFT JOIN chapitres c ON c.id = e.chapitre_id",
        ),
        "type": ("e.type_erreur", ""),
        "matiere": (
            "COALESCE(c.matiere, '(sans chapitre)')",
            "LEFT JOIN chapitres c ON c.id = e.chapitre_id",
        ),
        "contexte": ("e.contexte", ""),
    }
    expression, jointure = expressions[axe]
    return db.lignes(
        conn,
        f"SELECT {expression} AS cle, COUNT(*) AS nb,"
        " ROUND(SUM(e.points_perdus), 2) AS points"
        f" FROM erreurs e {jointure} WHERE e.date >= ?"
        " GROUP BY cle ORDER BY points DESC, nb DESC",
        (debut,),
    )


# --- Ecriture ------------------------------------------------------------

def ajouter(conn, chap, type_erreur, description, points=0.0, contexte="autre",
            date=None) -> dict:
    """Note une erreur.

    L'ordre des controles est celui de la saisie : chapitre, type, contexte,
    date, points. Une commande qui se trompe sur deux champs signale toujours
    le premier.
    """
    chapitre_id = chapitres.exiger(conn, chap, obligatoire=False)
    nom_type = resoudre_prefixe(type_erreur, TYPES, "type d'erreur")
    nom_contexte = resoudre_prefixe(contexte, CONTEXTES, "contexte")
    jour = parse_date(date)
    if points < 0:
        raise ErreurCarnet("les points perdus ne peuvent pas etre negatifs")
    identifiant = _inserer(
        conn, jour.isoformat(), chapitre_id, nom_contexte, nom_type,
        description.strip(), points,
    )
    return {
        "id": identifiant,
        "date": jour.isoformat(),
        "chapitre_id": chapitre_id,
        "reference": chapitres.libelle(conn, chapitre_id) or "-",
        "type_erreur": nom_type,
        "contexte": nom_contexte,
        "points_perdus": points,
    }


def par_id(conn, identifiant: int) -> dict | None:
    ligne = _par_id(conn, identifiant)
    return dict(ligne) if ligne else None


def supprimer(conn, identifiant: int) -> None:
    _supprimer(conn, identifiant)


# --- Lecture -------------------------------------------------------------

def lister(conn, depuis=None, chap=None, type_erreur=None, contexte=None,
           nombre=20) -> list[dict]:
    """Les erreurs, de la plus recente a la plus ancienne."""
    conditions = ["e.date >= ?"]
    params: list[object] = [parse_duree(depuis).isoformat()]
    if chap:
        conditions.append("e.chapitre_id = ?")
        params.append(chapitres.exiger(conn, chap))
    if type_erreur:
        conditions.append("e.type_erreur = ?")
        params.append(resoudre_prefixe(type_erreur, TYPES, "type d'erreur"))
    if contexte:
        conditions.append("e.contexte = ?")
        params.append(resoudre_prefixe(contexte, CONTEXTES, "contexte"))
    return [dict(l) for l in _selectionner(conn, conditions, params, nombre)]


def statistiques(conn, depuis=None, par=None) -> dict:
    """Ou est-ce que je saigne.

    Sans axe, retourne le croisement chapitre x type. Avec un axe, le total par
    chapitre, type, matiere ou contexte. Le resultat porte `axe` pour que
    l'appelant sache lequel des deux il tient.
    """
    debut = parse_duree(depuis).isoformat()
    if par:
        axe = resoudre_prefixe(par, AXES, "axe")
        lignes = [dict(l) for l in _par_axe(conn, debut, axe)]
        return {
            "axe": axe,
            "lignes": lignes,
            "total_nb": sum(l["nb"] for l in lignes),
            "total_points": round(sum(l["points"] for l in lignes), 2),
        }
    lignes = [dict(l) for l in _croisement(conn, debut)]
    totaux = _croisement_totaux(conn, debut)
    return {
        "axe": None,
        "types": list(TYPES),
        "lignes": lignes,
        "totaux": dict(totaux) if totaux else None,
    }
