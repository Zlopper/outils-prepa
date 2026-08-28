"""Contrat de suppression : retirer le fichier d'un module ne casse rien d'autre.

L'absence est simulee par un chercheur `sys.meta_path` qui leve ImportError,
dans un sous-processus pour ne pas polluer l'interpreteur des autres tests.
"""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path

import pytest

from prepa.cli import MODULES

MODULES_METIER = [
    "chapitres", "carnet", "colles", "indexation", "calcul", "anki",
    "anglais", "citations", "web",
]
# Le pivot mis a part : son retrait emporte legitimement ceux qui l'importent.
MODULES_SUPPRIMABLES = [m for m in MODULES_METIER if m != "chapitres"]
COMMANDES = {
    "chapitres": "chap", "carnet": "carnet", "colles": "colles",
    "indexation": "index", "calcul": "calcul", "anki": "anki",
    "anglais": "anglais", "citations": "cit", "web": "web",
}

# Le pivot et les deux modules techniques sont les seuls imports internes permis.
# `llm` est une bibliotheque, pas un module metier : aucune commande, aucun
# statut de pivot. Un module a le droit de s'en servir comme de `db` ou `util`.
IMPORTS_AUTORISES = {
    "prepa", "prepa.chapitres", "prepa.db", "prepa.util", "prepa.cli",
    "prepa.llm", "prepa.apkg",
}

SCRIPT = '''
import json, sys

CIBLE = sys.argv[1]


class Bloqueur:
    """Simule la disparition du fichier du module."""

    def find_spec(self, nom, chemin=None, cible=None):
        if nom == "prepa." + CIBLE:
            raise ImportError("module simule absent : " + nom)
        return None


sys.meta_path.insert(0, Bloqueur())

import prepa.cli
from typer.testing import CliRunner

runner = CliRunner()
resultats = {}
aide = runner.invoke(prepa.cli.app, ["--help"])
resultats["aide_code"] = aide.exit_code
resultats["aide"] = aide.stdout
resultats["init"] = runner.invoke(prepa.cli.app, ["init"]).exit_code
for commande in sys.argv[2:]:
    resultats[commande] = runner.invoke(prepa.cli.app, [commande, "--help"]).exit_code
resultats["chap_add"] = runner.invoke(
    prepa.cli.app, ["chap", "add", "maths", "1", "Essai"]
).exit_code if "chapitres" != CIBLE else None
print(json.dumps(resultats))
'''


def _lancer_sans(module: str, tmp_path: Path) -> dict:
    script = tmp_path / "sans_module.py"
    script.write_text(SCRIPT, encoding="utf-8")
    restants = [COMMANDES[m] for m in MODULES_METIER if m != module]
    processus = subprocess.run(
        [sys.executable, str(script), module, *restants],
        capture_output=True,
        text=True,
        cwd=Path(__file__).parent.parent,
        env={
            "PATH": "/usr/bin:/bin",
            "PREPA_DB": str(tmp_path / f"sans_{module}.db"),
            "HOME": str(tmp_path),
        },
        timeout=60,
    )
    assert processus.returncode == 0, processus.stderr
    return json.loads(processus.stdout.strip().splitlines()[-1])


@pytest.mark.parametrize("module", MODULES_SUPPRIMABLES)
def test_cli_survit_a_labsence_dun_module(module, tmp_path):
    resultats = _lancer_sans(module, tmp_path)
    assert resultats["aide_code"] == 0
    assert resultats["init"] == 0
    # Le module absent a disparu du CLI...
    assert COMMANDES[module] not in resultats["aide"].split()
    # ... et tous les autres repondent encore, aide comme commande reelle.
    for autre in MODULES_METIER:
        if autre == module:
            continue
        assert resultats[COMMANDES[autre]] == 0, autre
        assert COMMANDES[autre] in resultats["aide"]
    assert resultats["chap_add"] == 0


def test_absence_du_pivot_ne_casse_pas_le_cli(tmp_path):
    """Supprimer le pivot emporte ce qui en depend, et rien d'autre.

    `chapitres` est le seul module que les autres ont le droit d'importer : son
    retrait fait disparaitre ceux qui s'en servent. `calcul`, qui ne raisonne
    pas par chapitre, reste monte et utilisable. Le CLI ne plante nulle part :
    une commande absente repond une erreur d'usage, jamais une trace.
    """
    resultats = _lancer_sans("chapitres", tmp_path)
    assert resultats["aide_code"] == 0
    assert resultats["init"] == 0
    assert "init" in resultats["aide"]
    for module in ["chapitres", "carnet", "colles", "indexation", "anki"]:
        commande = COMMANDES[module]
        assert commande not in resultats["aide"].split()
        if commande != "chap":
            assert resultats[commande] == 2   # usage error de click, pas un plantage
    # `calcul`, `anglais` et `cit` ne raisonnent pas par chapitre : ils
    # survivent au pivot, et restent utilisables sans lui.
    for commande in ("calcul", "anglais", "cit", "web"):
        assert commande in resultats["aide"]
        assert resultats[commande] == 0


