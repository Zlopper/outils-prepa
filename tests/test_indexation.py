"""Indexation : parsing tolerant, scan incremental, recherche FTS5 et repli LIKE."""

from __future__ import annotations

import sys
import time

import pytest

from prepa import db, indexation
from conftest import sortie
from pdf_minimal import pdf_minimal

MOT_RARE = "hapaxlegomene"

CONFORMES = {
    "maths/maths_cours_07_ch07_suites-adjacentes.md": "Cours : le lemme de Cesaro et les suites.",
    "maths/maths_DM_02_ch07.tex": "Enonce du DM 2.",
    "maths/maths_corrige_03.txt": "Corrige du DS 3.",
    "maths/maths_TD_05_ch06_integration.md": "TD d'integration par parties.",
    "maths/maths_colle_01.txt": "Colle 1.",
    "physique/phys_cours_12_ch12.md": "Optique geometrique.",
    "physique/phys_TP_04.txt": "TP oscilloscope.",
    "physique/phys_DS_01_ch01_optique.tex": "DS d'optique.",
}
HORS_CONVENTION = {
    "maths/notes du 12 septembre.md": "Notes en vrac.",
    "physique/IMG_20260912_optique.txt": "Photo du tableau.",
    "maths/td3.md": "Sans convention.",
}


@pytest.fixture()
def arborescence(tmp_path):
    """12 fichiers dont 3 hors convention, 1 PDF, 1 markdown a mot rare."""
    racine = tmp_path / "documents"
    for chemin_relatif, contenu in {**CONFORMES, **HORS_CONVENTION}.items():
        fichier = racine / chemin_relatif
        fichier.parent.mkdir(parents=True, exist_ok=True)
        fichier.write_text(contenu, encoding="utf-8")
    (racine / "maths" / "maths_DS_03_ch07_suites-adjacentes.pdf").write_bytes(
        pdf_minimal(f"Devoir surveille sur les suites adjacentes et le {MOT_RARE}")
    )
    # Bruit qui doit etre ignore.
    (racine / "node_modules").mkdir()
    (racine / "node_modules" / "paquet.md").write_text("bruit", encoding="utf-8")
    (racine / ".git").mkdir()
    (racine / ".git" / "config").write_text("bruit", encoding="utf-8")
    (racine / "physique" / ".brouillon.md").write_text("bruit", encoding="utf-8")
    return racine


def test_parse_nom_conforme():
    champs = indexation.parse_nom("maths_DS_03_ch07_suites-adjacentes.pdf")
    assert champs == {
        "matiere": "maths", "type_doc": "DS", "numero": 3, "chapitre_num": 7,
        "slug": "suites-adjacentes", "conforme": True,
    }


def test_parse_nom_sans_chapitre_ni_slug():
    champs = indexation.parse_nom("maths_corrige_03.pdf")
    assert (champs["matiere"], champs["type_doc"], champs["numero"]) == ("maths", "corrige", 3)
    assert champs["chapitre_num"] is None and champs["slug"] is None


@pytest.mark.parametrize(
    "nom",
    ["notes du 12 septembre.md", "td3.md", "IMG_20260912.txt", "", "___.pdf",
     "maths_XX_03.pdf", "zzz_DS_03.pdf", "maths_DS_.pdf", "maths_DS_9999.pdf"],
)
def test_parse_nom_tolerant(nom):
    """Un nom bizarre ne leve jamais : il est simplement declare non conforme."""
    champs = indexation.parse_nom(nom)
    assert champs["conforme"] is False
    assert champs["matiere"] is None and champs["numero"] is None


def test_scan_indexe_douze_documents(cli, arborescence, base):
    resultat = cli("index", "scan", str(arborescence))
    assert resultat.exit_code == 0, sortie(resultat)
    assert base.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 12
    assert "12 nouveaux" in resultat.stdout


def test_scan_ignore_le_bruit(cli, arborescence, base):
    cli("index", "scan", str(arborescence))
    chemins = [l["chemin"] for l in db.lignes(base, "SELECT chemin FROM documents")]
    assert not any("node_modules" in c or "/.git/" in c or "brouillon" in c for c in chemins)


def test_second_scan_incremental(cli, arborescence, base):
    cli("index", "scan", str(arborescence))
    depart = time.monotonic()
    resultat = cli("index", "scan", str(arborescence))
    duree = time.monotonic() - depart
    assert "0 nouveaux, 0 mis a jour, 12 inchanges" in resultat.stdout
    assert duree < 1.0
    assert base.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 12


