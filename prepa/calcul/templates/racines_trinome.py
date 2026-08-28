"""Plus grande racine d'un trinome a racines entieres."""

from __future__ import annotations

import random

import sympy

from prepa.calcul.base import X, TemplateBase, afficher, coefficient, entier


class RacinesTrinome(TemplateBase):
    cle = "racines_trinome"
    famille = "polynomes"
    libelle = "plus grande racine d'un trinome"
    max_ops = 4

    def _tirer(self, rng: random.Random) -> dict:
        return {
            "a": entier(rng, -4, 4, sauf=(0,)),
            "r1": entier(rng, -6, 6),
            "r2": entier(rng, -6, 6),
        }

    def _degenere(self, p: dict) -> bool:
        # Racine double : « la plus grande » n'a plus d'interet.
        return p["r1"] == p["r2"]

    def _trinome(self, p: dict) -> sympy.Basic:
        return sympy.expand(p["a"] * (X - p["r1"]) * (X - p["r2"]))

    def _enonce(self, p: dict) -> str:
        return f"plus grande racine de   {afficher(self._trinome(p))}"

    def _reponse(self, p: dict) -> sympy.Basic:
        # Voie A : les racines ont ete choisies avant de developper.
        return sympy.Integer(max(p["r1"], p["r2"]))

    def _verite(self, p: dict) -> sympy.Basic:
        # Voie B : sympy resout l'equation.
        return max(sympy.solve(sympy.Eq(self._trinome(p), 0), X))
