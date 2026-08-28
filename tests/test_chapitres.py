"""Chapitres : resolution de reference, import en masse, suppression protegee."""

from __future__ import annotations

import pytest

from prepa import chapitres, db
from prepa.util import ErreurSaisie
from conftest import sortie

PROGRAMME = "\n".join(
    [f"maths;{i};Chapitre maths {i}" for i in range(1, 11)]
    + [f"physique;{i};Chapitre physique {i}" for i in range(1, 8)]
    + [f"chimie;{i};Chapitre chimie {i}" for i in range(1, 4)]
)


@pytest.fixture()
def programme(tmp_path):
    fichier = tmp_path / "programme.txt"
    fichier.write_text(PROGRAMME + "\n", encoding="utf-8")
    return fichier


def test_import_cree_vingt_chapitres(cli, programme, base):
    resultat = cli("chap", "import", str(programme))
    assert resultat.exit_code == 0
    assert base.execute("SELECT COUNT(*) FROM chapitres").fetchone()[0] == 20


def test_import_rejouable(cli, programme, base):
    cli("chap", "import", str(programme))
    resultat = cli("chap", "import", str(programme))
    assert resultat.exit_code == 0
    assert base.execute("SELECT COUNT(*) FROM chapitres").fetchone()[0] == 20


def test_import_signale_les_lignes_invalides(cli, tmp_path, base):
    fichier = tmp_path / "sale.txt"
    fichier.write_text(
        "# commentaire\n\nmaths;1;Bon\nn'importe quoi\nxyz;2;Matiere inconnue\n", encoding="utf-8"
    )
    resultat = cli("chap", "import", str(fichier))
    assert resultat.exit_code == 1
    assert base.execute("SELECT COUNT(*) FROM chapitres").fetchone()[0] == 1


def test_ls_trie_par_numero(cli, programme):
    cli("chap", "import", str(programme))
    resultat = cli("chap", "ls", "maths")
    assert resultat.exit_code == 0
    numeros = [ligne.split()[2] for ligne in resultat.stdout.strip().splitlines()[1:]]
    assert numeros == [str(i) for i in range(1, 11)]
    assert "physique" not in resultat.stdout


def test_doublon_refuse(cli, programme):
    cli("chap", "import", str(programme))
    resultat = cli("chap", "add", "maths", "7", "Doublon")
    assert resultat.exit_code != 0
    assert "existe deja" in sortie(resultat)


def test_resoudre_ref_formes(cli, programme, base):
    cli("chap", "import", str(programme))
    attendu = base.execute(
        "SELECT id FROM chapitres WHERE matiere='maths' AND numero=7"
    ).fetchone()["id"]
    assert chapitres.resoudre_ref(base, "m7") == attendu
    assert chapitres.resoudre_ref(base, "M7") == attendu
    assert chapitres.resoudre_ref(base, "maths7") == attendu
    assert chapitres.resoudre_ref(base, str(attendu)) == attendu
    assert chapitres.resoudre_ref(base, "chapitre maths 7") == attendu
    assert chapitres.resoudre_ref(base, None) is None
    assert chapitres.resoudre_ref(base, "-") is None
    assert chapitres.resoudre_ref(base, "m99") is None
    assert chapitres.resoudre_ref(base, "zzz") is None


def test_resoudre_ref_sans_accents(cli, base):
    cli("chap", "add", "maths", "3", "Suites numériques")
    identifiant = base.execute("SELECT id FROM chapitres").fetchone()["id"]
    assert chapitres.resoudre_ref(base, "numeriques") == identifiant
    assert chapitres.resoudre_ref(base, "NUMÉRIQUES") == identifiant


def test_resoudre_ref_ambigue(cli, base):
    cli("chap", "add", "maths", "3", "Suites numériques")
    cli("chap", "add", "maths", "7", "Suites adjacentes")
    with pytest.raises(chapitres.RefAmbigue) as capture:
        chapitres.resoudre_ref(base, "suites")
    assert len(capture.value.candidats) == 2
    assert "m3" in str(capture.value) and "m7" in str(capture.value)


def test_resoudre_ref_titre_exact_leve_lambiguite(cli, base):
    cli("chap", "add", "maths", "3", "Suites")
    cli("chap", "add", "maths", "7", "Suites adjacentes")
    identifiant = base.execute("SELECT id FROM chapitres WHERE numero=3").fetchone()["id"]
    assert chapitres.resoudre_ref(base, "suites") == identifiant


def test_resoudre_matiere_par_prefixe():
    assert chapitres.resoudre_matiere("m") == "maths"
    assert chapitres.resoudre_matiere("phys") == "physique"
    assert chapitres.resoudre_matiere("FR") == "francais"
    with pytest.raises(ErreurSaisie):
        chapitres.resoudre_matiere("zz")


def test_mv_renomme(cli, base):
    cli("chap", "add", "maths", "7", "Ancien")
    assert cli("chap", "mv", "m7", "Nouveau titre").exit_code == 0
    assert base.execute("SELECT titre FROM chapitres").fetchone()["titre"] == "Nouveau titre"


def test_rm_refuse_si_reference(cli, base):
    cli("chap", "add", "maths", "7", "Suites")
    cli("carnet", "add", "m7", "calc", "une erreur")
    resultat = cli("chap", "rm", "m7")
    assert resultat.exit_code == 1
    assert "erreurs" in sortie(resultat)
    assert base.execute("SELECT COUNT(*) FROM chapitres").fetchone()[0] == 1


def test_rm_force_conserve_les_lignes(cli, base):
    cli("chap", "add", "maths", "7", "Suites")
    cli("carnet", "add", "m7", "calc", "une erreur")
    assert cli("chap", "rm", "m7", "--force").exit_code == 0
    assert base.execute("SELECT COUNT(*) FROM chapitres").fetchone()[0] == 0
    ligne = base.execute("SELECT * FROM erreurs").fetchone()
    assert ligne is not None and ligne["chapitre_id"] is None


def test_rm_sans_reference(cli, base):
    cli("chap", "add", "maths", "7", "Suites")
    assert cli("chap", "rm", "m7").exit_code == 0
    assert base.execute("SELECT COUNT(*) FROM chapitres").fetchone()[0] == 0


def test_references_decouvertes_par_le_schema(cli, base):
    cli("chap", "add", "maths", "7", "Suites")
    identifiant = base.execute("SELECT id FROM chapitres").fetchone()["id"]
    assert chapitres.references(base, identifiant) == []
    cli("colles", "add", "Dupont", "maths", "suites", "--chap", "m7")
    assert chapitres.references(base, identifiant) == [("colles", 1)]
