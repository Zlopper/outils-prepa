"""Recherche insensible aux accents.

En mathematiques francaises, `integration`, `numerique`, `theoreme`,
`equivalent`, `derivee` couvrent l'essentiel du vocabulaire cherche : un index
qui distingue `integration` de `integration` accentue ne sert a rien.

On replie donc les accents du cote index seulement. `documents_contenu.contenu`
reste la source de verite pour l'affichage ; `contenu_sa` et `nom_fichier_sa`
en sont la projection sans accents, et c'est elle que FTS5 (ou le repli `LIKE`)
interroge. Le remplissage est retroactif et se fait en base, sans relire un
seul fichier.
"""

from __future__ import annotations

import sqlite3

from prepa.util import sans_accents

# Un document plafonne a 200 Ko de texte : par lots de 32, l'empreinte memoire
# reste de l'ordre de quelques mega-octets sur une machine qui en a peu.
TAILLE_LOT = 32

COLONNES = """
ALTER TABLE documents_contenu ADD COLUMN contenu_sa TEXT NOT NULL DEFAULT '';
ALTER TABLE documents_contenu ADD COLUMN nom_fichier_sa TEXT NOT NULL DEFAULT '';
"""

# L'index plein texte est reconstruit au-dessus des colonnes repliees.
SCHEMA_FTS = """
DROP TRIGGER IF EXISTS documents_contenu_ai;
DROP TRIGGER IF EXISTS documents_contenu_ad;
DROP TRIGGER IF EXISTS documents_contenu_au;
DROP TABLE IF EXISTS documents_fts;

CREATE VIRTUAL TABLE documents_fts USING fts5(
    nom_fichier_sa, contenu_sa, content='documents_contenu', content_rowid='document_id'
);
CREATE TRIGGER documents_contenu_ai AFTER INSERT ON documents_contenu BEGIN
    INSERT INTO documents_fts (rowid, nom_fichier_sa, contenu_sa)
    VALUES (new.document_id, new.nom_fichier_sa, new.contenu_sa);
END;
CREATE TRIGGER documents_contenu_ad AFTER DELETE ON documents_contenu BEGIN
    INSERT INTO documents_fts (documents_fts, rowid, nom_fichier_sa, contenu_sa)
    VALUES ('delete', old.document_id, old.nom_fichier_sa, old.contenu_sa);
END;
CREATE TRIGGER documents_contenu_au AFTER UPDATE ON documents_contenu BEGIN
    INSERT INTO documents_fts (documents_fts, rowid, nom_fichier_sa, contenu_sa)
    VALUES ('delete', old.document_id, old.nom_fichier_sa, old.contenu_sa);
    INSERT INTO documents_fts (rowid, nom_fichier_sa, contenu_sa)
    VALUES (new.document_id, new.nom_fichier_sa, new.contenu_sa);
END;
"""


def remplir(conn: sqlite3.Connection) -> int:
    """Projette le contenu deja indexe dans les colonnes sans accents, par lots."""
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
    conn.executescript(COLONNES)
    remplir(conn)
    # FTS5 peut etre absent : la migration 004 ne l'a alors pas cree, et le
    # repli LIKE sur documents_contenu.contenu_sa suffit.
    if conn.execute(
        "SELECT COUNT(*) FROM sqlite_master WHERE type = 'table' AND name = 'documents_fts'"
    ).fetchone()[0]:
        conn.executescript(SCHEMA_FTS)
        conn.execute("INSERT INTO documents_fts (documents_fts) VALUES ('rebuild')")
