"""Tirage sous contraintes, parametre sur tous les templates du registre.

Les mille tirages par template sont marques `lent` : `pytest -m "not lent"`
donne une boucle rapide au quotidien, la suite complete garde la couverture.
"""

from __future__ import annotations

import sympy
import pytest

from prepa.calcul.base import (
    DENOMINATEUR_MAX,
    MOTIF_DECIMAL,
    GenerateurSeme,
    egales,
)
from prepa.calcul.registre import charger, familles

NOMBRE_TIRAGES = 1000
GRAINE_DEPART = 12345
ENONCES_DISTINCTS_MIN = 200

CLES = sorted(charger())


def test_le_registre_est_peuple():
    registre = charger()
    assert len(registre) >= 15
    assert len(familles(registre)) >= 5


@pytest.mark.parametrize("cle", CLES)
def test_contrat_du_template(cle):
    """Chaque template annonce ce que le moteur attend de lui."""
    template = charger()[cle]
    assert template.cle == cle
    assert template.famille and template.libelle
    assert isinstance(template.max_ops, int) and template.max_ops > 0


@pytest.mark.parametrize("cle", CLES)
def test_determinisme(cle):
    """Meme graine, meme enonce et meme reponse, d'une execution a l'autre."""
    template = charger()[cle]
    for graine in range(GRAINE_DEPART, GRAINE_DEPART + 40):
        premier = template.generer(GenerateurSeme(graine))
        template._memo.clear()                      # on repart de zero
        second = template.generer(GenerateurSeme(graine))
        assert premier.enonce == second.enonce
        assert premier.reponse == second.reponse
        assert premier.reponse_str == second.reponse_str
        assert premier.seed == second.seed == graine


@pytest.mark.lent
@pytest.mark.parametrize("cle", CLES)
def test_mille_tirages(cle):
    """Mille tirages : contraintes, exactitude, et diversite des enonces.

    L'exactitude est verifiee item par item contre `verite_terrain`, qui
    recalcule la reponse par une voie sympy independante de la generation.
    """
    template = charger()[cle]
    enonces: set[str] = set()
    for indice in range(NOMBRE_TIRAGES):
        graine = GRAINE_DEPART + indice
        item = template.generer(GenerateurSeme(graine))
        contexte = f"{cle} graine={graine} : {item.enonce} -> {item.reponse_str}"

        assert item.seed == graine, contexte
        assert template.contraintes_ok(item), contexte
        # Aucun flottant, ni dans la reponse ni dans l'enonce affiche.
        assert not item.reponse.atoms(sympy.Float), contexte
        assert not MOTIF_DECIMAL.search(item.enonce), contexte
        # Denominateurs a portee de tete.
        assert all(
            abs(nombre.q) <= DENOMINATEUR_MAX for nombre in item.reponse.atoms(sympy.Rational)
        ), contexte
        assert sympy.count_ops(item.reponse) <= template.max_ops, contexte
        # Aucun cas degenere propre a la famille.
        assert not template._degenere(template._parametres_seme(graine)), contexte
        # La voie de controle retombe sur la meme reponse.
        assert egales(item.reponse, template.verite_terrain(item)), contexte

        enonces.add(item.enonce)

    assert len(enonces) >= ENONCES_DISTINCTS_MIN, (
        f"{cle} : seulement {len(enonces)} enonces distincts sur {NOMBRE_TIRAGES}"
    )
