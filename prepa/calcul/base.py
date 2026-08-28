"""Socle des templates : l'item, le contrat, et les garde-fous communs.

Ce module importe sympy au niveau module, et c'est voulu : il n'est jamais
charge au demarrage du CLI, seulement quand une commande `prepa calcul` s'execute.
`prepa/calcul/__init__.py`, lui, reste vide de sympy — un test le verifie.
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass
from typing import Protocol

import sympy
from sympy import Basic
from sympy.parsing.sympy_parser import (
    implicit_multiplication_application,
    parse_expr,
    standard_transformations,
)

X = sympy.Symbol("x", real=True)
N = sympy.Symbol("n", positive=True, integer=True)
K = sympy.Symbol("k", positive=True, integer=True)

COEFFICIENT_MAX = 9      # coefficients entiers dans [-9, 9]
DENOMINATEUR_MAX = 12    # aucun denominateur au-dela : ca doit se faire de tete
MAX_ESSAIS = 500         # garde-fou du tirage sous contraintes

MOTIF_DECIMAL = re.compile(r"\d\.\d")
MOTIF_FRACTION = re.compile(r"(\d+)\s*/\s*(\d+)")
# Defense en profondeur : `parse_expr` avec un global_dict restreint refuse deja
# ces formes, on ne leur laisse meme pas atteindre l'analyseur.
MOTIF_INTERDIT = re.compile(r"__|\bimport\b|\blambda\b|[;\\]")
LONGUEUR_MAX_SAISIE = 200


class ErreurTirage(RuntimeError):
    """Le tirage sous contraintes n'a pas abouti : le template est mal calibre."""


@dataclass(frozen=True)
class Item:
    """Une question tiree."""

    enonce: str          # affiche a l'utilisateur, notation ASCII lisible
    reponse: Basic       # expression sympy
    reponse_str: str     # forme canonique affichee a la correction
    seed: int


class Template(Protocol):
    """Contrat que chaque fichier de `templates/` doit remplir."""

    cle: str
    famille: str
    libelle: str
    max_ops: int

    def generer(self, rng: random.Random) -> Item: ...
    def contraintes_ok(self, item: Item) -> bool: ...
    def verite_terrain(self, item: Item) -> Basic: ...
    def verifier(self, item: Item, saisie: str) -> bool: ...


class GenerateurSeme(random.Random):
    """Un `random.Random` qui se souvient de sa graine.

    L'item doit porter sa graine, et la signature `generer(rng)` du contrat ne
    la transmet pas : on la fait voyager avec le generateur. C'est aussi ce qui
    permet a `verite_terrain` de rejouer exactement le meme tirage.
    """

    def __init__(self, graine: int) -> None:
        super().__init__(graine)
        self.graine = int(graine)


# --- Tirage --------------------------------------------------------------


def entier(rng: random.Random, mini: int, maxi: int, sauf: tuple[int, ...] = ()) -> int:
    """Entier dans [mini, maxi], en excluant des valeurs degenerantes."""
    while True:
        valeur = rng.randint(mini, maxi)
        if valeur not in sauf:
            return valeur


def coefficient(rng: random.Random, nul_permis: bool = False) -> int:
    """Coefficient entier dans [-9, 9], jamais nul quand cela degenererait."""
    return entier(rng, -COEFFICIENT_MAX, COEFFICIENT_MAX, () if nul_permis else (0,))


def rationnel(rng: random.Random) -> sympy.Rational:
    """Rationnel non nul de denominateur <= 12."""
    return sympy.Rational(coefficient(rng), entier(rng, 1, DENOMINATEUR_MAX))


# --- Garde-fous ----------------------------------------------------------


def sans_flottant(expression: Basic) -> bool:
    """Aucun flottant nulle part : tout doit rester exact."""
    return not expression.atoms(sympy.Float)


def denominateurs_ok(expression: Basic) -> bool:
    """Tous les denominateurs rationnels tiennent sous DENOMINATEUR_MAX."""
    return all(
        abs(nombre.q) <= DENOMINATEUR_MAX for nombre in expression.atoms(sympy.Rational)
    )


def enonce_ok(enonce: str) -> bool:
    """Meme exigence sur la chaine affichee : ni decimale, ni gros denominateur."""
    if MOTIF_DECIMAL.search(enonce):
        return False
    return all(
        int(denominateur) <= DENOMINATEUR_MAX
        for _, denominateur in MOTIF_FRACTION.findall(enonce)
    )


def afficher(expression: Basic) -> str:
    """Forme ASCII lisible, celle que l'utilisateur peut retaper telle quelle.

    `log` devient `ln` : c'est la notation francaise, et l'analyseur accepte
    les deux a la saisie.
    """
    return sympy.sstr(expression).replace("log(", "ln(")


# --- Analyse de la saisie utilisateur ------------------------------------

TRANSFORMATIONS = standard_transformations + (implicit_multiplication_application,)

# Liste blanche. `Integer`, `Float` et `Rational` sont indispensables : les
# transformations standard de sympy les appellent pour convertir les nombres.
FONCTIONS = {
    "sqrt": sympy.sqrt, "exp": sympy.exp, "ln": sympy.log, "log": sympy.log,
    "sin": sympy.sin, "cos": sympy.cos, "tan": sympy.tan,
    "pi": sympy.pi, "e": sympy.E, "I": sympy.I, "i": sympy.I,
    "Abs": sympy.Abs, "abs": sympy.Abs,
    "Integer": sympy.Integer, "Float": sympy.Float, "Rational": sympy.Rational,
    "Symbol": sympy.Symbol,
}
SYMBOLES = {"x": X, "n": N, "k": K}


