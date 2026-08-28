"""Les garde-fous sont-ils branches ?

Un test de garde qui n'a jamais echoue n'a pas ete prouve fonctionnel. Celui
d'architecture est reste vert plusieurs phases durant alors qu'il ne verifiait
plus rien : il reparsait la source deux fois et comparait des identites de
noeuds appartenant a deux arbres differents, si bien que sa condition etait
toujours fausse.

Chaque test ici construit deliberement une infraction et exige que le
verificateur la rejette. Ils protegent les verificateurs, pas le code.
"""

from __future__ import annotations

import shutil
import sqlite3
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

RACINE = Path(__file__).parent.parent


# --- Le verificateur d'architecture ---------------------------------------

def _copier_projet(destination: Path) -> Path:
    """Copie le projet dans un arbre jetable ou l'on peut casser ce qu'on veut."""
    shutil.copytree(
        RACINE, destination,
        ignore=shutil.ignore_patterns(
            ".venv", ".git", "__pycache__", "*.pyc", "build", "*.egg-info",
            ".pytest_cache", "*.db", "*.db-wal", "*.db-shm",
        ),
    )
    return destination


def _lancer_architecture(projet: Path, motif: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "pytest", "tests/test_architecture.py", "-q", "-k", motif,
         "-p", "no:cacheprovider"],
        capture_output=True, text=True, cwd=projet, timeout=300,
    )


@pytest.fixture(scope="module")
def projet_jetable(tmp_path_factory):
    return _copier_projet(tmp_path_factory.mktemp("garde") / "projet")


def test_le_verificateur_passe_sur_le_projet_intact(projet_jetable):
    """Point de reference : sans infraction, il doit etre vert."""
    resultat = _lancer_architecture(projet_jetable, "affiche or sql")
    assert resultat.returncode == 0, resultat.stdout[-2000:]


def _avec_infraction(projet_jetable, tmp_path, fichier: str, ajout: str) -> Path:
    """Une copie du projet ou un fichier porte l'infraction demandee."""
    copie = _copier_projet(tmp_path / "casse")
    cible = copie / fichier
    cible.write_text(cible.read_text(encoding="utf-8") + ajout, encoding="utf-8")
    return copie


def test_un_print_dans_la_logique_est_rejete(projet_jetable, tmp_path):
    copie = _avec_infraction(
        projet_jetable, tmp_path, "prepa/carnet/logique.py",
        '\n\ndef infraction():\n    print("je ne devrais pas exister")\n',
    )
    resultat = _lancer_architecture(copie, "affiche")
    assert resultat.returncode != 0, "le verificateur laisse passer un print"
    assert "carnet" in resultat.stdout


def test_du_sql_dans_le_cli_est_rejete(projet_jetable, tmp_path):
    copie = _avec_infraction(
        projet_jetable, tmp_path, "prepa/carnet/__init__.py",
        '\n\ndef infraction(conn):\n    return conn.execute("SELECT * FROM erreurs")\n',
    )
    resultat = _lancer_architecture(copie, "necrit_aucun_sql")
    assert resultat.returncode != 0, "le verificateur laisse passer du SQL dans le CLI"


def test_du_sql_en_ligne_dans_le_metier_est_rejete(projet_jetable, tmp_path):
    copie = _avec_infraction(
        projet_jetable, tmp_path, "prepa/carnet/logique.py",
        '\n\ndef infraction(conn):\n    return db.lignes(conn, "SELECT * FROM erreurs")\n',
    )
    resultat = _lancer_architecture(copie, "regroupe")
    assert resultat.returncode != 0, "le verificateur laisse passer du SQL en ligne"


def test_une_docstring_qui_parle_de_sql_reste_acceptee(projet_jetable, tmp_path):
    """L'inverse compte aussi : un verificateur qui accuse a tort finit debranche."""
    copie = _avec_infraction(
        projet_jetable, tmp_path, "prepa/carnet/logique.py",
        '\n\ndef innocente():\n    """Explique ON DELETE SET NULL et un SELECT, sans en faire."""\n'
        "    return None\n",
    )
    resultat = _lancer_architecture(copie, "regroupe or necrit_aucun_sql")
    assert resultat.returncode == 0, resultat.stdout[-2000:]


