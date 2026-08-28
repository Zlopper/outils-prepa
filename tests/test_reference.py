"""La sortie du CLI ne change pas.

Le remaniement de la phase A a ete fait sans avoir capture les sorties d'abord :
il a fallu reconstituer l'ancien code pour prouver l'equivalence. Ce fichier
existe pour que cela n'arrive plus. Les sorties de reference sont versionnees ;
toute divergence fait echouer un test, et la mettre a jour demande un geste
explicite.

Regenerer apres un changement voulu :
    python -m tests.reference.regenerer
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

RACINE = Path(__file__).parent.parent
DOSSIER = Path(__file__).parent / "reference"
ATTENDUES = DOSSIER / "sorties"


def commandes() -> list[str]:
    lignes = (DOSSIER / "COMMANDES.txt").read_text(encoding="utf-8").splitlines()
    return [l.strip() for l in lignes if l.strip() and not l.startswith("#")]


def nom_fichier(commande: str) -> str:
    return commande.replace(" ", "_").replace("--", "").replace("/", "_") + ".txt"


def construire(dossier: Path) -> dict[str, str]:
    """Cree la base de reference et retourne l'environnement pour l'utiliser."""
    sys.path.insert(0, str(DOSSIER.parent))
    from reference.peupler import peupler

    base = dossier / "reference.db"
    documents = dossier / "documents"
    environnement = {
        **os.environ,
        "PREPA_DB": str(base),
        "XDG_CONFIG_HOME": str(dossier / "config"),
        "XDG_CACHE_HOME": str(dossier / "cache"),
        "COLUMNS": "200",             # la largeur ne doit pas dependre du terminal
        "NO_COLOR": "1",
    }
    ancien = dict(os.environ)
    os.environ.update({k: v for k, v in environnement.items() if k in
                       ("PREPA_DB", "XDG_CONFIG_HOME", "XDG_CACHE_HOME")})
    try:
        from prepa import db

        conn = db.connexion()
        peupler(conn, documents)
        conn.close()
    finally:
        os.environ.clear()
        os.environ.update(ancien)
    environnement["PREPA_DOCUMENTS"] = str(documents)
    return environnement


def executer(commande: str, environnement: dict[str, str]) -> str:
    """Lance une commande du CLI et retourne stdout + stderr, normalises."""
    arguments = commande.replace("DOCUMENTS", environnement["PREPA_DOCUMENTS"]).split()
    processus = subprocess.run(
        [sys.executable, "-m", "prepa", *arguments],
        capture_output=True, text=True, cwd=RACINE, env=environnement, timeout=120,
    )
    texte = processus.stdout + processus.stderr
    # Le dossier temporaire change a chaque execution : il ne doit pas entrer
    # dans la reference.
    return texte.replace(environnement["PREPA_DOCUMENTS"], "<DOCUMENTS>")


@pytest.fixture(scope="module")
def environnement(tmp_path_factory):
    return construire(tmp_path_factory.mktemp("reference"))


@pytest.mark.parametrize("commande", commandes())
def test_sortie_inchangee(commande, environnement):
    attendu = ATTENDUES / nom_fichier(commande)
    assert attendu.is_file(), (
        f"aucune reference pour `prepa {commande}`\n"
        "  regenere avec : python -m tests.reference.regenerer"
    )
    obtenu = executer(commande, environnement)
    if obtenu != attendu.read_text(encoding="utf-8"):
        pytest.fail(
            f"`prepa {commande}` ne produit plus la meme sortie.\n"
            "Si le changement est voulu : python -m tests.reference.regenerer\n"
            f"--- attendu ---\n{attendu.read_text(encoding='utf-8')}\n"
            f"--- obtenu ---\n{obtenu}"
        )


def test_toutes_les_references_sont_utilisees():
    """Une reference orpheline signale une commande retiree sans menage."""
    attendus = {nom_fichier(c) for c in commandes()}
    presents = {f.name for f in ATTENDUES.glob("*.txt")}
    assert presents - attendus == set(), f"references orphelines : {presents - attendus}"
