"""Systeme lineaire 3x3 : on demande la valeur d'une seule inconnue.

Une seule inconnue, parce que taper un triplet coute plus de temps que le
resoudre, et que la reponse doit rester une expression scalaire.
"""

from __future__ import annotations

import random

import sympy

from prepa.calcul.base import TemplateBase, entier

INCONNUES = ("x", "y", "z")


class SystemeLineaire3x3(TemplateBase):
    cle = "systeme_lineaire_3x3"
    famille = "algebre_lineaire"
    libelle = "systeme lineaire 3x3"
    max_ops = 6

    def _tirer(self, rng: random.Random) -> dict:
        return {
            "matrice": [[entier(rng, -4, 4) for _ in range(3)] for _ in range(3)],
            "solution": [entier(rng, -5, 5) for _ in range(3)],
            "cible": rng.randrange(3),
        }

    def _degenere(self, p: dict) -> bool:
        # Determinant nul : le systeme n'a pas de solution unique.
        return sympy.Matrix(p["matrice"]).det() == 0

    def _second_membre(self, p: dict) -> list[int]:
        """b = A.s, calcule ligne par ligne : c'est la construction, pas la resolution."""
        return [
            sum(coefficient * valeur for coefficient, valeur in zip(ligne, p["solution"]))
            for ligne in p["matrice"]
        ]

    def _enonce(self, p: dict) -> str:
        lignes = []
        for ligne, membre in zip(p["matrice"], self._second_membre(p)):
            termes = []
            for coefficient, inconnue in zip(ligne, INCONNUES):
                if coefficient == 0:
                    continue
                signe = "-" if coefficient < 0 else "+"
                valeur = "" if abs(coefficient) == 1 else str(abs(coefficient))
                termes.append(f"{signe} {valeur}{inconnue}")
            equation = " ".join(termes).lstrip("+ ").replace("- ", "-", 1) or "0"
            lignes.append(f"{equation} = {membre}")
        return (
            f"systeme :  {' ;  '.join(lignes)}   -> valeur de {INCONNUES[p['cible']]}"
        )

    def _reponse(self, p: dict) -> sympy.Basic:
        # Voie A : la solution a ete choisie avant de fabriquer le systeme.
        return sympy.Integer(p["solution"][p["cible"]])

    def _verite(self, p: dict) -> sympy.Basic:
        # Voie B : sympy resout le systeme.
        matrice = sympy.Matrix(p["matrice"])
        membre = sympy.Matrix(self._second_membre(p))
        return matrice.solve(membre)[p["cible"]]
