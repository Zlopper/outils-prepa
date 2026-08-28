"""Moteur de migrations : versions, idempotence, transaction, PRAGMA."""

from __future__ import annotations

import sqlite3

import pytest

from prepa import db, util

# Derniere migration livree : les tests suivent le schema, ils ne le figent pas.
VERSION_COURANTE = max(numero for numero, _ in db.migrations_disponibles())


def test_chemin_base_suit_prepa_db(chemin_db):
    assert db.chemin_base() == chemin_db


def test_migrations_appliquees(base):
    assert db.version(base) == VERSION_COURANTE
    tables = {l["name"] for l in db.lignes(base, "SELECT name FROM sqlite_master WHERE type='table'")}
    assert {
        "chapitres", "erreurs", "colles", "documents", "documents_contenu",
        "calcul_tentatives",
    } <= tables
    colonnes = {l["name"] for l in db.lignes(base, "PRAGMA table_info(documents_contenu)")}
    assert {"contenu", "contenu_sa", "nom_fichier", "nom_fichier_sa"} <= colonnes


def test_migrations_idempotentes(base):
    assert db.appliquer_migrations(base) == []
    assert db.appliquer_migrations(base) == []
    assert db.version(base) == VERSION_COURANTE


def test_init_deux_fois_sans_doublon(cli, chemin_db):
    premier = cli("init")
    second = cli("init")
    assert premier.exit_code == 0 and second.exit_code == 0
    conn = db.connexion()
    assert db.version(conn) == VERSION_COURANTE
    assert conn.execute("SELECT COUNT(*) FROM chapitres").fetchone()[0] == 0


def test_pragmas(base):
    assert base.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert base.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"


def test_cles_etrangeres_actives(base):
    with pytest.raises(sqlite3.IntegrityError):
        base.execute(
            "INSERT INTO erreurs (date, chapitre_id, type_erreur, description)"
            " VALUES ('2026-09-01', 999, 'calcul', 'chapitre inexistant')"
        )


def test_numeros_de_migration_uniques_et_ordonnes():
    numeros = [numero for numero, _ in db.migrations_disponibles()]
    assert numeros == sorted(numeros)
    assert len(numeros) == len(set(numeros))


def test_migration_en_echec_annulee(base, tmp_path, monkeypatch):
    """Une migration qui echoue ne laisse aucune table derriere elle."""
    dossier = tmp_path / "migrations"
    dossier.mkdir()
    (dossier / f"{VERSION_COURANTE + 1:03d}_essai.sql").write_text(
        "CREATE TABLE essai_ok (x); CREATE TABLE chapitres (collision);", encoding="utf-8"
    )
    monkeypatch.setattr(db, "DOSSIER_MIGRATIONS", dossier)
    with pytest.raises(db.ErreurMigration):
        db.appliquer_migrations(base)
    assert db.version(base) == VERSION_COURANTE
    assert not db.table_existe(base, "essai_ok")


def test_migration_python_conditionnelle(base):
    """004 cree toujours la table de contenu ; l'index FTS depend du SQLite local."""
    assert db.table_existe(base, "documents_contenu")
    fts = db.table_existe(base, "documents_fts")
    assert fts == _fts5_compile()


def _fts5_compile() -> bool:
    conn = sqlite3.connect(":memory:")
    try:
        conn.execute("CREATE VIRTUAL TABLE t USING fts5(x)")
        return True
    except sqlite3.Error:
        return False
    finally:
        conn.close()


# --- Migration 005 : le cas qui compte est la base deja peuplee en version 4.

DOCUMENTS_V4 = [
    (1, "/docs/maths_cours_06_ch06.md", "maths_cours_06_ch06.md",
     "Cours d'integration par parties et theoreme des accroissements finis."),
    (2, "/docs/phys_DS_01.tex", "phys_DS_01.tex",
     "Interference lumineuse et equation differentielle."),
]


@pytest.fixture()
def base_version_4(chemin_db, monkeypatch):
    """Une base arretee en version 4, peuplee comme l'aurait fait la phase 1."""
    toutes = db.migrations_disponibles()
    monkeypatch.setattr(db, "migrations_disponibles", lambda: [m for m in toutes if m[0] <= 4])
    conn = db.connexion()
    assert db.version(conn) == 4
    for identifiant, chemin, nom, contenu in DOCUMENTS_V4:
        conn.execute(
            "INSERT INTO documents (id, chemin, nom_fichier, taille, mtime, contenu_ok)"
            " VALUES (?, ?, ?, 10, 1.0, 1)",
            (identifiant, chemin, nom),
        )
        conn.execute(
            "INSERT INTO documents_contenu (document_id, nom_fichier, contenu) VALUES (?, ?, ?)",
            (identifiant, nom, contenu),
        )
    conn.close()
    monkeypatch.setattr(db, "migrations_disponibles", lambda: toutes)


