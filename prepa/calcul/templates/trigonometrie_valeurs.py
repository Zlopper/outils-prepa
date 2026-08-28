"""Valeur exacte d'une expression trigonometrique en un angle remarquable.

La voie A est une table ecrite a la main, en douziemes de tour ; la voie B est
l'evaluation de sympy. Les deux ne partagent rien.
"""

from __future__ import annotations

import random

import sympy

from prepa.calcul.base import TemplateBase, afficher, coefficient, entier

DENOMINATEURS = (1, 2, 3, 4, 6)
FONCTIONS = ("cos", "sin", "tan")

# cos(m * pi / 12) pour m de 0 a 23. Seuls les multiples utiles sont renseignes,
# les autres angles ne sont jamais tires.
UN_DEMI = sympy.Rational(1, 2)
RACINE2 = sympy.sqrt(2) / 2
RACINE3 = sympy.sqrt(3) / 2
TABLE_COS = {
    0: sympy.Integer(1), 2: RACINE3, 3: RACINE2, 4: UN_DEMI, 6: sympy.Integer(0),
    8: -UN_DEMI, 9: -RACINE2, 10: -RACINE3, 12: sympy.Integer(-1),
    14: -RACINE3, 15: -RACINE2, 16: -UN_DEMI, 18: sympy.Integer(0),
    20: UN_DEMI, 21: RACINE2, 22: RACINE3,
}


def cos_table(douziemes: int) -> sympy.Basic:
    """cos(m*pi/12), lu dans la table, sans rien demander a sympy."""
    return TABLE_COS[douziemes % 24]


def sin_table(douziemes: int) -> sympy.Basic:
    """sin(t) = cos(t - pi/2), soit six douziemes de moins."""
    return cos_table(douziemes - 6)


class TrigonometrieValeurs(TemplateBase):
    cle = "trigonometrie_valeurs"
    famille = "trigonometrie"
    libelle = "valeur exacte d'un angle remarquable"
    max_ops = 8

    def _tirer(self, rng: random.Random) -> dict:
        return {
            "fonction": rng.choice(FONCTIONS),
            "c": coefficient(rng),
            "k": entier(rng, -11, 11),
            "d": rng.choice(DENOMINATEURS),
        }

    def _douziemes(self, p: dict) -> int:
        return p["k"] * 12 // p["d"]

    def _degenere(self, p: dict) -> bool:
        # tan n'existe pas la ou le cosinus s'annule.
        return p["fonction"] == "tan" and cos_table(self._douziemes(p)) == 0

    def _angle(self, p: dict) -> sympy.Basic:
        return sympy.Rational(p["k"], p["d"]) * sympy.pi

    def _expression(self, p: dict) -> sympy.Basic:
        angle = self._angle(p)
        return p["c"] * {
            "cos": sympy.cos, "sin": sympy.sin, "tan": sympy.tan
        }[p["fonction"]](angle)

    def _enonce(self, p: dict) -> str:
        angle = afficher(self._angle(p))
        return f"valeur exacte de   {p['c']}*{p['fonction']}({angle})"

    def _reponse(self, p: dict) -> sympy.Basic:
        # Voie A : la table des valeurs remarquables.
        m = self._douziemes(p)
        valeur = {
            "cos": cos_table(m),
            "sin": sin_table(m),
            "tan": sympy.nsimplify(sin_table(m) / cos_table(m)) if cos_table(m) else None,
        }[p["fonction"]]
        return p["c"] * valeur

    def _verite(self, p: dict) -> sympy.Basic:
        # Voie B : sympy evalue l'expression trigonometrique lui-meme.
        return self._expression(p)