def test_scan_reindexe_un_fichier_modifie(cli, arborescence, base):
    cli("index", "scan", str(arborescence))
    fichier = arborescence / "maths" / "maths_colle_01.txt"
    fichier.write_text("Colle 1 : theoreme de Rolle et accroissements finis.", encoding="utf-8")
    resultat = cli("index", "scan", str(arborescence))
    assert "0 nouveaux, 1 mis a jour, 11 inchanges" in resultat.stdout
    assert base.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 12
    assert indexation.rechercher(base, "Rolle")


def test_scan_force(cli, arborescence):
    cli("index", "scan", str(arborescence))
    resultat = cli("index", "scan", str(arborescence), "--force")
    assert "0 nouveaux, 12 mis a jour" in resultat.stdout


def test_find_mot_rare_dans_un_pdf(cli, arborescence):
    pytest.importorskip("pypdf")
    cli("index", "scan", str(arborescence))
    resultat = cli("index", "find", MOT_RARE)
    assert resultat.exit_code == 0
    assert "maths_DS_03_ch07_suites-adjacentes.pdf" in resultat.stdout
    assert len(resultat.stdout.strip().splitlines()) == 2   # entete + 1 resultat


def test_find_mot_rare_dans_un_markdown(cli, arborescence):
    cli("index", "scan", str(arborescence))
    resultat = cli("index", "find", "Cesaro")
    assert "maths_cours_07_ch07_suites-adjacentes.md" in resultat.stdout


@pytest.mark.parametrize("fts", [True, False])
def test_rechercher_les_deux_chemins(cli, arborescence, base, fts):
    """La meme fonction sert FTS5 et le repli LIKE ; les deux sont couverts."""
    if fts and not indexation.fts_disponible(base):
        pytest.skip("FTS5 absent de ce SQLite")
    cli("index", "scan", str(arborescence))
    resultats = indexation.rechercher(base, "Cesaro", fts=fts)
    assert [r["nom_fichier"] for r in resultats] == ["maths_cours_07_ch07_suites-adjacentes.md"]
    assert indexation.rechercher(base, "motabsent", fts=fts) == []


@pytest.mark.parametrize("fts", [True, False])
def test_recherche_saisie_hostile(cli, arborescence, base, fts):
    """Une requete pleine de syntaxe FTS ne doit pas faire remonter d'exception."""
    if fts and not indexation.fts_disponible(base):
        pytest.skip("FTS5 absent de ce SQLite")
    cli("index", "scan", str(arborescence))
    for requete in ['"', "NEAR(", "a OR b", "*", "'", "%_%"]:
        assert isinstance(indexation.rechercher(base, requete, fts=fts), list)


def test_find_filtres(cli, arborescence, base):
    cli("index", "scan", str(arborescence))
    cli("chap", "add", "maths", "7", "Suites adjacentes")
    cli("index", "scan", str(arborescence), "--force")   # rattache les documents au chapitre
    par_matiere = indexation.rechercher(base, "de", matiere="physique")
    assert all(r["matiere"] == "physique" for r in par_matiere)
    par_type = indexation.rechercher(base, "de", type_doc="DS")
    assert all(r["type_doc"] == "DS" for r in par_type)
    resultat = cli("index", "find", "suites", "--chap", "m7")
    assert resultat.exit_code == 0
    assert "m7" in resultat.stdout


def test_find_sans_resultat(cli, arborescence):
    cli("index", "scan", str(arborescence))
    resultat = cli("index", "find", "motalpha")
    assert resultat.exit_code != 0
    assert "aucun resultat" in resultat.stdout


def test_verifier_liste_exactement_les_non_conformes(cli, arborescence):
    resultat = cli("index", "verifier", str(arborescence))
    assert resultat.exit_code == 0
    lignes = resultat.stdout.strip().splitlines()[1:]
    assert len(lignes) == len(HORS_CONVENTION)
    for chemin in HORS_CONVENTION:
        assert any(chemin.split("/")[-1] in ligne for ligne in lignes)
    for chemin in CONFORMES:
        assert not any(chemin.split("/")[-1] in ligne for ligne in lignes)


def test_verifier_propose_un_nom_conforme(cli, arborescence):
    resultat = cli("index", "verifier", str(arborescence))
    assert "maths_TD_03.md" in resultat.stdout        # td3.md
    assert "phys_" in resultat.stdout                 # matiere deduite du dossier


