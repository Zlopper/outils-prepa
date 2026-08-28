"""Documents indexes.

Migration en Python parce que la table plein texte FTS5 n'est pas toujours
compilee dans le SQLite du systeme : on teste sa disponibilite a l'execution et
on retombe proprement sur une recherche `LIKE` quand elle manque.
"""

from __future__ import annotations

import sqlite3

SCHEMA = """
CREATE TABLE documents (
    id          INTEGER PRIMARY KEY,
    chemin      TEXT    NOT NULL UNIQUE,   -- absolu, resolu
    nom_fichier TEXT    NOT NULL,
    matiere     TEXT,
    type_doc    TEXT,          -- DS | DM | TD | TP | colle | cours | corrige | NULL si non parse
    numero      INTEGER,
    chapitre_id INTEGER REFERENCES chapitres (id) ON DELETE SET NULL,
    slug        TEXT,
    taille      INTEGER NOT NULL,
    mtime       REAL    NOT NULL,
    contenu_ok  INTEGER NOT NULL DEFAULT 0,  -- 1 si le texte a pu etre extrait
    indexe_le   TEXT    NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX idx_documents_matiere ON documents (matiere, type_doc);
CREATE INDEX idx_documents_chapitre ON documents (chapitre_id);

-- Source de verite du texte extrait, toujours creee : elle sert aussi de repli
-- LIKE quand FTS5 est absent.
CREATE TABLE documents_contenu (
    document_id INTEGER PRIMARY KEY REFERENCES documents (id) ON DELETE CASCADE,
    nom_fichier TEXT NOT NULL,
    contenu     TEXT NOT NULL DEFAULT ''
);
"""

# Index plein texte en « contenu externe » : aucune duplication du texte, et des
# declencheurs le tiennent synchronise pour que les modules ecrivent sans savoir
# si FTS5 existe.
SCHEMA_FTS = """
CREATE VIRTUAL TABLE documents_fts USING fts5(
    nom_fichier, contenu, content='documents_contenu', content_rowid='document_id'
);
CREATE TRIGGER documents_contenu_ai AFTER INSERT ON documents_contenu BEGIN
    INSERT INTO documents_fts (rowid, nom_fichier, contenu)
    VALUES (new.document_id, new.nom_fichier, new.contenu);
END;
CREATE TRIGGER documents_contenu_ad AFTER DELETE ON documents_contenu BEGIN
    INSERT INTO documents_fts (documents_fts, rowid, nom_fichier, contenu)
    VALUES ('delete', old.document_id, old.nom_fichier, old.contenu);
END;
CREATE TRIGGER documents_contenu_au AFTER UPDATE ON documents_contenu BEGIN
    INSERT INTO documents_fts (documents_fts, rowid, nom_fichier, contenu)
    VALUES ('delete', old.document_id, old.nom_fichier, old.contenu);
    INSERT INTO documents_fts (rowid, nom_fichier, contenu)
    VALUES (new.document_id, new.nom_fichier, new.contenu);
END;
"""


def fts5_disponible(conn: sqlite3.Connection) -> bool:
    """Teste FTS5 sur une table temporaire plutot que de se fier a la compilation."""
    try:
        conn.execute("CREATE VIRTUAL TABLE temp.essai_fts5 USING fts5(x)")
    except sqlite3.Error:
        return False
    conn.execute("DROP TABLE temp.essai_fts5")
    return True


def up(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    if fts5_disponible(conn):
        conn.executescript(SCHEMA_FTS)
