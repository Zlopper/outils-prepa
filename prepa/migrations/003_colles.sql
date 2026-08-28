-- Colles : ce qui est tombe, chez qui.
CREATE TABLE colles (
    id          INTEGER PRIMARY KEY,
    date        TEXT    NOT NULL,
    colleur     TEXT    NOT NULL,
    matiere     TEXT    NOT NULL,
    chapitre_id INTEGER REFERENCES chapitres (id) ON DELETE SET NULL,
    sujet       TEXT    NOT NULL,   -- ce qui est tombe
    blocage     TEXT,               -- ce qui a bloque
    note        REAL             CHECK (note IS NULL OR (note >= 0 AND note <= 20)),
    cree_le     TEXT    NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX idx_colles_colleur ON colles (colleur);
CREATE INDEX idx_colles_date    ON colles (date);
