-- Carnet d'erreurs.
CREATE TABLE erreurs (
    id            INTEGER PRIMARY KEY,
    date          TEXT    NOT NULL,
    chapitre_id   INTEGER REFERENCES chapitres (id) ON DELETE SET NULL,
    contexte      TEXT    NOT NULL DEFAULT 'autre'
                  CHECK (contexte IN ('DS','DM','colle','TD','TP','autre')),
    type_erreur   TEXT    NOT NULL
                  CHECK (type_erreur IN ('calcul','redaction','methode','cours','etourderie')),
    description   TEXT    NOT NULL,
    points_perdus REAL    NOT NULL DEFAULT 0 CHECK (points_perdus >= 0),
    cree_le       TEXT    NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX idx_erreurs_date     ON erreurs (date);
CREATE INDEX idx_erreurs_chapitre ON erreurs (chapitre_id);
CREATE INDEX idx_erreurs_type     ON erreurs (type_erreur);
