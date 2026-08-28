"""Developpement limite a l'ordre 3 en 0.

Les coefficients sont volontairement petits : avec a jusqu'a 9, le terme en
a**3 depasse ce qu'on calcule de tete.
"""

from __future__ import annotations

import random

import sympy

from prepa.calcul.base import X, TemplateBase, afficher, coefficient, entier

FORMES = ("exp", "ln", "inverse", "sin", "cos")
ORDRE = 3


class DlOrdre3(TemplateBase):
    cle = "dl_ordre_3"
    famille = "asymptotique"
    libelle = "DL a l'ordre 3 en 0"
    max_ops = 20

    def _tirer(self, rng: random.Random) -> dict:
        # `a` reste petit : au-dela, le terme en a**3 sort du calcul mental.
        # `c` en facteur, lui, ne coute rien et donne la diversite des enonces.
        return {
            "forme": rng.choice(FORMES),
            "a": entier(rng, -3, 3, sauf=(0,)),
            "c": coefficient(rng),
        }

    def _fonction(self, p: dict) -> sympy.Basic:
        a = p["a"]
        return p["c"] * {
            "exp": sympy.exp(a * X),
            "ln": sympy.log(1 + a * X),
            "inverse": 1 / (1 - a * X),
            "sin": sympy.sin(a * X),
            "cos": sympy.cos(a * X),
        }[p["forme"]]

    def _enonce(self, p: dict) -> str:
        return f"DL a l'ordre 3 en 0 de   {afficher(self._fonction(p))}"

    def _reponse(self, p: dict) -> sympy.Basic:
        # Voie A : les coefficients tabules des developpements usuels.
        a = sympy.Integer(p["a"])
        u = a * X
        return p["c"] * {
            "exp": 1 + u + u**2 / 2 + u**3 / 6,
            "ln": u - u**2 / 2 + u**3 / 3,
            "inverse": 1 + u + u**2 + u**3,
            "sin": u - u**3 / 6,
            "cos": 1 - u**2 / 2,
        }[p["forme"]].expand()

    def _verite(self, p: dict) -> sympy.Basic:
        # Voie B : le polynome de Taylor par les derivees successives en 0,
        # soit la definition meme du DL, sans passer par la table usuelle.
        fonction = self._fonction(p)
        return sympy.Add(*(
            fonction.diff(X, ordre).subs(X, 0) / sympy.factorial(ordre) * X**ordre
            for ordre in range(ORDRE + 1)
        )).expand()
