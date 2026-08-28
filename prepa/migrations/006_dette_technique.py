"""Solde des trois reports de la phase 1, avant que `calcul` ne s'appuie dessus.

1. `documents.contenu_ok` (booleen) devient `documents.extraction` (motif) :
   le booleen ne distinguait pas « PDF sans pypdf » de « type non supporte » ni
   de « extraction ratee », donc ne permettait pas de ne rescanner que ce qui
   valait la peine de l'etre.
2. Un `CHECK` de format sur les colonnes `date` de `erreurs` et `colles`.
   SQLite ne sait pas ajouter une contrainte : les deux tables sont reconstruites.
   `calcul_tentatives.date` (migration 007) n'est pas concernee, c'est un
   horodatage `datetime('now')` et non une date du calendrier.
3. Les ligatures : `util.sans_accents` replie desormais l'oeil-de-boeuf et son
   equivalent latin, et les colonnes d'index `_sa` sont recalculees en
   consequence. Sans cela, chercher `oeuvre` ne trouvait pas `oeuvre` ecrit
   avec la ligature — ce qui compte des la phase 3 et sa table `citations`.
"""

from __future__ import annotations

import sqlite3

from prepa.util import sans_accents

# Inline plutot qu'importee de `prepa.indexation` : une migration est un objet
# historique fige, et le module peut avoir ete supprime (contrat de suppression).
EXTENSIONS_TEXTE = {".md", ".txt", ".tex", ".markdown", ".csv", ".org", ".pdf"}

TAILLE_LOT = 32

MOTIF_DATE = "[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]"

EXTRACTION = """
ALTER TABLE documents ADD COLUMN extraction TEXT NOT NULL DEFAULT 'inconnu'
    CHECK (extraction IN ('ok', 'sans_outil', 'non_supporte', 'echec', 'inconnu'));

-- Ce qui etait extrait l'est reste.
UPDATE documents SET extraction = 'ok' WHERE contenu_ok = 1;
"""

ABANDON_CONTENU_OK = "ALTER TABLE documents DROP COLUMN contenu_ok;"


def classer_extractions(conn: sqlite3.Connection) -> int:
    """Distingue ce dont la cause est certaine de ce qui ne l'est pas.

    Une extension qu'on n'a jamais su lire donne `non_supporte` a coup sur. Le
    reste (PDF sans pypdf, lecture ratee) n'est pas reconstituable apres coup et
    reste `inconnu` : un `prepa index scan --force` retablira la vraie valeur.
    SQLite n'ayant pas de fonction d'extension de nom de fichier, le classement
    se fait en Python.
    """
    lignes = conn.execute(
        "SELECT id, nom_fichier FROM documents WHERE extraction = 'inconnu'"
    ).fetchall()
    non_supportes = [
        (identifiant,)
        for identifiant, nom in lignes
        if ("." + nom.rsplit(".", 1)[-1].lower() if "." in nom else "") not in EXTENSIONS_TEXTE
    ]
    conn.executemany(
        "UPDATE documents SET extraction = 'non_supporte' WHERE id = ?", non_supportes
    )
    return len(non_supportes)


# Reconstruction des deux tables portant une date du calendrier. Les index sont
# recrees : ils disparaissent avec la table qu'ils servaient.
DATES = f"""
CREATE TABLE erreurs_006 (
    id            INTEGER PRIMARY KEY,
    date          TEXT    NOT NULL CHECK (date GLOB '{MOTIF_DATE}'),
    chapitre_id   INTEGER REFERENCES chapitres (id) ON DELETE SET NULL,
    contexte      TEXT    NOT NULL DEFAULT 'autre'
                  CHECK (contexte IN ('DS','DM','colle','TD','TP','autre')),
    type_erreur   TEXT    NOT NULL
                  CHECK (type_erreur IN ('calcul','redaction','methode','cours','etourderie')),
    description   TEXT    NOT NULL,
    points_perdus REAL    NOT NULL DEFAULT 0 CHECK (points_perdus >= 0),
    cree_le       TEXT    NOT NULL DEFAULT (datetime('now'))
);
INSERT INTO erreurs_006 SELECT id, date, chapitre_id, contexte, type_erreur,
       description, points_perdus, cree_le FROM erreurs;
DROP TABLE erreurs;
ALTER TABLE erreurs_006 RENAME TO erreurs;
CREATE INDEX idx_erreurs_date     ON erreurs (date);
CREATE INDEX idx_erreurs_chapitre ON erreurs (chapitre_id);
CREATE INDEX idx_erreurs_type     ON erreurs (type_erreur);

CREATE TABLE colles_006 (
    id          INTEGER PRIMARY KEY,
    date        TEXT    NOT NULL CHECK (date GLOB '{MOTIF_DATE}'),
    colleur     TEXT    NOT NULL,
    matiere     TEXT    NOT NULL,
    chapitre_id INTEGER REFERENCES chapitres (id) ON DELETE SET NULL,
    sujet       TEXT    NOT NULL,
    blocage     TEXT,
    note        REAL             CHECK (note IS NULL OR (note >= 0 AND note <= 20)),
    cree_le     TEXT    NOT NULL DEFAULT (datetime('now'))
);
INSERT INTO colles_006 SELECT id, date, colleur, matiere, chapitre_id, sujet,
       blocage, note, cree_le FROM colles;
DROP TABLE colles;
ALTER TABLE colles_006 RENAME TO colles;
CREATE INDEX idx_colles_colleur ON colles (colleur);
CREATE INDEX idx_colles_date    ON colles (date);
"""


def verifier_dates(conn: sqlite3.Connection) -> None:
    """Refuse la migration plutot que de la faire echouer sur un `CHECK` opaque."""
    for table in ("erreurs", "colles"):
        fautives = conn.execute(
            f"SELECT id, date FROM {table} WHERE date NOT GLOB '{MOTIF_DATE}' LIMIT 5"
        ).fetchall()
        if fautives:
            details = ", ".join(f"#{identifiant} ({date!r})" for identifiant, date in fautives)
            raise ValueError(
                f"la table {table} contient des dates hors format AAAA-MM-JJ : {details}. "
                "Corrigez-les avant de relancer."
            )


def recalculer_sa(conn: sqlite3.Connection) -> int:
    """Reprojette les colonnes d'index avec le repliement des ligatures."""
    total = 0
    dernier = -1
    while True:
        lot = conn.execute(
            "SELECT document_id, nom_fichier, contenu FROM documents_contenu"
            " WHERE document_id > ? ORDER BY document_id LIMIT ?",
            (dernier, TAILLE_LOT),
        ).fetchall()
        if not lot:
            return total
        conn.executemany(
            "UPDATE documents_contenu SET nom_fichier_sa = ?, contenu_sa = ?"
            " WHERE document_id = ?",
            [(sans_accents(nom), sans_accents(contenu), identifiant)
             for identifiant, nom, contenu in lot],
        )
        dernier = lot[-1][0]
        total += len(lot)


def up(conn: sqlite3.Connection) -> None:
    verifier_dates(conn)
    conn.executescript(EXTRACTION)
    classer_extractions(conn)
    conn.execute(ABANDON_CONTENU_OK)
    conn.executescript(DATES)
    recalculer_sa(conn)
    if conn.execute(
        "SELECT COUNT(*) FROM sqlite_master WHERE type = 'table' AND name = 'documents_fts'"
    ).fetchone()[0]:
        conn.execute("INSERT INTO documents_fts (documents_fts) VALUES ('rebuild')")
