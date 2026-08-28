"""Derivee d'un quotient de deux fonctions affines."""

from __future__ import annotations

import random

import sympy

from prepa.calcul.base import X, TemplateBase, afficher, coefficient


class DeriveeQuotient(TemplateBase):
    cle = "derivee_quotient"
    famille = "derivation"
    libelle = "derivee d'un quotient"
    max_ops = 16

    def _tirer(self, rng: random.Random) -> dict:
        return {
            "a": coefficient(rng),
            "b": coefficient(rng, nul_permis=True),
            "c": coefficient(rng),
            "d": coefficient(rng, nul_permis=True),
        }

    def _degenere(self, p: dict) -> bool:
        # ad - bc = 0 : la fonction est constante, la derivee est nulle.
        return p["a"] * p["d"] - p["b"] * p["c"] == 0

    def _termes(self, p: dict) -> tuple[sympy.Basic, sympy.Basic]:
        return p["a"] * X + p["b"], p["c"] * X + p["d"]

    def _enonce(self, p: dict) -> str:
        haut, bas = self._termes(p)
        return f"derivee de   ({afficher(haut)})/({afficher(bas)})"

    def _reponse(self, p: dict) -> sympy.Basic:
        # Voie A : la formule du quotient, (u'v - uv')/v**2.
        haut, bas = self._termes(p)
        return (p["a"] * bas - haut * p["c"]) / bas**2

    def _verite(self, p: dict) -> sympy.Basic:
        # Voie B : sympy derive le quotient.
        haut, bas = self._termes(p)
        return sympy.diff(haut / bas, X)
