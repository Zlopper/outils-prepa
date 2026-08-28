"""Derivee d'une fonction composee f(ax + b)."""

from __future__ import annotations

import random

import sympy

from prepa.calcul.base import X, TemplateBase, afficher, coefficient

FORMES = ("puissance", "exp", "ln", "sin", "cos")


class DeriveeComposee(TemplateBase):
    cle = "derivee_composee"
    famille = "derivation"
    libelle = "derivee d'une composee"
    max_ops = 16

    def _tirer(self, rng: random.Random) -> dict:
        return {
            "forme": rng.choice(FORMES),
            "a": coefficient(rng),
            "b": coefficient(rng, nul_permis=True),
            "n": rng.randint(2, 5),
        }

    def _interieur(self, p: dict) -> sympy.Basic:
        return p["a"] * X + p["b"]

    def _fonction(self, p: dict) -> sympy.Basic:
        u = self._interieur(p)
        return {
            "puissance": u ** p["n"],
            "exp": sympy.exp(u),
            "ln": sympy.log(u),
            "sin": sympy.sin(u),
            "cos": sympy.cos(u),
        }[p["forme"]]

    def _enonce(self, p: dict) -> str:
        return f"derivee de   {afficher(self._fonction(p))}"

    def _reponse(self, p: dict) -> sympy.Basic:
        # Voie A : la formule de derivation en chaine, ecrite a la main.
        a, n = p["a"], p["n"]
        u = self._interieur(p)
        return {
            "puissance": n * a * u ** (n - 1),
            "exp": a * sympy.exp(u),
            "ln": a / u,
            "sin": a * sympy.cos(u),
            "cos": -a * sympy.sin(u),
        }[p["forme"]]

    def _verite(self, p: dict) -> sympy.Basic:
        # Voie B : sympy derive la composee lui-meme.
        return sympy.diff(self._fonction(p), X)