def test_005_remplit_retroactivement(base_version_4):
    """Les colonnes sans accents sont remplies depuis le texte deja en base."""
    conn = db.connexion()
    assert db.version(conn) == VERSION_COURANTE
    lignes = db.lignes(conn, "SELECT * FROM documents_contenu ORDER BY document_id")
    assert len(lignes) == len(DOCUMENTS_V4)
    for ligne, (_, _, nom, contenu) in zip(lignes, DOCUMENTS_V4, strict=True):
        assert ligne["contenu"] == contenu          # source de verite intacte
        assert ligne["contenu_sa"] == util.sans_accents(contenu)
        assert ligne["nom_fichier_sa"] == util.sans_accents(nom)


def test_005_index_reconstruit_sur_les_donnees_existantes(base_version_4):
    """Apres migration, la recherche accentuee trouve les documents d'avant."""
    from prepa import indexation

    conn = db.connexion()
    for chemin_fts in ([True, False] if indexation.fts_disponible(conn) else [False]):
        resultats = indexation.rechercher(conn, "integration", fts=chemin_fts)
        assert [r["id"] for r in resultats] == [1], chemin_fts


def test_005_remplissage_par_lots(chemin_db, monkeypatch):
    """Le remplissage est paginé : plus de documents que la taille d'un lot."""
    import importlib.util

    toutes = db.migrations_disponibles()
    monkeypatch.setattr(db, "migrations_disponibles", lambda: [m for m in toutes if m[0] <= 4])
    conn = db.connexion()
    fichier = dict(toutes)[5]
    spec = importlib.util.spec_from_file_location("migration_005", fichier)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    nombre = module.TAILLE_LOT * 2 + 3
    for identifiant in range(1, nombre + 1):
        conn.execute(
            "INSERT INTO documents (id, chemin, nom_fichier, taille, mtime, contenu_ok)"
            " VALUES (?, ?, 'f.md', 10, 1.0, 1)",
            (identifiant, f"/docs/{identifiant}.md"),
        )
        conn.execute(
            "INSERT INTO documents_contenu (document_id, nom_fichier, contenu)"
            " VALUES (?, 'f.md', ?)",
            (identifiant, f"theoreme numero {identifiant}"),
        )
    conn.close()
    monkeypatch.setattr(db, "migrations_disponibles", lambda: toutes)
    conn = db.connexion()
    assert db.version(conn) == VERSION_COURANTE
    restants = conn.execute(
        "SELECT COUNT(*) FROM documents_contenu WHERE contenu_sa = ''"
    ).fetchone()[0]
    assert restants == 0


# --- Migration 006 : la dette de schema, soldee avant que `calcul` s'y appuie.

@pytest.fixture()
def base_version_5(chemin_db, monkeypatch):
    """Base peuplee arretee en version 5, comme celle d'un utilisateur de phase 1.5."""
    toutes = db.migrations_disponibles()
    monkeypatch.setattr(db, "migrations_disponibles", lambda: [m for m in toutes if m[0] <= 5])
    conn = db.connexion()
    assert db.version(conn) == 5
    conn.execute("INSERT INTO chapitres (id, matiere, numero, titre) VALUES (1,'maths',7,'Suites')")
    conn.execute(
        "INSERT INTO erreurs (id, date, chapitre_id, type_erreur, description, points_perdus)"
        " VALUES (1, '2026-09-15', 1, 'calcul', 'signe oublie', 2)"
    )
    conn.execute(
        "INSERT INTO colles (id, date, colleur, matiere, chapitre_id, sujet, note)"
        " VALUES (1, '2026-09-16', 'Dupont', 'maths', 1, 'suites adjacentes', 14)"
    )
    for identifiant, nom, contenu_ok, contenu in [
        (1, "maths_cours_01.md", 1, "Une œuvre sur l'intégration"),
        (2, "scan.pdf", 0, ""),
        (3, "photo.jpg", 0, ""),
    ]:
        conn.execute(
            "INSERT INTO documents (id, chemin, nom_fichier, taille, mtime, contenu_ok)"
            " VALUES (?, ?, ?, 10, 1.0, ?)",
            (identifiant, f"/docs/{nom}", nom, contenu_ok),
        )
        conn.execute(
            "INSERT INTO documents_contenu"
            " (document_id, nom_fichier, contenu, nom_fichier_sa, contenu_sa)"
            " VALUES (?, ?, ?, ?, ?)",
            (identifiant, nom, contenu, nom, contenu),
        )
    conn.close()
    monkeypatch.setattr(db, "migrations_disponibles", lambda: toutes)