def test_pdf_sans_pypdf(cli, arborescence, base, monkeypatch):
    """Sans pypdf, le PDF est indexe sans contenu, sans crash ni exception."""
    monkeypatch.setitem(sys.modules, "pypdf", None)
    resultat = cli("index", "scan", str(arborescence))
    assert resultat.exit_code == 0, sortie(resultat)
    assert base.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 12
    ligne = base.execute("SELECT * FROM documents WHERE nom_fichier LIKE '%.pdf'").fetchone()
    assert ligne["extraction"] == "sans_outil"
    assert "avertissement" in sortie(resultat)
    assert cli("index", "find", "Cesaro").exit_code == 0   # le reste fonctionne


def test_extraction_plafonnee(tmp_path, monkeypatch):
    fichier = tmp_path / "maths_cours_01.md"
    fichier.write_text("a" * (indexation.CONTENU_MAX * 2), encoding="utf-8")
    texte, extraction = indexation.extraire_texte(fichier)
    assert extraction == "ok" and len(texte) == indexation.CONTENU_MAX


def test_gros_fichier_ignore(cli, tmp_path, base, monkeypatch):
    # La constante est patchee la ou `indexer` la lit, c'est-a-dire dans
    # `logique` : depuis l'extraction, `indexation.TAILLE_MAX` n'est qu'une
    # reexportation, et la reaffecter ne change pas ce que le metier consulte.
    monkeypatch.setattr(indexation.logique, "TAILLE_MAX", 100)
    racine = tmp_path / "docs"
    racine.mkdir()
    (racine / "maths_cours_01.md").write_text("x" * 500, encoding="utf-8")
    (racine / "maths_cours_02.md").write_text("court", encoding="utf-8")
    cli("index", "scan", str(racine))
    assert base.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 1


def test_scan_dossier_absent(cli):
    resultat = cli("index", "scan", "/dossier/qui/nexiste/pas")
    assert resultat.exit_code == 1
    assert "introuvable" in sortie(resultat)


# --- C5 : recherche insensible aux accents, sur les deux chemins.

ACCENTUE = "Cours : intégration par parties, théorème des accroissements finis."


@pytest.fixture()
def arborescence_accentuee(tmp_path):
    racine = tmp_path / "documents"
    racine.mkdir()
    (racine / "maths_cours_06_ch06.md").write_text(ACCENTUE, encoding="utf-8")
    (racine / "maths_cours_09_ch09.md").write_text("Suites et series.", encoding="utf-8")
    return racine


@pytest.mark.parametrize("fts", [True, False])
@pytest.mark.parametrize("requete", ["integration", "intégration", "INTEGRATION", "Intégration"])
def test_recherche_insensible_aux_accents(cli, arborescence_accentuee, base, fts, requete):
    if fts and not indexation.fts_disponible(base):
        pytest.skip("FTS5 absent de ce SQLite")
    cli("index", "scan", str(arborescence_accentuee))
    resultats = indexation.rechercher(base, requete, fts=fts)
    assert [r["nom_fichier"] for r in resultats] == ["maths_cours_06_ch06.md"], (requete, fts)


@pytest.mark.parametrize("requete", ["theoreme", "théorème", "THEOREME"])
def test_find_accents_par_le_cli(cli, arborescence_accentuee, requete):
    cli("index", "scan", str(arborescence_accentuee))
    avec_fts = cli("index", "find", requete)
    sans_fts = cli("index", "find", requete, "--sans-fts")
    assert avec_fts.exit_code == 0, sortie(avec_fts)
    assert "maths_cours_06_ch06.md" in avec_fts.stdout
    assert sans_fts.stdout == avec_fts.stdout      # les deux chemins concordent


def test_contenu_reste_la_source_de_verite(cli, arborescence_accentuee, base):
    """Seules les colonnes d'index sont repliees ; le texte affichable garde ses accents."""
    cli("index", "scan", str(arborescence_accentuee))
    ligne = base.execute(
        "SELECT * FROM documents_contenu k JOIN documents d ON d.id = k.document_id"
        " WHERE d.nom_fichier = 'maths_cours_06_ch06.md'"
    ).fetchone()
    assert "intégration" in ligne["contenu"]
    assert "integration" in ligne["contenu_sa"] and "é" not in ligne["contenu_sa"]


