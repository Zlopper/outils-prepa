"""Chapitres : resolution de reference, lecture, ecriture. Aucun affichage.

Le module est le pivot : tous les autres peuvent l'importer, l'inverse est
interdit. `resoudre_ref` est sa fonction centrale — elle accepte `m7`, un id
numerique, ou une recherche sur le titre, et refuse de choisir en silence quand
plusieurs chapitres correspondent.
"""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path

from prepa import db
from prepa.util import ErreurSaisie, normaliser, resoudre_prefixe

MATIERES = ["maths", "physique", "chimie", "si", "info", "francais", "anglais"]

# Chaque matiere est identifiee par sa premiere lettre : m7, p3, c2, s1, i4, f5, a2.
# Les initiales etant deja uniques, la resolution par prefixe suffit.
MOTIF_REF = re.compile(r"^([a-z]+)\s*(\d+)$")


class RefAmbigue(ErreurSaisie):
    """La reference designe plusieurs chapitres : on ne choisit jamais en silence."""

    def __init__(self, ref: str, candidats: list[sqlite3.Row]) -> None:
        self.candidats = candidats
        details = "\n".join(f"  {etiquette(c)}  {c['titre']}" for c in candidats)
        super().__init__(f"reference ambigue : {ref!r}\n{details}")


class ChapitreInconnu(ErreurSaisie):
    """La reference ne designe aucun chapitre existant."""


class ChapitreManquant(ErreurSaisie):
    """Aucune reference n'a ete donnee alors qu'elle etait obligatoire."""


class ChapitreExistant(ErreurSaisie):
    """Le couple (matiere, numero) est deja pris."""


class ChapitreReference(ErreurSaisie):
    """Le chapitre est cite ailleurs : suppression refusee sans --force."""


# --- Requetes SQL, toutes regroupees ici ---------------------------------

def _par_id(conn, chapitre_id):
    return db.une_ligne(conn, "SELECT * FROM chapitres WHERE id = ?", (chapitre_id,))


def _par_matiere_et_numero(conn, matiere, numero):
    return db.une_ligne(
        conn, "SELECT * FROM chapitres WHERE matiere = ? AND numero = ?", (matiere, numero)
    )


def _id_par_matiere_et_numero(conn, matiere, numero):
    return db.une_ligne(
        conn, "SELECT id FROM chapitres WHERE matiere = ? AND numero = ?", (matiere, numero)
    )


def _tous(conn):
    return db.lignes(conn, "SELECT * FROM chapitres ORDER BY matiere, numero")


def _dune_matiere(conn, matiere):
    return db.lignes(
        conn, "SELECT * FROM chapitres WHERE matiere = ? ORDER BY numero", (matiere,)
    )


def _inserer(conn, matiere, numero, titre):
    return conn.execute(
        "INSERT INTO chapitres (matiere, numero, titre) VALUES (?, ?, ?)",
        (matiere, numero, titre),
    ).lastrowid


def _renommer(conn, chapitre_id, titre):
    conn.execute("UPDATE chapitres SET titre = ? WHERE id = ?", (titre, chapitre_id))


def _supprimer(conn, chapitre_id):
    conn.execute("DELETE FROM chapitres WHERE id = ?", (chapitre_id,))


def _tables(conn):
    return [
        ligne["name"]
        for ligne in db.lignes(
            conn,
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'",
        )
    ]


def _cles_etrangeres(conn, table):
    return db.lignes(conn, f"PRAGMA foreign_key_list({table})")


def _compter_references(conn, table, colonne, chapitre_id):
    return db.une_ligne(
        conn, f"SELECT COUNT(*) AS n FROM {table} WHERE {colonne} = ?", (chapitre_id,)
    )["n"]


# --- Resolution ----------------------------------------------------------

def resoudre_matiere(saisie: str) -> str:
    """Nom canonique d'une matiere a partir de n'importe quel prefixe non ambigu."""
    return resoudre_prefixe(saisie, MATIERES, "matiere")


def etiquette(chapitre) -> str:
    """Reference courte affichable : `m7`."""
    return f"{chapitre['matiere'][0]}{chapitre['numero']}"


def libelle(conn: sqlite3.Connection, chapitre_id: int | None) -> str:
    """`m7 Suites numeriques`, ou chaine vide si le chapitre a disparu."""
    if chapitre_id is None:
        return ""
    ligne = _par_id(conn, chapitre_id)
    if ligne is None:
        return ""
    return f"{etiquette(ligne)} {ligne['titre']}"


def resoudre_ref(conn: sqlite3.Connection, ref: str | None) -> int | None:
    """Resout `m7`, un id numerique brut, ou une recherche sur le titre.

    Retourne l'id, ou None si rien ne correspond. Leve `RefAmbigue` si plusieurs
    chapitres correspondent : le choix silencieux est interdit.
    """
    if ref is None:
        return None
    brut = normaliser(ref)
    if not brut or brut == "-":
        return None

    correspondance = MOTIF_REF.match(brut)
    if correspondance:
        lettres, numero = correspondance.groups()
        try:
            matiere = resoudre_matiere(lettres)
        except ErreurSaisie:
            matiere = None
        if matiere is not None:
            ligne = _id_par_matiere_et_numero(conn, matiere, int(numero))
            return ligne["id"] if ligne else None

    if brut.isdigit():
        ligne = _par_id(conn, int(brut))
        return ligne["id"] if ligne else None

    # Recherche sur le titre, insensible a la casse et aux accents. La table est
    # petite (quelques dizaines de lignes) : le filtrage se fait en Python, ce
    # qui evite d'ajouter une colonne normalisee au schema.
    candidats = [ligne for ligne in _tous(conn) if brut in normaliser(ligne["titre"])]
    if not candidats:
        return None
    if len(candidats) > 1:
        exacts = [c for c in candidats if normaliser(c["titre"]) == brut]
        if len(exacts) == 1:
            return exacts[0]["id"]
        raise RefAmbigue(ref, candidats)
    return candidats[0]["id"]


