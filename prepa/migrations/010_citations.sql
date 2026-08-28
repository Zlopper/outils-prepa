-- Citations de lecture, saisies a la main.
--
-- Aucun appel LLM ne touche cette table, ni maintenant ni plus tard : c'est la
-- lecture de l'utilisateur, pas celle d'une machine. Une citation inventee par
-- un modele et placee dans une dissertation est une faute que le correcteur
-- voit, et que l'etudiant ne peut pas defendre.
--
-- `notion_sa` porte la forme sans accents ni ligatures, pour que « oeuvre »
-- trouve « œuvre » et « liberte » trouve « liberté ». Le module la calcule
-- avant insertion ; SQLite ne sait pas le faire.
--
-- `carte_id` relie la citation a la carte Anki qu'elle produit. Ces cartes
-- naissent `validee` : contrairement a celles du LLM, leur contenu a ete tape
-- par l'utilisateur, donc la relecture a deja eu lieu au moment de la saisie.

CREATE TABLE citations (
    id              INTEGER PRIMARY KEY,
    texte           TEXT NOT NULL,
    texte_sa        TEXT NOT NULL,
    oeuvre          TEXT NOT NULL,
    oeuvre_sa       TEXT NOT NULL,
    auteur          TEXT,
    page            TEXT,
    notion          TEXT NOT NULL,
    notion_sa       TEXT NOT NULL,
    contre_argument TEXT,
    carte_id        INTEGER REFERENCES cartes (id) ON DELETE SET NULL,
    cree_le         TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX idx_citations_notion ON citations (notion_sa);
CREATE INDEX idx_citations_oeuvre ON citations (oeuvre_sa);
