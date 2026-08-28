"""Decomposition en elements simples a deux poles."""

from __future__ import annotations

import random

import sympy

from prepa.calcul.base import X, TemplateBase, afficher, coefficient, entier


class DecompositionElementsSimples(TemplateBase):
    cle = "decomposition_elements_simples"
    famille = "fractions"
    libelle = "decomposition en elements simples"
    max_ops = 14

    def _tirer(self, rng: random.Random) -> dict:
        return {
            "p": coefficient(rng),
            "q": coefficient(rng),
            "c": entier(rng, -6, 6),
            "d": entier(rng, -6, 6),
        }

    def _degenere(self, p: dict) -> bool:
        # Deux poles confondus : ce n'est plus la meme decomposition.
        return p["c"] == p["d"]

    def _fraction(self, p: dict) -> sympy.Basic:
        numerateur = p["p"] * (X - p["d"]) + p["q"] * (X - p["c"])
        return numerateur / ((X - p["c"]) * (X - p["d"]))

    def _enonce(self, p: dict) -> str:
        return f"elements simples de   {afficher(self._fraction(p))}"

    def _reponse(self, p: dict) -> sympy.Basic:
        # Voie A : les residus ont ete choisis avant de recomposer la fraction.
        return p["p"] / (X - p["c"]) + p["q"] / (X - p["d"])

    def _verite(self, p: dict) -> sympy.Basic:
        # Voie B : la decomposition calculee par sympy.
        return sympy.apart(self._fraction(p), X)