def test_une_dependance_lourde_au_demarrage_est_rejetee(projet_jetable, tmp_path):
    copie = _avec_infraction(
        projet_jetable, tmp_path, "prepa/carnet/__init__.py", "\n\nimport sympy  # noqa\n",
    )
    resultat = _lancer_architecture(copie, "demarrage")
    assert resultat.returncode != 0, "le verificateur laisse passer un import lourd"


def test_un_import_danthropic_hors_de_llm_est_rejete(projet_jetable, tmp_path):
    copie = _avec_infraction(
        projet_jetable, tmp_path, "prepa/carnet/logique.py", "\n\nimport anthropic  # noqa\n",
    )
    resultat = _lancer_architecture(copie, "anthropic")
    assert resultat.returncode != 0, "anthropic peut etre importe n'importe ou"


def test_un_import_de_genanki_hors_de_apkg_est_rejete(projet_jetable, tmp_path):
    copie = _avec_infraction(
        projet_jetable, tmp_path, "prepa/carnet/logique.py", "\n\nimport genanki  # noqa\n",
    )
    resultat = _lancer_architecture(copie, "apkg_est_partage")
    assert resultat.returncode != 0, "genanki peut etre importe n'importe ou"


def test_un_appel_llm_dans_citations_est_rejete(projet_jetable, tmp_path):
    copie = _avec_infraction(
        projet_jetable, tmp_path, "prepa/citations/logique.py",
        "\n\ndef infraction():\n    from prepa import llm\n    return llm.MODELE\n",
    )
    resultat = _lancer_architecture(copie, "citations_nappelle_jamais")
    assert resultat.returncode != 0, "citations peut appeler le LLM"


# --- Le verrou d'export ---------------------------------------------------

def _carte(statut: str, guid: str = "g1") -> dict:
    return {
        "guid": guid, "recto": "r", "verso": "v", "statut": statut,
        "type_carte": "theoreme_demo", "tags": [],
    }


@pytest.mark.parametrize("statut", ["brouillon", "rejetee", "exportee", None, "", "VALIDEE"])
def test_le_verrou_rejette_tout_statut_non_valide(statut, tmp_path):
    """Le verrou doit refuser, quel que soit le statut presente."""
    from prepa import apkg

    cible = tmp_path / "interdit.apkg"
    with pytest.raises(apkg.ErreurExport):
        apkg.ecrire("D", [_carte(statut)], cible)
    assert not cible.exists(), "un paquet a ete ecrit malgre le refus"


def test_le_verrou_accepte_une_carte_validee(tmp_path):
    """Le controle inverse : sans lui, un verrou casse qui refuse tout passerait."""
    from prepa import apkg

    cible = tmp_path / "permis.apkg"
    assert apkg.ecrire("D", [_carte("validee")], cible) == 1
    assert zipfile.is_zipfile(cible)


def test_le_verrou_refuse_un_lot_ou_une_seule_carte_est_douteuse(tmp_path):
    from prepa import apkg

    cible = tmp_path / "melange.apkg"
    lot = [_carte("validee", "g1"), _carte("validee", "g2"), _carte("brouillon", "g3")]
    with pytest.raises(apkg.ErreurExport):
        apkg.ecrire("D", lot, cible)
    assert not cible.exists()


def test_le_schema_refuse_un_statut_invente(base):
    """Seconde barriere : l'enumeration de la table."""
    base.execute(
        "INSERT INTO cartes (guid, type_carte, recto, verso) VALUES ('g','theoreme_demo','r','v')"
    )
    for invente in ("exportable", "valide", "VALIDEE", "brouillon2", ""):
        with pytest.raises(sqlite3.IntegrityError):
            base.execute("UPDATE cartes SET statut = ? WHERE guid = 'g'", (invente,))
