"""Forme algebrique d'un produit de deux complexes."""

from __future__ import annotations

import random

import sympy

from prepa.calcul.base import TemplateBase, afficher, coefficient


class ProduitComplexes(TemplateBase):
    cle = "produit_complexes"
    famille = "complexes"
    libelle = "forme algebrique d'un produit"
    max_ops = 8

    def _tirer(self, rng: random.Random) -> dict:
        return {
            "a": coefficient(rng, nul_permis=True),
            "b": coefficient(rng),
            "c": coefficient(rng, nul_permis=True),
            "d": coefficient(rng),
        }

    def _facteurs(self, p: dict) -> tuple[sympy.Basic, sympy.Basic]:
        return p["a"] + p["b"] * sympy.I, p["c"] + p["d"] * sympy.I

    def _enonce(self, p: dict) -> str:
        premier, second = self._facteurs(p)
        return f"forme algebrique de   ({afficher(premier)})*({afficher(second)})"

    def _reponse(self, p: dict) -> sympy.Basic:
        # Voie A : (ac - bd) + i(ad + bc), la formule ecrite a la main.
        a, b, c, d = p["a"], p["b"], p["c"], p["d"]
        return sympy.Integer(a * c - b * d) + sympy.Integer(a * d + b * c) * sympy.I

    def _verite(self, p: dict) -> sympy.Basic:
        # Voie B : sympy developpe le produit.
        premier, second = self._facteurs(p)
        return sympy.expand(premier * second)