def test_006_conserve_les_donnees(base_version_5):
    conn = db.connexion()
    assert db.version(conn) == VERSION_COURANTE
    assert conn.execute("SELECT description FROM erreurs").fetchone()[0] == "signe oublie"
    colle = conn.execute("SELECT * FROM colles").fetchone()
    assert colle["sujet"] == "suites adjacentes" and colle["chapitre_id"] == 1


def test_006_extraction_remplace_contenu_ok(base_version_5):
    conn = db.connexion()
    colonnes = {l["name"] for l in db.lignes(conn, "PRAGMA table_info(documents)")}
    assert "extraction" in colonnes and "contenu_ok" not in colonnes
    motifs = dict(conn.execute("SELECT nom_fichier, extraction FROM documents").fetchall())
    assert motifs["maths_cours_01.md"] == "ok"
    assert motifs["photo.jpg"] == "non_supporte"     # cause certaine
    assert motifs["scan.pdf"] == "inconnu"           # non reconstituable apres coup


def test_006_extraction_contrainte(base_version_5):
    conn = db.connexion()
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE documents SET extraction = 'peut-etre' WHERE id = 1")


def test_006_ligatures_recalculees(base_version_5):
    conn = db.connexion()
    ligne = conn.execute("SELECT * FROM documents_contenu WHERE document_id = 1").fetchone()
    assert "œuvre" in ligne["contenu"]           # source de verite intacte
    assert "oeuvre" in ligne["contenu_sa"]
    assert "integration" in ligne["contenu_sa"]


@pytest.mark.parametrize("table", ["erreurs", "colles"])
def test_006_check_de_format_sur_les_dates(base_version_5, table):
    conn = db.connexion()
    colonnes = {
        "erreurs": "(date, type_erreur, description) VALUES (?, 'calcul', 'x')",
        "colles": "(date, colleur, matiere, sujet) VALUES (?, 'D', 'maths', 'x')",
    }[table]
    for mauvaise in ["15/09/2026", "2026-9-5", "hier", "20260915", ""]:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(f"INSERT INTO {table} {colonnes}", (mauvaise,))
    conn.execute(f"INSERT INTO {table} {colonnes}", ("2026-09-17",))


@pytest.mark.parametrize("table", ["erreurs", "colles"])
def test_006_index_recrees(base_version_5, table):
    conn = db.connexion()
    index = {
        l["name"]
        for l in db.lignes(
            conn,
            "SELECT name FROM sqlite_master WHERE type = 'index' AND tbl_name = ?",
            (table,),
        )
    }
    assert f"idx_{table}_date" in index


def test_006_cles_etrangeres_intactes(base_version_5):
    """La reconstruction des tables ne doit casser ni la contrainte ni le SET NULL."""
    conn = db.connexion()
    assert db.lignes(conn, "PRAGMA foreign_key_check") == []
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO erreurs (date, chapitre_id, type_erreur, description)"
            " VALUES ('2026-09-17', 999, 'calcul', 'chapitre inexistant')"
        )
    conn.execute("DELETE FROM chapitres WHERE id = 1")
    assert conn.execute("SELECT chapitre_id FROM erreurs").fetchone()[0] is None
    assert conn.execute("SELECT chapitre_id FROM colles").fetchone()[0] is None


def test_006_refuse_une_date_hors_format_plutot_que_dechouer(chemin_db, monkeypatch):
    """Une date illisible arrete la migration avec un message actionnable, sans rien perdre."""
    toutes = db.migrations_disponibles()
    monkeypatch.setattr(db, "migrations_disponibles", lambda: [m for m in toutes if m[0] <= 5])
    conn = db.connexion()
    conn.execute(
        "INSERT INTO erreurs (id, date, type_erreur, description)"
        " VALUES (1, '15/09/2026', 'calcul', 'date heritee illisible')"
    )
    conn.close()
    monkeypatch.setattr(db, "migrations_disponibles", lambda: toutes)
    with pytest.raises(db.ErreurMigration) as capture:
        db.connexion()
    message = str(capture.value)
    assert "AAAA-MM-JJ" in message and "15/09/2026" in message
    conn = db.connexion(migrer=False)
    assert db.version(conn) == 5                                   # rien n'a bouge
    assert conn.execute("SELECT COUNT(*) FROM erreurs").fetchone()[0] == 1