def test_tous_les_modules_sont_montes():
    """Les huit modules metier repondent, chacun sous son nom de commande."""
    from prepa.cli import app

    montes = {groupe.name for groupe in app.registered_groups}
    assert montes == set(COMMANDES.values())
    assert set(MODULES) == set(MODULES_METIER)


def _fichiers_du_module(module: str) -> list[Path]:
    """Un module est soit un fichier, soit un paquet (`calcul`)."""
    racine = Path(__file__).parent.parent / "prepa"
    fichier = racine / f"{module}.py"
    if fichier.is_file():
        return [fichier]
    return sorted((racine / module).rglob("*.py"))


# `web` est une seconde facade, au meme titre que `cli.py` : il consomme tous
# les modules metier. La regle qu'il doit tenir n'est pas l'independance, mais
# la paresse — chaque import se fait dans le corps d'une route, pour qu'un
# module supprime n'emporte que la sienne.
MODULES_INDEPENDANTS = [m for m in MODULES_METIER if m != "web"]


def test_le_web_importe_les_modules_metier_paresseusement():
    source = (Path(__file__).parent.parent / "prepa" / "web" / "api.py").read_text(
        encoding="utf-8")
    arbre = ast.parse(source)
    dans_une_fonction = {
        id(noeud)
        for fonction in ast.walk(arbre) if isinstance(fonction, ast.FunctionDef)
        for noeud in ast.walk(fonction)
    }
    for noeud in ast.walk(arbre):
        if not isinstance(noeud, ast.ImportFrom) or not (noeud.module or "").startswith("prepa."):
            continue
        if noeud.module in {"prepa.db", "prepa.util"}:
            continue      # socle commun, toujours present
        assert id(noeud) in dans_une_fonction, (
            f"api.py importe {noeud.module} au chargement, ligne {noeud.lineno}"
        )


@pytest.mark.parametrize("module", MODULES_INDEPENDANTS)
def test_aucune_dependance_croisee(module):
    """Un module metier n'importe que le pivot, `db`, `util`, et ses propres fichiers."""
    autorises = IMPORTS_AUTORISES | {f"prepa.{module}"}
    for chemin in _fichiers_du_module(module):
        _verifier_imports(chemin, autorises, module)


def _verifier_imports(chemin: Path, autorises: set[str], module: str) -> None:
    source = chemin.read_text(encoding="utf-8")
    for noeud in ast.walk(ast.parse(source)):
        if isinstance(noeud, ast.Import):
            noms = [alias.name for alias in noeud.names]
        elif isinstance(noeud, ast.ImportFrom):
            base = noeud.module or ""
            # `from prepa import carnet` importe un module, `from prepa.util import x`
            # une simple fonction : seul le premier cas designe un autre module.
            noms = [base] + (
                [f"{base}.{alias.name}" for alias in noeud.names] if base == "prepa" else []
            )
        else:
            continue
        for nom in noms:
            if not nom.startswith("prepa"):
                continue
            interne = nom.startswith(f"prepa.{module}.") or nom == f"prepa.{module}"
            assert interne or nom in autorises, f"{chemin.name} importe {nom}"


def test_prepa_calcul_ne_charge_pas_sympy():
    """Le paquet `calcul` est importe au demarrage : sympy doit rester dehors."""
    script = (
        "import sys, json;"
        " import prepa.cli;"
        " print(json.dumps(sorted(m for m in sys.modules if m.split('.')[0] in"
        " ('sympy', 'mpmath', 'pypdf'))))"
    )
    processus = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True, text=True, cwd=Path(__file__).parent.parent, timeout=60,
    )
    assert processus.returncode == 0, processus.stderr
    assert json.loads(processus.stdout.strip()) == []


def test_chaque_module_expose_le_contrat():
    import importlib

    for nom in MODULES_METIER:
        module = importlib.import_module(f"prepa.{nom}")
        assert isinstance(module.NOM_COMMANDE, str) and module.NOM_COMMANDE
        assert hasattr(module.app, "registered_commands")
