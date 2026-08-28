"""Derivee d'un polynome."""

from __future__ import annotations

import random

import sympy

from prepa.calcul.base import X, TemplateBase, afficher, coefficient


class DeriveePolynome(TemplateBase):
    cle = "derivee_polynome"
    famille = "derivation"
    libelle = "derivee d'un polynome"
    max_ops = 22

    def _tirer(self, rng: random.Random) -> dict:
        degre = rng.randint(2, 4)
        # coefficients[i] est celui de x**i ; celui de plus haut degre est non nul.
        coefficients = [coefficient(rng, nul_permis=True) for _ in range(degre)]
        coefficients.append(coefficient(rng))
        return {"coefficients": coefficients}

    def _polynome(self, p: dict) -> sympy.Basic:
        return sympy.Add(*(c * X**i for i, c in enumerate(p["coefficients"])))

    def _enonce(self, p: dict) -> str:
        return f"derivee de   {afficher(self._polynome(p))}"

    def _reponse(self, p: dict) -> sympy.Basic:
        # Voie A : derivation terme a terme, sans appeler sympy.diff.
        return sympy.Add(*(i * c * X ** (i - 1) for i, c in enumerate(p["coefficients"]) if i))

    def _verite(self, p: dict) -> sympy.Basic:
        # Voie B : la derivation symbolique de sympy.
        return sympy.diff(self._polynome(p), X)
