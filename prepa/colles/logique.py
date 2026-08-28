"""Colles : ce qui est tombe, chez qui, et ce qui revient. Aucun affichage.

`themes` est la raison d'etre du module : les colleurs se repetent. Le
regroupement est purement textuel (minuscules, sans accents, sans ponctuation,
mots vides retires) puis par chapitre quand il est renseigne. Aucun LLM, aucun
clustering semantique : deux formulations eloignees ne se regroupent pas, et
c'est assume.
"""

from __future__ import annotations

import re
from collections import defaultdict

from prepa import db
from prepa.chapitres import logique as chapitres
from prepa.util import ErreurSaisie, normaliser, parse_date, parse_duree

# Mots vides francais frequents dans un intitule de colle.
MOTS_VIDES = {
    "a", "au", "aux", "avec", "ce", "ces", "cet", "cette", "d", "dans", "de",
    "des", "du", "en", "et", "eux", "il", "je", "l", "la", "le", "les", "leur",
    "lui", "ma", "mais", "me", "mes", "mon", "n", "ne", "nos", "notre", "nous",
    "on", "ou", "par", "pas", "pour", "qu", "que", "qui", "sa", "sans", "se",
    "ses", "son", "sur", "ta", "te", "tes", "ton", "tu", "un", "une", "vos",
    "votre", "vous", "y", "est", "sont", "etre", "avoir", "exercice", "exo",
    "question", "sujet",
}
MOTIF_NON_MOT = re.compile(r"[^a-z0-9]+")

REQUETE_LIGNE = (
    "SELECT k.*, c.matiere AS chap_matiere, c.numero AS chap_numero FROM colles k"
    " LEFT JOIN chapitres c ON c.id = k.chapitre_id"
)


class ErreurColle(ErreurSaisie):
    """Erreur metier du module : message destine a l'utilisateur."""


# --- Requetes SQL, toutes regroupees ici ---------------------------------

def _matiere_du_chapitre(conn, chapitre_id):
    return db.une_ligne(conn, "SELECT matiere FROM chapitres WHERE id = ?", (chapitre_id,))


def _inserer(conn, jour, colleur, matiere, chapitre_id, sujet, blocage, note):
    return conn.execute(
        "INSERT INTO colles (date, colleur, matiere, chapitre_id, sujet, blocage, note)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (jour, colleur, matiere, chapitre_id, sujet, blocage, note),
    ).lastrowid


def _selectionner(conn, conditions, params, nombre):
    sql = f"{REQUETE_LIGNE} WHERE {' AND '.join(conditions)} ORDER BY k.date DESC, k.id DESC"
    if nombre and nombre > 0:
        sql += " LIMIT ?"
        params = [*params, nombre]
    return db.lignes(conn, sql, params)


def _par_id(conn, identifiant):
    return db.une_ligne(conn, f"{REQUETE_LIGNE} WHERE k.id = ?", (identifiant,))


def _supprimer(conn, identifiant):
    conn.execute("DELETE FROM colles WHERE id = ?", (identifiant,))


def _pour_themes(conn, conditions, params):
    return db.lignes(
        conn,
        f"SELECT k.* FROM colles k WHERE {' AND '.join(conditions)} ORDER BY k.colleur, k.date",
        params,
    )


# --- Resolution ----------------------------------------------------------

def resoudre_matiere_ou_chapitre(conn, saisie: str) -> tuple[str, int | None]:
    """Interprete le second argument positionnel de `colles add`.

    Il vaut soit une matiere (`maths`, `phys`), soit une reference de chapitre
    (`m7`, un id, un titre) dont la matiere est alors deduite. La matiere est
    essayee en premier : sans cela, un chapitre dont le titre contient
    « maths » capturerait la forme historique `colles add Dupont maths "..."`,
    et le rattachement se ferait en silence.
    """
    try:
        return chapitres.resoudre_matiere(saisie), None
    except ErreurSaisie:
        pass
    chapitre_id = chapitres.resoudre_ref(conn, saisie)   # peut lever RefAmbigue
    if chapitre_id is None:
        raise ErreurColle(
            f"{saisie!r} n'est ni une matiere ni un chapitre connu\n"
            f"  matieres : {', '.join(chapitres.MATIERES)}\n"
            "  chapitres : voir `prepa chap ls`"
        )
    ligne = _matiere_du_chapitre(conn, chapitre_id)
    return ligne["matiere"], chapitre_id


def normaliser_sujet(sujet: str) -> str:
    """Cle de regroupement d'un intitule.

    Les mots sont tries pour que l'ordre des termes ne separe pas deux
    formulations identiques ; c'est la seule liberte prise avec le texte brut.
    """
    mots = [m for m in MOTIF_NON_MOT.split(normaliser(sujet)) if m and m not in MOTS_VIDES]
    return " ".join(sorted(mots))


def cle_theme(ligne) -> tuple[str, object]:
    """Un chapitre renseigne prime sur le texte : c'est le regroupement le plus sur."""
    if ligne["chapitre_id"] is not None:
        return ("chapitre", ligne["chapitre_id"])
    return ("texte", normaliser_sujet(ligne["sujet"]) or normaliser(ligne["sujet"]))


# --- Ecriture ------------------------------------------------------------

