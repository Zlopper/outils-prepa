"""Limite d'un quotient, en 0 ou en +oo."""

from __future__ import annotations

import random

import sympy

from prepa.calcul.base import X, TemplateBase, afficher, coefficient

FORMES = ("rationnelle_infini", "sin_sur_x", "un_moins_cos")


class Limite(TemplateBase):
    cle = "limite"
    famille = "asymptotique"
    libelle = "limite d'un quotient"
    max_ops = 8

    def _tirer(self, rng: random.Random) -> dict:
        return {
            "forme": rng.choice(FORMES),
            "a": coefficient(rng),
            "b": coefficient(rng, nul_permis=True),
            "c": coefficient(rng),
            "d": coefficient(rng, nul_permis=True),
        }

    def _fonction(self, p: dict) -> sympy.Basic:
        a, b, c, d = p["a"], p["b"], p["c"], p["d"]
        return {
            "rationnelle_infini": (a * X**2 + b * X) / (c * X**2 + d * X + 1),
            "sin_sur_x": sympy.sin(a * X) / (c * X),
            "un_moins_cos": (1 - sympy.cos(a * X)) / (c * X**2),
        }[p["forme"]]

    def _point(self, p: dict):
        return sympy.oo if p["forme"] == "rationnelle_infini" else 0

    def _enonce(self, p: dict) -> str:
        ou = "+oo" if p["forme"] == "rationnelle_infini" else "0"
        return f"limite en {ou} de   {afficher(self._fonction(p))}"

    def _reponse(self, p: dict) -> sympy.Basic:
        # Voie A : la limite connue, ecrite directement.
        a, c = sympy.Integer(p["a"]), sympy.Integer(p["c"])
        return {
            "rationnelle_infini": a / c,
            "sin_sur_x": a / c,
            "un_moins_cos": a**2 / (2 * c),
        }[p["forme"]]

    def _verite(self, p: dict) -> sympy.Basic:
        # Voie B : le calcul de limite de sympy.
        return sympy.limit(self._fonction(p), X, self._point(p))
