"""Derivee d'un produit."""

from __future__ import annotations

import random

import sympy

from prepa.calcul.base import X, TemplateBase, afficher, coefficient

FACTEURS = ("exp", "sin", "cos", "ln")


class DeriveeProduit(TemplateBase):
    cle = "derivee_produit"
    famille = "derivation"
    libelle = "derivee d'un produit"
    max_ops = 20

    def _tirer(self, rng: random.Random) -> dict:
        return {
            "forme": rng.choice(FACTEURS),
            "a": coefficient(rng),
            "b": coefficient(rng, nul_permis=True),
            "c": coefficient(rng),
        }

    def _facteurs(self, p: dict) -> tuple[sympy.Basic, sympy.Basic]:
        """u : un polynome de degre 1 ; v : une fonction usuelle."""
        u = p["a"] * X + p["b"]
        v = {
            "exp": sympy.exp(p["c"] * X),
            "sin": sympy.sin(p["c"] * X),
            "cos": sympy.cos(p["c"] * X),
            "ln": sympy.log(X),
        }[p["forme"]]
        return u, v

    def _derivees(self, p: dict) -> tuple[sympy.Basic, sympy.Basic]:
        c = p["c"]
        v_prime = {
            "exp": c * sympy.exp(c * X),
            "sin": c * sympy.cos(c * X),
            "cos": -c * sympy.sin(c * X),
            "ln": sympy.Integer(1) / X,
        }[p["forme"]]
        return sympy.Integer(p["a"]), v_prime

    def _enonce(self, p: dict) -> str:
        u, v = self._facteurs(p)
        return f"derivee de   ({afficher(u)})*{afficher(v)}"

    def _reponse(self, p: dict) -> sympy.Basic:
        # Voie A : u'v + uv', applique a la main.
        u, v = self._facteurs(p)
        u_prime, v_prime = self._derivees(p)
        return u_prime * v + u * v_prime

    def _verite(self, p: dict) -> sympy.Basic:
        # Voie B : sympy derive le produit.
        u, v = self._facteurs(p)
        return sympy.diff(u * v, X)