def ajouter(conn, colleur, matiere_ou_chap, sujet, chap=None, blocage=None,
            note=None, date=None) -> dict:
    """Enregistre une colle.

    Forme recommandee : `prepa colles add Dupont m7 "suites adjacentes" -n 14`.
    La matiere est deduite du chapitre, il n'y a plus rien a saisir deux fois.
    """
    nom_matiere, chapitre_positionnel = resoudre_matiere_ou_chapitre(conn, matiere_ou_chap)
    jour = parse_date(date)
    if note is not None and not 0 <= note <= 20:
        raise ErreurColle("la note doit etre comprise entre 0 et 20")

    chapitre_id = chapitres.exiger(conn, chap, obligatoire=False)
    if chapitre_positionnel is not None:
        if chapitre_id is not None and chapitre_id != chapitre_positionnel:
            raise ErreurColle(
                f"deux chapitres differents sont demandes : {matiere_ou_chap!r} designe "
                f"{chapitres.libelle(conn, chapitre_positionnel)}, "
                f"et --chap designe {chapitres.libelle(conn, chapitre_id)}"
            )
        chapitre_id = chapitre_positionnel
    elif chapitre_id is not None:
        # `colles add Dupont physique "..." --chap m7` : la matiere est saisie a la
        # main et le chapitre vient d'ailleurs. Rien ne les rapproche, il faut donc
        # verifier qu'ils parlent de la meme chose avant d'enregistrer.
        ligne_chap = _matiere_du_chapitre(conn, chapitre_id)
        if ligne_chap["matiere"] != nom_matiere:
            raise ErreurColle(
                f"la matiere et le chapitre se contredisent : {matiere_ou_chap!r} designe "
                f"{nom_matiere}, et --chap designe "
                f"{chapitres.libelle(conn, chapitre_id)} ({ligne_chap['matiere']})"
            )

    identifiant = _inserer(
        conn, jour.isoformat(), colleur.strip(), nom_matiere, chapitre_id,
        sujet.strip(), blocage.strip() if blocage else None, note,
    )
    return {
        "id": identifiant,
        "date": jour.isoformat(),
        "colleur": colleur.strip(),
        "matiere": nom_matiere,
        "chapitre_id": chapitre_id,
        "note": note,
    }


def par_id(conn, identifiant: int) -> dict | None:
    ligne = _par_id(conn, identifiant)
    return dict(ligne) if ligne else None


def supprimer(conn, identifiant: int) -> None:
    _supprimer(conn, identifiant)


# --- Lecture -------------------------------------------------------------

def _filtres(conn, colleur, depuis, matiere=None):
    conditions = ["k.date >= ?"]
    params: list[object] = [parse_duree(depuis).isoformat()]
    if colleur:
        conditions.append("k.colleur LIKE ?")
        params.append(f"%{colleur}%")
    if matiere:
        conditions.append("k.matiere = ?")
        params.append(chapitres.resoudre_matiere(matiere))
    return conditions, params


def lister(conn, colleur=None, depuis=None, nombre=20) -> list[dict]:
    """Les colles, de la plus recente a la plus ancienne."""
    conditions, params = _filtres(conn, colleur, depuis)
    return [dict(l) for l in _selectionner(conn, conditions, params, nombre)]


def themes(conn, colleur=None, matiere=None, depuis=None) -> list[dict]:
    """Ce qui revient chez chaque colleur, du plus frequent au moins frequent.

    Le regroupement passe par la normalisation textuelle (retrait des mots
    vides), qui ne s'exprime pas en SQL : il se fait donc en Python, sur un
    volume qui reste celui d'une annee de colles.
    """
    conditions, params = _filtres(conn, colleur, depuis, matiere)
    lignes = _pour_themes(conn, conditions, params)
    if not lignes:
        return []

    par_colleur: dict[str, dict[tuple[str, object], list]] = defaultdict(
        lambda: defaultdict(list)
    )
    for ligne in lignes:
        par_colleur[ligne["colleur"]][cle_theme(ligne)].append(ligne)

    resultat = []
    for nom_colleur in sorted(par_colleur, key=lambda c: normaliser(c)):
        groupes = par_colleur[nom_colleur]
        sujets = []
        for cle, passages in sorted(
            groupes.items(), key=lambda kv: (-len(kv[1]), max(l["date"] for l in kv[1]))
        ):
            notes = [l["note"] for l in passages if l["note"] is not None]
            sujets.append({
                "passages": len(passages),
                "dernier": max(l["date"] for l in passages),
                "moyenne": sum(notes) / len(notes) if notes else None,
                "libelle": libelle_theme(conn, cle, passages),
            })
        resultat.append({
            "colleur": nom_colleur,
            "total": sum(len(g) for g in groupes.values()),
            "sujets": sujets,
        })
    return resultat


def libelle_theme(conn, cle: tuple[str, object], passages: list) -> str:
    """Titre du chapitre si connu, sinon la formulation la plus frequente."""
    if cle[0] == "chapitre":
        nom = chapitres.libelle(conn, cle[1])
        if nom:
            return nom
    compte: dict[str, int] = defaultdict(int)
    for ligne in passages:
        compte[ligne["sujet"]] += 1
    return max(compte, key=lambda sujet: (compte[sujet], sujet))
