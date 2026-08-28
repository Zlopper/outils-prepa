"""Primitive d'une fonction usuelle, celle qui s'annule en 0.

Pinner la constante en 0 n'est pas un detail de confort : sans cela, deux
reponses correctes different d'une constante et la correction automatique
n'aurait pas de sens.
"""

from __future__ import annotations

import random

import sympy

from prepa.calcul.base import X, TemplateBase, afficher, coefficient

FORMES = ("monome", "exp", "cos", "sin")


class PrimitiveUsuelle(TemplateBase):
    cle = "primitive_usuelle"
    famille = "integration"
    libelle = "primitive s'annulant en 0"
    max_ops = 16

    def _tirer(self, rng: random.Random) -> dict:
        return {
            "forme": rng.choice(FORMES),
            "a": coefficient(rng),
            "b": coefficient(rng),
            "n": rng.randint(1, 4),
        }

    def _fonction(self, p: dict) -> sympy.Basic:
        a, b, n = p["a"], p["b"], p["n"]
        return {
            "monome": a * X**n,
            "exp": a * sympy.exp(b * X),
            "cos": a * sympy.cos(b * X),
            "sin": a * sympy.sin(b * X),
        }[p["forme"]]

    def _enonce(self, p: dict) -> str:
        return f"primitive nulle en 0 de   {afficher(self._fonction(p))}"

    def _reponse(self, p: dict) -> sympy.Basic:
        # Voie A : la primitive usuelle, ajustee pour s'annuler en 0.
        a, b, n = sympy.Integer(p["a"]), sympy.Integer(p["b"]), p["n"]
        return {
            "monome": a * X ** (n + 1) / (n + 1),
            "exp": a / b * (sympy.exp(b * X) - 1),
            "cos": a / b * sympy.sin(b * X),
            "sin": a / b * (1 - sympy.cos(b * X)),
        }[p["forme"]]

    def _verite(self, p: dict) -> sympy.Basic:
        # Voie B : integration definie de 0 a x, qui fixe la constante d'elle-meme.
        t = sympy.Symbol("t", real=True)
        return sympy.integrate(self._fonction(p).subs(X, t), (t, 0, X))