def test_reindexation_met_a_jour_les_colonnes_repliees(cli, arborescence_accentuee, base):
    cli("index", "scan", str(arborescence_accentuee))
    (arborescence_accentuee / "maths_cours_06_ch06.md").write_text(
        "Nouveau contenu : équivalents et développements limités.", encoding="utf-8"
    )
    cli("index", "scan", str(arborescence_accentuee))
    for chemin_fts in ([True, False] if indexation.fts_disponible(base) else [False]):
        assert indexation.rechercher(base, "equivalents", fts=chemin_fts)
        assert not indexation.rechercher(base, "integration", fts=chemin_fts)


def test_suppression_du_contenu_nettoie_lindex(cli, arborescence_accentuee, base):
    """Le declencheur de suppression retire bien l'entree de l'index plein texte."""
    if not indexation.fts_disponible(base):
        pytest.skip("FTS5 absent de ce SQLite")
    cli("index", "scan", str(arborescence_accentuee))
    base.execute("DELETE FROM documents WHERE nom_fichier = 'maths_cours_06_ch06.md'")
    assert indexation.rechercher(base, "integration", fts=True) == []


def test_reconstruire(cli, arborescence_accentuee, base):
    cli("index", "scan", str(arborescence_accentuee))
    resultat = cli("index", "reconstruire")
    assert resultat.exit_code == 0
    if indexation.fts_disponible(base):
        assert "2 documents" in resultat.stdout
        assert indexation.rechercher(base, "integration", fts=True)
    else:
        assert "LIKE" in resultat.stdout


def test_reconstruire_repare_un_index_derive(cli, arborescence_accentuee, base):
    """Une ecriture faite hors declencheurs laisse l'index en retard ; rebuild repare."""
    if not indexation.fts_disponible(base):
        pytest.skip("FTS5 absent de ce SQLite")
    cli("index", "scan", str(arborescence_accentuee))
    base.execute("INSERT INTO documents_fts (documents_fts) VALUES ('delete-all')")
    assert indexation.rechercher(base, "integration", fts=True) == []
    assert cli("index", "reconstruire").exit_code == 0
    assert indexation.rechercher(base, "integration", fts=True)


# --- Migration 006 : le motif d'extraction et les ligatures.

def test_extraction_ok_sur_du_texte(tmp_path):
    fichier = tmp_path / "maths_cours_01.md"
    fichier.write_text("du texte", encoding="utf-8")
    assert indexation.extraire_texte(fichier) == ("du texte", "ok")


def test_extraction_non_supporte(tmp_path):
    fichier = tmp_path / "photo.jpg"
    fichier.write_bytes(b"\xff\xd8\xff")
    assert indexation.extraire_texte(fichier) == ("", "non_supporte")


def test_extraction_sans_outil(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "pypdf", None)
    fichier = tmp_path / "scan.pdf"
    fichier.write_bytes(pdf_minimal("peu importe"))
    assert indexation.extraire_texte(fichier) == ("", "sans_outil")


def test_extraction_echec_sur_un_pdf_casse(tmp_path):
    pytest.importorskip("pypdf")
    fichier = tmp_path / "casse.pdf"
    fichier.write_bytes(b"%PDF-1.4\nceci n'est pas un PDF\n")
    texte, motif = indexation.extraire_texte(fichier)
    assert texte == "" and motif == "echec"


def test_scan_enregistre_le_motif(cli, arborescence, base):
    cli("index", "scan", str(arborescence))
    motifs = dict(base.execute("SELECT nom_fichier, extraction FROM documents").fetchall())
    assert motifs["maths_cours_07_ch07_suites-adjacentes.md"] == "ok"
    assert all(motif in {"ok", "sans_outil", "non_supporte", "echec"} for motif in motifs.values())


@pytest.mark.parametrize("requete", ["oeuvre", "œuvre", "OEUVRE"])
def test_recherche_replie_les_ligatures(cli, tmp_path, base, requete):
    racine = tmp_path / "docs"
    racine.mkdir()
    (racine / "fr_cours_01.md").write_text(
        "Une œuvre majeure, lue ex æquo.", encoding="utf-8"
    )
    cli("index", "scan", str(racine))
    for chemin_fts in ([True, False] if indexation.fts_disponible(base) else [False]):
        assert indexation.rechercher(base, requete, fts=chemin_fts), (requete, chemin_fts)