def analyser(saisie: str, variables: tuple[str, ...] = ("x",)) -> Basic | None:
    """Analyse la saisie utilisateur. Jamais `eval`, jamais `sympify` brut.

    Retourne None sur toute saisie invalide ou hostile, sans jamais lever ni
    executer quoi que ce soit : le dictionnaire global est une liste blanche,
    donc un nom inconnu devient un symbole, pas un appel.
    """
    if not isinstance(saisie, str):
        return None
    texte = saisie.strip()
    if not texte or len(texte) > LONGUEUR_MAX_SAISIE or MOTIF_INTERDIT.search(texte):
        return None
    dictionnaire = dict(FONCTIONS)
    dictionnaire.update({nom: SYMBOLES[nom] for nom in variables if nom in SYMBOLES})
    try:
        expression = parse_expr(
            texte,
            local_dict=dictionnaire,
            global_dict=dictionnaire,
            transformations=TRANSFORMATIONS,
            evaluate=True,
        )
    except Exception:  # noqa: BLE001 - toute saisie fautive vaut un refus
        return None
    if not isinstance(expression, Basic):
        return None
    return expression


def egales(premiere: Basic, seconde: Basic) -> bool:
    """Egalite mathematique, par paliers du moins cher au plus cher.

    `expand` et `cancel` preservent l'equivalence : s'ils annulent la
    difference, `simplify` l'aurait annulee aussi. Ils ne peuvent donc pas
    rendre le controle plus permissif, seulement plus rapide — et sur les
    quinze mille items des tests, l'ecart se compte en minutes.
    """
    if premiere == seconde:
        return True
    difference = premiere - seconde
    if difference == 0:
        return True
    if sympy.expand(difference) == 0:
        return True
    try:
        if sympy.cancel(difference) == 0:
            return True
    except sympy.PolynomialError:
        pass
    return sympy.simplify(difference) == 0


def equivalentes(donnee: Basic, attendue: Basic) -> bool:
    """Egalite mathematique, pas egalite d'ecriture : `x*2` vaut `2*x`."""
    try:
        if egales(donnee, attendue):
            return True
        return bool(donnee.equals(attendue))
    except Exception:  # noqa: BLE001 - une comparaison impossible vaut un refus
        return False


# --- Classe de base ------------------------------------------------------


class TemplateBase:
    """Implementation commune : tirage sous contraintes, correction, verite terrain.

    Un template concret fournit cinq methodes privees. La separation entre
    `_reponse` (voie de generation) et `_verite` (voie de controle) est la
    raison d'etre de la classe : les tests comparent les deux, ce qui n'a de
    sens que si elles ne partagent pas leur calcul.
    """

    cle: str = ""
    famille: str = ""
    libelle: str = ""
    max_ops: int = 12
    variables: tuple[str, ...] = ("x",)

    MEMO_MAX = 512

    def __init__(self) -> None:
        # Le tirage est deterministe : generation et controle rejouent la meme
        # graine, autant ne le faire qu'une fois.
        self._memo: dict[int, dict] = {}

    # --- a fournir par le template concret
    def _tirer(self, rng: random.Random) -> dict:
        raise NotImplementedError

    def _enonce(self, p: dict) -> str:
        raise NotImplementedError

    def _reponse(self, p: dict) -> Basic:
        """Voie A : la reponse construite par la formule connue."""
        raise NotImplementedError

    def _verite(self, p: dict) -> Basic:
        """Voie B : la meme reponse, recalculee par un chemin sympy independant."""
        raise NotImplementedError

    def _degenere(self, p: dict) -> bool:
        """Cas degeneres propres a la famille."""
        return False

    # --- contrat commun
    def _parametres(self, rng: random.Random) -> dict:
        """Tire des parametres jusqu'a ce que toutes les contraintes tiennent.

        La boucle de rejet vit ici, et nulle part ailleurs : c'est ce qui rend
        le tirage rejouable a l'identique a partir de la seule graine.
        """
        for _ in range(MAX_ESSAIS):
            parametres = self._tirer(rng)
            if self._degenere(parametres):
                continue
            reponse = self._reponse(parametres)
            if not self._reponse_acceptable(reponse):
                continue
            if not enonce_ok(self._enonce(parametres)):
                continue
            return parametres
        raise ErreurTirage(
            f"{self.cle} : aucun tirage acceptable en {MAX_ESSAIS} essais"
        )

    def _reponse_acceptable(self, reponse: Basic) -> bool:
        return (
            sans_flottant(reponse)
            and denominateurs_ok(reponse)
            and sympy.count_ops(reponse) <= self.max_ops
        )

    def _parametres_seme(self, graine: int) -> dict:
        """Parametres d'une graine, memoises."""
        if graine not in self._memo:
            if len(self._memo) >= self.MEMO_MAX:
                self._memo.clear()
            self._memo[graine] = self._parametres(GenerateurSeme(graine))
        return self._memo[graine]

    def generer(self, rng: random.Random) -> Item:
        graine = getattr(rng, "graine", None)
        parametres = self._parametres_seme(graine) if graine is not None else self._parametres(rng)
        reponse = self._reponse(parametres)
        return Item(
            enonce=self._enonce(parametres),
            reponse=reponse,
            reponse_str=afficher(reponse),
            seed=graine if graine is not None else 0,
        )

    def verite_terrain(self, item: Item) -> Basic:
        """Rejoue le tirage depuis la graine, puis emprunte la voie de controle."""
        return self._verite(self._parametres_seme(item.seed))

    def contraintes_ok(self, item: Item) -> bool:
        return self._reponse_acceptable(item.reponse) and enonce_ok(item.enonce)

    def verifier(self, item: Item, saisie: str) -> bool:
        expression = analyser(saisie, self.variables)
        if expression is None:
            return False
        return equivalentes(expression, item.reponse)
