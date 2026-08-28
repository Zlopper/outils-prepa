"""Integrale definie d'un polynome."""

from __future__ import annotations

import random

import sympy

from prepa.calcul.base import X, TemplateBase, afficher, coefficient, entier


class IntegraleDefinie(TemplateBase):
    cle = "integrale_definie"
    famille = "integration"
    libelle = "integrale definie d'un polynome"
    max_ops = 8

    def _tirer(self, rng: random.Random) -> dict:
        degre = rng.randint(1, 3)
        coefficients = [coefficient(rng, nul_permis=True) for _ in range(degre)]
        coefficients.append(coefficient(rng))
        bas = entier(rng, -3, 3)
        return {"coefficients": coefficients, "bas": bas, "haut": entier(rng, bas + 1, bas + 4)}

    def _polynome(self, p: dict) -> sympy.Basic:
        return sympy.Add(*(c * X**i for i, c in enumerate(p["coefficients"])))

    def _enonce(self, p: dict) -> str:
        return (
            f"integrale de {p['bas']} a {p['haut']} de   {afficher(self._polynome(p))}"
        )

    def _reponse(self, p: dict) -> sympy.Basic:
        # Voie A : primitive terme a terme, evaluee aux deux bornes.
        haut, bas = sympy.Integer(p["haut"]), sympy.Integer(p["bas"])
        return sympy.Add(*(
            sympy.Rational(c, i + 1) * (haut ** (i + 1) - bas ** (i + 1))
            for i, c in enumerate(p["coefficients"])
        ))

    def _verite(self, p: dict) -> sympy.Basic:
        # Voie B : l'integration definie de sympy.
        return sympy.integrate(self._polynome(p), (X, p["bas"], p["haut"]))
