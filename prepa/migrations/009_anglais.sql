-- Digests de presse anglophone : articles, vocabulaire, faits chiffres.
--
-- `vocabulaire.mot` est UNIQUE : c'est ce qui fait qu'un mot deja vu n'est
-- jamais represente. La contrainte porte sur une forme normalisee (minuscules,
-- sans accents), calculee par le module avant insertion — sinon « Sluggish »
-- et « sluggish » cohabiteraient et le mot reviendrait chaque semaine.
--
-- `carte_id` relie un mot a la carte Anki qu'il a produite : les cartes vivent
-- dans la table `cartes`, avec le meme cycle brouillon -> validee -> exportee
-- que celles du module `anki`. Il n'y a qu'un seul chemin d'export dans tout
-- l'outil, et un seul verrou.

CREATE TABLE digests (
    id        INTEGER PRIMARY KEY,
    semaine   TEXT NOT NULL UNIQUE
              CHECK (semaine GLOB '[0-9][0-9][0-9][0-9]-W[0-9][0-9]'),
    genere_le TEXT NOT NULL DEFAULT (datetime('now')),
    chemin_md TEXT
);

CREATE TABLE articles (
    id        INTEGER PRIMARY KEY,
    digest_id INTEGER NOT NULL REFERENCES digests (id) ON DELETE CASCADE,
    titre     TEXT NOT NULL,
    url       TEXT NOT NULL UNIQUE,
    source    TEXT,
    publie_le TEXT,
    resume    TEXT,
    faits_chiffres TEXT              -- JSON : liste de {chiffre, unite, description}
);
CREATE INDEX idx_articles_digest ON articles (digest_id);

CREATE TABLE vocabulaire (
    id         INTEGER PRIMARY KEY,
    mot        TEXT NOT NULL UNIQUE,   -- forme normalisee : la cle d'unicite
    affichage  TEXT NOT NULL,          -- le terme tel qu'il apparait dans l'article
    traduction TEXT,
    contexte   TEXT,                   -- la phrase ou il apparait
    article_id INTEGER REFERENCES articles (id) ON DELETE SET NULL,
    carte_id   INTEGER REFERENCES cartes (id) ON DELETE SET NULL,
    vu_le      TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX idx_vocabulaire_article ON vocabulaire (article_id);
