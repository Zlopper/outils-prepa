-- Noyau : les chapitres, pivot de tout le reste.
CREATE TABLE chapitres (
    id       INTEGER PRIMARY KEY,
    matiere  TEXT    NOT NULL,   -- maths | physique | chimie | si | info | francais | anglais
    numero   INTEGER NOT NULL,
    titre    TEXT    NOT NULL,
    cree_le  TEXT    NOT NULL DEFAULT (datetime('now')),
    UNIQUE (matiere, numero)
);
CREATE INDEX idx_chapitres_matiere ON chapitres (matiere);
