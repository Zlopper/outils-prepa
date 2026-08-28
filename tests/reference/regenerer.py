"""Regenere les sorties de reference. Geste explicite, jamais automatique.

    python -m tests.reference.regenerer

Relis toujours le `git diff` qui en resulte : c'est la seule occasion de voir
qu'un changement de comportement a eu lieu.
"""

from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from tests.test_reference import ATTENDUES, commandes, construire, executer, nom_fichier


def main() -> None:
    dossier = Path(tempfile.mkdtemp())
    try:
        environnement = construire(dossier)
        if ATTENDUES.exists():
            shutil.rmtree(ATTENDUES)
        ATTENDUES.mkdir(parents=True)
        for commande in commandes():
            sortie = executer(commande, environnement)
            (ATTENDUES / nom_fichier(commande)).write_text(sortie, encoding="utf-8")
            print(f"  {commande}  ({len(sortie)} octets)")
        print(f"\n{len(commandes())} references ecrites dans {ATTENDUES}")
    finally:
        shutil.rmtree(dossier, ignore_errors=True)


if __name__ == "__main__":
    main()
