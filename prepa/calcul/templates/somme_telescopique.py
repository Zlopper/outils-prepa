"""Somme telescopique : forme close en fonction de n."""

from __future__ import annotations

import random

import sympy

from prepa.calcul.base import K, N, TemplateBase, afficher, coefficient, entier

FORMES = ("fraction", "carre")


class SommeTelescopique(TemplateBase):
    cle = "somme_telescopique"
    famille = "sommes"
    libelle = "somme telescopique"
    max_ops = 14
    variables = ("n",)

    def _tirer(self, rng: random.Random) -> dict:
        return {"forme": rng.choice(FORMES), "c": coefficient(rng), "a": entier(rng, 0, 9)}

    def _terme(self, p: dict) -> sympy.Basic:
        c, a = p["c"], p["a"]
        return {
            "fraction": c / ((K + a) * (K + a + 1)),
            "carre": c * ((K + a) ** 2 - (K + a - 1) ** 2),
        }[p["forme"]]

    def _enonce(self, p: dict) -> str:
        return f"somme pour k de 1 a n de   {afficher(self._terme(p))}"

    def _reponse(self, p: dict) -> sympy.Basic:
        # Voie A : le telescopage, u(n+1) - u(1), ecrit a la main.
        c, a = sympy.Integer(p["c"]), p["a"]
        if p["forme"] == "fraction":
            # somme de 1/((k+a)(k+a+1)) = 1/(a+1) - 1/(n+a+1)
            return sympy.together(c * (sympy.Rational(1, a + 1) - 1 / (N + a + 1)))
        # somme de (k+a)**2 - (k+a-1)**2 = (n+a)**2 - a**2
        return sympy.expand(c * ((N + a) ** 2 - a**2))

    def _verite(self, p: dict) -> sympy.Basic:
        # Voie B : la sommation symbolique de sympy.
        return sympy.summation(self._terme(p), (K, 1, N))
