"""Indexation des documents : analyse des noms, extraction, recherche.

Convention de nommage :
    <matiere>_<type>_<NN>[_ch<NN>][_<slug>].<ext>
    maths_DS_03_ch07_suites-adjacentes.pdf

Le parseur est volontairement tolerant : un fichier hors convention est indexe
quand meme, avec matiere / type / numero a NULL, et ne leve jamais d'exception.

Aucun affichage ici : les fonctions retournent des donnees.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from prepa import db
from prepa.chapitres import logique as chapitres
from prepa.util import ErreurSaisie, normaliser, resoudre_prefixe, sans_accents

NOM_COMMANDE = "index"

# Codes de matiere utilises dans les noms de fichiers -> nom canonique en base.
CODES_MATIERE = {
    "maths": "maths", "math": "maths",
    "phys": "physique", "physique": "physique",
    "chim": "chimie", "chimie": "chimie",
    "si": "si",
    "info": "info",
    "fr": "francais", "francais": "francais",
    "ang": "anglais", "anglais": "anglais",
}
CODE_PAR_MATIERE = {
    "maths": "maths", "physique": "phys", "chimie": "chim",
    "si": "si", "info": "info", "francais": "fr", "anglais": "ang",
}
TYPES_DOC = ["DS", "DM", "TD", "TP", "colle", "cours", "corrige"]

MOTIF_NOM = re.compile(
    r"^(?P<matiere>[a-z]+)"
    r"_(?P<type_doc>ds|dm|td|tp|colle|cours|corrige)"
    r"_(?P<numero>\d{1,3})"
    r"(?:_ch(?P<chapitre>\d{1,3}))?"
    r"(?:_(?P<slug>.+))?$",
    re.IGNORECASE,
)

EXTENSIONS_TEXTE = {".md", ".txt", ".tex", ".markdown", ".csv", ".org"}
DOSSIERS_IGNORES = {".git", "node_modules", "__pycache__", ".venv", "venv", ".cache"}
TAILLE_MAX = 50 * 1024 * 1024   # au-dela, on indexe le nom sans lire le fichier
CONTENU_MAX = 200 * 1024        # plafond d'extraction : la machine a peu de RAM



def parse_nom(nom_fichier: str) -> dict[str, object]:
    """Decompose un nom de fichier. Ne leve jamais : les champs inconnus sont None."""
    tige = Path(nom_fichier).stem
    vide: dict[str, object] = {
        "matiere": None, "type_doc": None, "numero": None, "chapitre_num": None,
        "slug": None, "conforme": False,
    }
    correspondance = MOTIF_NOM.match(normaliser(tige).replace(" ", "_"))
    if not correspondance:
        return vide
    matiere = CODES_MATIERE.get(correspondance.group("matiere"))
    if matiere is None:
        return vide
    type_brut = correspondance.group("type_doc").lower()
    type_doc = next(t for t in TYPES_DOC if t.lower() == type_brut)
    chapitre = correspondance.group("chapitre")
    return {
        "matiere": matiere,
        "type_doc": type_doc,
        "numero": int(correspondance.group("numero")),
        "chapitre_num": int(chapitre) if chapitre else None,
        "slug": correspondance.group("slug"),
        "conforme": True,
    }


def extraire_texte(chemin: Path) -> tuple[str, str]:
    """Extrait le texte d'un document.

    Retourne (texte, extraction), ou `extraction` dit pourquoi on n'a pas le
    texte : `ok`, `sans_outil` (PDF sans pypdf), `non_supporte` (extension
    qu'on ne sait pas lire) ou `echec`. C'est ce motif qui permettra de ne
    rescanner que ce qui vaut la peine de l'etre. L'extraction est plafonnee a
    CONTENU_MAX caracteres.
    """
    suffixe = chemin.suffix.lower()
    if suffixe in EXTENSIONS_TEXTE:
        try:
            with chemin.open("r", encoding="utf-8", errors="replace") as fichier:
                return fichier.read(CONTENU_MAX), "ok"
        except OSError:
            return "", "echec"
    if suffixe == ".pdf":
        try:
            from pypdf import PdfReader  # import paresseux : extra optionnel [index]
        except ImportError:
            return "", "sans_outil"
        try:
            lecteur = PdfReader(str(chemin))
            morceaux: list[str] = []
            total = 0
            for page in lecteur.pages:
                texte = page.extract_text() or ""
                morceaux.append(texte)
                total += len(texte)
                if total >= CONTENU_MAX:
                    break
            texte = "\n".join(morceaux)[:CONTENU_MAX]
            return (texte, "ok") if texte.strip() else ("", "echec")
        except Exception:  # noqa: BLE001 - un PDF casse ne doit pas arreter le scan
            return "", "echec"
    return "", "non_supporte"


def _fichiers(dossier: Path):
    """Parcourt l'arborescence en ignorant caches, .git, node_modules, gros fichiers."""
    for racine, sous_dossiers, noms in os.walk(dossier):
        sous_dossiers[:] = [
            d for d in sous_dossiers if d not in DOSSIERS_IGNORES and not d.startswith(".")
        ]
        for nom in sorted(noms):
            if nom.startswith("."):
                continue
            chemin = Path(racine) / nom
            try:
                infos = chemin.stat()
            except OSError:
                continue
            if not chemin.is_file() or infos.st_size > TAILLE_MAX:
                continue
            yield chemin, infos


def _empreintes(conn):
    return db.lignes(conn, "SELECT id, chemin, mtime, taille FROM documents")


def _enregistrer_document(conn, cle, nom, champs, chapitre_id, taille, mtime, extraction):
    conn.execute(
        "INSERT INTO documents"
        " (chemin, nom_fichier, matiere, type_doc, numero, chapitre_id, slug,"
        "  taille, mtime, extraction, indexe_le)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now'))"
        " ON CONFLICT (chemin) DO UPDATE SET"
        "  nom_fichier = excluded.nom_fichier, matiere = excluded.matiere,"
        "  type_doc = excluded.type_doc, numero = excluded.numero,"
        "  chapitre_id = excluded.chapitre_id, slug = excluded.slug,"
        "  taille = excluded.taille, mtime = excluded.mtime,"
        "  extraction = excluded.extraction, indexe_le = datetime('now')",
        (
            cle, nom, champs["matiere"], champs["type_doc"], champs["numero"],
            chapitre_id, champs["slug"], taille, mtime, extraction,
        ),
    )


def _id_du_chemin(conn, cle):
    return db.une_ligne(conn, "SELECT id FROM documents WHERE chemin = ?", (cle,))["id"]


def _enregistrer_contenu(conn, document_id, nom, texte):
    conn.execute(
        "INSERT INTO documents_contenu"
        " (document_id, nom_fichier, contenu, nom_fichier_sa, contenu_sa)"
        " VALUES (?, ?, ?, ?, ?)"
        " ON CONFLICT (document_id) DO UPDATE SET"
        "  nom_fichier = excluded.nom_fichier, contenu = excluded.contenu,"
        "  nom_fichier_sa = excluded.nom_fichier_sa, contenu_sa = excluded.contenu_sa",
        (document_id, nom, texte, sans_accents(nom), sans_accents(texte)),
    )


def indexer(conn, dossier: Path, force: bool = False) -> dict[str, int]:
    """Indexe un dossier de maniere incrementale : (mtime, taille) inchanges = ignore."""
    connus = {ligne["chemin"]: ligne for ligne in _empreintes(conn)}
    bilan = {"nouveaux": 0, "maj": 0, "inchanges": 0, "sans_contenu": 0, "sans_outil": 0}
    conn.execute("BEGIN")
    try:
        for chemin, infos in _fichiers(dossier):
            cle = str(chemin.resolve())
            ancien = connus.get(cle)
            if (
                ancien is not None
                and not force
                and int(ancien["taille"]) == infos.st_size
                and abs(float(ancien["mtime"]) - infos.st_mtime) < 1e-6
            ):
                bilan["inchanges"] += 1
                continue
            champs = parse_nom(chemin.name)
            chapitre_id = _chapitre(conn, champs)
            texte, extraction = extraire_texte(chemin)
            if extraction == "sans_outil":
                bilan["sans_outil"] += 1
            if extraction != "ok":
                bilan["sans_contenu"] += 1
            _enregistrer_document(
                conn, cle, chemin.name, champs, chapitre_id,
                infos.st_size, infos.st_mtime, extraction,
            )
            _enregistrer_contenu(conn, _id_du_chemin(conn, cle), chemin.name, texte)
            bilan["maj" if ancien is not None else "nouveaux"] += 1
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return bilan


def _chapitre(conn, champs: dict[str, object]) -> int | None:
    if champs["matiere"] is None or champs["chapitre_num"] is None:
        return None
    ligne = db.une_ligne(
        conn,
        "SELECT id FROM chapitres WHERE matiere = ? AND numero = ?",
        (champs["matiere"], champs["chapitre_num"]),
    )
    return ligne["id"] if ligne else None


def fts_disponible(conn) -> bool:
    """Vrai si l'index plein texte a ete cree par la migration 004."""
    return db.table_existe(conn, "documents_fts")


def _requete_fts(requete: str) -> str:
    """Echappe la saisie : chaque mot devient un terme cite, jamais de syntaxe FTS.

    La requete est repliee sans accents, comme l'est le contenu indexe.
    """
    mots = [m for m in re.split(r"\s+", sans_accents(requete).strip()) if m]
    return " ".join('"' + m.replace('"', '""') + '"' for m in mots)


# Les deux socles de requete, l'un par chemin de recherche. Ils vivent ici
# plutot que dans le corps de `rechercher` pour que le module garde une seule
# region ou lire du SQL.
SOCLE_FTS = (
    "SELECT d.* FROM documents_fts f JOIN documents d ON d.id = f.rowid"
    " WHERE documents_fts MATCH ?"
)
SOCLE_LIKE = (
    "SELECT d.* FROM documents d JOIN documents_contenu k ON k.document_id = d.id"
    " WHERE (k.contenu_sa LIKE ? OR k.nom_fichier_sa LIKE ?)"
)


def _executer_recherche(conn, sql, params):
    return db.lignes(conn, sql, params)


def rechercher(
    conn,
    requete: str,
    matiere: str | None = None,
    type_doc: str | None = None,
    chapitre_id: int | None = None,
    limite: int = 20,
    fts: bool | None = None,
) -> list:
    """Recherche plein texte, avec repli `LIKE` quand FTS5 est absent.

    `fts=False` force le repli : c'est ainsi que les tests couvrent les deux chemins.
    """
    if fts is None:
        fts = fts_disponible(conn)
    conditions: list[str] = []
    params: list[object] = []
    if fts:
        base = SOCLE_FTS
        params.append(_requete_fts(requete))
        ordre = " ORDER BY rank"
    else:
        base = SOCLE_LIKE
        # LIKE est insensible a la casse sur l'ASCII : une fois les accents
        # replies des deux cotes, `INTEGRATION` retrouve `integration`.
        motif = f"%{sans_accents(requete).strip()}%"
        params += [motif, motif]
        ordre = " ORDER BY d.matiere, d.type_doc, d.numero"
    if matiere:
        conditions.append("d.matiere = ?")
        params.append(matiere)
    if type_doc:
        conditions.append("d.type_doc = ?")
        params.append(type_doc)
    if chapitre_id is not None:
        conditions.append("d.chapitre_id = ?")
        params.append(chapitre_id)
    sql = base + ("".join(f" AND {c}" for c in conditions)) + ordre + " LIMIT ?"
    params.append(limite)
    try:
        return _executer_recherche(conn, sql, params)
    except Exception:
        # Une requete FTS mal formee ne doit pas remonter en trace : on retombe.
        if fts:
            return rechercher(conn, requete, matiere, type_doc, chapitre_id, limite, fts=False)
        raise


def proposer_nom(chemin: Path) -> str:
    """Propose un nom conforme a la convention pour un fichier qui ne l'est pas."""
    tige = normaliser(chemin.stem)
    # Les frontieres lettre/chiffre comptent : « td3 » vaut « td 3 ».
    mots = re.findall(r"[a-z]+|\d+", tige)
    matiere = None
    for element in [*mots, *[normaliser(p) for p in chemin.parts[:-1]]]:
        if element in CODES_MATIERE:
            matiere = CODE_PAR_MATIERE[CODES_MATIERE[element]]
            break
    type_doc = next((t for t in TYPES_DOC if t.lower() in mots), None)
    numero = next((m for m in mots if m.isdigit() and len(m) <= 3), None)
    restants = [
        m for m in mots
        if m != numero and m.lower() != (type_doc or "").lower() and m not in CODES_MATIERE
    ]
    slug = "-".join(restants)[:40]
    morceaux = [
        matiere or "<matiere>",
        type_doc or "<type>",
        f"{int(numero):02d}" if numero else "<NN>",
    ]
    if slug:
        morceaux.append(slug)
    return "_".join(morceaux) + chemin.suffix.lower()

def resoudre_type(saisie: str) -> str:
    """Nom canonique d'un type de document a partir d'un prefixe non ambigu."""
    return resoudre_prefixe(saisie, TYPES_DOC, "type de document")


def reconstruire(conn) -> dict:
    """Reconstruit l'index plein texte. Retourne ce qui a ete fait."""
    if not fts_disponible(conn):
        return {"fts": False, "documents": 0}
    _reconstruire_fts(conn)
    return {"fts": True, "documents": _compter_contenus(conn)}


def _reconstruire_fts(conn):
    conn.execute("INSERT INTO documents_fts (documents_fts) VALUES ('rebuild')")


def _compter_contenus(conn):
    return db.une_ligne(conn, "SELECT COUNT(*) AS n FROM documents_contenu")["n"]


def hors_convention(racine: Path) -> list[tuple[str, str]]:
    """Fichiers ne respectant pas la convention, avec un nom conforme propose."""
    return [
        (str(chemin.relative_to(racine)), proposer_nom(chemin))
        for chemin, _ in _fichiers(racine)
        if not parse_nom(chemin.name)["conforme"]
    ]
