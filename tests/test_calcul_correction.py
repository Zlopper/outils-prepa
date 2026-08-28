"""Correction : uniquement sympy, jamais `eval`, et rien d'executable.

La saisie utilisateur est le seul endroit du projet ou du texte arbitraire
entre dans une expression : ces tests sont autant securite que justesse.
"""

from __future__ import annotations

import sympy
import pytest

from prepa.calcul.base import X, GenerateurSeme, Item, analyser
from prepa.calcul.registre import charger

CLES = sorted(charger())
GRAINES = [12345, 20000, 31337]

SAISIES_HOSTILES = [
    "", "   ", "))(", "((", "import os", "__import__('os')", "eval('1+1')",
    "os.system('ls')", "open('/etc/passwd')", "lambda: 1", "x;y", "1 if 1 else 2",
    "exec('x=1')", "x." * 50, "(" * 300, "\\\\", "__class__", "().__class__",
]


def _item(reponse) -> Item:
    return Item(enonce="test", reponse=reponse, reponse_str=str(reponse), seed=1)


@pytest.mark.parametrize("cle", CLES)
@pytest.mark.parametrize("graine", GRAINES)
def test_accepte_sa_propre_reponse(cle, graine):
    """La forme affichee a la correction doit etre acceptee si on la retape."""
    template = charger()[cle]
    item = template.generer(GenerateurSeme(graine))
    assert template.verifier(item, item.reponse_str), f"{cle} : {item.reponse_str}"


@pytest.mark.parametrize("cle", CLES)
@pytest.mark.parametrize("graine", GRAINES)
def test_accepte_une_ecriture_equivalente(cle, graine):
    """`2*x` et `x*2` sont la meme reponse ; l'ecriture n'est pas corrigee."""
    template = charger()[cle]
    item = template.generer(GenerateurSeme(graine))
    autre = sympy.sstr(sympy.expand(item.reponse)).replace("log(", "ln(")
    assert template.verifier(item, autre), f"{cle} : {autre}"
    assert template.verifier(item, f"({item.reponse_str})"), cle


@pytest.mark.parametrize("cle", CLES)
@pytest.mark.parametrize("graine", GRAINES)
def test_rejette_une_reponse_perturbee(cle, graine):
    """Un signe inverse ou un +1 doivent etre refuses."""
    template = charger()[cle]
    item = template.generer(GenerateurSeme(graine))
    assert not template.verifier(item, f"({item.reponse_str}) + 1"), cle
    if item.reponse != 0:
        assert not template.verifier(item, f"-({item.reponse_str})"), cle


@pytest.mark.parametrize("cle", CLES)
@pytest.mark.parametrize("saisie", SAISIES_HOSTILES)
def test_saisie_hostile(cle, saisie):
    """Aucune saisie ne doit lever, ni executer quoi que ce soit."""
    template = charger()[cle]
    item = template.generer(GenerateurSeme(12345))
    assert template.verifier(item, saisie) is False


def test_aucune_execution_de_code(tmp_path):
    """Preuve directe : une saisie qui tenterait d'ecrire un fichier n'ecrit rien."""
    temoin = tmp_path / "temoin.txt"
    saisie = f"open({str(temoin)!r}, 'w').write('rate')"
    template = charger()["derivee_polynome"]
    item = template.generer(GenerateurSeme(12345))
    assert template.verifier(item, saisie) is False
    assert not temoin.exists()


def test_analyser_refuse_sans_lever():
    for saisie in SAISIES_HOSTILES:
        assert analyser(saisie) is None, saisie
    assert analyser(None) is None
    assert analyser("x" * 500) is None


def test_analyser_accepte_les_formes_usuelles():
    assert analyser("2*x") == 2 * X
    assert analyser("x*2") == 2 * X
    assert analyser("3x") == 2 * X + X            # multiplication implicite
    assert analyser("ln(x)") == sympy.log(X)
    assert analyser("e**x") == sympy.exp(X)
    assert analyser("sqrt(3)/2") == sympy.sqrt(3) / 2


def test_equivalences_numeriques():
    """`1/2` et `0.5` sont la meme reponse ; `2*x` et `x*2` aussi."""
    template = charger()["derivee_polynome"]
    demi = _item(sympy.Rational(1, 2))
    assert template.verifier(demi, "1/2")
    assert template.verifier(demi, "0.5")
    assert template.verifier(demi, "2/4")
    assert not template.verifier(demi, "0.51")

    lineaire = _item(2 * X)
    assert template.verifier(lineaire, "2*x")
    assert template.verifier(lineaire, "x*2")
    assert template.verifier(lineaire, "2x")
    assert template.verifier(lineaire, "x+x")
    assert not template.verifier(lineaire, "2*x + 1")
    assert not template.verifier(lineaire, "-2*x")


def test_reponse_vide_refusee():
    template = charger()["derivee_polynome"]
    item = template.generer(GenerateurSeme(12345))
    assert template.verifier(item, "") is False
    assert template.verifier(item, "?") is False
