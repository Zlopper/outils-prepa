"""Equivalent en 0 d'une somme de deux termes d'ordres differents.

L'enonce demande la forme la plus simple, c x**n : sans cette convention, un
equivalent reste vrai a un terme negligeable pres et rien ne serait corrigeable.
"""

from __future__ import annotations

import random

import sympy

from prepa.calcul.base import X, TemplateBase, afficher, coefficient

# forme -> (ordre du terme dominant, coefficient de cet ordre en fonction de a)
TERMES = {
    "sin": (1, lambda a: a),
    "ln": (1, lambda a: a),
    "exp": (1, lambda a: a),
    "tan": (1, lambda a: a),
    "cos": (2, lambda a: -sympy.Rational(a**2, 2)),
}


class Equivalent(TemplateBase):
    cle = "equivalent"
    famille = "asymptotique"
    libelle = "equivalent en 0"
    max_ops = 8

    def _tirer(self, rng: random.Random) -> dict:
        return {
            "forme": rng.choice(sorted(TERMES)),
            "a": coefficient(rng),
            "b": coefficient(rng),
            "puissance": rng.randint(3, 5),
        }

    def _terme(self, p: dict) -> sympy.Basic:
        a = p["a"]
        return {
            "sin": sympy.sin(a * X),
            "ln": sympy.log(1 + a * X),
            "exp": sympy.exp(a * X) - 1,
            "tan": sympy.tan(a * X),
            "cos": sympy.cos(a * X) - 1,
        }[p["forme"]]

    def _fonction(self, p: dict) -> sympy.Basic:
        # Un terme d'ordre superieur, negligeable, pour que l'exercice ne soit
        # pas une simple lecture du tableau des equivalents usuels.
        return self._terme(p) + p["b"] * X ** p["puissance"]

    def _enonce(self, p: dict) -> str:
        return f"equivalent en 0 (forme c*x**n) de   {afficher(self._fonction(p))}"

    def _reponse(self, p: dict) -> sympy.Basic:
        # Voie A : le tableau des equivalents usuels.
        ordre, facteur = TERMES[p["forme"]]
        return facteur(p["a"]) * X**ordre

    def _verite(self, p: dict) -> sympy.Basic:
        # Voie B : le terme dominant extrait par sympy.
        return self._fonction(p).as_leading_term(X)
