-- Cartes Anki et journal de cout des appels LLM.
--
-- `guid` est tire une seule fois a la creation et ne bouge plus : Anki s'en sert
-- comme identite de note, donc un re-export met a jour la carte au lieu d'en
-- creer une seconde. Le perdre reviendrait a dupliquer tout le paquet.
--
-- `statut` gouverne l'export : seules les cartes `validee` en sortent. La valeur
-- par defaut est `brouillon`, jamais autre chose, pour qu'une insertion qui
-- oublierait la colonne produise une carte inoffensive plutot qu'exportable.

CREATE TABLE cartes (
    id          INTEGER PRIMARY KEY,
    guid        TEXT    NOT NULL UNIQUE,
    chapitre_id INTEGER REFERENCES chapitres (id) ON DELETE SET NULL,
    type_carte  TEXT    NOT NULL
                CHECK (type_carte IN ('theoreme_hypotheses', 'theoreme_demo',
                                      'definition_contrexemple', 'vocabulaire', 'citation')),
    recto       TEXT    NOT NULL,
    verso       TEXT    NOT NULL,
    source      TEXT,
    statut      TEXT    NOT NULL DEFAULT 'brouillon'
                CHECK (statut IN ('brouillon', 'validee', 'rejetee', 'exportee')),
    cree_le     TEXT    NOT NULL DEFAULT (datetime('now')),
    valide_le   TEXT
);
CREATE INDEX idx_cartes_statut ON cartes (statut);
CREATE INDEX idx_cartes_chapitre ON cartes (chapitre_id);

-- Journal de cout : ecrit apres chaque appel, jamais lu par la logique metier.
-- `cache_hit = 1` marque une reponse servie depuis le disque, qui n'a rien coute.
CREATE TABLE llm_appels (
    id        INTEGER PRIMARY KEY,
    date      TEXT    NOT NULL DEFAULT (datetime('now')),
    modele    TEXT    NOT NULL,
    operation TEXT    NOT NULL,
    tokens_in INTEGER,
    tokens_out INTEGER,
    cache_hit INTEGER NOT NULL DEFAULT 0 CHECK (cache_hit IN (0, 1))
);
