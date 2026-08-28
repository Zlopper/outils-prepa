-- Entrainement au calcul : une ligne par question posee.
CREATE TABLE calcul_tentatives (
    id               INTEGER PRIMARY KEY,
    famille          TEXT    NOT NULL,
    template_cle     TEXT    NOT NULL,
    seed             INTEGER NOT NULL,
    enonce           TEXT    NOT NULL,
    reponse_attendue TEXT    NOT NULL,
    reponse_donnee   TEXT,
    resultat         TEXT    NOT NULL CHECK (resultat IN ('juste','faux','passe')),
    duree_ms         INTEGER NOT NULL,
    -- Horodatage, pas une date du calendrier : le CHECK de format de la
    -- migration 006 ne s'y applique pas.
    date             TEXT    NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX idx_calcul_famille ON calcul_tentatives (famille, date);