def exiger(conn: sqlite3.Connection, ref: str | None, obligatoire: bool = True) -> int | None:
    """`resoudre_ref` qui leve au lieu de retourner None.

    Variante metier de l'ancienne `exiger_ref` : meme decisions, memes messages,
    mais une exception a la place d'un `print` et d'un code de retour.
    """
    if ref is None or normaliser(ref) in {"", "-"}:
        if obligatoire:
            raise ChapitreManquant("chapitre manquant (exemple : m7)")
        return None
    chapitre_id = resoudre_ref(conn, ref)
    if chapitre_id is None:
        raise ChapitreInconnu(
            f"chapitre inconnu : {ref!r} (voir `prepa chap ls`, ou `prepa chap add`)"
        )
    return chapitre_id


def references(conn: sqlite3.Connection, chapitre_id: int) -> list[tuple[str, int]]:
    """Tables pointant vers ce chapitre, avec leur nombre de lignes.

    La decouverte passe par `PRAGMA foreign_key_list`, ce qui evite au pivot de
    connaitre les modules qui l'utilisent : un module supprime disparait tout seul.
    """
    trouve: list[tuple[str, int]] = []
    for table in sorted(_tables(conn)):
        for cle in _cles_etrangeres(conn, table):
            if cle["table"] != "chapitres":
                continue
            nombre = _compter_references(conn, table, cle["from"], chapitre_id)
            if nombre:
                trouve.append((table, nombre))
    return trouve


# --- Ecriture ------------------------------------------------------------

def ajouter(conn, matiere: str, numero: int, titre: str) -> dict:
    """Ajoute un chapitre. Leve si la matiere est inconnue ou le numero pris."""
    nom_matiere = resoudre_matiere(matiere)
    try:
        chapitre_id = _inserer(conn, nom_matiere, numero, titre.strip())
    except sqlite3.IntegrityError:
        existant = _par_matiere_et_numero(conn, nom_matiere, numero)
        raise ChapitreExistant(
            f"{nom_matiere} {numero} existe deja : {existant['titre']!r} "
            f"(utiliser `prepa chap mv {etiquette(existant)} \"nouveau titre\"`)"
        ) from None
    return dict(_par_id(conn, chapitre_id))


def lister(conn, matiere: str | None = None) -> list[dict]:
    """Les chapitres, tries par matiere puis numero."""
    if matiere:
        return [dict(l) for l in _dune_matiere(conn, resoudre_matiere(matiere))]
    return [dict(l) for l in _tous(conn)]


def renommer(conn, ref: str, titre: str) -> str:
    """Renomme un chapitre. Retourne son nouveau libelle."""
    chapitre_id = exiger(conn, ref)
    _renommer(conn, chapitre_id, titre.strip())
    return libelle(conn, chapitre_id)


def supprimer(conn, ref: str, force: bool = False) -> str:
    """Supprime un chapitre. Refuse s'il est reference, sauf avec `force`.

    Les lignes qui le referencent ne sont jamais detruites : leur chapitre passe
    a NULL (ON DELETE SET NULL).
    """
    chapitre_id = exiger(conn, ref)
    nom = libelle(conn, chapitre_id)
    liens = references(conn, chapitre_id)
    if liens and not force:
        details = ", ".join(f"{table} : {nombre}" for table, nombre in liens)
        raise ChapitreReference(
            f"{nom} est reference ({details}). "
            "Utiliser --force : les lignes sont conservees, leur chapitre passe a vide."
        )
    _supprimer(conn, chapitre_id)
    return nom


def importer(conn, fichier: str) -> dict:
    """Importe un fichier `matiere;numero;titre`. Retourne le bilan.

    Les lignes vides et celles commencant par `#` sont ignorees ; un chapitre
    deja present est mis a jour plutot que rejete, pour que l'import soit rejouable.
    """
    chemin = Path(fichier).expanduser()
    if not chemin.is_file():
        raise ErreurSaisie(f"fichier introuvable : {fichier}")

    ajoutes = majs = 0
    problemes: list[str] = []
    for numero_ligne, ligne in enumerate(
        chemin.read_text(encoding="utf-8", errors="replace").splitlines(), start=1
    ):
        contenu = ligne.strip()
        if not contenu or contenu.startswith("#"):
            continue
        morceaux = [m.strip() for m in contenu.split(";")]
        if len(morceaux) < 3 or not morceaux[2]:
            problemes.append(
                f"  ligne {numero_ligne} : {contenu!r} (attendu `matiere;numero;titre`)"
            )
            continue
        matiere_brute, numero_brut = morceaux[0], morceaux[1]
        titre = ";".join(morceaux[2:]).strip()
        try:
            nom_matiere = resoudre_matiere(matiere_brute)
        except ErreurSaisie as exc:
            problemes.append(f"  ligne {numero_ligne} : {contenu!r} ({exc})")
            continue
        if not numero_brut.lstrip("+-").isdigit():
            problemes.append(
                f"  ligne {numero_ligne} : {contenu!r} "
                f"(le numero doit etre un entier, lu : {numero_brut!r})"
            )
            continue
        numero = int(numero_brut)
        existant = _par_matiere_et_numero(conn, nom_matiere, numero)
        if existant is None:
            _inserer(conn, nom_matiere, numero, titre)
            ajoutes += 1
        elif existant["titre"] != titre:
            _renommer(conn, existant["id"], titre)
            majs += 1
    return {"ajoutes": ajoutes, "majs": majs, "problemes": problemes}
